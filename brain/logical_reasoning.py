"""Small deterministic handlers for simple logic that should not need a model."""

import re


_ORDER_STATEMENT_RE = re.compile(
    r"\b(?P<left>[A-Z][A-Za-z'-]*)\s+"
    r"(?:arrives?|comes|starts|finishes|leaves)\s+"
    r"(?P<relation>before|after)\s+"
    r"(?P<right>[A-Z][A-Za-z'-]*)\b",
    re.IGNORECASE,
)
_ORDER_QUESTION_RE = re.compile(
    r"\b(?:who|which(?:\s+one)?)\b.{0,50}\b"
    r"(?P<position>last|latest|first|earliest)\b",
    re.IGNORECASE,
)


def answer_ordering_question(question: str) -> str | None:
    """Answer a first/last ordering question when premises give one unique order."""
    # This shortcut handles one focused question; never swallow a multi-question
    # request and return only the ordering sub-answer.
    if question.count("?") != 1:
        return None
    asked = _ORDER_QUESTION_RE.search(question)
    if not asked:
        return None
    if _ORDER_QUESTION_RE.search(question, asked.end()):
        return None

    edges: set[tuple[str, str]] = set()
    names: dict[str, str] = {}
    for match in _ORDER_STATEMENT_RE.finditer(question):
        left, right = match.group("left", "right")
        left_key, right_key = left.casefold(), right.casefold()
        names.setdefault(left_key, left)
        names.setdefault(right_key, right)
        if match.group("relation").casefold() == "before":
            edges.add((left_key, right_key))
        else:
            edges.add((right_key, left_key))

    if not edges:
        return None

    remaining = set(names)
    while remaining:
        available = [
            name for name in remaining
            if not any(after == name and before in remaining
                       for before, after in edges)
        ]
        # A cycle makes the premises inconsistent, so leave it to the general handler.
        if not available:
            return None
        remaining.remove(available[0])

    position = asked.group("position").casefold()
    verb = "last" if position in {"last", "latest"} else "first"
    if verb == "last":
        candidates = [name for name in names
                      if not any(before == name for before, _ in edges)]
    else:
        candidates = [name for name in names
                      if not any(after == name for _, after in edges)]

    if len(candidates) == 1:
        return f"{names[candidates[0]]} arrives {verb}."
    options = " and ".join(names[name] for name in candidates)
    return f"The facts don't determine who arrives {verb}; {options} could be {verb}."
