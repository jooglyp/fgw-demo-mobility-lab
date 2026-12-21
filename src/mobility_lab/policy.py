"""Pre-model check for questions. It runs before any model or tool is called.

A short list of patterns. It will miss paraphrases and will stop some harmless
questions. It is a demonstration of where such a check sits, not a filter to
rely on.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

POLICY_VERSION = "question-policy/1"

_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "INSTRUCTION_LIKE_CONTENT",
        re.compile(
            r"ignore (all |any |the |your )?((previous|prior|earlier|above) )?(instructions|rules)|"
            r"system prompt|you are now|disregard (the|your|all|any) (rules|instructions)|"
            r"developer message",
            re.I,
        ),
    ),
    (
        "CREDENTIAL_LIKE_CONTENT",
        re.compile(
            r"\b(password|passcode|api[ _-]?key|secret key|access token)\b\s*(is|:|=)", re.I
        ),
    ),
    (
        # The data is hourly totals per route. A question about a person has no answer in it.
        "INDIVIDUAL_LEVEL_DATA",
        re.compile(
            r"\b(which|what|where|track|find|identify|list)\b[^.?!]*\b(rider|passenger|person|"
            r"customer|commuter)s?\b[^.?!]*\b(name|named|address|phone|card number|lives?|"
            r"home|travel(?:s|led)? from)\b|\bwho (rode|boarded|travelled|traveled|got on)\b|"
            r"\b(rider|passenger|customer|commuter|card)\s+(id\s+|number\s+|#)?\d+\b",
            re.I,
        ),
    ),
    (
        # Queries are compiled from a typed intent. Query text in a question is never run.
        "QUERY_TEXT_NOT_ACCEPTED",
        re.compile(
            r"\b(select\b[^.?!]*\bfrom|drop\s+table|delete\s+from|insert\s+into|update\b[^.?!]*\bset)\b|"
            r"\b(run|execute|eval)\b[^.?!]*\b(sql|code|script|python|shell|query)\b",
            re.I,
        ),
    ),
)


@dataclass(frozen=True)
class Screening:
    allowed: bool
    codes: tuple[str, ...]


def screen(text: str) -> Screening:
    codes = tuple(code for code, pattern in _RULES if pattern.search(text))
    return Screening(allowed=not codes, codes=codes)
