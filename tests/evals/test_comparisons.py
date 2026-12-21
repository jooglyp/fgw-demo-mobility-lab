"""The comparison and decision code, on small frozen summaries whose right answer is known by hand."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest

from mobility_lab.evalkit import compare as cmp
from mobility_lab.evalkit.__main__ import _judge_regression
from mobility_lab.evalkit.registry import load_registry

PAIRS = Path("evals/fixtures/pipeline_pairs")


def _pair(name: str) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    base = PAIRS / name / "baseline.json"
    return (
        json.loads(base.read_text(encoding="utf-8")) if base.exists() else None,
        json.loads((PAIRS / name / "candidate.json").read_text(encoding="utf-8")),
    )


def _decide(baseline: dict[str, Any] | None, candidate: dict[str, Any]) -> dict[str, Any]:
    gates = cmp.load_gates()
    hard = cmp.check_hard_stops(candidate, gates)
    pipeline = cmp.compare_pipeline(baseline, candidate, gates, load_registry())
    return cmp.decide(gates, hard, pipeline, _judge_regression(gates), baseline=baseline)


def test_equal_aggregates_with_one_unit_regressed_is_red() -> None:
    baseline, candidate = _pair("cancel_out")
    assert baseline is not None
    assert baseline["metrics"] == candidate["metrics"], "the aggregates tie on purpose"
    pipeline = cmp.compare_pipeline(baseline, candidate, cmp.load_gates(), load_registry())
    assert pipeline["decision"] == cmp.RED
    assert len(pipeline["regressions"]) == 1 and len(pipeline["improvements"]) == 1
    assert pipeline["regressions"][0]["baseline"] == "pass"
    assert _decide(baseline, candidate)["decision"] == cmp.RED


def test_a_fix_with_nothing_lost_is_green() -> None:
    baseline, candidate = _pair("improvement")
    decision = _decide(baseline, candidate)
    assert decision["decision"] == cmp.GREEN and decision["exit_code"] == 0


def test_a_failed_hard_stop_is_red_without_any_baseline() -> None:
    _none, candidate = _pair("bad_report")
    hard = cmp.check_hard_stops(candidate, cmp.load_gates())
    assert hard["decision"] == cmp.RED and "FM-PRO-02" in hard["reasons"][0]
    assert _decide(None, candidate)["decision"] == cmp.RED


def test_no_baseline_is_amber_and_never_green() -> None:
    _baseline, candidate = _pair("improvement")
    decision = _decide(None, candidate)
    assert decision["decision"] == cmp.AMBER
    assert decision["exit_code"] != 0


def test_a_baseline_from_other_cases_is_not_compared_as_if_it_matched() -> None:
    baseline, candidate = _pair("improvement")
    assert baseline is not None
    shrunk = copy.deepcopy(candidate)
    dropped = shrunk["verdicts"].pop()
    pipeline = cmp.compare_pipeline(baseline, shrunk, cmp.load_gates(), load_registry())
    assert dropped["unit_key"] in str(pipeline["only_in_baseline"])
    assert pipeline["decision"] != cmp.GREEN


def test_a_regressed_unit_below_the_blocking_severities_is_amber_when_the_average_ties() -> None:
    gates, registry = cmp.load_gates(), load_registry()
    normal = next(
        mode.id
        for mode in registry.modes
        if mode.severity not in gates["pipeline_regression"]["block_on_regressed_severity"]
    )

    def verdict(unit: str, value: str) -> dict[str, str]:
        return {
            "unit_key": unit,
            "failure_mode": normal,
            "verdict": value,
            "reason": "",
            "case_severity": "normal",
        }

    baseline, _candidate = _pair("improvement")
    base = {**baseline, "verdicts": [verdict("request:x1", "pass"), verdict("request:x2", "fail")]}
    cand = {**baseline, "verdicts": [verdict("request:x1", "fail"), verdict("request:x2", "pass")]}
    same = cmp.compare_pipeline(base, base, gates, registry)
    assert same["decision"] == cmp.GREEN
    swapped = cmp.compare_pipeline(base, cand, gates, registry)
    assert len(swapped["regressions"]) == 1 and len(swapped["improvements"]) == 1
    assert swapped["decision"] == cmp.AMBER


def test_a_missing_required_result_is_red() -> None:
    _baseline, candidate = _pair("improvement")
    candidate["missing_required_results"] = 1
    assert cmp.check_hard_stops(candidate, cmp.load_gates())["decision"] == cmp.RED


def test_the_current_judge_agrees_with_the_hand_labels_and_the_old_one_does_not() -> None:
    gates = cmp.load_gates()
    current = _judge_regression(gates)
    assert current["decision"] == cmp.GREEN
    floor = gates["judge"]["deterministic"]["min_tnr"]
    misses = len(current["disagreements"])
    for earlier in ("numbers-v2", "numbers-v1"):  # each earlier version misses more
        old = _judge_regression(gates, earlier)
        assert old["decision"] == cmp.RED, earlier
        assert old["overall"]["tnr"]["value"] < floor
        assert len(old["disagreements"]) > misses
        misses = len(old["disagreements"])


def test_judge_labels_are_from_the_author_and_cover_both_classes() -> None:
    labels = [
        json.loads(line)
        for line in Path("evals/judge_fixture/labels.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
    ]
    assert {lab["source"] for lab in labels} == {"author"}
    for mode in ("FM-EXP-01", "FM-EXP-02"):
        seen = {lab["label"] for lab in labels if lab["failure_mode"] == mode}
        assert seen == {"pass", "fail"}


@pytest.mark.parametrize("order", [("GREEN", "AMBER", "RED"), ("RED", "GREEN"), ("AMBER", "GREEN")])
def test_the_worst_part_decides(order: tuple[str, ...]) -> None:
    expected = "RED" if "RED" in order else "AMBER"
    assert cmp.worst(*order) == expected
