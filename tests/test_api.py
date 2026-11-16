import base64
import dataclasses
import json

from fastapi.testclient import TestClient

from brain.api import create_app
from brain.config import Settings, get_settings
from brain.engine import EmptyIndexError, QueryResult, Source
from brain.ollama_client import OllamaDown, OllamaError

from conftest import TEST_ADMIN_PASSWORD


def make_client(**kwargs) -> TestClient:
    """Authenticated TestClient: the admin middleware guards every non-/health
    route, so tests must present valid Basic credentials for the same settings
    object the app was built with."""
    settings = kwargs.pop("settings", None) or get_settings()
    if len(settings.admin_password) < 10:
        settings = dataclasses.replace(settings, admin_password=TEST_ADMIN_PASSWORD)
    client = TestClient(create_app(settings=settings, **kwargs))
    token = base64.b64encode(
        f"{settings.admin_username}:{settings.admin_password}".encode("utf-8")).decode("ascii")
    client.headers["Authorization"] = f"Basic {token}"
    return client


class FakeEngine:
    def __init__(self, fail=None):
        self.fail = fail
        self.last_query = None

    def query(self, question, top_k=None, deep_think=False):
        self.last_query = {"question": question, "top_k": top_k, "deep_think": deep_think}
        if self.fail == "down":
            raise OllamaDown("unreachable")
        if self.fail == "model_error":
            raise OllamaError("model returned an error")
        return QueryResult(
            answer="The venue is the old library [chat.txt].",
            sources=[Source(file="chat.txt", snippet="the venue is...", score=0.8)],
            timing={"retrieve_ms": 5, "generate_ms": 900, "tokens": 40, "tok_per_s": 44.0})

    def query_stream(self, question, top_k=None, deep_think=False):
        yield {"type": "delta", "text": "The venue "}
        yield {"type": "delta", "text": "is the old library."}
        yield {"type": "final", "sources": [{"file": "chat.txt", "snippet": "s", "score": 0.8}],
               "timing": {"retrieve_ms": 5}}

    def chunk_count(self):
        return 42


def test_health():
    client = make_client(engine=FakeEngine())
    r = client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["indexed_chunks"] == 42
    assert body["voice"]["vad"]["silence_ms"] == 700


def test_unconfigured_live_claim_check_does_not_generate_uncited_answer(tmp_path, monkeypatch):
    import brain.api as api_module

    class EmptyResearch:
        def __init__(self, _provider):
            pass

        def retrieve(self, _query, limit=5):
            assert limit == 10
            return []

        def summarize(self, _query, _sources, _llm):
            return {"summary": "I couldn't retrieve any usable sources for this search.",
                    "citations": [], "possible_conflicts": []}

    monkeypatch.setattr(api_module, "WebResearch", EmptyResearch)
    settings = Settings(raw_dir=tmp_path / "raw", index_path=tmp_path / "index",
                        web_search_provider="newsapi", news_api_key="",
                        tts_engine="off", stt_engine="off")
    client = make_client(settings=settings, engine=FakeEngine())

    response = client.post("/query", json={
        "question": "Was Clash of Clans voted the best mobile game of all time?"})

    assert response.status_code == 200
    body = response.json()
    assert "couldn't retrieve any usable sources" in body["answer"]
    assert body["sources"] == []
    assert "Clash of Clans" not in body["answer"]


def test_current_ranking_without_paid_search_key_uses_free_provider(tmp_path, monkeypatch):
    import brain.api as api_module
    from brain.research import GoogleNewsRSSSearchProvider

    class EmptyResearch:
        def __init__(self, provider):
            assert isinstance(provider, GoogleNewsRSSSearchProvider)

        def retrieve(self, _query, limit=5):
            assert limit == 10
            return []

        def summarize(self, _query, _sources, _llm):
            return {"summary": "No usable current sources were retrieved.",
                    "citations": [], "possible_conflicts": []}

    monkeypatch.setattr(api_module, "WebResearch", EmptyResearch)
    settings = Settings(raw_dir=tmp_path / "raw", index_path=tmp_path / "index",
                        web_search_provider="newsapi", news_api_key="",
                        tts_engine="off", stt_engine="off")
    client = make_client(settings=settings, engine=FakeEngine())

    response = client.post("/query", json={
        "question": "What are the top 10 mobile games in 2026?"})

    assert response.status_code == 200
    assert "No usable current sources" in response.json()["answer"]
    assert response.json()["sources"] == []


def test_static_research_falls_back_to_wikipedia_without_search_key(tmp_path, monkeypatch):
    import brain.api as api_module
    from brain.research import WikipediaSearchProvider

    observed = []

    class FakeResearch:
        def __init__(self, provider):
            observed.append(provider)

        def retrieve(self, _query, limit=5):
            assert limit == 10
            return [object()]

        def summarize(self, _query, _sources, _llm):
            return {"summary": "Background summary.", "citations": [{
                "id": 1, "title": "Reference", "url": "https://en.wikipedia.org/wiki/Example",
                "domain": "en.wikipedia.org", "quality_tier": "reference",
            }], "possible_conflicts": []}

    monkeypatch.setattr(api_module, "WebResearch", FakeResearch)
    settings = Settings(raw_dir=tmp_path / "raw", index_path=tmp_path / "index",
                        web_search_provider="newsapi", news_api_key="",
                        tts_engine="off", stt_engine="off")
    client = make_client(settings=settings, engine=FakeEngine())

    response = client.post("/query", json={"question": "What is retrieval-augmented generation?"})

    assert response.status_code == 200
    assert "[Reference](https://en.wikipedia.org/wiki/Example)" in response.json()["answer"]
    assert isinstance(observed[0], WikipediaSearchProvider)


def test_configured_tavily_is_selected_for_general_web_research(tmp_path, monkeypatch):
    import brain.api as api_module
    from brain.research import TavilySearchProvider

    observed = []

    class FakeResearch:
        def __init__(self, provider):
            observed.append(provider)

        def retrieve(self, _query, limit=5):
            assert limit == 10
            return []

        def summarize(self, _query, _sources, _llm):
            return {"summary": "No usable source excerpts.", "citations": [],
                    "possible_conflicts": []}

    monkeypatch.setattr(api_module, "WebResearch", FakeResearch)
    settings = Settings(raw_dir=tmp_path / "raw", index_path=tmp_path / "index",
                        web_search_provider="tavily", tavily_api_key="configured-secret",
                        tts_engine="off", stt_engine="off")
    client = make_client(settings=settings, engine=FakeEngine())

    response = client.post("/query", json={"question": "What is retrieval-augmented generation?"})

    assert response.status_code == 200
    assert response.json()["answer"] == "No usable source excerpts."
    assert isinstance(observed[0], TavilySearchProvider)


def test_latest_update_is_not_misrouted_to_news(tmp_path):
    settings = Settings(raw_dir=tmp_path / "raw", index_path=tmp_path / "index",
                        news_api_key="", tts_engine="off", stt_engine="off")
    client = make_client(settings=settings, engine=FakeEngine())

    response = client.post("/query", json={"question": "What's your latest update?"})

    assert response.status_code == 200
    assert "Latest update:" in response.json()["answer"]
    assert "NewsAPI" not in response.json()["answer"]


def test_stream_latest_update_is_not_misrouted_to_news(tmp_path):
    settings = Settings(raw_dir=tmp_path / "raw", index_path=tmp_path / "index",
                        news_api_key="", tts_engine="off", stt_engine="off")
    client = make_client(settings=settings, engine=FakeEngine())

    response = client.post("/query/stream", json={"question": "What is your latest update?"})

    assert response.status_code == 200
    assert "Latest update:" in response.text
    assert "NewsAPI" not in response.text


def test_live_research_response_uses_only_returned_https_citations(tmp_path, monkeypatch):
    import brain.api as api_module

    class FakeResearch:
        def __init__(self, provider):
            self.provider = provider

        def retrieve(self, query, limit):
            assert "mobile game" in query
            assert limit == 10
            return [object()]

        def summarize(self, query, sources, llm):
            assert sources
            return {"summary": "The retrieved pages do not establish a single best game.",
                    "citations": [{"id": 1, "title": "Example source",
                                   "url": "https://example.com/review",
                                   "domain": "example.com"}],
                    "possible_conflicts": []}

    monkeypatch.setattr(api_module, "WebResearch", FakeResearch)
    settings = Settings(raw_dir=tmp_path / "raw", index_path=tmp_path / "index",
                        web_search_provider="brave", brave_search_api_key="test-key",
                        tts_engine="off", stt_engine="off")
    client = make_client(settings=settings, engine=FakeEngine())

    # A normal best/recommendation question should trigger online research too.
    research_question = "What is the best mobile game?"
    response = client.post("/query", json={"question": research_question})

    assert response.status_code == 200
    body = response.json()
    assert "[Example source](https://example.com/review)" in body["answer"]
    assert body["sources"] == [{"file": "Example source",
                                "snippet": "https://example.com/review", "score": 0.0}]

    streamed = client.post("/query/stream", json={
        "question": research_question})
    assert streamed.status_code == 200
    assert "[Example source](https://example.com/review)" in streamed.text
    assert '"file": "Example source"' in streamed.text


def test_diagnostics_endpoint_is_authenticated_and_returns_structured_checks():
    settings = dataclasses.replace(get_settings(), ollama_host="http://127.0.0.1:1")
    client = TestClient(create_app(settings=settings, engine=FakeEngine(),
                                   tts=None, stt=None))
    assert client.get("/diagnostics").status_code == 401
    authenticated = make_client(settings=settings, engine=FakeEngine(),
                                tts=None, stt=None)
    response = authenticated.get("/diagnostics")
    assert response.status_code == 200
    body = response.json()
    assert body["summary"]["total"] == len(body["checks"])
    assert {"component", "severity", "evidence", "remediation"} <= set(body["checks"][0])


def test_voice_ask_offloads_speech_work_from_async_event_loop():
    import asyncio
    from types import SimpleNamespace

    class RecordingStt:
        ran_on_event_loop = None

        def transcribe(self, _audio):
            try:
                asyncio.get_running_loop()
                self.ran_on_event_loop = True
            except RuntimeError:
                self.ran_on_event_loop = False
            return SimpleNamespace(text="Where is the venue in my notes?", confidence=0.9)

    class RecordingTts:
        ran_on_event_loop = None

        def synthesize(self, _text):
            try:
                asyncio.get_running_loop()
                self.ran_on_event_loop = True
            except RuntimeError:
                self.ran_on_event_loop = False
            return b"wav"

    stt, tts = RecordingStt(), RecordingTts()
    client = make_client(engine=FakeEngine(), stt=stt, tts=tts)
    response = client.post("/voice/ask", files={"file": ("speech.wav", b"audio")})
    assert response.status_code == 200
    assert response.json()["transcript"] == "Where is the venue in my notes?"
    assert stt.ran_on_event_loop is False
    assert tts.ran_on_event_loop is False


def test_voice_ask_stream_transcribes_then_streams_text_and_audio():
    from types import SimpleNamespace

    class FakeStt:
        def transcribe(self, _audio):
            return SimpleNamespace(text="What do my notes say is next?", confidence=0.88)

    class FakeTts:
        def synthesize(self, text):
            return ("WAV:" + text).encode()

    client = make_client(engine=FakeEngine(), stt=FakeStt(), tts=FakeTts())
    response = client.post("/voice/ask/stream",
                           files={"file": ("utterance.wav", b"wav")})
    assert response.status_code == 200
    assert '"type": "transcript"' in response.text
    assert '"type": "delta"' in response.text
    assert '"type": "audio"' in response.text


def test_voice_transcribe_passes_explicit_language_and_returns_detected_language():
    from types import SimpleNamespace

    class LanguageStt:
        language = None

        def transcribe(self, _audio, language=None):
            self.language = language
            return SimpleNamespace(text="வணக்கம்", confidence=0.95, language="ta")

    stt = LanguageStt()
    client = make_client(engine=FakeEngine(), stt=stt)
    response = client.post(
        "/voice/transcribe",
        files={"file": ("speech.wav", b"audio")},
        data={"language": "ta-IN"},
    )
    assert response.status_code == 200
    assert stt.language == "ta"
    assert response.json()["language"] == "ta"


def test_voice_transcribe_rejects_unsupported_language_code():
    class NeverCalledStt:
        def transcribe(self, *_args, **_kwargs):
            raise AssertionError("invalid language must be rejected first")

    client = make_client(engine=FakeEngine(), stt=NeverCalledStt())
    response = client.post(
        "/voice/transcribe",
        files={"file": ("speech.wav", b"audio")},
        data={"language": "fr"},
    )
    assert response.status_code == 422


def test_app_starts_with_empty_index_and_reports_ingest_hint(tmp_path):
    settings = Settings(index_path=tmp_path / "missing-index", raw_dir=tmp_path / "raw")
    client = make_client(settings=settings)
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["status"] == "needs_ingest"
    assert health.json()["indexed_chunks"] == 0

    query = client.post("/query", json={"question": "What did I tell you?"})
    assert query.status_code == 200
    assert query.json()["answer"] == "I don't know - that's not in your documents."

    stream = client.post("/query/stream", json={"question": "What did I tell you?"})
    assert stream.status_code == 200
    assert "I don't know - that's not in your documents." in stream.text


def test_browser_action_opens_without_a_knowledge_index(tmp_path):
    opened = []
    settings = Settings(index_path=tmp_path / "missing-index", raw_dir=tmp_path / "raw")
    client = make_client(
        settings=settings,
        browser_opener=lambda url, **kw: opened.append(url) or True,
    )
    response = client.post("/query", json={"question": "open YouTube"})
    assert response.status_code == 200
    assert response.json()["answer"] == "Opened YouTube in your default browser."
    assert opened == ["https://www.youtube.com/"]

    events = client.post("/query/stream", json={"question": "open Google"})
    assert events.status_code == 200
    assert "Opened Google in your default browser." in events.text
    assert opened[-1] == "https://www.google.com/"


def test_marketplace_order_request_opens_search_but_does_not_purchase(tmp_path):
    opened = []
    settings = Settings(index_path=tmp_path / "missing-index", raw_dir=tmp_path / "raw")
    client = make_client(
        settings=settings,
        browser_opener=lambda url, **kw: opened.append((url, kw)) or True,
    )
    response = client.post("/query", json={"question": "Order brown bread on Blinkit"})
    assert response.status_code == 200
    assert opened == [("https://blinkit.com/s/?q=brown+bread", {"new": 2})]
    assert "haven't placed an order" in response.json()["answer"]
    assert "confirm checkout yourself" in response.json()["answer"]

    stream = client.post(
        "/query/stream", json={"question": "Buy oat milk from Amazon"})
    assert stream.status_code == 200
    assert "haven't placed an order" in stream.text
    assert opened[-1] == ("https://www.amazon.in/s?k=oat+milk", {"new": 2})


def test_query_ok_and_forwards_flags():
    eng = FakeEngine()
    client = make_client(engine=eng)
    r = client.post("/query", json={"question": "Where is the venue in my notes?", "top_k": 3, "deep_think": True})
    assert r.status_code == 200
    body = r.json()
    assert "old library" in body["answer"]
    assert body["sources"][0]["file"] == "chat.txt"
    assert eng.last_query == {"question": "Where is the venue in my notes?", "top_k": 3, "deep_think": True}


def test_query_validation_error():
    client = make_client(engine=FakeEngine())
    assert client.post("/query", json={}).status_code == 422
    assert client.post("/query", json={"question": "   "}).status_code == 422
    assert client.post("/query", json={"question": "q", "top_k": 0}).status_code == 422
    assert client.post("/query", json={"question": "q", "top_k": 21}).status_code == 422


def test_query_ollama_down_is_503():
    client = make_client(engine=FakeEngine(fail="down"))
    r = client.post("/query", json={"question": "q"})
    assert r.status_code == 503
    assert "Ollama" in r.json()["detail"]


def test_query_ollama_error_is_503():
    client = make_client(engine=FakeEngine(fail="model_error"))
    r = client.post("/query", json={"question": "q"})
    assert r.status_code == 503
    assert "model returned an error" in r.json()["detail"]


def test_query_empty_index_is_409():
    class EmptyEng(FakeEngine):
        def query(self, *a, **kw):
            raise EmptyIndexError("no index")
    client = make_client(engine=EmptyEng())
    assert client.post("/query", json={"question": "q"}).status_code == 409


def test_stream_emits_sse_events():
    client = make_client(engine=FakeEngine())
    r = client.post("/query/stream", json={"question": "Where is the venue in my notes?"})
    assert r.status_code == 200
    text = r.text
    deltas = [json.loads(l[6:]) for l in text.splitlines() if l.startswith("data: ") and "delta" in l]
    final = [json.loads(l[6:]) for l in text.splitlines() if l.startswith("data: ") and "final" in l]
    assert "".join(d["text"] for d in deltas) == "The venue is the old library."
    assert final and final[0]["sources"][0]["file"] == "chat.txt"


def test_stream_ollama_error_emits_error_event():
    class BrokenEng(FakeEngine):
        def query_stream(self, question, top_k=None, deep_think=False):
            yield {"type": "delta", "text": "partial"}
            raise OllamaError("model x returned 500")

    client = make_client(engine=BrokenEng())
    r = client.post("/query/stream", json={"question": "q"})
    assert r.status_code == 200
    assert "error" in r.text and "model x returned 500" in r.text


def test_caretaker_task_api_persists_state_and_audit_events(tmp_path):
    from brain.caretaker import CaretakerLedger

    settings = Settings(raw_dir=tmp_path / "raw", autonomy_level=3,
                        tts_engine="off", stt_engine="off")
    client = make_client(settings=settings)
    created = client.post("/tasks", json={
        "objective": "Check a configured service",
        "scope": "Local health endpoint",
        "planned_steps": ["health_check"],
    })
    assert created.status_code == 201
    task_id = created.json()["task_id"]
    assert created.json()["autonomy"] == 3

    assert client.post(f"/tasks/{task_id}/authorize", json={
        "consequential": True,
    }).json()["permitted"] is False
    assert client.post(f"/tasks/{task_id}/authorize", json={
        "consequential": True, "user_approved": True,
    }).json()["permitted"] is False

    assert client.post(f"/tasks/{task_id}/transition", json={
        "status": "running",
    }).status_code == 200
    assert client.post(f"/tasks/{task_id}/steps", json={
        "step_id": "health_check",
    }).status_code == 200
    assert client.post(f"/tasks/{task_id}/transition", json={
        "status": "completed",
    }).status_code == 409
    assert client.post(f"/tasks/{task_id}/transition", json={
        "status": "completed", "verification_evidence": ["HTTP 200 observed"],
    }).status_code == 409

    events = client.get(f"/tasks/{task_id}/events").json()["events"]
    assert [event["event"] for event in events] == [
        "task_created", "status:running", "step_recorded",
    ]
    restored = CaretakerLedger(settings.task_path).get_task(task_id)
    assert restored.status.value == "running"
    assert restored.verification_evidence == ()


def test_caretaker_task_api_uses_configured_autonomy_ceiling(tmp_path):
    settings = Settings(raw_dir=tmp_path / "raw", autonomy_level=0,
                        tts_engine="off", stt_engine="off")
    client = make_client(settings=settings)
    response = client.post("/tasks", json={
        "objective": "Check service",
        "scope": "Configured target",
    })
    task_id = response.json()["task_id"]
    result = client.post(f"/tasks/{task_id}/authorize", json={
        "consequential": True, "user_approved": True,
    })
    assert result.status_code == 200
    assert result.json()["permitted"] is False


def test_typed_execution_plan_is_persisted_and_execute_uses_saved_arguments(tmp_path, monkeypatch):
    import brain.api as api_module
    monkeypatch.setattr(api_module, "get_news_answer", lambda *_args: "AI headlines: one useful article")
    settings = Settings(raw_dir=tmp_path / "raw", autonomy_level=2,
                        tts_engine="off", stt_engine="off")
    client = make_client(settings=settings)
    created = client.post("/tasks", json={
        "objective": "Search headlines", "scope": "Read news only",
        "execution_plan": [{"step_id": "news-1", "tool_name": "news.search",
                             "arguments": {"query": "local AI"}}],
    })
    assert created.status_code == 201
    task = created.json()
    assert task["planned_steps"] == ["news-1"]
    assert task["execution_plan"][0]["arguments"] == {"query": "local AI"}
    executed = client.post(f"/tasks/{task['task_id']}/execute", json={})
    assert executed.status_code == 200
    assert executed.json()["status"] == "waiting_for_approval"
    approval = client.get(f"/tasks/{task['task_id']}/approvals").json()["approvals"][0]
    approved = client.post(f"/tasks/{task['task_id']}/approve", json={
        "step_id": approval["step_id"], "approval_digest": approval["approval_digest"]})
    assert approved.status_code == 200
    executed = client.post(f"/tasks/{task['task_id']}/execute", json={})
    assert executed.status_code == 200
    assert executed.json()["task"]["status"] == "completed"
    assert executed.json()["task"]["verification_evidence"]


def test_task_planning_route_persists_model_proposed_plan(tmp_path, monkeypatch):
    from brain.llm import ChatResult
    import brain.api as api_module

    class PlannerLLM:
        def chat(self, *_args, **_kwargs):
            return ChatResult(json.dumps({"complexity": 1, "risk": "low",
                "missing_information": [], "steps": [{
                "step_id": "lookup", "description": "Search AI news",
                "dependencies": [], "tool_name": "news.search",
                "arguments": {"query": "AI"}, "expected_output": "News results",
                "verification_criteria": ["schema_valid", "non_empty", "expected_output_match"]}]}), "", 1, 1)

    monkeypatch.setattr(api_module, "create_llm_provider", lambda _settings: PlannerLLM())
    settings = Settings(raw_dir=tmp_path / "raw", autonomy_level=2,
                        tts_engine="off", stt_engine="off")
    client = make_client(settings=settings)
    response = client.post("/tasks/plan", json={
        "objective": "Find current AI news", "scope": "Read only", "max_steps": 4})
    assert response.status_code == 201
    assert response.json()["execution_plan"][0]["tool_name"] == "news.search"


def test_memory_update_api_keeps_user_in_control(tmp_path):
    settings = Settings(raw_dir=tmp_path / "raw", tts_engine="off", stt_engine="off")
    client = make_client(settings=settings)
    created = client.post("/memory", json={"text": "I live in Chennai", "kind": "fact"})
    memory_id = created.json()["memory"]["id"]
    updated = client.put(f"/memory/{memory_id}", json={
        "text": "I live in Coimbatore", "kind": "fact"})
    assert updated.status_code == 200
    assert updated.json()["memory"]["id"] == memory_id
    assert updated.json()["memory"]["text"] == "I live in Coimbatore"


def test_caretaker_task_api_requires_authentication(tmp_path):
    settings = Settings(raw_dir=tmp_path / "raw", admin_password=TEST_ADMIN_PASSWORD,
                        tts_engine="off", stt_engine="off")
    client = TestClient(create_app(settings=settings))
    response = client.post("/tasks", json={
        "objective": "Check service", "scope": "Configured target",
    })
    assert response.status_code == 401


def test_caretaker_reminder_api_surfaces_due_message_once(tmp_path):
    from datetime import datetime, timedelta, timezone

    settings = Settings(raw_dir=tmp_path / "raw", admin_password=TEST_ADMIN_PASSWORD,
                        tts_engine="off", stt_engine="off")
    client = make_client(settings=settings)
    created = client.post("/tasks", json={
        "objective": "Call the clinic",
        "scope": "User-created reminder; no external action is authorized.",
        "remind_at": (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat(),
    })
    assert created.status_code == 201

    response = client.get("/caretaker/nudges")
    assert response.status_code == 200
    assert response.json()["nudges"][0]["message"] == "A reminder you set: Call the clinic."
    assert "scheduled reminder time" in response.json()["nudges"][0]["reason"]
    assert client.get("/caretaker/nudges").json() == {"nudges": []}


def test_caretaker_reminder_api_rejects_timezone_free_times(tmp_path):
    settings = Settings(raw_dir=tmp_path / "raw", admin_password=TEST_ADMIN_PASSWORD,
                        tts_engine="off", stt_engine="off")
    client = make_client(settings=settings)
    response = client.post("/tasks", json={
        "objective": "Call the clinic", "scope": "User-created reminder",
        "remind_at": "2026-10-21T09:00:00",
    })
    assert response.status_code == 422
