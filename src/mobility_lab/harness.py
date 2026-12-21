"""Context harness: the versioned settings that decide what a model sees and how far a run may go.

Every answer stores the manifest it was produced with, so a result can be traced
back to the task schema, the context selection rules, the budgets, the tool
registry, the policy, the prompts, the model adapter and the output contracts.
"""

from __future__ import annotations

import hashlib
import time
from dataclasses import asdict, dataclass, field
from importlib import resources
from typing import Any

from .domain import EXPLANATION_CONTRACT_VERSION, ROUTER_CONTRACT_VERSION, TASK_SCHEMA_VERSION
from .errors import BudgetExceeded
from .policy import POLICY_VERSION

HARNESS_VERSION = "harness/1"
TOOL_REGISTRY_VERSION = "tools/1"
SELECTION_RULES_VERSION = "explanation-context/1"

# Illustrative prices used only to turn token counts into a spend figure.
# They are assumptions, not quotes from any provider.
ASSUMED_PRICE_PER_1K_INPUT = 0.0005
ASSUMED_PRICE_PER_1K_OUTPUT = 0.0015

# Which values of a result the explanation step is given, per tool. Everything else in the
# result is left out and recorded as left out. A value that is undefined is left out too.
EXPLANATION_VALUES: dict[str, tuple[str, ...]] = {
    "run_scenario": (
        "headway_before",
        "headway_after",
        "wait_before",
        "wait_after",
        "baseline_boardings",
        "baseline_low",
        "baseline_high",
        "scenario_boardings",
        "boardings_change",
        "boardings_change_percent",
    ),
    "forecast_summary": ("forecast_boardings", "forecast_low", "forecast_high"),
    "history_total": ("total_boardings", "weeks"),
    "busiest_hour": ("busiest_hour", "mean_boardings", "weeks"),
}
# At least one of these must be cited by an explanation of the tool's result.
REQUIRED_VALUES: dict[str, tuple[str, ...]] = {
    "run_scenario": ("scenario_boardings", "boardings_change", "boardings_change_percent"),
    "forecast_summary": ("forecast_boardings",),
    "history_total": ("total_boardings",),
    "busiest_hour": ("busiest_hour",),
}


def load_prompt(name: str) -> str:
    return (
        resources.files("mobility_lab.prompts").joinpath(f"{name}.txt").read_text(encoding="utf-8")
    )


def prompt_id(name: str) -> str:
    return f"{name}:{hashlib.sha256(load_prompt(name).encode()).hexdigest()[:12]}"


@dataclass(frozen=True)
class Limits:
    max_steps: int = 8
    max_model_calls: int = 4
    max_tool_calls: int = 2
    max_output_retries: int = 1
    max_tokens: int = 8000
    max_seconds: float = 180.0
    max_spend: float = 0.02


@dataclass(frozen=True)
class HarnessConfig:
    limits: Limits = field(default_factory=Limits)
    router_prompt: str = "router_v3"
    explain_prompt: str = "explain_v3"
    # "assisted": a model words the explanation and code checks it; on failure the plain report is used.
    # "plain": the plain report only. No model call for the explanation.
    explanation_mode: str = "assisted"

    def manifest(self, model_id: str) -> dict[str, Any]:
        return {
            "harness": HARNESS_VERSION,
            "task_schema": TASK_SCHEMA_VERSION,
            "selection_rules": SELECTION_RULES_VERSION,
            "tool_registry": TOOL_REGISTRY_VERSION,
            "question_policy": POLICY_VERSION,
            "explanation_mode": self.explanation_mode,
            "prompts": {
                "router": prompt_id(self.router_prompt),
                **(
                    {"explain": prompt_id(self.explain_prompt)}
                    if self.explanation_mode == "assisted"
                    else {}
                ),
            },
            "model_adapter": model_id,
            "output_contracts": [ROUTER_CONTRACT_VERSION, EXPLANATION_CONTRACT_VERSION],
            "limits": asdict(self.limits),
        }


class RunBudget:
    """Counts what a run has used and stops it at the first cap it reaches."""

    def __init__(self, limits: Limits) -> None:
        self.limits = limits
        self.usage: dict[str, Any] = {
            "steps": 0,
            "model_calls": 0,
            "tool_calls": 0,
            "input_tokens": 0,
            "output_tokens": 0,
            "spend": 0.0,
        }
        self._t0 = time.monotonic()

    def snapshot(self) -> dict[str, Any]:
        out = dict(self.usage)
        out["seconds"] = round(time.monotonic() - self._t0, 3)
        out["spend"] = round(out["spend"], 6)
        return out

    def _check(self) -> None:
        u, lim = self.snapshot(), self.limits
        if u["steps"] > lim.max_steps:
            raise BudgetExceeded(code="BUDGET_STEPS")
        if u["model_calls"] > lim.max_model_calls:
            raise BudgetExceeded(code="BUDGET_MODEL_CALLS")
        if u["tool_calls"] > lim.max_tool_calls:
            raise BudgetExceeded(code="BUDGET_TOOL_CALLS")
        if u["input_tokens"] + u["output_tokens"] > lim.max_tokens:
            raise BudgetExceeded(code="BUDGET_TOKENS")
        if u["seconds"] > lim.max_seconds:
            raise BudgetExceeded(code="BUDGET_TIME")
        if u["spend"] > lim.max_spend:
            raise BudgetExceeded(code="BUDGET_SPEND")

    def step(self) -> None:
        self.usage["steps"] += 1
        self._check()

    def before_model_call(self) -> None:
        self.usage["model_calls"] += 1
        self._check()

    def after_model_call(self, input_tokens: int, output_tokens: int) -> None:
        self.usage["input_tokens"] += input_tokens
        self.usage["output_tokens"] += output_tokens
        self.usage["spend"] += (
            input_tokens / 1000 * ASSUMED_PRICE_PER_1K_INPUT
            + output_tokens / 1000 * ASSUMED_PRICE_PER_1K_OUTPUT
        )
        self._check()

    def tool_call(self) -> None:
        self.usage["tool_calls"] += 1
        self._check()
