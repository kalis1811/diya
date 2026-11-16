import json
import re
import time
from collections.abc import Iterator
from dataclasses import asdict, dataclass, field

from rank_bm25 import BM25Okapi

from brain import persona
from brain.browser_actions import run_browser_command
from brain.config import Settings
from brain.memory import parse_preference_command, parse_remember_command
from brain.logical_reasoning import answer_ordering_question
from brain.news import get_news_answer
from brain.storage import get_storage
from brain.ollama_client import OllamaDown
from brain.llm import ChatResult, LLMProvider, create_llm_provider
from brain.sequential_thinking import (
    chat_with_sequential_thinking,
    should_use_project_context,
    should_use_sequential_thinking,
)
from brain.reasoning import ReasoningContext, ReasoningPipeline
from brain.scheduling import appointment_schedule

COLLECTION = "brain"
_RRF_K = 60

# Stopwords are stripped from BM25 tokens (index and query sides): stopword
# overlap would otherwise open the evidence gate for any English sentence pair.
_STOPWORDS = frozenset(
    "a an and are as at be been but by did do does for from has have he her his "
    "how i in is it its my of on or she that the their them they this to was we "
    "were what when where which who why will with you your".split())
_QUERY_WRAPPERS = frozenset(
    "according chat chats file files note notes document documents pdf image images "
    "message messages say says said tell told me please based about explain summarize "
    "summarize describe using from in my own".split())
_FOLLOW_UP_RE = re.compile(
    r"^(?:and\b|what about\b|how about\b|why\b|how so\b|tell me more\b|"
    r"what do you mean\b|can you explain\b|it\b|that\b|they\b|those\b|these\b|this\b)",
    re.IGNORECASE)
_SOURCE_REQUEST_RE = re.compile(
    r"\b(?:according\s+to|from|in)\s+(?:my\s+)?(?:files?|documents?|notes?|chats?|history)\b",
    re.IGNORECASE)
_SOURCE_FILENAME_RE = re.compile(
    r"\b([\w.-]+\.(?:pdf|markdown|md|txt|docx?|csv|html?|json))\b",
    re.IGNORECASE,
)
_RECOMMENDATION_RE = re.compile(
    r"\bwhat\b.{0,35}\b(?:best|better)\b|"
    r"\bwhich\b.{0,80}\b(?:best|better|should\s+i\s+choose)\b|"
    r"\b(?:recommend|recommendation)\b",
    re.IGNORECASE,
)
_RECOMMENDATION_SCHEMA = {
    "type": "object",
    "properties": {
        "choice": {"type": "string"},
        "reason": {"type": "string"},
        "tradeoff": {"type": "string"},
        "alternatives": {
            "type": "array", "maxItems": 3, "items": {
                "type": "object",
                "properties": {"title": {"type": "string"},
                               "best_for": {"type": "string"}},
                "required": ["title", "best_for"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["choice", "reason", "tradeoff", "alternatives"],
    "additionalProperties": False,
}
_SELF_CONTAINED_SCHEDULE_RE = re.compile(
    r"(?=.*\b(?:schedule|plan)\b)(?=.*\bappointment\b)"
    r"(?=.*\b\d{1,2}(?::\d{2})?\s*(?:am|pm)\b)"
    r"(?=.*\b(?:travel|drive|trip|commute)\b.{0,50}\b\d+\s*"
    r"(?:minutes?|mins?|hours?|hrs?)\b)",
    re.IGNORECASE | re.DOTALL)


def _retrieval_question(question: str, history: list[dict] | None) -> str:
    """Add the last user question to short follow-ups so retrieval keeps its topic."""
    if not history:
        return question
    prior = next((item.get("content", "") for item in reversed(history)
                  if item.get("role") == "user" and item.get("content")), "")
    short_or_referential = len(question.split()) <= 5 or _FOLLOW_UP_RE.search(question.strip())
    return f"{prior}\n{question}" if prior and short_or_referential else question


def _needs_personal_retrieval(question: str) -> bool:
    # When the user supplies the appointment and travel times and asks for a
    # schedule, solve from those facts instead of retrieving unrelated chat
    # templates or instructions. Explicit questions about stored sources still
    # use retrieval.
    if (_SELF_CONTAINED_SCHEDULE_RE.search(question) and
            not _SOURCE_REQUEST_RE.search(question)):
        return False
    return persona.is_personal_fact_question(question)


def _should_search_knowledge(question: str,
                             history: list[dict] | None = None) -> bool:
    """Use local documents only when the user asks about their stored material."""
    search_question = _retrieval_question(question, history)
    return (_needs_personal_retrieval(search_question)
            or bool(_SOURCE_REQUEST_RE.search(search_question))
            or bool(_requested_source_names(search_question)))


def _saved_response_preferences(settings: Settings, question: str) -> list[str]:
    return get_storage(settings).memories.preferences(question)


def _saved_corrections(settings: Settings, question: str) -> list[str]:
    return [item["text"] for item in get_storage(settings).memories.recall(question)
            if item["kind"] == "correction"]


def _liked_answer_examples(settings: Settings, question: str) -> list[str]:
    return get_storage(settings).memories.liked_examples(question)


def should_use_deep_thinking(question: str, requested: bool = False,
                             model: str = "", capabilities=None) -> bool:
    """Use supported extra reasoning on request or for clearly complex tasks."""
    automatic = bool(re.search(
        r"\b(?:reason\s+through|think\s+(?:carefully|through)|analy[sz]e|"
        r"debug|step[ -]by[ -]step|multi[ -]step|prove|calculate|derive|"
        r"trade[ -]offs?|compare\s+(?:options|approaches|alternatives))\b",
        question, re.I))
    if not requested and not automatic:
        return False
    return bool(capabilities and capabilities.thinking is True)


def _thinking_capabilities(client):
    discover = getattr(client, "model_capabilities", None)
    return discover() if discover is not None else None


def _structured_recommendation(client, settings, question: str,
                               messages: list[dict]) -> ChatResult | None:
    """Force recommendation answers into a direct choice when JSON output is supported."""
    if not _RECOMMENDATION_RE.search(question):
        return None
    capabilities = _thinking_capabilities(client)
    if not capabilities or capabilities.structured_output is not True:
        return None
    recommendation_messages = [
        {"role": "system", "content": (
            "You are Diya. The user asks for a recommendation. Give one useful default choice "
            "even when they have not told you their preferences. Do not say 'it depends', do not "
            "say there is no best option, and do not ask a follow-up question. Treat the answer "
            "as a subjective pick, not an objective ranking. Give a short reason and one drawback. "
            "You may add up to three distinct alternatives, each with an actual game title and a "
            "short genre/use case. Never repeat the main choice. Use an empty alternatives array "
            "if no distinct option is useful. Do not invent awards, polls, rankings, statistics, "
            "or current popularity. Return only the required JSON object."
        )},
        *messages[1:-1],
        messages[-1],
    ]
    result = None
    payload = None
    for attempt in range(2):
        try:
            result = client.chat(
                recommendation_messages, format=_RECOMMENDATION_SCHEMA,
                think=False, max_tokens=350, keep_alive=settings.keep_alive)
            try:
                payload = json.loads(result.text)
            except (ValueError, TypeError):
                match = re.search(r"\{[\s\S]*\}", result.text)
                payload = json.loads(match.group(0)) if match else None
        except (ValueError, TypeError, AttributeError):
            payload = None
        if isinstance(payload, dict):
            choice = str(payload.get("choice", "")).strip()
            reason = str(payload.get("reason", "")).strip()
            tradeoff = str(payload.get("tradeoff", "")).strip()
            alternatives = payload.get("alternatives", [])
            invalid_choice = (not choice or choice.casefold().startswith((
                "it depends", "there is no", "no single", "i can't", "i cannot"))
                or "?" in choice)
            if reason and tradeoff and isinstance(alternatives, list) and not invalid_choice:
                answer = f"My pick: {choice}. {reason} Trade-off: {tradeoff}"
                choice_key = " ".join(choice.casefold().split())
                seen = {choice_key}
                clean_alternatives = []
                for item in alternatives:
                    if not isinstance(item, dict):
                        continue
                    title = " ".join(str(item.get("title", "")).split())
                    best_for = " ".join(str(item.get("best_for", "")).split())
                    title_key = title.casefold()
                    words = title.split()
                    generic_article = (len(words) > 1 and words[0].casefold() in {"a", "an", "the"}
                                       and words[1][:1].islower())
                    repeats_choice = (title_key == choice_key
                                      or title_key.startswith(choice_key + " "))
                    if (not title or not best_for or len(title) > 80
                            or generic_article or repeats_choice or title_key in seen
                            or "?" in title or "\n" in title):
                        continue
                    seen.add(title_key)
                    clean_alternatives.append((title, best_for[:100]))
                    if len(clean_alternatives) == 3:
                        break
                if clean_alternatives:
                    answer += " Other good fits:\n" + "\n".join(
                        f"- {title} — {best_for}"
                        for title, best_for in clean_alternatives)
                return ChatResult(answer, result.thinking, result.eval_count, result.tok_per_s)
        if attempt == 0:
            recommendation_messages.insert(-1, {"role": "system", "content": (
                "Retry: the choice field must name one concrete, real option, not a disclaimer "
                "or a statement that the answer depends on preferences. The user gave enough "
                "information for a reasonable default. Keep the choice to a short name and put "
                "the subjective caveat in the tradeoff field. Add up to three alternatives only "
                "when each is a distinct title, and never repeat the main choice. Do not ask a question."
            )})
    return None


class EmptyIndexError(RuntimeError):
    pass


@dataclass
class Source:
    file: str
    snippet: str
    score: float


@dataclass
class QueryResult:
    answer: str
    sources: list[Source]
    timing: dict = field(default_factory=dict)
    reasoning: dict = field(default_factory=dict)


def _tokenize(text: str) -> list[str]:
    return [t for t in re.findall(r"\w+", text.lower()) if t not in _STOPWORDS]


def _content_terms(question: str) -> set[str]:
    """Remove phrasing used to request personal context, keeping topic terms."""
    return set(_tokenize(question)) - _QUERY_WRAPPERS


def _source_file(meta: dict) -> str:
    base = meta.get("file_name") or meta.get("chat_name") or meta.get("file_path") or "unknown"
    page = meta.get("page")
    return f"{base}#p{page}" if page else base


def _requested_source_names(question: str) -> set[str]:
    """Extract explicit source filenames so named-file questions stay scoped."""
    return {match.group(1).casefold() for match in _SOURCE_FILENAME_RE.finditer(question)}


class _BM25:
    def __init__(self, corpus: dict[str, tuple[str, dict]]):
        self._ids = list(corpus)
        docs = [_tokenize(corpus[pid][0]) for pid in self._ids]
        self._bm25 = BM25Okapi(docs) if docs and any(docs) else None

    def search(self, query: str, top_k: int) -> list[tuple[str, float]]:
        if self._bm25 is None:
            return []
        scores = self._bm25.get_scores(_tokenize(query))
        ranked = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)[:top_k]
        # score is exactly 0.0 iff the doc contains none of the query terms;
        # tiny corpora can give matched terms negative IDF, so >0 would drop real hits
        return [(self._ids[i], scores[i]) for i in ranked if scores[i] != 0]


class BrainEngine:
    def __init__(self, index, client: LLMProvider, settings: Settings,
                 corpus: dict[str, tuple[str, dict]] | None = None,
                 qdrant=None, browser_opener=None):
        self._index = index
        self._client = client
        self._settings = settings
        self._corpus = corpus or {}
        self._bm25 = _BM25(self._corpus) if self._corpus else None
        self._qdrant = qdrant
        self._browser_opener = browser_opener
        self._reasoning = ReasoningPipeline(
            classify=self._classify_request,
            needs_memory=lambda text: bool(parse_remember_command(text))
            or _needs_personal_retrieval(text),
            needs_rag=_should_search_knowledge,
            needs_tools=lambda text: bool(re.search(
                r"\b(?:open|launch|visit|search|news|calendar|email)\b", text, re.I)),
        )

    @staticmethod
    def _classify_request(question: str) -> str:
        lowered = question.casefold()
        if persona.is_self_question(question):
            return "assistant_identity"
        if parse_remember_command(question):
            return "memory_update"
        if re.search(r"\b(?:open|launch|visit|search)\b", lowered):
            return "browser_action"
        if re.search(r"\b(?:news|headlines|latest)\b", lowered):
            return "news_lookup"
        if _needs_personal_retrieval(question):
            return "personal_memory"
        if _should_search_knowledge(question):
            return "knowledge_lookup"
        if _SELF_CONTAINED_SCHEDULE_RE.search(question):
            return "appointment_planning"
        return "general_chat"

    @classmethod
    def load(cls, settings: Settings, embed_model=None,
             client: LLMProvider | None = None) -> "BrainEngine":
        from llama_index.core import VectorStoreIndex
        from llama_index.vector_stores.qdrant import QdrantVectorStore
        from qdrant_client import QdrantClient
        from brain.embeddings import create_embedding

        qdrant = QdrantClient(path=str(settings.index_path))
        if not qdrant.collection_exists(COLLECTION) or \
                qdrant.count(COLLECTION, exact=True).count == 0:
            qdrant.close()
            raise EmptyIndexError(
                f"No index at {settings.index_path}. Run: uv run python -m brain.ingest")
        embed = embed_model or create_embedding(settings)
        store = QdrantVectorStore(client=qdrant, collection_name=COLLECTION)
        index = VectorStoreIndex.from_vector_store(store, embed_model=embed)
        corpus = _scroll_corpus(qdrant, COLLECTION)
        ollama = client or create_llm_provider(settings)
        return cls(index, ollama, settings, corpus=corpus, qdrant=qdrant)

    def _retrieve(self, question: str, top_k: int):
        requested_sources = _requested_source_names(question)
        dense = self._index.as_retriever(similarity_top_k=top_k * 2).retrieve(question)
        cand: dict[str, dict] = {}
        for rank, n in enumerate(dense):
            pid = str(n.id_)
            cand[pid] = {"text": n.get_content(), "metadata": dict(n.metadata),
                         "dense_rank": rank, "dense_score": float(n.score or 0.0),
                         "bm25_rank": None}
        if self._bm25 is not None:
            for rank, (pid, _s) in enumerate(self._bm25.search(question, top_k * 2)):
                if pid in cand:
                    cand[pid]["bm25_rank"] = rank
                elif pid in self._corpus:
                    text, meta = self._corpus[pid]
                    cand[pid] = {"text": text, "metadata": meta, "dense_rank": None,
                                 "dense_score": 0.0, "bm25_rank": rank}

        if requested_sources:
            # Seed all chunks from explicitly named indexed files, even if dense
            # retrieval omitted them from its initial top-k candidate list.
            for pid, (text, metadata) in self._corpus.items():
                source_name = _source_file(metadata).split("#", 1)[0]
                source_name = source_name.replace("\\", "/").rsplit("/", 1)[-1].casefold()
                if source_name in requested_sources:
                    cand.setdefault(pid, {
                        "text": text, "metadata": metadata, "dense_rank": None,
                        "dense_score": 0.0, "bm25_rank": None,
                    })
            # An explicit filename is a source constraint, not merely another
            # semantic hint. Exclude other documents from both context and chips.
            cand = {
                pid: candidate for pid, candidate in cand.items()
                if _source_file(candidate["metadata"]).split("#", 1)[0]
                .replace("\\", "/").rsplit("/", 1)[-1].casefold() in requested_sources
            }

        def rrf(c: dict) -> float:
            score = 0.0
            if c["dense_rank"] is not None:
                score += 1.0 / (_RRF_K + c["dense_rank"] + 1)
            if c["bm25_rank"] is not None:
                score += 1.0 / (_RRF_K + c["bm25_rank"] + 1)
            return score

        intent_terms = _content_terms(question)
        if intent_terms:
            # Keep a lexical guard for private chat history, where a broad
            # semantic match can surface an unrelated personal message. For
            # authored documents and web pages, allow confident dense matches
            # through even when the user paraphrases a key term; otherwise the
            # overlap check silently turns hybrid RAG back into exact-keyword
            # search.
            min_term_overlap = min(2, len(intent_terms))
            filtered = {}
            for pid, candidate in cand.items():
                overlap = len(intent_terms & set(_tokenize(candidate["text"])))
                category = str(candidate["metadata"].get("category", "")).casefold()
                if overlap >= min_term_overlap:
                    filtered[pid] = candidate
                elif (category in {"doc", "docs", "web"} and
                      (candidate["dense_score"] >= self._settings.min_score
                       or candidate["bm25_rank"] is not None)):
                    filtered[pid] = candidate
                # Chats, unknown sources, and legacy chunks without category
                # metadata keep the conservative overlap requirement.
            cand = filtered
        fused = sorted(cand.items(), key=lambda kv: rrf(kv[1]), reverse=True)[:top_k]

        def strong(c: dict) -> bool:
            return c["dense_score"] >= self._settings.min_score or c["bm25_rank"] is not None

        sources_by_file = {}
        for _, candidate in fused:
            source = Source(file=_source_file(candidate["metadata"]),
                            snippet=candidate["text"][:200],
                            score=round(candidate["dense_score"], 3))
            source_key = source.file.split("#", 1)[0].casefold()
            previous = sources_by_file.get(source_key)
            if previous is None or source.score > previous.score:
                sources_by_file[source_key] = source
        sources = list(sources_by_file.values())
        context = "\n\n---\n\n".join(
            f"[{_source_file(c['metadata'])}]\n{c['text']}" for _, c in fused)
        has_strong = any(strong(c) for _, c in fused) if fused else False
        memories = get_storage(self._settings).memories.recall(question)
        if memories:
            memory_text = "\n".join(f"- ({item['kind']}) {item['text']}" for item in memories)
            context = (context + "\n\n---\n\n" if context else "") + \
                f"[Personal memory]\n{memory_text}"
            query_terms = set(_tokenize(question))
            for item in memories:
                memory_terms = set(_tokenize(item["text"]))
                relevant = item["kind"] != "preference" or bool(query_terms & memory_terms)
                if relevant:
                    sources.append(Source(file="personal memory",
                                          snippet=item["text"][:200], score=1.0))
                    has_strong = True
        return context, sources, has_strong

    def query(self, question: str, top_k: int | None = None,
              deep_think: bool = False,
              history: list[dict] | None = None) -> QueryResult:
        result = self._reasoning.run(
            question,
            execute=lambda _context: self._query_core(question, top_k, deep_think, history),
            verify=self._verify_result,
        )
        if isinstance(result.value, BaseException):
            raise result.value
        if isinstance(result.value, QueryResult):
            result.value.reasoning = {
                "intent": result.context.intent,
                "needs_memory": result.context.needs_memory,
                "needs_rag": result.context.needs_rag,
                "needs_tools": result.context.needs_tools,
                "missing_information": list(result.context.missing_information),
                "confidence": result.context.confidence,
                "contradictions": list(result.context.contradictions),
                "plan": list(result.context.plan),
                "verified": result.verified,
            }
            return result.value
        return QueryResult(result.answer, [], {"reasoning_confidence": result.context.confidence})

    @staticmethod
    def _verify_result(value, context: ReasoningContext):
        if not isinstance(value, QueryResult):
            return False, [], ["The request did not produce a valid answer object."]
        evidence = [f"{source.file}: {source.snippet[:240]}" for source in value.sources]
        if evidence:
            context.missing_information = ()
        claims = []
        for source in value.sources:
            for match in re.finditer(r"\b\d+(?:[.,]\d+)?\b", source.snippet):
                nearby = source.snippet[max(0, match.start() - 70):match.end() + 70]
                terms = set(_tokenize(nearby))
                if terms:
                    claims.append((source.file, match.group(), terms))
        contradictions = []
        for index, (file_a, number_a, terms_a) in enumerate(claims):
            for file_b, number_b, terms_b in claims[index + 1:]:
                shared = len(terms_a & terms_b) / max(1, len(terms_a | terms_b))
                if file_a != file_b and number_a != number_b and shared >= 0.55:
                    contradictions.append(
                        f"Sources {file_a} and {file_b} report different values for a similar numeric claim.")
        return bool(value.answer.strip()) and not contradictions, evidence, contradictions

    def _query_core(self, question: str, top_k: int | None = None,
              deep_think: bool = False,
              history: list[dict] | None = None) -> QueryResult:
        t0 = time.perf_counter()
        greeting = persona.greeting_response(question, self._settings.user_name)
        if greeting is not None:
            return QueryResult(answer=greeting, sources=[],
                               timing={"retrieve_ms": 0, "generate_ms": 0,
                                       "tokens": 0, "tok_per_s": 0.0})
        ordering_answer = answer_ordering_question(question)
        if ordering_answer is not None:
            return QueryResult(answer=ordering_answer, sources=[],
                               timing={"retrieve_ms": 0, "generate_ms": 0,
                                       "tokens": 0, "tok_per_s": 0.0})
        if persona.is_self_question(question):
            answer = persona.self_response(
                question, self._settings.llm_model, self._settings,
                indexed_chunks=self.chunk_count())
            return QueryResult(answer=answer, sources=[],
                               timing={"retrieve_ms": 0,
                                       "generate_ms": round((time.perf_counter() - t0) * 1000),
                                       "tokens": 0, "tok_per_s": 0.0})
        news_answer = get_news_answer(question, self._settings)
        if news_answer is not None:
            return QueryResult(answer=news_answer, sources=[],
                               timing={"retrieve_ms": 0, "generate_ms": 0,
                                       "tokens": 0, "tok_per_s": 0.0})
        reminder_answer = persona.reminder_limit_response(question)
        if reminder_answer is not None:
            return QueryResult(answer=reminder_answer, sources=[],
                               timing={"retrieve_ms": 0, "generate_ms": 0,
                                       "tokens": 0, "tok_per_s": 0.0})
        remembered = parse_remember_command(question)
        if remembered:
            get_storage(self._settings).memories.add(remembered)
            return QueryResult(answer="Got it — I'll remember that.", sources=[],
                               timing={"retrieve_ms": 0, "generate_ms": 0,
                                       "tokens": 0, "tok_per_s": 0.0})
        preference = parse_preference_command(question)
        if preference:
            get_storage(self._settings).memories.add(preference, "preference")
            return QueryResult(answer="Got it — I'll use that preference in future answers.",
                               sources=[], timing={"retrieve_ms": 0, "generate_ms": 0,
                                                   "tokens": 0, "tok_per_s": 0.0})
        action_answer = run_browser_command(question, self._browser_opener)
        if action_answer is not None:
            return QueryResult(answer=action_answer, sources=[],
                               timing={"retrieve_ms": 0, "generate_ms": 0,
                                       "tokens": 0, "tok_per_s": 0.0})
        scheduled_answer = appointment_schedule(question)
        if scheduled_answer is not None:
            return QueryResult(answer=scheduled_answer, sources=[],
                               timing={"retrieve_ms": 0, "generate_ms": 0,
                                       "tokens": 0, "tok_per_s": 0.0})
        k = top_k or self._settings.top_k
        personal_question = _needs_personal_retrieval(question)
        if _should_search_knowledge(question, history):
            search_question = _retrieval_question(question, history)
            try:
                context, sources, has_strong = self._retrieve(search_question, k)
            except (ConnectionError, TimeoutError) as e:
                service = (f"SIE at {self._settings.sie_url}"
                           if self._settings.embed_backend == "sie" else
                           f"Ollama at {self._settings.ollama_host}")
                raise OllamaDown(
                    f"Embedding service unreachable ({service}): {e}") from e
        else:
            context, sources, has_strong = "", [], False
        t1 = time.perf_counter()
        if not has_strong and personal_question:
            return QueryResult(answer=persona.REFUSAL, sources=sources,
                               timing={"retrieve_ms": round((t1 - t0) * 1000),
                                       "generate_ms": 0, "tokens": 0, "tok_per_s": 0.0})
        if not has_strong:
            sources = []
        messages = [
            {"role": "system", "content": persona.build_system_prompt(
                context if has_strong else "", grounded_only=personal_question,
                preferences=_saved_response_preferences(self._settings, question),
                corrections=_saved_corrections(self._settings, question),
                liked_examples=_liked_answer_examples(self._settings, question))},
            *(history or []),
            {"role": "user", "content": question},
        ]
        recommendation = _structured_recommendation(
            self._client, self._settings, question, messages)
        if recommendation is not None:
            res = recommendation
        elif (should_use_sequential_thinking(question)
                or should_use_project_context(question)):
            res = chat_with_sequential_thinking(
                self._client, messages, keep_alive=self._settings.keep_alive)
        else:
            res = self._client.chat(
                messages, think=should_use_deep_thinking(
                    question, deep_think, self._settings.llm_model,
                    _thinking_capabilities(self._client)),
                max_tokens=self._settings.deep_think_max_tokens
                if should_use_deep_thinking(
                    question, deep_think, self._settings.llm_model,
                    _thinking_capabilities(self._client)) else None,
                keep_alive=self._settings.keep_alive)
        t2 = time.perf_counter()
        timing = {"retrieve_ms": round((t1 - t0) * 1000), "generate_ms": round((t2 - t1) * 1000),
                  "tokens": res.eval_count, "tok_per_s": res.tok_per_s}
        answer = res.text.strip() or "I couldn't generate an answer just now. Please try again."
        return QueryResult(answer=answer, sources=sources, timing=timing)

    def query_stream(self, question: str, top_k: int | None = None,
                     deep_think: bool = False,
                     history: list[dict] | None = None) -> Iterator[dict]:
        context = self._reasoning.understand(question)
        answer_parts = []
        try:
            for event in self._query_stream_core(question, top_k, deep_think, history):
                if event.get("type") == "delta":
                    answer_parts.append(event.get("text", ""))
                if event.get("type") == "final":
                    sources = event.get("sources", [])
                    normalized_sources = [Source(
                        str(source.get("file", "source")), str(source.get("snippet", "")),
                        float(source.get("score", 0.0)))
                        for source in sources if isinstance(source, dict)]
                    verified, evidence, contradictions = self._verify_result(
                        QueryResult("".join(answer_parts), normalized_sources), context)
                    context.evidence = evidence
                    context.contradictions = tuple(contradictions)
                    if context.evidence:
                        context.missing_information = ()
                    context.confidence = (0.25 if contradictions else 0.8 if context.evidence
                                          else 0.25 if context.missing_information else 0.55)
                    event["reasoning"] = {
                        "intent": context.intent,
                        "needs_memory": context.needs_memory,
                        "needs_rag": context.needs_rag,
                        "needs_tools": context.needs_tools,
                        "missing_information": list(context.missing_information),
                        "confidence": context.confidence,
                        "contradictions": list(context.contradictions),
                        "verified": verified,
                        "plan": list(context.plan),
                    }
                yield event
        except Exception as exc:
            yield {"type": "error", "detail": str(exc), "intent": context.intent}

    def _query_stream_core(self, question: str, top_k: int | None = None,
                           deep_think: bool = False,
                           history: list[dict] | None = None) -> Iterator[dict]:
        t0 = time.perf_counter()
        greeting = persona.greeting_response(question, self._settings.user_name)
        if greeting is not None:
            yield {"type": "delta", "text": greeting}
            yield {"type": "final", "sources": [],
                   "timing": {"retrieve_ms": round((time.perf_counter() - t0) * 1000)}}
            return
        ordering_answer = answer_ordering_question(question)
        if ordering_answer is not None:
            yield {"type": "delta", "text": ordering_answer}
            yield {"type": "final", "sources": [],
                   "timing": {"retrieve_ms": round((time.perf_counter() - t0) * 1000)}}
            return
        news_answer = get_news_answer(question, self._settings)
        if news_answer is not None:
            yield {"type": "delta", "text": news_answer}
            yield {"type": "final", "sources": [],
                   "timing": {"retrieve_ms": round((time.perf_counter() - t0) * 1000)}}
            return
        if persona.is_self_question(question):
            answer = persona.self_response(
                question, self._settings.llm_model, self._settings,
                indexed_chunks=self.chunk_count())
            yield {"type": "delta", "text": answer}
            yield {"type": "final", "sources": [],
                   "timing": {"retrieve_ms": round((time.perf_counter() - t0) * 1000)}}
            return
        reminder_answer = persona.reminder_limit_response(question)
        if reminder_answer is not None:
            yield {"type": "delta", "text": reminder_answer}
            yield {"type": "final", "sources": [], "timing": {"retrieve_ms": 0}}
            return
        remembered = parse_remember_command(question)
        if remembered:
            get_storage(self._settings).memories.add(remembered)
            yield {"type": "delta", "text": "Got it — I'll remember that."}
            yield {"type": "final", "sources": [], "timing": {"retrieve_ms": 0}}
            return
        preference = parse_preference_command(question)
        if preference:
            get_storage(self._settings).memories.add(preference, "preference")
            yield {"type": "delta", "text": "Got it — I'll use that preference in future answers."}
            yield {"type": "final", "sources": [], "timing": {"retrieve_ms": 0}}
            return
        action_answer = run_browser_command(question, self._browser_opener)
        if action_answer is not None:
            yield {"type": "delta", "text": action_answer}
            yield {"type": "final", "sources": [],
                   "timing": {"retrieve_ms": 0, "generate_ms": 0,
                              "tokens": 0, "tok_per_s": 0.0}}
            return
        scheduled_answer = appointment_schedule(question)
        if scheduled_answer is not None:
            yield {"type": "delta", "text": scheduled_answer}
            yield {"type": "final", "sources": [],
                   "timing": {"retrieve_ms": 0, "generate_ms": 0,
                              "tokens": 0, "tok_per_s": 0.0}}
            return
        k = top_k or self._settings.top_k
        personal_question = _needs_personal_retrieval(question)
        if _should_search_knowledge(question, history):
            search_question = _retrieval_question(question, history)
            try:
                context, sources, has_strong = self._retrieve(search_question, k)
            except (ConnectionError, TimeoutError) as e:
                service = (f"SIE at {self._settings.sie_url}"
                           if self._settings.embed_backend == "sie" else
                           f"Ollama at {self._settings.ollama_host}")
                raise OllamaDown(
                    f"Embedding service unreachable ({service}): {e}") from e
        else:
            context, sources, has_strong = "", [], False
        t1 = time.perf_counter()
        first = {"retrieve_ms": round((t1 - t0) * 1000)}
        if not has_strong and personal_question:
            yield {"type": "delta", "text": persona.REFUSAL}
            yield {"type": "final", "sources": [asdict(s) for s in sources], "timing": first}
            return
        if not has_strong:
            sources = []
        messages = [
            {"role": "system", "content": persona.build_system_prompt(
                context if has_strong else "", grounded_only=personal_question,
                preferences=_saved_response_preferences(self._settings, question),
                corrections=_saved_corrections(self._settings, question),
                liked_examples=_liked_answer_examples(self._settings, question))},
            *(history or []),
            {"role": "user", "content": question},
        ]
        recommendation = _structured_recommendation(
            self._client, self._settings, question, messages)
        if recommendation is not None:
            yield {"type": "delta", "text": recommendation.text}
            first["time_to_first_token_ms"] = round((time.perf_counter() - t0) * 1000)
        elif (should_use_sequential_thinking(question)
                or should_use_project_context(question)):
            # Tool-use rounds stay internal; emit only Diya's final response.
            result = chat_with_sequential_thinking(
                self._client, messages, keep_alive=self._settings.keep_alive)
            if result.text:
                yield {"type": "delta", "text": result.text}
            first["time_to_first_text_ms"] = (
                round((time.perf_counter() - t0) * 1000) if result.text else None)
        else:
            first_token_at = None
            for delta in self._client.chat_stream(
                    messages, think=should_use_deep_thinking(
                        question, deep_think, self._settings.llm_model,
                        _thinking_capabilities(self._client)),
                    max_tokens=self._settings.deep_think_max_tokens
                    if should_use_deep_thinking(
                        question, deep_think, self._settings.llm_model,
                        _thinking_capabilities(self._client)) else None,
                    keep_alive=self._settings.keep_alive):
                if first_token_at is None and delta:
                    first_token_at = time.perf_counter()
                yield {"type": "delta", "text": delta}
            first["time_to_first_token_ms"] = (
                round((first_token_at - t0) * 1000) if first_token_at else None)
        yield {"type": "final", "sources": [asdict(s) for s in sources], "timing": first}

    def chunk_count(self) -> int:
        if self._qdrant is not None:
            return self._qdrant.count(COLLECTION, exact=True).count
        if not self._settings.index_path.exists():
            return 0
        from qdrant_client import QdrantClient

        c = QdrantClient(path=str(self._settings.index_path))
        try:
            return c.count(COLLECTION, exact=True).count
        finally:
            c.close()


def _scroll_corpus(qdrant, collection: str) -> dict[str, tuple[str, dict]]:
    corpus: dict[str, tuple[str, dict]] = {}
    offset = None
    while True:
        points, offset = qdrant.scroll(
            collection_name=collection, limit=256, offset=offset,
            with_payload=True, with_vectors=False)
        for p in points:
            raw = (p.payload or {}).get("_node_content")
            if not raw:
                continue
            node = json.loads(raw)
            corpus[str(p.id)] = (node.get("text", ""), node.get("metadata") or {})
        if offset is None:
            return corpus


def load_engine(settings: Settings, embed_model=None,
                client: LLMProvider | None = None) -> BrainEngine:
    return BrainEngine.load(settings, embed_model=embed_model, client=client)
