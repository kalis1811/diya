"""Sentence-safe text segmentation for incremental speech output."""
from __future__ import annotations

import json
import re


_BOUNDARY = re.compile(r"(?<=[.!?])(?:[\"')\]]*)\s+")
_CLAUSE = re.compile(r"(?<=[,;:])(?:[\"')\]]*)\s+")
_URL = re.compile(r"\b(?:https?://|www\.)\S+", re.IGNORECASE)


def _strip_json_payloads(text: str) -> str:
    decoder = json.JSONDecoder()
    spans = []
    index = 0
    while index < len(text):
        opening = re.search(r"[\[{]", text[index:])
        if not opening:
            break
        index += opening.start()
        try:
            value, end = decoder.raw_decode(text, index)
        except (json.JSONDecodeError, ValueError):
            index += 1
            continue
        if isinstance(value, (dict, list)):
            spans.append((index, end))
            index = end
        else:
            index += 1
    for start, end in reversed(spans):
        text = text[:start] + " " + text[end:]
    return text


def clean_speech_text(text: str) -> str:
    """Remove common markup and non-spoken payloads before local synthesis."""
    text = re.sub(r"```[\s\S]*?(?:```|$)", " ", text)
    text = _strip_json_payloads(text)
    text = re.sub(r"`[^`]*`", " ", text)
    text = re.sub(r"\[([^\]\n]+)\]\([^)]*\)", r"\1", text)
    text = _URL.sub("", text)
    text = re.sub(r"(?m)^\s{0,3}#{1,6}\s*", "", text)
    text = re.sub(r"(?m)^\s*[-*+]\s+", "", text)
    text = re.sub(r"[*_~]{1,3}", "", text)
    text = " ".join(text.split())
    if not text:
        return ""
    if re.match(r"^\{.*\}\s*[.!?]?$", text, re.DOTALL):
        return ""
    return text


class SpeechSegmenter:
    """Buffer streamed text until a phrase boundary, with a bounded segment size."""

    def __init__(self, max_chars: int = 280, first_clause_chars: int = 70):
        if max_chars < 40:
            raise ValueError("max_chars must be at least 40")
        if first_clause_chars < 40:
            raise ValueError("first_clause_chars must be at least 40")
        self.max_chars = max_chars
        self.first_clause_chars = min(first_clause_chars, max_chars)
        self._buffer = ""
        self._discarding = False
        self._first_segment_sent = False

    def feed(self, text: str, *, final: bool = False) -> list[str]:
        if self._discarding:
            if final:
                self._discarding = False
            return []
        self._buffer += text
        segments: list[str] = []
        while self._buffer:
            stripped = self._buffer.lstrip()
            if "{" in self._buffer or re.match(r"\[\s*[\[{\"0-9-]", stripped):
                if not final:
                    break
                spoken = clean_speech_text(self._buffer)
                if spoken:
                    segments.append(spoken)
                self._buffer = ""
                break
            boundary = _BOUNDARY.search(self._buffer)
            cut = boundary.end() if boundary else None
            if cut is not None and self._buffer[:cut].count("```") % 2:
                closing = self._buffer.find("```", cut)
                if closing < 0:
                    cut = None
                else:
                    later = _BOUNDARY.search(self._buffer, closing + 3)
                    cut = later.end() if later else None
            in_code = self._buffer.count("```") % 2 == 1
            if (cut is None and not in_code and "```" not in self._buffer
                    and not self._first_segment_sent):
                for match in _CLAUSE.finditer(self._buffer):
                    if match.end() > self.first_clause_chars + 20:
                        break
                    if match.end() >= 45:
                        cut = match.end()
                        break
            if (cut is None and not in_code and "```" not in self._buffer
                    and len(self._buffer) > self.max_chars):
                whitespace = self._buffer.rfind(" ", 0, self.max_chars + 1)
                if whitespace > 0:
                    cut = whitespace + 1
            if cut is None:
                if final:
                    cut = len(self._buffer)
                else:
                    break
            chunk, self._buffer = self._buffer[:cut], self._buffer[cut:]
            spoken = clean_speech_text(chunk)
            if spoken:
                segments.append(spoken)
                self._first_segment_sent = True
        if len(self._buffer) > self.max_chars * 4:
            self._buffer = ""
            self._discarding = True
        return segments
