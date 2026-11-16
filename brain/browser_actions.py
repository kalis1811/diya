"""Explicit, allow-listed browser actions for common Google/YouTube requests."""

import re
import webbrowser
from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import urlencode


@dataclass(frozen=True)
class BrowserCommand:
    label: str
    url: str


_OPEN_SITE = re.compile(
    r"^(?:(?:can|could|would)\s+you\s+)?(?:please\s+)?"
    r"(?:open|launch|go\s+to|visit)\s+(?:the\s+)?"
    r"(google|youtube)(?:\.com)?"
    r"(?:\s+(?:app|website|web\s+site|site|page))?"
    r"(?:\s+(?:in|on)\s+(?:(?:my|the|a|your)\s+)?(?:web\s+)?browser)?"
    r"[.!?]*$",
    re.IGNORECASE,
)
_SEARCH_FOR = re.compile(
    r"^(?:(?:can|could|would)\s+you\s+)?(?:please\s+)?"
    r"search\s+(google|youtube)\s+for\s+(.+?)[.!?]*$",
    re.IGNORECASE,
)
_SEARCH_ON = re.compile(
    r"^(?:(?:can|could|would)\s+you\s+)?(?:please\s+)?"
    r"(?:search|find)\s+(.+?)\s+on\s+(google|youtube)[.!?]*$",
    re.IGNORECASE,
)
_ORDER_PRODUCT = re.compile(
    r"^(?:(?:can|could|would)\s+you\s+)?(?:please\s+)?"
    r"(?:i\s+want\s+to\s+|i'd\s+like\s+to\s+)?"
    r"(?:order|buy|purchase|get)\s+(?:me\s+)?(.+?)\s+"
    r"(?:on|in|from|at|via)\s+(amazon(?:\.in)?|blinkit|flipkart|flipcart)"
    r"(?:\s+(?:please|for\s+me))?[.!?]*$",
    re.IGNORECASE,
)
_PLACE_ORDER_FOR = re.compile(
    r"^(?:(?:can|could|would)\s+you\s+)?(?:please\s+)?"
    r"(?:place\s+)?(?:an?\s+)?order\s+for\s+(.+?)\s+"
    r"(?:on|in|from|at|via)\s+(amazon(?:\.in)?|blinkit|flipkart|flipcart)"
    r"[.!?]*$",
    re.IGNORECASE,
)


def parse_browser_command(text: str) -> BrowserCommand | None:
    """Recognize explicit site, search, and marketplace product-search requests."""
    text = text.strip()
    match = _ORDER_PRODUCT.fullmatch(text) or _PLACE_ORDER_FOR.fullmatch(text)
    if match:
        product, marketplace = match.groups()
        product = product.strip().strip("\"'")
        if not product:
            return None
        marketplace = marketplace.lower()
        if marketplace in {"amazon", "amazon.in"}:
            url = "https://www.amazon.in/s?" + urlencode({"k": product})
            label = "Amazon product search"
        elif marketplace == "blinkit":
            url = "https://blinkit.com/s/?" + urlencode({"q": product})
            label = "Blinkit product search"
        else:
            url = "https://www.flipkart.com/search?" + urlencode({"q": product})
            label = "Flipkart product search"
        return BrowserCommand(label, url)

    match = _OPEN_SITE.fullmatch(text)
    if match:
        site = match.group(1).lower()
        if site == "youtube":
            return BrowserCommand("YouTube", "https://www.youtube.com/")
        return BrowserCommand("Google", "https://www.google.com/")

    match = _SEARCH_FOR.fullmatch(text)
    if match:
        site, terms = match.groups()
    else:
        match = _SEARCH_ON.fullmatch(text)
        if not match:
            return None
        terms, site = match.groups()

    terms = terms.strip().strip("\"'")
    if not terms:
        return None
    site = site.lower()
    if site == "youtube":
        url = "https://www.youtube.com/results?" + urlencode({"search_query": terms})
        return BrowserCommand("YouTube search", url)
    url = "https://www.google.com/search?" + urlencode({"q": terms})
    return BrowserCommand("Google search", url)


def run_browser_command(
    text: str,
    opener: Callable[..., bool] | None = None,
) -> str | None:
    """Open an allow-listed destination in the user's default browser."""
    command = parse_browser_command(text)
    if command is None:
        return None
    opener = opener or webbrowser.open
    try:
        opened = opener(command.url, new=2)
    except Exception:
        return f"I couldn't open {command.label} in the default browser."
    if opened is False:
        return f"I couldn't open {command.label} in the default browser."
    if command.label.endswith(" product search"):
        return (f"Opened {command.label} in your default browser. I haven't placed an order. "
                "Review the item, delivery address, and total, then confirm checkout yourself.")
    return f"Opened {command.label} in your default browser."
