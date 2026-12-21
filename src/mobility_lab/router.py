"""Question to typed tool request.

A model reads the question and fills in a ``RouterDraft``. Code then checks the
draft against the question and the network and turns it into the input of one
tool, or declines with a reason code. The model never chooses SQL, never
supplies a number that is used without a range check, and cannot name a route
the question does not name.
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError

from .data import Network, Route
from .domain import BandName, ForecastSpec, HistorySpec, RouterDraft, ScenarioSpec
from .errors import InvalidRequest, MalformedOutput
from .harness import load_prompt
from .models.base import ModelAdapter

T = TypeVar("T", bound=BaseModel)

INTENT_TOOL = {
    "headway_scenario": "run_scenario",
    "forecast_summary": "forecast_summary",
    "history_total": "history_total",
    "busiest_hour": "busiest_hour",
}
BAND_HELP = (
    "am_peak (weekdays 06:00 to 09:00)",
    "midday (weekdays 09:00 to 15:00)",
    "pm_peak (weekdays 15:00 to 19:00)",
    "evening (weekdays 19:00 to 23:00)",
    "weekend (Saturday and Sunday)",
)
# A question that asks for a cause is declined whatever the model made of it. The data and
# the scenario rule cannot say why anything happened.
_ASKS_FOR_CAUSE = re.compile(
    r"\bwhy\b|\bcaus(?:e|ed|es|ing)\b|\bbecause of\b|\bdue to\b|\bresponsible for\b|"
    r"\bwhat (?:explains|led to|drove)\b|\bthe reason\b",
    re.I,
)


def structured[T: BaseModel](
    model: ModelAdapter,
    *,
    role: str,
    prompt: str,
    payload: dict[str, Any],
    contract: type[T],
    retries: int,
    max_tokens: int,
) -> tuple[T, int]:
    """One model turn that must return JSON matching ``contract``. Returns (draft, attempts)."""
    messages: list[dict[str, Any]] = [{"role": "user", "content": json.dumps(payload)}]
    code = "MALFORMED_OUTPUT"
    for attempt in range(1, retries + 2):
        turn = model.chat(
            role=role,
            system=load_prompt(prompt),
            messages=messages,
            json_schema=contract.model_json_schema(),
            max_tokens=max_tokens,
        )
        try:
            return contract.model_validate(json.loads(turn.text)), attempt
        except json.JSONDecodeError:
            code = "MALFORMED_OUTPUT_NOT_JSON"
        except ValidationError:
            code = "MALFORMED_OUTPUT_SCHEMA_MISMATCH"
        messages = [
            *messages,
            {"role": "assistant", "content": turn.text},
            {
                "role": "user",
                "content": "That reply did not match the required JSON object. "
                "Reply again with the JSON object only.",
            },
        ]
    raise MalformedOutput(code=code)


def route_question(
    model: ModelAdapter, question: str, network: Network, prompt: str, retries: int
) -> tuple[RouterDraft, int]:
    payload = {
        "question": question,
        "routes": [{"route_id": r.route_id, "name": r.name} for r in network.routes],
        "bands": list(BAND_HELP),
    }
    return structured(
        model,
        role="router",
        prompt=prompt,
        payload=payload,
        contract=RouterDraft,
        retries=retries,
        max_tokens=160,
    )


# The network's own names for its bands, as a person writes them. "evening rush" and
# "evening peak" are left to the model: people use them for the pm peak.
_BAND_NAMES: dict[BandName, re.Pattern[str]] = {
    "am_peak": re.compile(r"\bam[ -]peak\b", re.I),
    "midday": re.compile(r"\bmid-?day\b", re.I),
    "pm_peak": re.compile(r"\bpm[ -]peak\b", re.I),
    "evening": re.compile(r"\bevenings?\b(?!\s+(?:rush|peak))", re.I),
    "weekend": re.compile(
        r"\bweekends?\b|\bsaturdays?\s+and\s+sundays?\b|\bsundays?\s+and\s+saturdays?\b", re.I
    ),
}
# Ways of naming a time of day or a kind of day. A band in the draft counts only when the
# question has one of these; a question without any is about all bands.
_TIME_OF_DAY = re.compile(
    r"\b(?:mornings?|afternoons?|evenings?|nights?|noon|mid-?day|lunch(?:time)?|daytime|overnight|"
    r"rush|peaks|(?:am|pm|morning|afternoon|evening|off|the)[ -]peak|weekends?|weekdays?|"
    r"(?:mon|tues|wednes|thurs|fri|satur|sun)days?|early|late|o'clock|middle of the day|"
    r"\d{1,2}(?::\d{2})?\s*(?:am|pm)|\d{1,2}:\d{2})\b",
    re.I,
)
_WEEKS_STATED = re.compile(r"(?<![\d.])(\d{1,3})\s+weeks?\b", re.I)
_PLAIN_NUMBER = re.compile(r"(?<![A-Za-z\d.])\d+(?:\.\d+)?(?![\d])")
# Words that state how much more or less often. "More often" alone states no amount.
_AMOUNT_WORDS = re.compile(
    r"\b(?:twice|double[sd]?|doubling|half|halve[sd]?|halving|triple[sd]?|tripling|quadruple[sd]?|"
    r"thirds?|quarters?|times|percent|per cent|fold)\b|%",
    re.I,
)


def band_named_in(question: str) -> BandName | None:
    """The band the question names in the network's own words, if it names exactly one."""
    found: list[BandName] = [
        name for name, pattern in _BAND_NAMES.items() if pattern.search(question)
    ]
    return found[0] if len(found) == 1 else None


def weeks_in_question(question: str) -> int | None:
    """The number of weeks the question states in digits, if it states exactly one."""
    found = {int(n) for n in _WEEKS_STATED.findall(question)}
    return found.pop() if len(found) == 1 else None


def change_in_question(kind: str, value: float, question: str) -> bool:
    """Is the drafted change something the question states?

    A new headway must appear in the question as a number of minutes or of hours. A
    multiplier must come with a word that states an amount.
    """
    if kind == "headway_minutes":
        numbers = [float(n) for n in _PLAIN_NUMBER.findall(question)]
        return any(abs(n - value) < 1e-6 or abs(n * 60 - value) < 1e-6 for n in numbers)
    return bool(_AMOUNT_WORDS.search(question))


def named_in(question: str, route: Route) -> bool:
    """Is this route named in the question, by its id or by the first word of its name?"""
    first_word = route.name.split()[0]
    return bool(
        re.search(rf"\b{re.escape(route.route_id)}\b", question, re.I)
        or re.search(rf"\b{re.escape(first_word)}\b", question, re.I)
    )


@dataclass(frozen=True)
class Routed:
    tool: str
    spec: ScenarioSpec | ForecastSpec | HistorySpec


def resolve(draft: RouterDraft, question: str, network: Network) -> Routed:
    """Check a draft and build the tool request. Raises ``InvalidRequest`` with a reason code."""
    if _ASKS_FOR_CAUSE.search(question):
        raise InvalidRequest(code="UNSUPPORTED_ASKS_FOR_A_CAUSE")
    if draft.intent == "unsupported":
        raise InvalidRequest(code=f"UNSUPPORTED_{(draft.unsupported_reason or 'other').upper()}")
    # What the question states literally is read by code, whatever the draft says: the one
    # route it names, a band it names in the network's own words, a number of weeks in digits.
    named = [r for r in network.routes if named_in(question, r)]
    if len(named) == 1:
        route = named[0]
    else:
        if not draft.route_id:
            raise InvalidRequest(code="ROUTE_NOT_STATED")
        route = network.route(draft.route_id)  # raises UNKNOWN_ROUTE
        if route not in named:
            raise InvalidRequest(code="ROUTE_NOT_IN_QUESTION")
    # Other ways of naming a time of day are left to the model, but only when the question
    # names a time of day at all.
    drafted_band = draft.band if _TIME_OF_DAY.search(question) else None
    band = band_named_in(question) or drafted_band or "all"
    tool = INTENT_TOOL[draft.intent]
    if tool == "run_scenario":
        change = draft.change
        if change is None:
            raise InvalidRequest(code="CHANGE_NOT_STATED")
        if not math.isfinite(change.value) or change.value <= 0:
            raise InvalidRequest(code="IMPOSSIBLE_CHANGE")
        if not change_in_question(change.kind, change.value, question):
            raise InvalidRequest(code="CHANGE_NOT_IN_QUESTION")
        if change.kind == "headway_minutes":
            return Routed(
                tool, ScenarioSpec(route_id=route.route_id, band=band, headway_minutes=change.value)
            )
        # Running x times as often divides the gap between departures by x.
        return Routed(
            tool,
            ScenarioSpec(
                route_id=route.route_id, band=band, headway_factor=round(1.0 / change.value, 6)
            ),
        )
    if tool == "forecast_summary":
        return Routed(tool, ForecastSpec(route_id=route.route_id, band=band))
    stated = weeks_in_question(question)
    weeks = stated if stated is not None else 4 if draft.weeks is None else draft.weeks
    if not 1 <= weeks <= 12:
        raise InvalidRequest(code="WEEKS_OUT_OF_RANGE")
    return Routed(tool, HistorySpec(route_id=route.route_id, band=band, weeks=weeks))
