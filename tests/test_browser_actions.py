import pytest
from urllib.parse import parse_qs, urlparse

from brain.browser_actions import parse_browser_command, run_browser_command


def test_open_youtube_is_allow_listed():
    command = parse_browser_command("Can you open YouTube?")
    assert command is not None
    assert command.url == "https://www.youtube.com/"


def test_open_youtube_app_request_routes_to_default_browser():
    command = parse_browser_command("Could you open the YouTube app in my browser?")
    assert command is not None
    assert command.label == "YouTube"
    assert command.url == "https://www.youtube.com/"


def test_launch_google_website_request_routes_to_default_browser():
    command = parse_browser_command("Please launch the Google website")
    assert command is not None
    assert command.label == "Google"
    assert command.url == "https://www.google.com/"


@pytest.mark.parametrize(("prompt", "host", "query_key"), [
    ("Order oat milk from Amazon", "www.amazon.in", "k"),
    ("Could you order brown bread on Blinkit?", "blinkit.com", "q"),
    ("Get eggs in Blinkit", "blinkit.com", "q"),
    ("I want to buy AA batteries on Flipkart", "www.flipkart.com", "q"),
    ("Place an order for a phone charger from Flipcart", "www.flipkart.com", "q"),
])
def test_marketplace_order_request_only_opens_search(prompt, host, query_key):
    from urllib.parse import parse_qs, urlparse

    command = parse_browser_command(prompt)
    assert command is not None
    parsed = urlparse(command.url)
    assert parsed.netloc == host
    assert parse_qs(parsed.query)[query_key]


def test_marketplace_handoff_does_not_claim_to_place_order():
    opened = []
    answer = run_browser_command(
        "Order oat milk from Amazon",
        opener=lambda url, **kwargs: opened.append((url, kwargs)) or True,
    )
    assert opened == [("https://www.amazon.in/s?k=oat+milk", {"new": 2})]
    assert "haven't placed an order" in answer
    assert "confirm checkout yourself" in answer


def test_google_search_encodes_query():
    command = parse_browser_command('search google for "best local RAG tools"')
    assert command is not None
    parsed = urlparse(command.url)
    assert parsed.netloc == "www.google.com"
    assert parse_qs(parsed.query) == {"q": ["best local RAG tools"]}


def test_youtube_search_encodes_query():
    command = parse_browser_command("find piano basics on youtube")
    assert command is not None
    parsed = urlparse(command.url)
    assert parsed.netloc == "www.youtube.com"
    assert parse_qs(parsed.query) == {"search_query": ["piano basics"]}


def test_arbitrary_urls_are_not_opened():
    opened = []
    answer = run_browser_command(
        "open https://not-google.example", opener=lambda url, **kwargs: opened.append(url) or True)
    assert answer is None
    assert opened == []


def test_browser_failure_is_reported():
    result = run_browser_command("open youtube", opener=lambda *a, **kw: False)
    assert result == "I couldn't open YouTube in the default browser."
