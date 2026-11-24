from pathlib import Path
import json

from brain.config import Settings
from brain.engine import (BrainEngine, EmptyIndexError, QueryResult, Source,
                          should_use_deep_thinking)
from brain.ollama_client import ChatResult, OllamaDown
from brain.llm import ModelCapabilities


class FakeNode:
    def __init__(self, id_, text, score, meta):
        self.id_, self.text, self.score, self.metadata = id_, text, score, meta

    def get_content(self):
        return self.text


class FakeRetriever:
    def __init__(self, nodes, calls):
        self.nodes = nodes
        self.calls = calls

    def retrieve(self, q):
        self.calls.append(q)
        return self.nodes


class FakeIndex:
    def __init__(self, nodes):
        self.nodes = nodes
        self.retrieve_calls = []

    def as_retriever(self, similarity_top_k=5):
        return FakeRetriever(self.nodes, self.retrieve_calls)


class FakeClient:
    def __init__(self):
        self.calls = []

    def chat(self, messages, **kw):
        self.calls.append({"messages": messages, **kw})
        return ChatResult(text="The launch date is 2026-11-01 [meeting.md].",
                          thinking="", eval_count=10, tok_per_s=15.0)

    def chat_stream(self, messages, **kw):
        self.calls.append({"messages": messages, **kw})
        yield from ["The launch ", "date is 2026-11-01."]


def make_engine(settings, client=None, corpus=None):
    nodes = [FakeNode("p1", "We decided the launch date is 2026-11-01.", 0.82,
                      {"file_name": "meeting.md"}),
             FakeNode("p2", "Venue is the old library.", 0.61, {"file_name": "chat.txt"})]
    return BrainEngine(FakeIndex(nodes), client or FakeClient(), settings, corpus=corpus)


def make_settings(tmp_path):
    return Settings(raw_dir=tmp_path, index_path=tmp_path / "idx")


def test_vague_help_request_gets_focus_contract(tmp_path):
    client = FakeClient()
    eng = make_engine(make_settings(tmp_path), client)
    eng.query("I need a breakthrough")
    system = client.calls[0]["messages"][0]["content"]
    assert "OPEN-ENDED REQUEST CONTRACT" in system


def test_concrete_question_omits_focus_contract(tmp_path):
    client = FakeClient()
    eng = make_engine(make_settings(tmp_path), client)
    eng.query("What does HTTP 404 mean?")
    assert "OPEN-ENDED REQUEST CONTRACT" not in client.calls[0]["messages"][0]["content"]


def test_stream_vague_help_request_gets_focus_contract(tmp_path):
    client = FakeClient()
    eng = make_engine(make_settings(tmp_path), client)
    list(eng.query_stream("I feel overwhelmed"))
    assert "OPEN-ENDED REQUEST CONTRACT" in client.calls[0]["messages"][0]["content"]


def test_query_returns_answer_sources_timing(tmp_path):
    eng = make_engine(make_settings(tmp_path))
    res = eng.query("According to my notes, when is the launch?")
    assert isinstance(res, QueryResult)
    assert "2026-11-01" in res.answer
    assert [src.file for src in res.sources] == ["meeting.md"]
    assert res.sources[0].score == 0.82
    assert set(res.timing) == {"retrieve_ms", "generate_ms", "tokens", "tok_per_s"}


def test_query_default_uses_no_thinking(tmp_path):
    s = make_settings(tmp_path)
    client = FakeClient()
    client.model_capabilities = lambda: ModelCapabilities(
        "ollama", s.llm_model, True, True, True, True)
    eng = make_engine(s, client)
    eng.query("What did I tell you?")
    call = client.calls[0]
    assert call["think"] is False
    assert call["max_tokens"] is None
    assert call["keep_alive"] == s.keep_alive


def test_empty_normal_model_answer_gets_a_clear_retry_message(tmp_path):
    class EmptyAnswerClient(FakeClient):
        def chat(self, messages, **kw):
            self.calls.append({"messages": messages, **kw})
            return ChatResult(text="", thinking="", eval_count=5, tok_per_s=0.0)

    eng = make_engine(make_settings(tmp_path), EmptyAnswerClient())
    result = eng.query("Explain a general topic.")
    assert result.answer == "I couldn't generate an answer just now. Please try again."


def test_general_support_request_does_not_search_personal_files(tmp_path):
    client = FakeClient()
    eng = make_engine(make_settings(tmp_path), client)
    result = eng.query("I had a hard day and don't want advice. Please listen.")
    assert result.sources == []
    assert eng._index.retrieve_calls == []
    assert "Mass Nithish" not in client.calls[0]["messages"][0]["content"]


def test_general_recommendation_does_not_retrieve_unrelated_local_files(tmp_path):
    client = FakeClient()
    eng = make_engine(make_settings(tmp_path), client)

    result = eng.query("What is the best game for mobile?")

    assert result.sources == []
    assert eng._index.retrieve_calls == []
    system_prompt = client.calls[0]["messages"][0]["content"]
    assert "Treat 'best' as subjective" in system_prompt
    assert "Never invent or repeat awards" in system_prompt


def test_structured_recommendation_returns_a_concrete_pick(tmp_path):
    class RecommendationClient(FakeClient):
        def model_capabilities(self, **_kwargs):
            return ModelCapabilities("ollama", "test", True, True, True, False)

        def chat(self, messages, **kwargs):
            self.calls.append({"messages": messages, **kwargs})
            return ChatResult(json.dumps({
                "choice": "Stardew Valley",
                "reason": "It offers a polished mix of farming, exploration, and relaxed play.",
                "tradeoff": "It is paid and has a slower pace than action games.",
                "alternatives": [
                    {"title": "Stardew Valley", "best_for": "farming"},
                    {"title": "A relaxing farming simulation experience", "best_for": "farming"},
                    {"title": "Clash of Clans", "best_for": "strategy"},
                    {"title": "Monument Valley", "best_for": "puzzles"},
                ],
            }), "", 35, 20.0)

    client = RecommendationClient()
    eng = make_engine(make_settings(tmp_path), client)

    result = eng.query("What is the best mobile game?")

    assert result.answer.startswith("My pick: Stardew Valley.")
    assert "Trade-off:" in result.answer
    assert "?" not in result.answer
    assert "Other good fits:" in result.answer
    assert "- Clash of Clans — strategy" in result.answer
    assert "- Monument Valley — puzzles" in result.answer
    assert result.answer.count("Stardew Valley") == 1
    assert "relaxing farming simulation experience" not in result.answer
    assert client.calls[0]["format"]["required"] == [
        "choice", "reason", "tradeoff", "alternatives"]
    assert eng._index.retrieve_calls == []


def test_structured_recommendation_streams_one_clean_answer(tmp_path):
    class RecommendationClient(FakeClient):
        def model_capabilities(self, **_kwargs):
            return ModelCapabilities("ollama", "test", True, True, True, False)

        def chat(self, messages, **kwargs):
            self.calls.append({"messages": messages, **kwargs})
            return ChatResult(json.dumps({
                "choice": "Monument Valley",
                "reason": "It is a strong fit for a short, polished puzzle game.",
                "tradeoff": "It is paid and is not an action game.",
                "alternatives": [],
            }), "", 25, 20.0)

    client = RecommendationClient()
    eng = make_engine(make_settings(tmp_path), client)

    events = list(eng.query_stream("What is the best mobile game?"))

    assert next(event for event in events if event["type"] == "delta")["text"].startswith(
        "My pick: Monument Valley.")
    assert events[-1]["type"] == "final"
    assert len(client.calls) == 1


def test_self_contained_schedule_uses_current_request_not_chat_templates(tmp_path):
    client = FakeClient()
    eng = make_engine(make_settings(tmp_path), client)
    result = eng.query(
        "I'm overwhelmed. It's 1 PM, my appointment is at 3 PM, and travel takes "
        "30 minutes one way. I also need groceries, but don't know how long shopping "
        "takes. Make a short schedule. Don't invent times or promise reminders.")
    assert result.sources == []
    assert eng._index.retrieve_calls == []
    assert client.calls == []
    assert "2:15 PM: Leave" in result.answer
    assert "2:45 PM: Arrive" in result.answer
    assert "After the appointment" in result.answer
    assert "12:30" not in result.answer


def test_schedule_asks_for_missing_travel_time_without_searching_chats(tmp_path):
    client = FakeClient()
    eng = make_engine(make_settings(tmp_path), client)
    result = eng.query(
        "It's 1 PM, my appointment is at 3 PM, and I need groceries. Make a short "
        "schedule, but I don't know how long travel takes.")
    assert result.answer == "How long does it take to travel one way to the appointment?"
    assert result.sources == []
    assert eng._index.retrieve_calls == []
    assert client.calls == []


def test_deep_think_caps_tokens(tmp_path):
    s = Settings(llm_model="qwen3.5:4b", raw_dir=tmp_path,
                 index_path=tmp_path / "idx")
    client = FakeClient()
    client.model_capabilities = lambda: ModelCapabilities(
        "ollama", s.llm_model, True, True, True, True)
    eng = make_engine(s, client)
    eng.query("hard question", deep_think=True)
    call = client.calls[0]
    assert call["think"] is True
    assert call["max_tokens"] == s.deep_think_max_tokens


def test_deep_think_is_disabled_for_phi_mini(tmp_path):
    s = make_settings(tmp_path)
    client = FakeClient()
    make_engine(s, client).query("hard question", deep_think=True)
    call = client.calls[0]
    assert call["think"] is False
    assert call["max_tokens"] is None


def test_native_thinking_auto_activates_for_reliability_work():
    capabilities = ModelCapabilities(
        "ollama", "nemotron", True, True, True, True)
    assert should_use_deep_thinking(
        "Audit Diya, reproduce the failure, find the root cause, and verify the fix",
        capabilities=capabilities)
    assert should_use_deep_thinking(
        "Improve this reasoning process", capabilities=capabilities)
    assert not should_use_deep_thinking(
        "What is the capital of France?", capabilities=capabilities)


def test_reliability_prompt_does_not_force_unsupported_native_thinking():
    capabilities = ModelCapabilities(
        "ollama", "some-model", True, True, True, False)
    assert not should_use_deep_thinking(
        "Audit Diya and identify the root cause", capabilities=capabilities)


def test_system_prompt_contains_context_and_rules(tmp_path):
    s = make_settings(tmp_path)
    client = FakeClient()
    eng = make_engine(s, client)
    eng.query("What did I tell you?")
    sys_msg = client.calls[0]["messages"][0]
    assert sys_msg["role"] == "system"
    assert "meeting.md" in sys_msg["content"]      # context included
    assert "Answer only from the CONTEXT below" in sys_msg["content"]


def test_insufficient_evidence_short_circuits_with_refusal(tmp_path):
    # No chunk above min_score and no BM25 hit -> canned refusal, NO generation call,
    # but nearest sources still returned so the caller can judge.
    s = Settings(raw_dir=tmp_path, index_path=tmp_path / "idx", min_score=0.9)
    client = FakeClient()
    nodes = [FakeNode("p1", "irrelevant", 0.10, {"file_name": "a.md"})]
    eng = BrainEngine(FakeIndex(nodes), client, s)
    res = eng.query("What is in my notes?")
    assert res.answer == "I don't know - that's not in your documents."
    assert res.sources[0].file == "a.md"
    assert client.calls == []
    assert res.timing["tokens"] == 0


def test_bm25_surfaces_exact_match_missing_from_dense(tmp_path):
    s = make_settings(tmp_path)
    nodes = [FakeNode("p1", "We decided the launch date is 2026-11-01.", 0.40,
                      {"file_name": "meeting.md"})]
    corpus = {"p2": ("Invoice 4471 total is 88 euros", {"file_name": "invoice.txt"})}
    eng = BrainEngine(FakeIndex(nodes), FakeClient(), s, corpus=corpus)
    res = eng.query("What does my file say about 4471?")
    files = [src.file for src in res.sources]
    assert "invoice.txt" in files


def test_rrf_ranks_dual_channel_hits_first(tmp_path):
    s = make_settings(tmp_path)
    nodes = [FakeNode("p1", "We decided the launch date is 2026-11-01.", 0.80,
                      {"file_name": "meeting.md"}),
             FakeNode("p2", "Venue is the old library.", 0.50, {"file_name": "dual.txt"})]
    corpus = {"p2": ("Venue is the old library.", {"file_name": "dual.txt"})}
    eng = BrainEngine(FakeIndex(nodes), FakeClient(), s, corpus=corpus)
    res = eng.query("What do my notes say about the venue old library?")
    assert res.sources[0].file == "dual.txt"  # in both channels beats dense-only p1


def test_bm25_hit_counts_as_strong_evidence(tmp_path):
    # min_score is huge, but the BM25 channel matched -> generation proceeds anyway
    s = Settings(raw_dir=tmp_path, index_path=tmp_path / "idx", min_score=0.99)
    nodes = [FakeNode("p1", "unrelated filler text here", 0.10, {"file_name": "a.md"})]
    corpus = {"p2": ("Invoice 4471 total is 88 euros", {"file_name": "invoice.txt"})}
    client = FakeClient()
    eng = BrainEngine(FakeIndex(nodes), client, s, corpus=corpus)
    res = eng.query("What does my file say about 4471?")
    assert res.answer != "I don't know - that's not in your documents."
    sys_msg = client.calls[0]["messages"][0]["content"]
    assert "invoice.txt" in sys_msg


def test_bm25_ignores_question_wrapper_words(tmp_path):
    # Wrapper phrasing ("notes", "file", "say") exists in many saved sources and
    # must not make an absent-topic question look grounded.
    from brain import persona
    s = Settings(raw_dir=tmp_path, index_path=tmp_path / "idx", min_score=0.99)
    nodes = [FakeNode("p1", "unrelated filler text here", 0.10, {"file_name": "a.md"})]
    corpus = {"p2": ("release notes for the docs file",
                     {"file_name": "notes.md", "category": "docs"})}
    client = FakeClient()
    eng = BrainEngine(FakeIndex(nodes), client, s, corpus=corpus)
    res = eng.query("What does my notes file say about Iceland?")
    assert res.answer == persona.REFUSAL
    assert client.calls == []


def test_plural_document_reference_abstains_when_topic_is_absent(tmp_path):
    # "my documents" (plural) must ground like "my notes file"; otherwise the
    # model answers a saved-knowledge question from general knowledge.
    from brain import persona
    s = Settings(raw_dir=tmp_path, index_path=tmp_path / "idx", min_score=0.99)
    nodes = [FakeNode("p1", "unrelated filler text here", 0.10, {"file_name": "a.md"})]
    corpus = {"p2": ("release notes for the docs file",
                     {"file_name": "notes.md", "category": "docs"})}
    client = FakeClient()
    eng = BrainEngine(FakeIndex(nodes), client, s, corpus=corpus)
    res = eng.query("What do my documents say about quantum entanglement?")
    assert res.answer == persona.REFUSAL
    assert client.calls == []


def test_bm25_search_excludes_unwanted_categories():
    # Live corpora can fill the BM25 window with web captures that repeat the
    # query words; owned-document questions must be able to skip them entirely.
    from brain.engine import _BM25
    corpus = {"w1": ("phishing security notes", {"category": "web"}),
              "d1": ("phishing awareness", {"category": "docs"})}
    hits = _BM25(corpus).search("Summarize my security notes about phishing.",
                                1, exclude_categories={"web"})
    assert [pid for pid, _ in hits] == ["d1"]


def test_possessive_document_reference_scopes_to_matching_file(tmp_path):
    # "my getting started guide" must resolve to getting_started.md even when
    # chat transcripts crowd it out of the dense and BM25 candidate lists.
    s = Settings(raw_dir=tmp_path, index_path=tmp_path / "idx", min_score=0.9)
    noise = [FakeNode(f"n{i}", "chat about getting started guide contents", 0.95,
                      {"file_name": "chat.txt"}) for i in range(3)]
    corpus = {"g1": ("# Brain getting-started notes\nSetup and safety steps.",
                     {"file_name": "getting_started.md"})}
    client = FakeClient()
    eng = BrainEngine(FakeIndex(noise), client, s, corpus=corpus)
    res = eng.query("What is covered in my getting started guide?")
    assert [src.file for src in res.sources] == ["getting_started.md"]
    assert client.calls
    assert "getting_started.md" in client.calls[0]["messages"][0]["content"]


def test_possessive_resume_reference_matches_single_distinctive_name_token(tmp_path):
    # "my resume" has one distinct filename token; it is distinctive because no
    # other indexed file shares it, so it should still resolve the source.
    s = Settings(raw_dir=tmp_path, index_path=tmp_path / "idx", min_score=0.9)
    nodes = [FakeNode("n1", "Resume writing tips from a chat", 0.95,
                      {"file_name": "chat.txt"})]
    corpus = {"r1": ("Jordan Rivera\nSkills: Python, FastAPI, retrieval.",
                     {"file_name": "Jordan_Rivera_Resume.pdf"})}
    client = FakeClient()
    eng = BrainEngine(FakeIndex(nodes), client, s, corpus=corpus)
    res = eng.query("What skills are listed on my resume?")
    assert [src.file for src in res.sources] == ["Jordan_Rivera_Resume.pdf"]
    assert client.calls


def test_possessive_reference_requires_two_matching_name_tokens(tmp_path):
    # "my voice design document" shares voice+design with the voice document;
    # a single shared token must not scope the search.
    s = Settings(raw_dir=tmp_path, index_path=tmp_path / "idx", min_score=0.9)
    corpus = {
        "v1": ("Voice pipeline latency notes.", {"file_name": "2026-10-18-kalis-voice-design.md"}),
        "b1": ("Personal assistant brain notes.", {"file_name": "2026-10-18-personal-ai-brain-design.md"}),
    }
    nodes = [FakeNode("n1", "Unrelated chat about latency.", 0.95, {"file_name": "chat.txt"})]
    client = FakeClient()
    eng = BrainEngine(FakeIndex(nodes), client, s, corpus=corpus)
    res = eng.query("What does my voice design document say about latency?")
    assert [src.file for src in res.sources] == ["2026-10-18-kalis-voice-design.md"]
    assert client.calls


def test_possessive_note_reference_matches_hyphenated_file_name(tmp_path):
    s = Settings(raw_dir=tmp_path, index_path=tmp_path / "idx", min_score=0.9)
    nodes = [FakeNode("n1", "chat about phishing awareness", 0.95,
                      {"file_name": "chat.txt"})]
    corpus = {"c1": ("Phishing emails impersonate known senders.",
                     {"file_name": "cybersecurity-learning.md"})}
    client = FakeClient()
    eng = BrainEngine(FakeIndex(nodes), client, s, corpus=corpus)
    res = eng.query("What does my cybersecurity learning note say about phishing?")
    assert [src.file for src in res.sources] == ["cybersecurity-learning.md"]
    assert client.calls


def test_two_letter_name_token_does_not_scope_retrieval(tmp_path):
    # "ai" is too short and generic to identify a document on its own.
    s = make_settings(tmp_path)
    corpus = {"b1": ("brain design notes",
                     {"file_name": "2026-10-18-personal-ai-brain-design.md"})}
    eng = BrainEngine(FakeIndex([]), FakeClient(), s, corpus=corpus)
    assert eng._mentioned_sources("What does my AI assistant help with?") == set()


def test_ambiguous_name_token_does_not_scope_retrieval(tmp_path):
    # "design" appears in two indexed filenames, so it is not distinctive on
    # its own; a generic design question keeps normal hybrid retrieval.
    s = make_settings(tmp_path)
    corpus = {
        "a1": ("alpha design notes", {"file_name": "alpha-design.md"}),
        "b1": ("beta design notes", {"file_name": "beta-design.md"}),
    }
    nodes = [FakeNode("a1", "alpha design notes", 0.80, {"file_name": "alpha-design.md"}),
             FakeNode("b1", "beta design notes", 0.78, {"file_name": "beta-design.md"})]
    eng = BrainEngine(FakeIndex(nodes), FakeClient(), s, corpus=corpus)
    res = eng.query("What do my notes say about design?")
    assert {src.file for src in res.sources} == {"alpha-design.md", "beta-design.md"}


def test_query_stream(tmp_path):
    eng = make_engine(make_settings(tmp_path))
    events = list(eng.query_stream("According to my notes, when is the launch?"))
    assert any(event == {"type": "status", "text": "Checking your saved knowledge"}
               for event in events)
    assert next(event for event in events if event["type"] == "delta")["type"] == "delta"
    assert events[-1]["type"] == "final"
    assert events[-1]["sources"][0]["file"] == "meeting.md"
    assert events[-1]["timing"]["time_to_first_token_ms"] >= 0


def test_short_follow_up_uses_recent_history_for_retrieval_and_generation(tmp_path):
    client = FakeClient()
    eng = make_engine(make_settings(tmp_path), client)
    history = [
        {"role": "user", "content": "According to my notes, when is the launch?"},
        {"role": "assistant", "content": "The launch is on November 1."},
    ]

    events = list(eng.query_stream("What about that?", history=history))

    assert eng._index.retrieve_calls == [
        "According to my notes, when is the launch?\nWhat about that?",
    ]
    model_messages = client.calls[0]["messages"]
    assert model_messages[1:3] == history
    assert model_messages[-1] == {"role": "user", "content": "What about that?"}
    assert events[-1]["type"] == "final"


def test_query_stream_short_circuits_without_generation(tmp_path):
    s = Settings(raw_dir=tmp_path, index_path=tmp_path / "idx", min_score=0.9)
    client = FakeClient()
    nodes = [FakeNode("p1", "irrelevant", 0.10, {"file_name": "a.md"})]
    eng = BrainEngine(FakeIndex(nodes), client, s)
    events = list(eng.query_stream("What is in my notes?"))
    assert events[-2] == {"type": "delta", "text": "I don't know - that's not in your documents."}
    assert events[-1]["type"] == "final"
    assert events[-1]["sources"][0]["file"] == "a.md"
    assert client.calls == []


def test_load_engine_raises_on_missing_index(tmp_path):
    from brain.engine import load_engine

    s = Settings(raw_dir=tmp_path, index_path=tmp_path / "does-not-exist")
    try:
        load_engine(s)
        raise AssertionError("expected EmptyIndexError")
    except EmptyIndexError:
        pass


def test_stopword_only_bm25_match_is_not_strong_evidence(tmp_path):
    # Stopword overlap ("is", "the") must not open the evidence gate -
    # the user's flowchart contract: no strong evidence -> refusal, NO LLM call.
    from brain import persona
    s = Settings(raw_dir=tmp_path, index_path=tmp_path / "idx", min_score=0.9)
    nodes = [FakeNode("p1", "irrelevant", 0.10, {"file_name": "a.md"})]
    corpus = {"p2": ("The engine is the model and the machine has an of to in on",
                     {"file_name": "b.txt"})}
    client = FakeClient()
    eng = BrainEngine(FakeIndex(nodes), client, s, corpus=corpus)
    res = eng.query("What does my file say about this?")
    assert res.answer == persona.REFUSAL
    assert client.calls == []
    assert res.timing["tokens"] == 0


def test_chunk_count_uses_stored_qdrant_client(tmp_path):
    # The engine already holds the Qdrant local client; chunk_count must use it.
    # Opening a second client on the same path fails on the local-mode file lock
    # and silently reported 0 indexed chunks (observed live on /health).
    s = make_settings(tmp_path)

    class FakeQdrant:
        def count(self, collection_name, exact=True):
            assert collection_name == "brain"
            return type("CountResult", (), {"count": 7})()

    eng = BrainEngine(FakeIndex([]), FakeClient(), s, qdrant=FakeQdrant())
    assert eng.chunk_count() == 7


def test_embedding_connection_error_becomes_ollama_down(tmp_path):
    class BrokenRetriever:
        def retrieve(self, question):
            raise ConnectionError("connection refused")

    class BrokenIndex:
        def as_retriever(self, similarity_top_k=5):
            return BrokenRetriever()

    eng = BrainEngine(BrokenIndex(), FakeClient(), make_settings(tmp_path))
    try:
        eng.query("What is in my notes?")
        raise AssertionError("expected OllamaDown")
    except OllamaDown as exc:
        assert "connection refused" in str(exc)


def test_open_youtube_command_skips_rag(tmp_path):
    opened = []
    client = FakeClient()
    eng = BrainEngine(FakeIndex([]), client, make_settings(tmp_path),
                      browser_opener=lambda url, **kw: opened.append((url, kw)) or True)
    res = eng.query("open YouTube")
    assert res.answer == "Opened YouTube in your default browser."
    assert opened == [("https://www.youtube.com/", {"new": 2})]
    assert res.sources == []
    assert client.calls == []


def test_browser_command_streams_as_action_result(tmp_path):
    opened = []
    eng = BrainEngine(FakeIndex([]), FakeClient(), make_settings(tmp_path),
                      browser_opener=lambda url, **kw: opened.append(url) or True)
    events = list(eng.query_stream("search Google for local AI brain"))
    assert opened == ["https://www.google.com/search?q=local+AI+brain"]
    assert events[0] == {"type": "delta", "text": "Opened Google search in your default browser."}
    assert events[-1]["sources"] == []


def test_identity_question_answers_with_intro_without_llm(tmp_path):
    # "Who are you?" is not a document question - it must never hit retrieval
    # or the model, and it must never be refused by the evidence gate.
    from brain import persona
    client = FakeClient()
    eng = make_engine(make_settings(tmp_path), client)
    res = eng.query("What is your name?")
    assert res.answer.startswith("I'm Diya, an AI assistant")
    assert "language model" in res.answer
    assert client.calls == []
    assert res.sources == []


def test_ai_identity_and_creator_questions_use_fixed_answer(tmp_path):
    for question in (
        "You are an AI or an LLM model",
        "Are you an AI?",
        "Who created you?",
        "Who made Diya?",
    ):
        client = FakeClient()
        eng = make_engine(make_settings(tmp_path), client)
        result = eng.query(question)
        assert result.answer.startswith("I'm Diya, an AI assistant created by you")
        assert "not created by Microsoft" in result.answer
        assert eng._settings.llm_model in result.answer
        assert len(result.answer.split()) < 40
        assert client.calls == []
        assert eng._index.retrieve_calls == []


def test_capability_question_keeps_capability_summary(tmp_path):
    client = FakeClient()
    eng = make_engine(make_settings(tmp_path), client)
    result = eng.query("What can you do?")
    assert "search your indexed files" in result.answer
    assert "What I cannot do" in result.answer
    assert client.calls == []


def test_personal_document_question_ignores_web_and_chat_chunks(tmp_path):
    # "my notes" should search authored documents, not captured web pages or
    # imported chat transcripts that happen to be denser matches.
    s = make_settings(tmp_path)
    nodes = [FakeNode("w1", "Phishing is a common web attack vector", 0.88,
                      {"file_name": "a1b2c3d4.md", "category": "web"}),
             FakeNode("c1", "we talked about phishing last week", 0.84,
                      {"file_name": "sureshk.txt", "category": "chats"})]
    corpus = {"d1": ("Phishing emails impersonate a known sender.",
                     {"file_name": "cybersecurity-learning.md", "category": "docs"})}
    eng = BrainEngine(FakeIndex(nodes), FakeClient(), s, corpus=corpus)
    res = eng.query("Summarize my notes about phishing.")
    assert [src.file for src in res.sources] == ["cybersecurity-learning.md"]


def test_personal_document_question_without_evidence_refuses(tmp_path):
    from brain import persona
    s = make_settings(tmp_path)
    nodes = [FakeNode("w1", "Iceland travel guide with waterfalls", 0.88,
                      {"file_name": "a1b2c3d4.md", "category": "web"})]
    client = FakeClient()
    eng = BrainEngine(FakeIndex(nodes), client, s)
    res = eng.query("Summarize my notes about the 2019 trip to Iceland.")
    assert res.answer == persona.REFUSAL
    assert res.sources == []
    assert client.calls == []


def test_chat_question_keeps_chat_transcript_sources(tmp_path):
    s = make_settings(tmp_path)
    nodes = [FakeNode("c1", "we talked about the launch venue", 0.80,
                      {"file_name": "sureshk.txt", "category": "chats"})]
    eng = BrainEngine(FakeIndex(nodes), FakeClient(), s)
    res = eng.query("What did I say in my chats about the launch venue?")
    assert "sureshk.txt" in [src.file for src in res.sources]


def test_document_question_refuses_weak_semantic_doc_match(tmp_path):
    from brain import persona
    s = make_settings(tmp_path)
    nodes = [FakeNode("d1", "Quarterly planning moved to Friday", 0.30,
                      {"file_name": "planning.md", "category": "docs"})]
    client = FakeClient()
    eng = BrainEngine(FakeIndex(nodes), client, s)
    res = eng.query("What do my notes say about Iceland?")
    assert res.answer == persona.REFUSAL
    assert client.calls == []


def test_document_question_accepts_confident_semantic_doc_match(tmp_path):
    # A paraphrase with no shared terms is still answered when the match is
    # clearly confident; the higher bar applies only to owned documents.
    s = make_settings(tmp_path)
    nodes = [FakeNode("d1", "The northern isle tour itinerary",
                      0.40, {"file_name": "travel.md", "category": "docs"})]
    eng = BrainEngine(FakeIndex(nodes), FakeClient(), s)
    res = eng.query("What do my notes say about Iceland?")
    assert [src.file for src in res.sources] == ["travel.md"]


def test_unrelated_fact_memory_does_not_ground_document_question(tmp_path):
    import brain.engine as engine_module
    s = make_settings(tmp_path)
    engine_module.get_storage(s).memories.add(
        "When asked about notes or files, search the internet using available tools.",
        kind="fact")
    nodes = [FakeNode("w1", "Iceland travel guide with waterfalls", 0.88,
                      {"file_name": "a1b2c3d4.md", "category": "web"})]
    eng = BrainEngine(FakeIndex(nodes), FakeClient(), s)
    _, sources, strong = eng._retrieve(
        "Summarize my notes about the 2019 trip to Iceland.", 5)
    assert strong is False
    assert "personal memory" not in [src.file for src in sources]


def test_memory_question_still_uses_recalled_facts(tmp_path):
    import brain.engine as engine_module
    s = make_settings(tmp_path)
    engine_module.get_storage(s).memories.add("My name is Sam.", kind="fact")
    client = FakeClient()
    eng = BrainEngine(FakeIndex([]), client, s)
    res = eng.query("What is my name?")
    assert res.answer != "I don't know - that's not in your documents."
    assert "personal memory" in [src.file for src in res.sources]
    assert client.calls


def test_capability_summary_describes_sentinel_and_mcp_surfaces(tmp_path):
    from brain import persona
    text = persona.self_description("test-model", make_settings(tmp_path))
    assert "Sentinel" in text
    assert "read-only" in text
    assert "MCP" in text
    assert "approve" in text


def test_identity_question_streams_intro(tmp_path):
    from brain import persona
    client = FakeClient()
    eng = make_engine(make_settings(tmp_path), client)
    events = list(eng.query_stream("Who are you?"))
    assert events[0] == {
        "type": "delta", "text": persona.self_identity(eng._settings.llm_model)}
    assert events[-1]["type"] == "final"
    assert events[-1]["sources"] == []
    assert client.calls == []
