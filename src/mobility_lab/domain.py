"""Typed contracts. Everything that crosses a boundary (HTTP, a tool call, a model reply) is one of these."""

from __future__ import annotations

import hashlib
import json
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

TASK_SCHEMA_VERSION = "question/1"
ROUTER_CONTRACT_VERSION = "router-draft/1"
EXPLANATION_CONTRACT_VERSION = "explanation-draft/1"

BandName = Literal["am_peak", "midday", "pm_peak", "evening", "weekend"]
# "all" means every band in which the route has service.
BandChoice = Literal["am_peak", "midday", "pm_peak", "evening", "weekend", "all"]
IntentName = Literal[
    "headway_scenario", "forecast_summary", "history_total", "busiest_hour", "unsupported"
]
ROLES = ("analyst", "operator", "approver")


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Principal(Strict):
    principal_id: str = Field(min_length=1, max_length=60)
    roles: list[str]


class Question(Strict):
    """Input of the interactive path. The asker comes from the session, not from this body."""

    text: str = Field(min_length=1, max_length=600)


# -- what the router model returns ------------------------------------------------------------
class Change(Strict):
    """A service change as the question states it.

    ``frequency_multiplier`` 0.5 means half as many departures; 2 means twice as many.
    ``headway_minutes`` 20 means a departure every 20 minutes.
    """

    kind: Literal["frequency_multiplier", "headway_minutes"]
    value: float


class RouterDraft(Strict):
    intent: IntentName
    route_id: str | None = Field(default=None, max_length=12)
    band: BandName | None = None
    change: Change | None = None
    weeks: int | None = None
    unsupported_reason: (
        Literal["asks_for_a_cause", "about_a_person", "outside_the_network", "other"] | None
    ) = None


# -- validated tool inputs --------------------------------------------------------------------
class ScenarioSpec(Strict):
    """One of ``headway_factor`` and ``headway_minutes`` is set, never both."""

    route_id: str
    band: BandChoice
    headway_factor: float | None = None  # new headway / current headway; 2.0 is half as often
    headway_minutes: float | None = None  # the new headway itself
    week: int = Field(default=1, ge=1, le=4)  # which forecast week, counted from the origin


class ForecastSpec(Strict):
    route_id: str
    band: BandChoice
    week: int = Field(default=1, ge=1, le=4)


class HistorySpec(Strict):
    route_id: str
    band: BandChoice
    weeks: int = Field(default=4, ge=1, le=12)


# -- tool output ------------------------------------------------------------------------------
class Value(Strict):
    """One number of a result. ``display`` is the only way the number may be written."""

    id: str
    label: str
    value: float | int | None
    unit: str
    display: str
    kind: Literal["input", "schedule", "forecast", "computed", "history"]


class ToolResult(Strict):
    result_id: str
    tool: str
    spec: dict[str, Any]
    model_version: str | None
    rule_version: str | None
    data_sha256: str
    values: list[Value]
    assumptions: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    table: dict[str, dict[str, int]] = Field(default_factory=dict)  # per-route parts of a total
    bands: dict[str, dict[str, float]] = Field(default_factory=dict)  # per-band schedule figures

    def value(self, value_id: str) -> Value:
        for v in self.values:
            if v.id == value_id:
                return v
        raise KeyError(value_id)


def result_id(tool: str, spec: dict[str, Any], model_version: str | None, data_sha256: str) -> str:
    """The same question about the same data and model gets the same id."""
    body = json.dumps([tool, spec, model_version, data_sha256], sort_keys=True)
    return "res_" + hashlib.sha256(body.encode()).hexdigest()[:16]


# -- explanation ------------------------------------------------------------------------------
class Sentence(Strict):
    text: str = Field(min_length=1, max_length=400)
    values: list[str] = Field(default_factory=list, max_length=6)


class ExplanationDraft(Strict):
    sentences: list[Sentence] = Field(min_length=1, max_length=4)


# -- promotion --------------------------------------------------------------------------------
class PipelineRequest(Strict):
    """Input of the batch path.

    ``candidate`` names a feature set to fit and test. ``baseline`` fits nothing: it puts the
    seasonal-naive baseline forward for review, which is how an operator falls back from a
    promoted model that turned out badly.
    """

    candidate: Literal["full", "hour_only", "baseline"] = "full"


class Decision(Strict):
    action: Literal["approve", "reject"]
    artifact_version: str = Field(min_length=4, max_length=40)
