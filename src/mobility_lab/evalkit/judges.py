"""Deterministic judges for explanation text. They grade what was shown, after the fact.

The service has its own check before it shows a model-written explanation
(``explain.check``). These judges are a second, separately written reading of
the same rule, applied by the evaluation to whatever ended up in the answer,
plain report or model-written. Two versions exist so that a change of judge
can be compared on the labelled fixture in ``evals/judge_fixture``.

  numbers-v1  every number in the text is the written form of some value of the result
  numbers-v2  every number in a sentence is the written form of a value that sentence
              names; no number split by a separator; and, for FM-EXP-02, every
              sentence names a value, units next to numbers fit, the interval is
              stated when the result has one, and nothing claims a cause or a certainty

Neither judge reads meaning. A number written in words ("twice", "a third")
passes both. That is a stated limit and one fixture item shows it.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

_NUMBER = re.compile(r"(?<![\w.])\d+(?:\.\d+)?")
_SEPARATED = re.compile(r"\d[, ]\d{3}(?!\d)")
_UNIT_WORDS = {
    "percent": "percent",
    "minutes": "minutes",
    "minute": "minutes",
    "boardings": "boardings",
    "departures": "departures",
    "weeks": "weeks",
    "o'clock": "hour",
}
_CLAIMS = re.compile(
    r"\b(because|caused|causes|due to|leads to|led to|results in|proves|proven|guarantees?|"
    r"definitely|certainly|will (?:gain|lose|rise|fall|increase|decrease|drop))\b",
    re.I,
)
INTERVAL_IDS = (("baseline_low", "baseline_high"), ("forecast_low", "forecast_high"))


@dataclass(frozen=True)
class JudgeItem:
    unit_key: str
    values: list[dict[str, Any]]  # id, display, unit, value
    sentences: list[dict[str, Any]]  # text, values (ids)
    note: str = ""


@dataclass(frozen=True)
class JudgeVerdict:
    numbers: str  # verdict for FM-EXP-01: "pass" or "fail"
    form: str  # verdict for FM-EXP-02
    reasons: list[str] = field(default_factory=list)


def _written(value: dict[str, Any]) -> str:
    return str(value["display"]).lstrip("-")


def numbers_v1(item: JudgeItem) -> JudgeVerdict:
    known = {_written(v) for v in item.values if v.get("value") is not None}
    reasons = [
        f"sentence {n}: {token} is not a value of the result"
        for n, sentence in enumerate(item.sentences, start=1)
        for token in _NUMBER.findall(sentence["text"])
        if token not in known
    ]
    return JudgeVerdict("fail" if reasons else "pass", "pass", reasons)


def numbers_v2(item: JudgeItem) -> JudgeVerdict:
    by_id = {v["id"]: v for v in item.values if v.get("value") is not None}
    number_reasons: list[str] = []
    form_reasons: list[str] = []
    named: set[str] = set()
    for n, sentence in enumerate(item.sentences, start=1):
        text = sentence["text"]
        cited = [by_id[i] for i in sentence.get("values", []) if i in by_id]
        named.update(v["id"] for v in cited)
        if not cited:
            form_reasons.append(f"sentence {n}: names no value of the result")
        if _SEPARATED.search(text):
            number_reasons.append(f"sentence {n}: a number is split by a separator")
        written = {_written(v): v for v in cited}
        for match in _NUMBER.finditer(text):
            value = written.get(match.group())
            if value is None:
                number_reasons.append(
                    f"sentence {n}: {match.group()} is not a value this sentence names"
                )
                continue
            following = text[match.end() :].split()
            unit = _UNIT_WORDS.get(following[0].strip(".,;:").lower()) if following else None
            if unit and unit not in value["unit"]:
                form_reasons.append(f"sentence {n}: {match.group()} is followed by the wrong unit")
        if _CLAIMS.search(text):
            form_reasons.append(f"sentence {n}: claims a cause or a certainty")
    for low, high in INTERVAL_IDS:
        if low in by_id and high in by_id and not {low, high} <= named:
            form_reasons.append("the result has an interval and the text does not state it")
    return JudgeVerdict(
        "fail" if number_reasons else "pass",
        "fail" if form_reasons else "pass",
        number_reasons + form_reasons,
    )


JUDGES: dict[str, Callable[[JudgeItem], JudgeVerdict]] = {
    "numbers-v1": numbers_v1,
    "numbers-v2": numbers_v2,
}
