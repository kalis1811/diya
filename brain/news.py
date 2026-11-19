"""NewsAPI-backed current headlines for Diya."""

from __future__ import annotations

import re

import httpx

from brain.config import Settings
from brain.research import (
    GoogleNewsRSSSearchProvider, TavilySearchProvider,
    _AI_DEVELOPMENT_RE, _AI_UPDATE_QUERY_RE,
)

_TOP_HEADLINES_URL = "https://newsapi.org/v2/top-headlines"
_NEWS_REQUEST = re.compile(
    r"\b(?:today'?s?|latest|current|recent|breaking|top|daily)\s+(?:world\s+)?news\b|"
    r"\bnews\s+(?:today|now|headlines)\b|\b(?:top|latest|breaking)\s+headlines\b|"
    r"\bwhat(?:'s|\s+is)\s+(?:the\s+)?(?:latest\s+)?news\b|"
    r"\b(?:tell|show|give)\s+me\s+(?:the\s+)?(?:latest\s+)?news\b|"
    r"\bany\s*thing\s+new(?:\s+about\b.*)?|"
    r"\bwhat(?:'s|\s+is)\s+new(?:\s+about\b.*)?|"
    r"\b(?:latest|recent|current|new)\s+updates?\b|"
    r"\bupdates?\s+(?:today|now|recently)\b",
    re.IGNORECASE,
)
_CATEGORIES = {
    "business": "business",
    "entertainment": "entertainment",
    "health": "health",
    "science": "science",
    "sports": "sports",
    "technology": "technology",
    "tech": "technology",
}
_COUNTRY_SEARCH_TERMS = {"in": "India", "us": "United States", "gb": "United Kingdom"}


def is_news_request(question: str) -> bool:
    # Product/tool update questions need dated, full-page research and citations.
    # The generic headline matcher would otherwise intercept phrases like
    # "recent updates to AI coding assistants" and return raw search snippets.
    if _AI_DEVELOPMENT_RE.search(question) and _AI_UPDATE_QUERY_RE.search(question):
        return False
    return bool(_NEWS_REQUEST.search(question))


def get_news_answer(question: str, settings: Settings) -> str | None:
    """Fetch headlines for explicit current-news requests; never guess news."""
    if not is_news_request(question):
        return None
    if settings.web_search_provider == "tavily" and settings.tavily_api_key.strip():
        try:
            hits = TavilySearchProvider(settings.tavily_api_key).search(question, 5)
        except (httpx.HTTPError, ValueError):
            return "Diya couldn't reach Tavily search. Check your key, internet connection, and monthly credits."
        if not hits:
            return "Tavily returned no headlines for that search."
        lines = ["Recent headlines from web search:"]
        for hit in hits:
            lines.append(f"- [{hit.title}]({hit.url})\n  {hit.snippet}")
        return "\n".join(lines)
    api_key = settings.news_api_key.strip()
    if not api_key:
        # Public Google News RSS needs no key. It supplies headlines, not a
        # guarantee of full-article access or independent verification.
        try:
            hits = GoogleNewsRSSSearchProvider(
                country=settings.news_country.upper(),
                language="en-IN" if settings.news_country.lower() == "in" else "en-US",
            ).search(question, 5)
        except (httpx.HTTPError, ValueError):
            return "Diya couldn't reach the free public news feed. Check the internet connection and try again."
        if not hits:
            return "The free public news feed returned no headlines for that search."
        lines = ["Recent headlines from Google News RSS (open a link for the article):"]
        for hit in hits:
            lines.append(f"- [{hit.title}]({hit.url})\n  {hit.snippet}")
        return "\n".join(lines)

    lowered = question.casefold()
    category = next((value for keyword, value in _CATEGORIES.items()
                     if re.search(rf"\b{re.escape(keyword)}\b", lowered)), None)
    params = {"country": settings.news_country.strip().lower() or "in", "pageSize": 5}
    if category:
        params["category"] = category
    try:
        response = httpx.get(
            _TOP_HEADLINES_URL,
            params=params,
            headers={"X-Api-Key": api_key},
            timeout=12,
        )
    except httpx.TimeoutException:
        return "The news service took too long to respond. Try again in a moment."
    except httpx.HTTPError:
        return "Diya couldn't reach the news service. Check your internet connection and try again."

    if response.status_code == 401:
        return "NewsAPI rejected the key. Check BRAIN_NEWS_API_KEY in .env."
    if response.status_code == 429:
        return "The NewsAPI request limit has been reached. Try again later."
    if not response.is_success:
        return f"The news service returned an error (HTTP {response.status_code})."
    try:
        payload = response.json()
    except ValueError:
        return "The news service returned an unreadable response. Try again later."
    if payload.get("status") != "ok":
        return "The news service could not provide headlines for that request."

    articles = payload.get("articles") or []
    if not articles:
        # Some valid regional feeds can be empty at a given moment. Search the
        # latest articles mentioning the country before reporting no results.
        country = params["country"]
        search_terms = [_COUNTRY_SEARCH_TERMS.get(country, country), "world"]
        for term in search_terms:
            query = term + (f" AND {category}" if category else "")
            try:
                fallback = httpx.get(
                    "https://newsapi.org/v2/everything",
                    params={"q": query, "sortBy": "publishedAt", "pageSize": 5},
                    headers={"X-Api-Key": api_key},
                    timeout=12,
                )
            except httpx.TimeoutException:
                return "The news service took too long to respond. Try again in a moment."
            except httpx.HTTPError:
                return "Diya couldn't reach the news service. Check your internet connection and try again."
            if fallback.status_code == 401:
                return "NewsAPI rejected the key. Check BRAIN_NEWS_API_KEY in .env."
            if fallback.status_code == 429:
                return "The NewsAPI request limit has been reached. Try again later."
            if not fallback.is_success:
                try:
                    error = fallback.json()
                except ValueError:
                    error = {}
                detail = error.get("message") if isinstance(error, dict) else None
                if isinstance(detail, str) and detail:
                    return f"NewsAPI error (HTTP {fallback.status_code}): {detail[:240]}"
                return f"The news service returned an error (HTTP {fallback.status_code})."
            try:
                fallback_payload = fallback.json()
            except ValueError:
                return "The news service returned an unreadable response. Try again later."
            if fallback_payload.get("status") != "ok":
                detail = fallback_payload.get("message")
                return f"NewsAPI could not complete the request: {str(detail)[:240]}" if detail else (
                    "The news service could not provide headlines for that selection.")
            articles = fallback_payload.get("articles") or []
            if articles:
                break
    if not articles:
        return "There are no current headlines available for that selection."
    label = f"Latest {category + ' ' if category else ''}headlines:"
    lines = [label]
    for article in articles[:5]:
        title = str(article.get("title") or "").strip()
        if not title:
            continue
        source = str((article.get("source") or {}).get("name") or "News source").strip()
        url = str(article.get("url") or "").strip()
        published = str(article.get("publishedAt") or "").strip()
        line = f"- {title} — {source}"
        if published:
            line += f" ({published})"
        if url.startswith("https://"):
            line += f"\n  {url}"
        lines.append(line)
    return "\n".join(lines) if len(lines) > 1 else "No current headlines were returned."
