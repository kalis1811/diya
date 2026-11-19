import json
from datetime import date, timedelta

import httpx

from brain.research import (
    BraveSearchProvider, GoogleNewsRSSSearchProvider, ResearchSource, SearchHit, WebResearch,
    TavilySearchProvider, WikipediaSearchProvider, _ai_update_lookback_days,
    _source_quality,
)


class FakeSearch:
    def search(self, query, limit=5):
        assert query == "diya"
        return [SearchHit("Fallback", "http://example.com/not-secure", "", "test"),
                SearchHit("Fallback title", "https://example.gov/page", "snippet", "test")]


def test_research_retrieves_real_content_and_cites_final_url():
    def handler(request):
        return httpx.Response(200, text="<html><title>Official page</title><script>bad</script>"
                                  "<body>" + "Evidence about the project. " * 30 + "</body></html>")

    research = WebResearch(FakeSearch(), transport=httpx.MockTransport(handler))
    sources = research.retrieve("diya")
    assert len(sources) == 1
    assert sources[0].title == "Official page"
    assert "bad" not in sources[0].text
    citations = research.citations(sources)
    assert citations[0]["url"] == "https://example.gov/page"
    assert sources[0].quality > 0.6


def test_summary_rejects_citations_not_in_retrieved_sources():
    class FakeLLM:
        def chat(self, *_args, **_kwargs):
            from brain.llm import ChatResult
            return ChatResult('{"summary":"fact","citation_ids":[4]}', "", 1, 1)

    source = ResearchSource("Title", "https://example.gov", "example.gov", 1,
                            "a verified long source body", 0.8)
    try:
        WebResearch(FakeSearch()).summarize("query", [source], FakeLLM())
    except ValueError as exc:
        assert "valid retrieved sources" in str(exc)
    else:
        raise AssertionError("out-of-range citations must be rejected")


def test_summary_prompt_keeps_supported_partial_recommendations():
    class PromptCheckingLLM:
        messages = None

        def chat(self, messages, **_kwargs):
            from brain.llm import ChatResult
            self.messages = messages
            self.kwargs = _kwargs
            return ChatResult('{"summary":"A sourced partial recommendation.","citation_ids":[1]}',
                              "", 1, 1)

    llm = PromptCheckingLLM()
    source = ResearchSource("Play Store", "https://play.google.com/store/apps/details?id=x",
                            "play.google.com", 1, "Verified listing and platform details.", 0.8)

    result = WebResearch(FakeSearch()).summarize(
        "Recommend five Android games available in India", [source], llm)

    prompt = llm.messages[0]["content"]
    assert "Do not reject the whole request" in prompt
    assert "Prefer official store or publisher pages" in prompt
    assert len(llm.messages[1]["content"]) <= WebResearch.SUMMARY_EVIDENCE_BUDGET_CHARS + 1000
    assert llm.kwargs["max_tokens"] == 900
    assert result["summary"] == "A sourced partial recommendation."
    assert result["citations"][0]["url"] == source.url


def test_ai_update_lookback_honors_requested_time_window():
    assert _ai_update_lookback_days(
        "Find recent updates to AI coding assistants from the last 30 days") == 30
    assert _ai_update_lookback_days("AI coding tool updates from the past 2 weeks") == 14
    assert _ai_update_lookback_days("Find recent AI coding assistant updates") == 365


def test_ai_update_summary_excludes_official_pages_outside_requested_window():
    class ShouldNotSummarize:
        def chat(self, *_args, **_kwargs):
            raise AssertionError("a 40-day-old page must be filtered from a 30-day request")

    published = (date.today() - timedelta(days=40)).isoformat()
    source = ResearchSource(
        "CodeRabbit release notes", "https://docs.coderabbit.ai/changelog",
        "docs.coderabbit.ai", 1,
        f"CodeRabbit release notes. Published {published}. New coding feature. " * 10,
        0.9, "primary-or-institutional")

    result = WebResearch(FakeSearch()).summarize(
        "Find recent updates to AI coding assistants from the last 30 days",
        [source], ShouldNotSummarize())

    assert result["citations"] == []
    assert "requested last 30 days" in result["summary"]


def test_summary_recovers_complete_numbered_points_from_truncated_json():
    class TruncatedLLM:
        def chat(self, *_args, **_kwargs):
            from brain.llm import ChatResult
            lines = [f"{index}. Supported fact {index} [1]." for index in range(1, 11)]
            raw = '{"summary":' + json.dumps("\n".join(lines))[:-1]
            return ChatResult(raw, "", 1, 1)

    source = ResearchSource("Official source", "https://example.gov/release",
                            "example.gov", 1, "Supported facts from the official page.", 0.9)
    result = WebResearch(FakeSearch()).summarize(
        "Summarize these facts", [source], TruncatedLLM())

    assert len([line for line in result["summary"].splitlines()
                if line[:1].isdigit()]) == 10
    assert result["citations"][0]["url"] == source.url


def test_summary_evidence_stays_within_small_model_context_budget():
    class RecordingLLM:
        content = None

        def chat(self, messages, **_kwargs):
            from brain.llm import ChatResult
            self.content = messages[1]["content"]
            return ChatResult('{"summary":"Summary","citation_ids":[1]}', "", 1, 1)

    llm = RecordingLLM()
    sources = [ResearchSource(
        f"Game listing {index}", f"https://store{index}.example/game", "store.example",
        float(index), "Supported page text. " * 10000, 0.8) for index in range(10)]
    WebResearch(FakeSearch()).summarize("Recommend five games", sources, llm)

    assert len(llm.content) <= WebResearch.SUMMARY_EVIDENCE_BUDGET_CHARS + 1000
    assert llm.content.count("Supported page text.") <= 300


def test_summary_removes_unverified_game_prices_and_free_paid_claims():
    class PricingLLM:
        def chat(self, *_args, **_kwargs):
            from brain.llm import ChatResult
            return ChatResult(json.dumps({
                "summary": "Stardew Valley is paid at $7.99. Threes is free at $0.00.",
                "citation_ids": [1]}), "", 1, 1)

    source = ResearchSource(
        "Best Android Games", "https://www.pcmag.com/picks/the-best-android-games",
        "www.pcmag.com", 1,
        "Stardew Valley and Threes are among the Android games mentioned in this guide.",
        0.7)
    result = WebResearch(FakeSearch()).summarize("Android games and prices", [source], PricingLLM())

    assert "$7.99" not in result["summary"]
    assert "$0.00" not in result["summary"]
    assert "is paid" not in result["summary"]
    assert "is free" not in result["summary"]
    assert "couldn't verify the listed prices" in result["summary"]


def test_summary_keeps_price_when_same_source_sentence_names_game_and_price():
    class PricingLLM:
        def chat(self, *_args, **_kwargs):
            from brain.llm import ChatResult
            return ChatResult(json.dumps({
                "summary": "Stardew Valley is listed at $7.99.", "citation_ids": [1]}), "", 1, 1)

    source = ResearchSource(
        "Google Play listing", "https://play.google.com/store/apps/details?id=example",
        "play.google.com", 1, "Stardew Valley is listed at $7.99 on Google Play.", 0.9,
        "primary-or-institutional")
    result = WebResearch(FakeSearch()).summarize("Stardew Valley price", [source], PricingLLM())

    assert "$7.99" in result["summary"]
    assert "couldn't verify" not in result["summary"]


def test_brave_search_provider_parses_real_search_results():
    def handler(request):
        assert request.url.host == "api.search.brave.com"
        assert request.headers["X-Subscription-Token"] == "configured-secret"
        return httpx.Response(200, json={"web": {"results": [{
            "title": "Result", "url": "https://example.org/", "description": "snippet"}]}})

    provider = BraveSearchProvider("configured-secret", transport=httpx.MockTransport(handler))
    result = provider.search("query")
    assert result == [SearchHit("Result", "https://example.org/", "snippet", "brave")]


def test_tavily_search_provider_uses_bearer_key_and_parses_sources():
    def handler(request):
        assert request.url == "https://api.tavily.com/search"
        assert request.headers["Authorization"] == "Bearer configured-secret"
        payload = json.loads(request.read())
        assert payload["search_depth"] == "advanced"
        assert payload["max_results"] == 4
        return httpx.Response(200, json={"results": [{
            "title": "Result", "url": "https://example.org/page",
            "content": "Useful source excerpt.", "score": 0.9,
        }]})

    provider = TavilySearchProvider("configured-secret", transport=httpx.MockTransport(handler))
    result = provider.search("Recommend the best Android games in India", limit=4)

    assert result == [SearchHit(
        "Result", "https://example.org/page", "Useful source excerpt.", "tavily")]


def test_wikipedia_reference_provider_uses_public_mediawiki_search():
    def handler(request):
        assert request.url.host == "en.wikipedia.org"
        assert request.url.params["action"] == "query"
        assert request.url.params["srsearch"] == "retrieval augmented generation"
        return httpx.Response(200, json={"query": {"search": [{
            "title": "Retrieval-augmented generation",
            "snippet": "A technique for grounding model answers.",
        }]}})

    provider = WikipediaSearchProvider(transport=httpx.MockTransport(handler))
    results = provider.search("retrieval augmented generation")

    assert results == [SearchHit(
        "Retrieval-augmented generation",
        "https://en.wikipedia.org/wiki/Retrieval-augmented_generation",
        "A technique for grounding model answers.", "wikipedia")]


def test_google_news_rss_provider_parses_public_no_key_feed():
    def handler(request):
        assert request.url.host == "news.google.com"
        assert request.url.path == "/rss/search"
        assert request.url.params["q"] == "latest AI news"
        return httpx.Response(200, content=b"""
            <rss><channel><item>
              <title>AI research update</title>
              <link>https://news.google.com/rss/articles/example</link>
              <description>New work announced</description>
              <source>Example News</source>
              <pubDate>Mon, 16 Nov 2026 10:00:00 GMT</pubDate>
            </item></channel></rss>
        """, headers={"Content-Type": "application/rss+xml"})

    provider = GoogleNewsRSSSearchProvider(transport=httpx.MockTransport(handler))
    results = provider.search("latest AI news")

    assert results == [SearchHit(
        "AI research update", "https://news.google.com/rss/articles/example",
        "Example News Mon, 16 Nov 2026 10:00:00 GMT New work announced", "google-news-rss")]


def test_source_quality_is_tiered_as_a_heuristic():
    official_quality, official_tier = _source_quality("example.gov", 5000)
    wiki_quality, wiki_tier = _source_quality("en.wikipedia.org", 5000)
    unknown_quality, unknown_tier = _source_quality("unknown.example", 5000)

    assert official_tier == "primary-or-institutional"
    assert wiki_tier == "reference"
    assert unknown_tier == "general"
    assert official_quality > wiki_quality > unknown_quality


def test_research_flags_conflicting_numeric_claims():
    a = ResearchSource("A", "https://a.gov", "a.gov", 1,
        "The project launched in 2020 for local families.", 0.8)
    b = ResearchSource("B", "https://b.org", "b.org", 1,
        "The project launched in 2021 for local families.", 0.6)
    assert WebResearch.conflicting_sources([a, b]) == [(a.url, b.url)]


def test_research_does_not_follow_redirects_to_local_network():
    requests = []

    def handler(request):
        requests.append(str(request.url))
        return httpx.Response(302, headers={"Location": "https://127.0.0.1/private"})

    research = WebResearch(FakeSearch(), transport=httpx.MockTransport(handler))
    assert research.retrieve("diya") == []
    assert requests == ["https://example.gov/page"]
