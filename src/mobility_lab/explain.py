"""The explanation step: a plain report written by code, and a model-worded one that code checks.

The plain report is a fixed template filled with the values of a result. It is
always produced. In assisted mode a model also writes a few sentences, each
naming the values it uses. Code rejects the draft if a sentence

- names a value that was not given to the model,
- contains a number that is not the display string of a value it names,
- puts a unit next to a number that is not that value's unit,
- says "rise" for a fall or the reverse,
- states a cause, a proof or a certainty, or
- uses no value at all.

A rejected draft is not repaired. The answer falls back to the plain report.
"""

from __future__ import annotations

import re
from typing import Any

from .domain import ExplanationDraft, ToolResult, Value
from .harness import EXPLANATION_VALUES, REQUIRED_VALUES
from .models.base import ModelAdapter
from .router import structured

NUMBER = re.compile(r"\d+(?:\.\d+)?")
_GROUPED = re.compile(r"\d[,\u202f ]\d{3}\b")  # 1,516 or 1 516: a number split by a separator
# A unit word right after a number, and the word that must then be in the value's unit.
_UNIT_AFTER = re.compile(
    r"^\s*(?:-|\u2013)?\s*(percent|per cent|%|minutes?|mins?|boardings?|riders?|passengers?|"
    r"departures?|trips?|vehicle hours?|seats?|weeks?|hours?)(?![A-Za-z])"
    r"(?:\s+(?:per|a|an|each|every)\s+([A-Za-z]+))?",
    re.I,
)
# A minus sign that belongs to the number after it: attached to it and not to a word or a
# number before it. The hyphen of a range ("2456-3066", "2456 - 3066") is not a sign.
_SIGN_BEFORE = re.compile(r"(?:^|[\s(])[-\u2212]$")
# A number that is scaled or combined into another number: 3.5k, 3.5 thousand, 3184/2761, 7½.
_SCALED_AFTER = re.compile(
    r"^\s?(?:k|m|bn|thousand|million|billion|hundred|dozen)\b|^\s?[/*x\u00d7]\s?\d|^[\u00bd\u00bc\u00be]",
    re.I,
)
_COMBINED_BEFORE = re.compile(r"\d\s?[/*x\u00d7]\s?$", re.I)
# Quantities written in words. The check cannot compare them with a value, so a sentence that
# has one is not shown.
_NUMBER_WORDS = re.compile(
    r"\b(?:two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|twenty|thirty|forty|fifty|"
    r"sixty|seventy|eighty|ninety|hundreds?|thousands?|millions?|dozens?|twice|thrice|"
    r"doubl(?:e|es|ed|ing)|tripl(?:e|es|ed|ing)|quadrupl(?:e|es|ed|ing)|hal(?:f|ve|ves|ved|ving)|"
    r"thirds?|quarters?|[a-z]+fold)\b",
    re.I,
)
_UNIT_FAMILY = {
    "percent": "percent",
    "%": "percent",
    "per cent": "percent",
    "minute": "minutes",
    "min": "minutes",
    "boarding": "boardings",
    "rider": "boardings",
    "passenger": "boardings",
    "departure": "departures",
    "trip": "departures",
    "vehicle hour": "vehicle hours",
    "seat": "seats",
    "week": "weeks",
    "hour": "hour",
}
_UP = re.compile(
    r"\b(rise|rises|rising|increase|increases|increased|gain|gains|more|higher|grow|grows|up)\b",
    re.I,
)
_DOWN = re.compile(
    r"\b(fall|falls|falling|drop|drops|decrease|decreases|decreased|decline|declines|loss|lose|loses|"
    r"fewer|less|lower|reduction|down)\b",
    re.I,
)
_CAUSAL = re.compile(
    r"\b(caus(?:e|es|ed|ing)|because|due to|leads? to|led to|results? in|resulted in|as a result|"
    r"prov(?:e|es|ed|en)|guarantee[sd]?|definitely|certain(?:ly)?|will (?:lose|gain|drop|rise|fall|"
    r"increase|decrease)|observed effect|shows that)\b",
    re.I,
)
SIGNED = ("boardings_change", "boardings_change_percent")


def select_values(result: ToolResult) -> tuple[list[Value], list[dict[str, str]]]:
    """The values the explanation step may use, and a record of every value with the reason."""
    wanted = EXPLANATION_VALUES.get(result.tool, ())
    chosen, record = [], []
    for value in result.values:
        if value.id not in wanted:
            reason = "NOT_IN_EXPLANATION_SET"
        elif value.value is None:
            reason = "UNDEFINED"
        else:
            reason = "SELECTED"
            chosen.append(value)
        record.append({"value_id": value.id, "reason": reason})
    return chosen, record


def describe(result: ToolResult, route_name: str) -> str:
    """One line that says what was computed, in words. No numbers that are not in the spec."""
    spec = result.spec
    band = "all bands" if spec["band"] == "all" else spec["band"]
    if result.tool == "run_scenario":
        return f"{route_name}, {band}, a change of how often it runs"
    if result.tool == "forecast_summary":
        return f"{route_name}, {band}, boardings expected in the next week"
    if result.tool == "history_total":
        return f"{route_name}, {band}, boardings in past weeks"
    return f"{route_name}, {band}, the busiest hour in past weeks"


def plain_report(result: ToolResult, route_name: str) -> list[dict[str, Any]]:
    """Sentences from a fixed template. Same shape as an explanation draft."""
    d = {v.id: v.display for v in result.values if v.value is not None}
    band = (
        "in all its bands" if result.spec["band"] == "all" else f"in the {result.spec['band']} band"
    )
    out: list[dict[str, Any]] = []

    def add(text: str, *ids: str) -> None:
        out.append({"text": text, "values": list(ids)})

    if result.tool == "run_scenario":
        if "headway_before" in d and d["headway_before"] == d["headway_after"]:
            add(
                f"{route_name} {band}: the headway stays at {d['headway_after']} minutes, which is "
                f"the current schedule ({d['headway_before']} minutes).",
                "headway_after",
                "headway_before",
            )
        elif "headway_before" in d:
            add(
                f"{route_name} {band}: a departure every {d['headway_after']} minutes instead of "
                f"every {d['headway_before']} minutes.",
                "headway_after",
                "headway_before",
            )
            add(
                f"The average wait would go from {d['wait_before']} minutes to {d['wait_after']} minutes.",
                "wait_before",
                "wait_after",
            )
        else:
            add(
                f"{route_name} {band}: {d['trips_after']} departures per week instead of "
                f"{d['trips_before']} departures per week.",
                "trips_after",
                "trips_before",
            )
        text = (
            f"The calculation gives {d['scenario_boardings']} boardings per week against a forecast "
            f"of {d['baseline_boardings']} boardings per week"
        )
        ids = ["scenario_boardings", "baseline_boardings"]
        if "boardings_change_percent" in d:
            text += f", a change of {d['boardings_change_percent']} percent"
            ids.append("boardings_change_percent")
        add(text + ".", *ids)
        if "baseline_low" in d:
            add(
                f"The forecast interval is {d['baseline_low']} to {d['baseline_high']} boardings per week.",
                "baseline_low",
                "baseline_high",
            )
    elif result.tool == "forecast_summary":
        add(
            f"{route_name} {band}: the forecast is {d['forecast_boardings']} boardings per week.",
            "forecast_boardings",
        )
        if "forecast_low" in d:
            add(
                f"The forecast interval is {d['forecast_low']} to {d['forecast_high']} boardings per week.",
                "forecast_low",
                "forecast_high",
            )
    elif result.tool == "history_total":
        add(
            f"{route_name} {band}: {d['total_boardings']} boardings in the last {d['weeks']} weeks.",
            "total_boardings",
            "weeks",
        )
    elif result.tool == "busiest_hour":
        add(
            f"{route_name} {band}: the busiest hour in the last {d['weeks']} weeks started at "
            f"{d['busiest_hour']} o'clock, with {d['mean_boardings']} boardings on average.",
            "weeks",
            "busiest_hour",
            "mean_boardings",
        )
    return out


# A result that comes with an interval is not explained without it.
INTERVAL_PAIRS = (("baseline_low", "baseline_high"), ("forecast_low", "forecast_high"))


def _unit_family(word: str) -> str:
    word = word.lower().rstrip("s") if word != "%" else word
    return _UNIT_FAMILY.get(word, word)


def _unit_problem(value: Value, word: str, rate: str | None) -> bool:
    """Does the unit written after a number disagree with the unit of ``value``?

    "boardings per week" has the head "boardings" and the rate "week". The written word must
    be of the head's family, and a written rate must be the value's rate.
    """
    head, _, per = value.unit.partition(" per ")
    if _unit_family(word) != _unit_family(head):
        return True
    return rate is not None and _unit_family(rate) != _unit_family(per)


def _number_problem(value: Value, negative: bool, falls: bool, after: str) -> str | None:
    """Why this value cannot be what the text wrote, or None when it fits."""
    below_zero = value.display.startswith("-")
    if negative and not below_zero:
        return "SIGN_MISMATCH"
    # The size of a negative value without its sign needs a word that says it goes down.
    if below_zero and not negative and not falls:
        return "SIGN_MISMATCH"
    unit = _UNIT_AFTER.match(after)
    if unit and _unit_problem(value, unit.group(1), unit.group(2)):
        return "UNIT_MISMATCH"
    return None


def check(
    draft: ExplanationDraft, result: ToolResult, allowed: list[Value]
) -> list[tuple[str, str]]:
    """Problems of a draft as (code, detail). An empty list means the draft may be shown."""
    by_id = {v.id: v for v in allowed}
    found: list[tuple[str, str]] = []
    cited_anywhere: set[str] = set()
    for number, sentence in enumerate(draft.sentences, start=1):
        where = f"sentence {number}"
        unknown = [vid for vid in sentence.values if vid not in by_id]
        if unknown:
            found.append(("UNKNOWN_VALUE_ID", where))
        cited = [by_id[vid] for vid in sentence.values if vid in by_id]
        cited_anywhere.update(v.id for v in cited)
        if not cited:
            found.append(("SENTENCE_WITHOUT_VALUE", where))
        text = sentence.text
        # The details below say where and what kind, never the text or the number that was
        # rejected: they are returned to the asker.
        if _GROUPED.search(text):
            found.append(("NUMBER_NOT_IN_RESULT", f"{where}: a number is written with a separator"))
        if _NUMBER_WORDS.search(text):
            found.append(("NUMBER_IN_WORDS", where))
        up, down = bool(_UP.search(text)), bool(_DOWN.search(text))
        for match in NUMBER.finditer(text):
            before, after = text[: match.start()], text[match.end() :]
            if _SCALED_AFTER.match(after) or _COMBINED_BEFORE.search(before):
                found.append(("NUMBER_NOT_IN_RESULT", f"{where}: a number is scaled or combined"))
                continue
            candidates = [v for v in cited if v.display.lstrip("-") == match.group()]
            if not candidates:
                found.append(("NUMBER_NOT_IN_RESULT", f"{where}: a number that is no cited value"))
                continue
            negative = bool(_SIGN_BEFORE.search(before))
            problems = [_number_problem(v, negative, down and not up, after) for v in candidates]
            if all(problems):
                found.append((problems[0] or "", where))
        if _CAUSAL.search(text):
            found.append(("CAUSAL_OR_CERTAIN_CLAIM", where))
        signed = [v for v in cited if v.id in SIGNED and isinstance(v.value, int | float)]
        if signed:
            sign = signed[0].value or 0
            if (
                (sign < 0 and up and not down)
                or (sign > 0 and down and not up)
                or (sign == 0 and (up or down))
            ):
                found.append(("DIRECTION_MISMATCH", where))
    for low, high in INTERVAL_PAIRS:
        offered = low in by_id and high in by_id and by_id[low].value is not None
        if offered and not {low, high} <= cited_anywhere:
            found.append(("INTERVAL_NOT_STATED", f"{low},{high}"))
    required = REQUIRED_VALUES.get(result.tool, ())
    if required and not cited_anywhere & set(required) & set(by_id):
        found.append(("REQUIRED_VALUE_MISSING", ",".join(required)))
    return found


def explain(
    model: ModelAdapter,
    result: ToolResult,
    route_name: str,
    prompt: str,
    retries: int,
) -> tuple[ExplanationDraft, list[Value], int]:
    """Ask the model for an explanation of ``result``. Returns (draft, values it was given, attempts)."""
    allowed, _record = select_values(result)
    payload = {
        "tool": result.tool,
        "what": describe(result, route_name),
        "values": [
            {"id": v.id, "label": v.label, "unit": v.unit, "display": v.display} for v in allowed
        ],
    }
    draft, attempts = structured(
        model,
        role="explain",
        prompt=prompt,
        payload=payload,
        contract=ExplanationDraft,
        retries=retries,
        max_tokens=400,
    )
    return draft, allowed, attempts
