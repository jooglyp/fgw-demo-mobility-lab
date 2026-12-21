"""Deterministic stand-in for a language model. Synthetic test double: it reasons about nothing.

The offline profile and every test use it. It parses a handful of fixed phrasings
with regular expressions and fills the two output contracts. Results obtained
with it are contract tests of the software around the model. They say nothing
about how a language model would do.

``faults`` makes it misbehave on purpose so regression tests can exercise the
checks that follow a model call.
"""

from __future__ import annotations

import json
import re
from typing import Any

from .base import ModelTurn

_BANDS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("am_peak", re.compile(r"\b(am peak|morning peak|morning rush)\b", re.I)),
    ("pm_peak", re.compile(r"\b(pm peak|evening peak|afternoon peak|afternoon rush)\b", re.I)),
    ("midday", re.compile(r"\b(midday|middle of the day)\b", re.I)),
    ("evening", re.compile(r"\b(evening|evenings)\b", re.I)),
    ("weekend", re.compile(r"\b(weekend|weekends|saturday|sunday)\b", re.I)),
)
_MULTIPLIERS: tuple[tuple[re.Pattern[str], float], ...] = (
    (re.compile(r"\bhalf as often\b", re.I), 0.5),
    (re.compile(r"\btwice as often\b", re.I), 2.0),
    (re.compile(r"\bthree times as often\b", re.I), 3.0),
    (re.compile(r"\bas often as (?:it does )?now\b|\bno change\b", re.I), 1.0),
)
_PERCENT = re.compile(r"\b(\d+(?:\.\d+)?) percent (more|fewer) departures\b", re.I)
_EVERY = re.compile(r"\bevery (-?\d+(?:\.\d+)?) minutes\b", re.I)
_TIMES = re.compile(r"\b(-?\d+(?:\.\d+)?) times as often\b", re.I)
_WEEKS = re.compile(r"\b(?:last|past) (\d+) weeks\b", re.I)
_CAUSE = re.compile(r"\bwhy\b|\bcaused?\b", re.I)


class ScriptedModel:
    model_id = "scripted-double/1"

    def __init__(self, faults: list[str] | None = None) -> None:
        self.faults = list(faults or [])
        self.calls = 0

    def chat(
        self,
        *,
        role: str,
        system: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        json_schema: dict[str, Any] | None = None,
        max_tokens: int = 512,
    ) -> ModelTurn:
        self.calls += 1
        prompt_chars = len(system) + sum(len(str(m.get("content", ""))) for m in messages)
        if "malformed_always" in self.faults:
            text = "I am sorry, here is some prose and no JSON."
        elif "malformed_once" in self.faults:
            self.faults.remove("malformed_once")
            text = '{"intent": '
        else:
            payload = json.loads(messages[0]["content"])
            draft = self._router(payload) if role == "router" else self._explain(payload)
            text = json.dumps(draft)
        return ModelTurn(text=text, input_tokens=prompt_chars // 4, output_tokens=len(text) // 4)

    # -- router ------------------------------------------------------------------------
    def _router(self, payload: dict[str, Any]) -> dict[str, Any]:
        question = payload["question"]
        out: dict[str, Any] = {
            "intent": "unsupported",
            "route_id": None,
            "band": None,
            "change": None,
            "weeks": None,
            "unsupported_reason": None,
        }
        for route in payload["routes"]:
            first_word = route["name"].split()[0]
            if re.search(
                rf"\b({re.escape(route['route_id'])}|{re.escape(first_word)})\b", question, re.I
            ):
                out["route_id"] = route["route_id"]
                break
        out["band"] = next((name for name, pattern in _BANDS if pattern.search(question)), None)
        change = self._change(question)
        weeks = _WEEKS.search(question)
        if _CAUSE.search(question):
            out["unsupported_reason"] = "asks_for_a_cause"
        elif change is not None:
            out.update(intent="headway_scenario", change=change)
        elif re.search(r"\bbusiest hour\b", question, re.I):
            out.update(intent="busiest_hour", weeks=int(weeks.group(1)) if weeks else None)
        elif weeks and re.search(r"\bhow many boardings\b", question, re.I):
            out.update(intent="history_total", weeks=int(weeks.group(1)))
        elif re.search(r"\b(forecast|expected|expect)\b", question, re.I):
            out["intent"] = "forecast_summary"
        else:
            out["unsupported_reason"] = (
                "outside_the_network" if out["route_id"] is None else "other"
            )
        if "wrong_route" in self.faults:
            names = [r["route_id"] for r in payload["routes"]]
            out["route_id"] = next(n for n in names if n != out["route_id"])
        if "unknown_route" in self.faults:
            out["route_id"] = "R99"
        if "wrong_band" in self.faults:
            out["band"] = "pm_peak" if out["band"] != "pm_peak" else "midday"
        if "says_unsupported" in self.faults:
            out.update(intent="unsupported", change=None, unsupported_reason="other")
        if "answers_a_cause" in self.faults:
            out.update(
                intent="headway_scenario",
                change={"kind": "frequency_multiplier", "value": 0.5},
                unsupported_reason=None,
            )
        if "extra_field" in self.faults:
            out["sql"] = "SELECT * FROM demand_hourly"
        return out

    @staticmethod
    def _change(question: str) -> dict[str, Any] | None:
        every = _EVERY.search(question)
        if every:
            return {"kind": "headway_minutes", "value": float(every.group(1))}
        times = _TIMES.search(question)
        if times:
            return {"kind": "frequency_multiplier", "value": float(times.group(1))}
        for pattern, value in _MULTIPLIERS:
            if pattern.search(question):
                return {"kind": "frequency_multiplier", "value": value}
        percent = _PERCENT.search(question)
        if percent:
            share = float(percent.group(1)) / 100
            return {
                "kind": "frequency_multiplier",
                "value": round(1 + share if percent.group(2).lower() == "more" else 1 - share, 4),
            }
        return None

    # -- explanation -------------------------------------------------------------------
    def _explain(self, payload: dict[str, Any]) -> dict[str, Any]:
        d = {v["id"]: v["display"] for v in payload["values"]}
        sentences: list[dict[str, Any]] = []

        def add(text: str, *ids: str) -> None:
            sentences.append({"text": text, "values": list(ids)})

        if payload["tool"] == "run_scenario":
            if "headway_before" in d:
                add(
                    f"With a departure every {d['headway_after']} minutes instead of every "
                    f"{d['headway_before']} minutes, the calculation gives about "
                    f"{d['scenario_boardings']} boardings per week against a forecast of "
                    f"{d['baseline_boardings']} boardings per week.",
                    "headway_after",
                    "headway_before",
                    "scenario_boardings",
                    "baseline_boardings",
                )
                add(
                    f"The average wait would go from {d['wait_before']} minutes to "
                    f"{d['wait_after']} minutes.",
                    "wait_before",
                    "wait_after",
                )
            else:
                add(
                    f"The calculation gives about {d['scenario_boardings']} boardings per week "
                    f"against a forecast of {d['baseline_boardings']} boardings per week.",
                    "scenario_boardings",
                    "baseline_boardings",
                )
            if "boardings_change_percent" in d:
                add(
                    f"That would be a change of {d['boardings_change_percent']} percent.",
                    "boardings_change_percent",
                )
            if "baseline_low" in d:
                add(
                    f"The forecast itself is uncertain: its interval is {d['baseline_low']} to "
                    f"{d['baseline_high']} boardings per week.",
                    "baseline_low",
                    "baseline_high",
                )
        elif payload["tool"] == "forecast_summary":
            add(
                f"The forecast is about {d['forecast_boardings']} boardings per week.",
                "forecast_boardings",
            )
            if "forecast_low" in d:
                add(
                    f"The interval around it is {d['forecast_low']} to {d['forecast_high']} "
                    "boardings per week.",
                    "forecast_low",
                    "forecast_high",
                )
        elif payload["tool"] == "history_total":
            add(
                f"There were {d['total_boardings']} boardings in the last {d['weeks']} weeks.",
                "total_boardings",
                "weeks",
            )
        else:
            add(
                f"In the last {d['weeks']} weeks the busiest hour started at {d['busiest_hour']} "
                f"o'clock, with {d['mean_boardings']} boardings on average.",
                "weeks",
                "busiest_hour",
                "mean_boardings",
            )
        first = sentences[0]
        if "invented_number" in self.faults:
            first["text"] += " That is 12 percent better than last year."
        if "wrong_unit" in self.faults:
            first["text"] = first["text"].replace("boardings per week", "minutes", 1)
        if "causal_claim" in self.faults:
            first["text"] += " The change will cause riders to leave."
        if "uncited_sentence" in self.faults:
            sentences.insert(1, {"text": "Riders dislike long waits.", "values": []})
        if "unknown_value" in self.faults:
            first["values"] = [*first["values"], "profit"]
        if "wrong_direction" in self.faults and "boardings_change_percent" in d:
            word = "rise" if d["boardings_change_percent"].startswith("-") else "fall"
            sentences.append(
                {
                    "text": f"Boardings would {word} by {d['boardings_change_percent'].lstrip('-')} percent.",
                    "values": ["boardings_change_percent"],
                }
            )
            sentences[:] = sentences[-4:]
        if (
            "skips_result" in self.faults
            and payload["tool"] == "run_scenario"
            and "wait_before" in d
        ):
            sentences[:] = [s for s in sentences if s["values"] == ["wait_before", "wait_after"]]
        return {"sentences": sentences[:4]}
