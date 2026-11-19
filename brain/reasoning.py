"""Request understanding, evidence routing and verification around app operations."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Callable


_PRODUCT_RECOMMENDATION_RE = re.compile(
    r"\b(?:best|better|recommend(?:ation)?|top\s+\d+)\b.{0,100}\b"
    r"(?:game|phone|laptop|computer|tablet|app|software|tool|product|service|"
    r"restaurant|hotel|destination|course|book|camera|headphones?|car|brand|"
    r"model|plan|provider|platform)\b|"
    r"\b(?:game|phone|laptop|computer|tablet|app|software|tool|product|service|"
    r"restaurant|hotel|destination|course|book|camera|headphones?|car|brand|"
    r"model|plan|provider|platform)\b.{0,100}\b(?:best|better|recommend(?:ation)?|top\s+\d+)\b",
    re.IGNORECASE,
)


@dataclass
class ReasoningContext:
    request: str
    intent: str = "general"
    needs_memory: bool = False
    needs_rag: bool = False
    needs_tools: bool = False
    missing_information: tuple[str, ...] = ()
    confidence: float = 0.5
    plan: tuple[str, ...] = ()
    evidence: list[str] = field(default_factory=list)
    contradictions: tuple[str, ...] = ()


@dataclass
class ReasoningResult:
    answer: str
    context: ReasoningContext
    verified: bool
    value: Any = None


class ReasoningPipeline:
    """Explicit stages with an app-supplied executor; never exposes private reasoning."""

    def __init__(self, *, classify: Callable[[str], str] | None = None,
                 needs_memory: Callable[[str], bool] | None = None,
                 needs_rag: Callable[[str], bool] | None = None,
                 needs_tools: Callable[[str], bool] | None = None,
                 plan: Callable[[str, str], tuple[str, ...]] | None = None,
                 retrieve_memory: Callable[[str], list] | None = None,
                 retrieve_rag: Callable[[str], list] | None = None,
                 tools: Callable[[str, str], tuple[str, list[str]]] | None = None,
                 generate: Callable[[ReasoningContext, list, list], str] | None = None):
        self.classify = classify or (lambda _request: "general")
        self._needs_memory = needs_memory or (lambda text: any(
            word in text.casefold() for word in ("my ", "remember", "i told you", "what did i say")))
        self._needs_rag = needs_rag or (lambda text: any(
            word in text.casefold() for word in ("document", "notes", "according to", "file")))
        self._needs_tools = needs_tools or (lambda text: any(
            word in text.casefold() for word in ("search", "open", "email", "calendar", "news")))
        self.plan = plan or self._default_plan
        self.retrieve_memory = retrieve_memory or (lambda _request: [])
        self.retrieve_rag = retrieve_rag or (lambda _request: [])
        self.tools = tools
        self.generate = generate or (lambda ctx, _memory, _rag: ctx.request)

    @staticmethod
    def _default_plan(request: str, intent: str) -> tuple[str, ...]:
        """Build a request-specific flow instead of a generic three-step plan."""
        steps = [
            "understand_request_and_check_persona_self",
            "use_llm_general_knowledge_for_stable_questions",
            "check_local_data_for_personal_or_source_specific_questions",
            "manage_context_and_token_budget",
        ]
        if re.search(r"\b(?:my|remember|i told you|what did i say|personal memory)\b",
                     request, re.I):
            steps.append("retrieve_relevant_saved_memory")
        if re.search(r"\b(?:document|notes?|file|pdf|according to|uploaded)\b",
                     request, re.I):
            steps.append("retrieve_relevant_local_documents")
        if (re.search(r"\b(?:latest|current|today|recent|news|search online|on the web|"
                      r"ai development|ai coding|ai programming|ai developer tools?|"
                      r"llm development)\b", request, re.I)
                or _PRODUCT_RECOMMENDATION_RE.search(request)):
            steps.append("search_web_last_for_relevant_current_evidence_if_available")
        if re.search(r"\b(?:open|launch|visit|email|calendar|send|create|schedule)\b",
                     request, re.I):
            steps.append("check_permitted_tools_and_required_approval")
        if re.search(
                r"\b(?:compare|trade[- ]?offs?|pros and cons|analy[sz]e|debug|"
                r"troubleshoot|calculate|derive|prove|plan|design|step[- ]by[- ]step|"
                r"and then|after that|multiple)\b", request, re.I
        ) or len(request.split()) > 18:
            steps.append("break_down_and_solve_in_dependency_order")
        steps.extend(("draft_answer_from_relevant_evidence", "verify_answer_and_uncertainty"))
        return tuple(steps)

    def understand(self, request: str) -> ReasoningContext:
        request = request.strip()
        if not request:
            return ReasoningContext(request, missing_information=("request",), confidence=0)
        intent = self.classify(request)
        context = ReasoningContext(
            request=request, intent=intent,
            needs_memory=self._needs_memory(request),
            needs_rag=self._needs_rag(request),
            needs_tools=self._needs_tools(request),
        )
        context.plan = tuple(self.plan(request, intent))
        if context.needs_memory:
            context.missing_information = ("relevant saved memory",)
        return context

    def run(self, request: str, *, execute: Callable[[ReasoningContext], Any] | None = None,
            verify: Callable[[Any, ReasoningContext], tuple[bool, list[str], list[str]]] | None = None
            ) -> ReasoningResult:
        context = self.understand(request)
        if not context.request:
            return ReasoningResult("Please tell me what you need.", context, False)
        memory = self.retrieve_memory(context.request) if context.needs_memory else []
        rag = self.retrieve_rag(context.request) if context.needs_rag else []
        context.evidence.extend(
            str(item)[:500] for item in [*memory, *rag] if item is not None
        )
        if self.tools and context.needs_tools:
            answer, evidence = self.tools(context.intent, context.request)
            context.evidence.extend(evidence)
            if answer:
                return ReasoningResult(answer, context, bool(evidence), answer)
        try:
            value = execute(context) if execute else self.generate(context, memory, rag)
        except Exception as exc:
            return ReasoningResult(
                "I couldn't complete that request. Please try again or add more detail.",
                context, False, exc)
        if verify:
            verified, evidence, contradictions = verify(value, context)
            context.evidence.extend(evidence)
            context.contradictions = tuple(contradictions)
        else:
            verified = bool(value)
        if context.contradictions:
            context.confidence = 0.25
        elif context.evidence or memory or rag:
            context.confidence = 0.8
        elif context.missing_information:
            context.confidence = 0.25
        else:
            context.confidence = 0.55
        answer = value if isinstance(value, str) else getattr(value, "answer", "")
        if not isinstance(answer, str) or not answer.strip():
            return ReasoningResult(
                "I couldn't verify a result for that request. Please add detail and try again.",
                context, False, value)
        return ReasoningResult(answer.strip(), context, bool(verified), value)
