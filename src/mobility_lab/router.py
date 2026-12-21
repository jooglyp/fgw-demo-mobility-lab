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
from .domain import ForecastSpec, HistorySpec, RouterDraft, ScenarioSpec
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
    if not draft.route_id:
        raise InvalidRequest(code="ROUTE_NOT_STATED")
    route = network.route(draft.route_id)  # raises UNKNOWN_ROUTE
    if not named_in(question, route):
        raise InvalidRequest(code="ROUTE_NOT_IN_QUESTION")
    band = draft.band or "all"
    tool = INTENT_TOOL[draft.intent]
    if tool == "run_scenario":
        change = draft.change
        if change is None:
            raise InvalidRequest(code="CHANGE_NOT_STATED")
        if not math.isfinite(change.value) or change.value <= 0:
            raise InvalidRequest(code="IMPOSSIBLE_CHANGE")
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
    weeks = 4 if draft.weeks is None else draft.weeks
    if not 1 <= weeks <= 12:
        raise InvalidRequest(code="WEEKS_OUT_OF_RANGE")
    return Routed(tool, HistorySpec(route_id=route.route_id, band=band, weeks=weeks))
