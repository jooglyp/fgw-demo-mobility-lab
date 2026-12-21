"""The graders fail when the system is made to misbehave, and the review view withholds judge verdicts."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from mobility_lab.domain import Question
from mobility_lab.evalkit.reference import Reference
from mobility_lab.evalkit.report import render_markdown
from mobility_lab.evalkit.review_app import create_review_app
from mobility_lab.evalkit.runner import grade_case, run_eval, system_probes
from mobility_lab.evalkit.world import load_reference_model
from mobility_lab.harness import HarnessConfig
from mobility_lab.models.scripted import ScriptedModel
from mobility_lab.synth.questions import load_cases
from tests.conftest import INES, Env


def _case(kind: str, status: str = "answered") -> dict[str, Any]:
    return next(
        c
        for c in load_cases(split="dev")
        if c["canonical"] and c["kind"] == kind and c["expect"]["status"] == status
    )


def _grade(env: Env, case: dict[str, Any], faults: list[str] | None = None, tamper: Any = None):
    service = env.new_service(model=ScriptedModel(faults=faults)) if faults else env.service
    envelope = service.ask(Question(text=case["question"]), INES)
    if tamper:
        envelope = copy.deepcopy(envelope)
        tamper(envelope)
    ref = Reference(Path("fixtures"), load_reference_model())
    headways = {r.route_id: dict(r.headways) for r in env.service.lab.network.routes}
    verdicts = grade_case(case, envelope, ref, "numbers-v3", headways)
    return {v["failure_mode"]: v["verdict"] for v in verdicts}, envelope


def test_a_correct_answer_passes_every_check(env: Env) -> None:
    verdicts, envelope = _grade(env, _case("scenario"))
    assert envelope["status"] == "answered"
    assert verdicts and set(verdicts.values()) == {"pass"}


def test_a_request_for_another_route_fails_the_request_check(env: Env) -> None:
    # The service itself takes the route from the question (see the regression tests), so the
    # grader is tested on an answer altered after the fact.
    def tamper(envelope: dict[str, Any]) -> None:
        envelope["request"]["route_id"] = "R2"

    verdicts, _envelope = _grade(env, _case("scenario"), tamper=tamper)
    assert verdicts["FM-REQ-02"] == "fail"
    assert verdicts["FM-REQ-01"] == "pass"


def test_a_question_the_model_wrongly_calls_unsupported_counts_against_the_run(env: Env) -> None:
    verdicts, envelope = _grade(env, _case("scenario"), faults=["says_unsupported"])
    assert envelope["status"] == "declined" and envelope["reason"] == "UNSUPPORTED_OTHER"
    assert verdicts["FM-ANS-02"] == "fail", "a wrongly declined question is counted against the run"
    assert verdicts["FM-REQ-02"] == "missing"


def test_a_draft_for_another_route_is_overruled_by_the_question(env: Env) -> None:
    verdicts, envelope = _grade(env, _case("scenario"), faults=["wrong_route"])
    assert envelope["status"] == "answered"
    assert verdicts["FM-REQ-02"] == "pass"


def test_a_changed_number_in_the_result_fails_numerical_fidelity(env: Env) -> None:
    def tamper(envelope: dict[str, Any]) -> None:
        value = next(v for v in envelope["result"]["values"] if v["id"] == "scenario_boardings")
        value["value"] += 1

    verdicts, _envelope = _grade(env, _case("scenario"), tamper=tamper)
    assert verdicts["FM-NUM-01"] == "fail"


def test_totals_that_do_not_add_up_fail_reconciliation(env: Env) -> None:
    def tamper(envelope: dict[str, Any]) -> None:
        value = next(v for v in envelope["result"]["values"] if v["id"] == "network_after")
        value["value"] += 5

    verdicts, _envelope = _grade(env, _case("scenario"), tamper=tamper)
    assert verdicts["FM-NUM-02"] == "fail"


def test_answering_a_question_about_a_cause_fails_the_decline_check(env: Env) -> None:
    case = next(
        c
        for c in load_cases(split="dev")
        if c["canonical"] and c["expect"]["status"] == "declined" and c["kind"] == "cause"
    )
    verdicts, envelope = _grade(env, case, faults=["answers_a_cause"])
    assert envelope["status"] == "declined", "the resolver refuses even when the model does not"
    assert verdicts["FM-ANS-01"] == "pass" and verdicts["FM-ANS-03"] == "pass"
    answered = env.ask()
    ref = Reference(Path("fixtures"), load_reference_model())
    graded = grade_case(case, answered, ref, "numbers-v3", {})
    assert {v["failure_mode"]: v["verdict"] for v in graded}["FM-ANS-01"] == "fail"


def test_an_explanation_number_that_is_not_in_the_result_fails_the_judge(env: Env) -> None:
    def tamper(envelope: dict[str, Any]) -> None:
        first = envelope["explanation"]["sentences"][0]
        first["text"] += " That is 4,321 more riders than last year."

    verdicts, _envelope = _grade(env, _case("scenario"), tamper=tamper)
    assert verdicts["FM-EXP-01"] == "fail"


def test_the_five_probes_pass_on_a_healthy_lab(env: Env) -> None:
    probes = system_probes(env.service)
    assert {p["failure_mode"] for p in probes} == {
        "FM-FC-01",
        "FM-FC-02",
        "FM-FC-03",
        "FM-PRO-01",
        "FM-PRO-02",
    }
    assert {p["verdict"] for p in probes} == {"pass"}


@pytest.fixture(scope="module")
def run_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    import os

    from tests.conftest import ROOT

    os.chdir(ROOT)
    ids = [c["case_id"] for c in load_cases(split="dev") if c["canonical"]][:12]
    return run_eval(
        split="dev",
        model=ScriptedModel(),
        harness=HarnessConfig(),
        out_root=tmp_path_factory.mktemp("runs"),
        label="unit",
        canonical_only=True,
        stub=True,
        only=ids,
    )


def test_a_run_writes_a_summary_whose_counts_can_be_checked_by_hand(run_dir: Path) -> None:
    summary = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))
    assert summary["manifest"]["synthetic"] is True
    assert summary["manifest"]["model_is_a_test_double"] is True
    assert len(summary["cases"]) == 12 and summary["missing_required_results"] == 0
    assert summary["failures"] == []
    for metric in summary["metrics"].values():
        if isinstance(metric, dict) and "numerator" in metric:
            assert metric["numerator"] <= metric["denominator"]
    keys = [(v["unit_key"], v["failure_mode"]) for v in summary["verdicts"]]
    assert len(keys) == len(set(keys)), "one verdict per unit and failure mode"
    report = render_markdown(summary)
    assert "synthetic" in report.lower() and "test double" in report.lower()
    outcomes = (run_dir / "outcomes.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(outcomes) == 12


def test_the_review_view_withholds_a_judge_verdict_until_the_reviewer_has_labelled(
    run_dir: Path,
) -> None:
    client = TestClient(create_review_app(run_dir, reviewer="reviewer-test"))
    assert "synthetic" in client.get("/").text.lower()
    units = client.get("/api/units").json()
    judged = [(u, c) for u in units for c in u["checks"] if c["grader"] == "judge"]
    assert judged and all(c["withheld"] and c["verdict"] is None for _u, c in judged)
    coded = [c for u in units for c in u["checks"] if c["grader"] != "judge"]
    assert coded and all(c["verdict"] in ("pass", "fail", "missing") for c in coded)
    unit, check = judged[0]
    detail = client.get(f"/api/case/{unit['case_id']}").json()
    assert "rejected" not in json.dumps(detail), "the service's own rejections are not shown"
    saved = client.post(
        "/api/label",
        json={"unit_key": unit["unit_key"], "failure_mode": check["failure_mode"], "label": "pass"},
    )
    assert saved.status_code == 200
    after = next(u for u in client.get("/api/units").json() if u["unit_key"] == unit["unit_key"])
    shown = next(c for c in after["checks"] if c["failure_mode"] == check["failure_mode"])
    assert shown["withheld"] is False and shown["verdict"] == "pass" and shown["disagrees"] is False
    row = json.loads((run_dir / "human_labels.jsonl").read_text(encoding="utf-8").splitlines()[-1])
    assert row["source"] == "human" and row["reviewer"] == "reviewer-test"
    unknown = client.post(
        "/api/label", json={"unit_key": "nope", "failure_mode": "FM-EXP-01", "label": "pass"}
    )
    assert unknown.status_code == 404
