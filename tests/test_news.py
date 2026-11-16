from brain.config import Settings
from brain.news import get_news_answer
from brain.research import SearchHit


def test_headlines_use_free_public_rss_when_newsapi_key_is_missing(monkeypatch, tmp_path):
    from brain import news

    observed = {}

    def search(provider, query, limit=5):
        observed.update(query=query, limit=limit, country=provider.country)
        return [SearchHit("AI research update", "https://news.google.com/rss/articles/example",
                          "Example News Mon, 16 Nov 2026 10:00:00 GMT", "google-news-rss")]

    monkeypatch.setattr(news.GoogleNewsRSSSearchProvider, "search", search)
    settings = Settings(raw_dir=tmp_path / "raw", index_path=tmp_path / "index",
                        news_api_key="", news_country="in")

    answer = get_news_answer("latest news", settings)

    assert observed == {"query": "latest news", "limit": 5, "country": "IN"}
    assert "AI research update" in answer
    assert "Google News RSS" in answer
    assert "https://news.google.com/rss/articles/example" in answer
