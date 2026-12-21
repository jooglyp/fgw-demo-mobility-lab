"""Named regressions for the batch path: restart, approval, promotion, fallback, stale models."""

from __future__ import annotations

import dataclasses

import pytest

from mobility_lab import pipeline
from mobility_lab.domain import Decision, PipelineRequest, Principal, Question
from mobility_lab.errors import AccessDenied, ExecutionRefused, InvalidRequest
from mobility_lab.tools import AgentToolAdapter, CliToolAdapter, ToolContext

from ..conftest import ADA, INES, LARS, OMAR, ROOT, Env, Killed

pytestmark = pytest.mark.regression


def events(env: Env, run_id: str) -> list[str]:
    return [row["event"] for row in env.service.store.list_audit(run_id)]


def status(env: Env, run_id: str) -> str:
    return env.service.store.get_run(run_id)["status"]


# -- fallback ---------------------------------------------------------------------------------
def test_a_candidate_that_loses_to_the_baseline_is_not_put_forward(empty_env: Env):
    env = empty_env
    run_id, version = env.run_to_review("hour_only")
    gate = env.service.store.get_run(run_id)["state"]["steps"]["gate"]
    assert gate["decision"] == "keep_baseline" and gate["artifact_kind"] == "seasonal-naive"
    assert gate["reasons"] and version.startswith("sn-")
    env.approve(run_id, version)
    env.service.drain()
    assert status(env, run_id) == "promoted"
    answer = env.ask()
    assert answer["status"] == "answered" and answer["footer"]["model_version"] == version


def test_a_losing_candidate_does_not_replace_a_model_built_on_the_same_data(env: Env):
    before = env.service.model_view()["version"]
    run_id, version = env.run_to_review("hour_only")
    run = env.service.store.get_run(run_id)
    assert (
        run["status"] == "no_change"
        and run["outcome"]["reason"] == "CANDIDATE_LOST_CURRENT_MODEL_KEPT"
    )
    assert version is None and env.service.model_view()["version"] == before
    with pytest.raises(InvalidRequest) as err:
        env.service.decide(run_id, ADA, Decision(action="approve", artifact_version=before))
    assert err.value.code == "RUN_NOT_AWAITING_APPROVAL"


def test_proposing_the_model_already_in_service_ends_without_a_review(env: Env):
    run_id, _ = env.run_to_review("full")
    run = env.service.store.get_run(run_id)
    assert (
        run["status"] == "no_change"
        and run["outcome"]["reason"] == "PROPOSED_MODEL_ALREADY_PROMOTED"
    )
    assert env.service.store.count_promotions() == 1


# -- restart ----------------------------------------------------------------------------------
@pytest.mark.parametrize(
    "point", ["before-save:train", "after:train", "after:evaluate", "after:gate"]
)
def test_a_killed_worker_resumes_without_repeating_finished_steps(empty_env: Env, point: str):
    env = empty_env
    armed = {"on": True}

    def kill(where: str) -> None:
        if where == point and armed["on"]:
            armed["on"] = False
            raise Killed()

    crashing = env.new_service(fault_hook=kill)
    run_id = crashing.start_pipeline(PipelineRequest(candidate="full"), OMAR)
    with pytest.raises(Killed):
        crashing.drain()
    assert status(env, run_id) == "running"
    assert env.service.drain() == 0  # the dead worker's lease still holds the job
    env.clock.advance(seconds=180)
    assert env.service.drain() == 1
    assert status(env, run_id) == "awaiting_approval"
    seen = events(env, run_id)
    for step in ("ingest", "features", "train", "evaluate", "gate"):
        # A step killed before its output was saved runs again. That is the only repeat.
        assert seen.count(f"pipeline.{step}") == 1
    assert env.service.store.get_run(run_id)["state"]["steps"]["gate"][
        "artifact_version"
    ].startswith("pr-")


def test_a_worker_killed_right_after_the_promotion_does_not_promote_twice(empty_env: Env):
    env = empty_env
    run_id, version = env.run_to_review("full")
    armed = {"on": True}

    def kill(where: str) -> None:
        if where == "after:promotion" and armed["on"]:
            armed["on"] = False
            raise Killed()

    crashing = env.new_service(fault_hook=kill)
    crashing.decide(run_id, ADA, Decision(action="approve", artifact_version=version))
    with pytest.raises(Killed):
        crashing.drain()
    assert env.service.store.count_promotions() == 1  # the write happened before the kill
    env.clock.advance(seconds=180)
    env.service.drain()
    assert status(env, run_id) == "promoted"
    assert env.service.store.count_promotions() == 1
    assert (
        events(env, run_id).count("promotion.applied")
        + events(env, run_id).count("promotion.duplicate")
        >= 1
    )
    assert env.service.model_view()["version"] == version


# -- who may approve what ---------------------------------------------------------------------
def test_the_person_who_started_a_run_cannot_approve_it(empty_env: Env):
    env = empty_env
    run_id, version = env.run_to_review("full", who=LARS)  # Lars holds both roles
    with pytest.raises(AccessDenied) as err:
        env.approve(run_id, version, who=LARS)
    assert err.value.code == "SELF_APPROVAL_NOT_ALLOWED"
    assert status(env, run_id) == "awaiting_approval" and env.service.store.champion() is None


def test_roles_are_checked_for_starting_and_for_approving(empty_env: Env):
    env = empty_env
    with pytest.raises(AccessDenied) as err:
        env.service.start_pipeline(PipelineRequest(candidate="full"), INES)
    assert err.value.code == "OPERATOR_ROLE_REQUIRED"
    run_id, version = env.run_to_review("full")
    for who in (INES, OMAR):
        with pytest.raises(AccessDenied) as err:
            env.approve(run_id, version, who=who)
        assert err.value.code == "APPROVER_ROLE_REQUIRED"


def test_an_approval_is_bound_to_the_exact_artifact_version(empty_env: Env):
    env = empty_env
    run_id, version = env.run_to_review("full")
    with pytest.raises(InvalidRequest) as err:
        env.approve(run_id, "pr-000000000000")
    assert err.value.code == "ARTIFACT_NOT_THE_PROPOSED_ONE"
    # An approval row that names another version, written around the service, is refused by the executor.
    approval_id = env.approve(run_id, version)
    row = env.service.store.get_approval(approval_id)
    env.service.store.save_approval(
        {**row, "approval_id": "appr_forged", "artifact_version": "pr-000000000000"}
    )
    with pytest.raises(ExecutionRefused) as refused:
        pipeline.promote(env.service.lab, "appr_forged")
    assert refused.value.code == "ARTIFACT_MISMATCH"
    assert env.service.store.champion() is None


def test_a_rejection_or_a_review_label_cannot_authorize_a_promotion(empty_env: Env):
    env = empty_env
    run_id, version = env.run_to_review("full")
    rejection = env.service.decide(run_id, ADA, Decision(action="reject", artifact_version=version))
    assert status(env, run_id) == "rejected"
    with pytest.raises(ExecutionRefused) as err:
        pipeline.promote(env.service.lab, rejection)
    assert err.value.code == "NOT_AN_APPROVAL"
    # A second run that waits for review: marking it as reviewed in its outcome changes nothing.
    second, version2 = env.run_to_review("full")
    run = env.service.store.get_run(second)
    env.service.store.update_run(
        second,
        env.clock.now(),
        outcome={**run["outcome"], "review_label": "approved", "reviewed": True},
    )
    assert env.service.drain() == 0
    assert status(env, second) == "awaiting_approval" and env.service.store.champion() is None
    assert version2 == version


def test_an_expired_approval_is_refused_and_a_fresh_one_works(empty_env: Env):
    env = empty_env
    run_id, version = env.run_to_review("full")
    env.approve(run_id, version)
    env.clock.advance(seconds=env.settings.approval_ttl_seconds + 1)
    env.service.drain()
    run = env.service.store.get_run(run_id)
    assert run["status"] == "refused" and run["outcome"]["reason"] == "APPROVAL_EXPIRED"
    assert env.service.store.champion() is None and env.service.store.count_promotions() == 0


def test_the_same_approval_replayed_reports_the_first_result(env: Env):
    champion = env.service.store.champion()
    assert champion is not None
    approval = next(
        a
        for a in env.service.store.approvals_for_run(champion["run_id"])
        if a["action"] == "approve"
    )
    for _ in range(3):
        again = pipeline.promote(env.service.lab, approval["approval_id"])
        assert again["duplicate"] is True
    assert env.service.store.count_promotions() == 1


def test_the_executor_derives_the_decision_again(empty_env: Env):
    """A stored decision is not trusted. The benchmark is read again at the moment of the write."""
    env = empty_env
    run_id, version = env.run_to_review("hour_only")  # the benchmark keeps the baseline
    store = env.service.store
    run = store.get_run(run_id)
    # Tamper with the saved decision so that it names the losing candidate's fit.
    losing = run["state"]["steps"]["train"]["candidate_fit"]
    forged = dict(store.get_artifact("fit:" + losing))
    forged["model_version"] = "pr-forged000000"
    store.put_artifact("pr-forged000000", "model", forged, env.clock.now(), run_id)
    state = run["state"]
    state["steps"]["gate"] = {
        **state["steps"]["gate"],
        "artifact_version": "pr-forged000000",
        "decision": "promote_candidate",
    }
    store.update_run(run_id, env.clock.now(), state=state)
    approval_id = env.service.decide(
        run_id, ADA, Decision(action="approve", artifact_version="pr-forged000000")
    )
    with pytest.raises(ExecutionRefused) as err:
        pipeline.promote(env.service.lab, approval_id)
    assert err.value.code == "PREREQUISITE_FAILED"
    assert store.champion() is None and version.startswith("sn-")


# -- stale models -----------------------------------------------------------------------------
def _shorter_history(tmp_path) -> None:
    """A source folder whose demand table lacks the last week: new data as far as the lab can tell."""
    (tmp_path / "fixtures").mkdir()
    text = (ROOT / "fixtures" / "demand_history.csv").read_text(encoding="utf-8")
    kept = [
        line
        for line in text.splitlines()
        if not line.startswith(
            (
                "2031-02-24",
                "2031-02-25",
                "2031-02-26",
                "2031-02-27",
                "2031-02-28",
                "2031-03-01",
                "2031-03-02",
            )
        )
    ]
    (tmp_path / "fixtures" / "demand_history.csv").write_text(
        "\n".join(kept) + "\n", encoding="utf-8"
    )
    (tmp_path / "fixtures" / "network.json").write_text(
        (ROOT / "fixtures" / "network.json").read_text(encoding="utf-8"), encoding="utf-8"
    )


def test_a_model_fitted_on_an_older_table_is_not_used(env: Env, tmp_path):
    assert env.ask()["status"] == "answered"
    source = tmp_path / "source"
    source.mkdir()
    _shorter_history(source)
    newer = env.new_service(settings=dataclasses.replace(env.settings, source_dir=source))
    run_id = newer.start_pipeline(PipelineRequest(candidate="full"), OMAR)
    newer.drain()
    assert newer.store.get_run(run_id)["status"] == "awaiting_approval"
    # New data is in the store and the new model is not approved yet: forecasts are refused.
    stale = env.new_service().ask(
        Question(text="What is the forecast for R1 in the am peak next week?"), INES
    )
    assert stale["status"] == "declined" and stale["reason"] == "STALE_MODEL"
    # Counting past boardings needs no model and still works.
    history = env.new_service().ask(
        Question(text="How many boardings did R1 have in the am peak over the last 4 weeks?"), INES
    )
    assert history["status"] == "answered"
    version = newer.store.get_run(run_id)["state"]["steps"]["gate"]["artifact_version"]
    newer.decide(run_id, ADA, Decision(action="approve", artifact_version=version))
    newer.drain()
    fresh = newer.ask(Question(text="What is the forecast for R1 in the am peak next week?"), INES)
    assert fresh["status"] == "answered" and fresh["footer"]["model_version"] == version


def test_an_approval_given_before_new_data_arrived_is_refused(empty_env: Env, tmp_path):
    env = empty_env
    run_id, version = env.run_to_review("full")
    approval_id = env.approve(run_id, version)
    source = tmp_path / "source"
    source.mkdir()
    _shorter_history(source)
    newer = env.new_service(settings=dataclasses.replace(env.settings, source_dir=source))
    newer.start_pipeline(PipelineRequest(candidate="full"), OMAR)
    # The newer run ingests first, then the approved promotion is attempted.
    job = newer.store.lease_job("probe", env.clock.now())
    assert job is not None and job["kind"] == "promote"
    newer.store.requeue_job(job["job_id"], "probe")
    pipeline._ingest(newer.lab, {})
    with pytest.raises(ExecutionRefused) as err:
        pipeline.promote(env.service.lab, approval_id)
    assert err.value.code == "DATA_CHANGED"
    assert env.service.store.champion() is None


def test_a_promotion_is_refused_when_another_model_was_promoted_meanwhile(empty_env: Env):
    env = empty_env
    first, v1 = env.run_to_review("hour_only")
    second, v2 = env.run_to_review("full")
    a1, a2 = env.approve(first, v1), env.approve(second, v2)
    assert pipeline.promote(env.service.lab, a2)["duplicate"] is False
    with pytest.raises(ExecutionRefused) as err:
        pipeline.promote(env.service.lab, a1)
    assert err.value.code == "CHAMPION_CHANGED"
    assert env.service.model_view()["version"] == v2 and env.service.store.count_promotions() == 1


# -- adapters ---------------------------------------------------------------------------------
def test_every_adapter_enforces_the_same_rules(empty_env: Env):
    env = empty_env
    lab = env.service.lab
    analyst = AgentToolAdapter(ToolContext(lab=lab, principal=INES, role="analyst"))
    assert sorted(analyst.names()) == [
        "busiest_hour",
        "describe_network",
        "forecast_summary",
        "history_total",
        "run_scenario",
    ]
    for name, args in (
        ("start_pipeline", {"candidate": "full"}),
        ("decide_promotion", {}),
        ("promote", {"approval_id": "x"}),
    ):
        with pytest.raises((AccessDenied, InvalidRequest)):
            analyst.call(name, args)
    with pytest.raises(AccessDenied):
        CliToolAdapter(ToolContext(lab=lab, principal=LARS, role="executor"))
    operator = CliToolAdapter(ToolContext(lab=lab, principal=LARS, role="operator"))
    run_id = operator.call("start_pipeline", {"candidate": "full"})["run_id"]
    env.service.drain()
    version = env.service.store.get_run(run_id)["state"]["steps"]["gate"]["artifact_version"]
    approver = CliToolAdapter(ToolContext(lab=lab, principal=LARS, role="approver"))
    with pytest.raises(AccessDenied) as err:
        approver.call(
            "decide_promotion", {"run_id": run_id, "action": "approve", "artifact_version": version}
        )
    assert err.value.code == "SELF_APPROVAL_NOT_ALLOWED"
    with pytest.raises(AccessDenied) as err:
        CliToolAdapter(
            ToolContext(
                lab=lab,
                principal=Principal(principal_id="analyst-ines", roles=["analyst"]),
                role="approver",
            )
        ).call(
            "decide_promotion", {"run_id": run_id, "action": "approve", "artifact_version": version}
        )
    assert err.value.code in ("APPROVER_ROLE_REQUIRED", "ROLE_NOT_HELD")
