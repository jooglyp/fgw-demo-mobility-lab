"""The batch path: ingest, features, train, evaluate, decide, wait for a person, promote.

A pipeline run is a row in the store with one saved output per finished step.
A worker that restarts reads the row and continues with the first step that has
no output. Steps write through keys that are their own content (a data hash, an
artifact version), so running a step twice stores nothing twice.

Nothing is served until a person approves. The approval is a record bound to
one run and one artifact version. The executor checks the record, repeats the
decision from the stored benchmark, and promotes exactly once. An approval
cannot turn a failed check into a pass: if the benchmark says "keep the
baseline", the only artifact that can be approved is the baseline.
"""

from __future__ import annotations

import hashlib
import json
from datetime import timedelta
from typing import Any

from . import benchmark
from .data import parse_demand
from .domain import Decision, PipelineRequest, Principal
from .errors import AccessDenied, ExecutionRefused, InvalidRequest
from .features import FEATURES_VERSION, build_lags
from .forecast import canonical, fit_poisson, naive_artifact, version_of
from .lab import Lab, code_version
from .store import new_id
from .telemetry import current_traceparent, set_attrs, span, trace_id_of

STEPS = ("ingest", "features", "train", "evaluate", "gate")
PIPELINE_VERSION = "pipeline/1"


def start(lab: Lab, request: PipelineRequest, principal: Principal) -> str:
    if "operator" not in principal.roles:
        raise AccessDenied(code="OPERATOR_ROLE_REQUIRED")
    with span("pipeline.submit") as current:
        traceparent = current_traceparent()
        run_id = lab.store.create_run(
            "pipeline",
            principal.principal_id,
            lab.clock.now(),
            traceparent=traceparent,
            trace_id=trace_id_of(traceparent),
            state={"request": request.model_dump(), "steps": {}, "pipeline": PIPELINE_VERSION},
        )
        set_attrs(current, **{"run.id": run_id})
        lab.store.audit(
            "pipeline.submitted",
            actor=principal.principal_id,
            now=lab.clock.now(),
            run_id=run_id,
            trace_id=trace_id_of(traceparent),
            detail={"candidate": request.candidate},
        )
        lab.store.enqueue(run_id, "advance", {}, lab.clock.now())
    return run_id


# -- steps ------------------------------------------------------------------------------------
def _ingest(lab: Lab, _state: dict[str, Any]) -> dict[str, Any]:
    text = (lab.settings.source_dir / "fixtures" / "demand_history.csv").read_text(encoding="utf-8")
    table = parse_demand(text, lab.network.route_ids)  # every defect is an InvalidRequest
    stored = lab.store.ingest(table, lab.clock.now())
    return {
        "dataset_sha": table.sha256,
        "weeks": table.weeks,
        "rows": int(table.values.size),
        "newly_stored": stored,
    }


def _features(lab: Lab, state: dict[str, Any]) -> dict[str, Any]:
    demand = lab.demand(state["steps"]["ingest"]["dataset_sha"])
    lags = build_lags(demand, lab.network, demand.weeks)
    digest = hashlib.sha256(lags.mean4.tobytes() + lags.last.tobytes()).hexdigest()
    return {
        "features_version": FEATURES_VERSION,
        "origin_week": demand.weeks,
        "origin_date": (demand.day(demand.days - 1) + timedelta(days=1)).isoformat(),
        "source_days": lags.source_days,
        "lags_sha256": digest,
    }


def _train(lab: Lab, state: dict[str, Any], run_id: str) -> dict[str, Any]:
    demand = lab.demand(state["steps"]["ingest"]["dataset_sha"])
    baseline = naive_artifact(demand, lab.network, demand.weeks)
    now = lab.clock.now()
    lab.store.put_artifact("fit:" + baseline["model_version"], "fit", baseline, now, run_id)
    if state["request"]["candidate"] == "baseline":
        # A fallback run fits nothing. The baseline needs no training.
        return {
            "candidate_fit": baseline["model_version"],
            "baseline_fit": baseline["model_version"],
            "training_rows": 0,
            "dispersion": None,
        }
    fitted = fit_poisson(demand, lab.network, demand.weeks, state["request"]["candidate"])
    lab.store.put_artifact("fit:" + fitted["model_version"], "fit", fitted, now, run_id)
    return {
        "candidate_fit": fitted["model_version"],
        "baseline_fit": baseline["model_version"],
        "training_rows": fitted["training_rows"],
        "dispersion": fitted["dispersion"],
    }


def _evaluate(lab: Lab, state: dict[str, Any], run_id: str) -> dict[str, Any]:
    demand = lab.demand(state["steps"]["ingest"]["dataset_sha"])
    candidate = state["request"]["candidate"]
    report = benchmark.run_folds(
        demand, lab.network, () if candidate == "baseline" else (candidate,)
    )
    report["dataset_sha"] = demand.sha256
    report["features_version"] = FEATURES_VERSION
    benchmark_id = "bench-" + hashlib.sha256(canonical(report).encode()).hexdigest()[:12]
    lab.store.put_artifact(benchmark_id, "benchmark", report, lab.clock.now(), run_id)
    pooled = {name: m["pooled"]["overall"] for name, m in report["models"].items()}
    return {
        "benchmark_id": benchmark_id,
        "baseline_wape": pooled["baseline"]["wape"],
        "candidate_wape": pooled[candidate]["wape"],
    }


def proposed_artifact(lab: Lab, state: dict[str, Any], decision: dict[str, Any]) -> dict[str, Any]:
    """The artifact the decision puts forward: the winner's fit with its interval factors."""
    train = state["steps"]["train"]
    fit_id = train["candidate_fit"] if decision["winner"] != "baseline" else train["baseline_fit"]
    artifact = dict(lab.store.get_artifact("fit:" + fit_id))
    artifact["intervals"] = {
        "nominal": benchmark.NOMINAL_COVERAGE,
        "factors": decision["interval_factors"],
        "benchmark_id": state["steps"]["evaluate"]["benchmark_id"],
    }
    artifact["model_version"] = version_of(artifact)
    return artifact


def _gate(lab: Lab, state: dict[str, Any], run_id: str) -> dict[str, Any]:
    report = lab.store.get_artifact(state["steps"]["evaluate"]["benchmark_id"])
    decision = benchmark.decide(report, state["request"]["candidate"])
    artifact = proposed_artifact(lab, state, decision)
    champion = lab.store.champion()
    current = lab.store.get_artifact(champion["version"]) if champion else None
    # There is nothing to put in front of a reviewer when the model in service already is the
    # proposed one, or when the candidate lost and the model in service was built on this data.
    nothing_to_do = None
    if current is not None and current["model_version"] == artifact["model_version"]:
        nothing_to_do = "PROPOSED_MODEL_ALREADY_PROMOTED"
    elif (
        current is not None
        and decision["winner"] == "baseline"
        and state["request"]["candidate"] != "baseline"
        and current["data_sha256"] == artifact["data_sha256"]
    ):
        nothing_to_do = "CANDIDATE_LOST_CURRENT_MODEL_KEPT"
    if nothing_to_do is None:
        lab.store.put_artifact(
            artifact["model_version"], "model", artifact, lab.clock.now(), run_id
        )
    return {
        "decision": decision["decision"],
        "reasons": decision["reasons"],
        "rules": decision["rules"],
        "interval_levels_offered": decision["interval_levels_offered"],
        "artifact_version": None if nothing_to_do else artifact["model_version"],
        "artifact_kind": artifact["kind"],
        "previous_champion": champion["version"] if champion else None,
        "no_proposal": nothing_to_do,
    }


def advance(lab: Lab, run_id: str) -> str:
    """Run every step that has no saved output yet, then wait for a person. Returns the status."""
    run = lab.store.get_run(run_id)
    if run["status"] not in ("queued", "running"):
        return run["status"]
    state = run["state"]
    trace_id = run["trace_id"]
    lab.store.update_run(run_id, lab.clock.now(), status="running")
    for name in STEPS:
        if name in state["steps"]:
            continue  # finished before a restart
        with span(f"pipeline.{name}", traceparent=run["traceparent"], **{"run.id": run_id}):
            if name == "ingest":
                output = _ingest(lab, state)
            elif name == "features":
                output = _features(lab, state)
            elif name == "train":
                output = _train(lab, state, run_id)
            elif name == "evaluate":
                output = _evaluate(lab, state, run_id)
            else:
                output = _gate(lab, state, run_id)
        lab.fault_hook(f"before-save:{name}")
        state["steps"][name] = output
        lab.store.update_run(run_id, lab.clock.now(), state=state)
        lab.store.audit(
            f"pipeline.{name}",
            actor="pipeline",
            now=lab.clock.now(),
            run_id=run_id,
            trace_id=trace_id,
            detail={k: v for k, v in output.items() if k != "reasons"},
        )
        lab.fault_hook(f"after:{name}")
    record = experiment_record(lab, run_id, state)
    write_experiment(lab, run_id, record)
    if state["steps"]["gate"]["no_proposal"]:
        lab.store.update_run(
            run_id,
            lab.clock.now(),
            status="no_change",
            outcome={**record, "reason": state["steps"]["gate"]["no_proposal"]},
        )
        return "no_change"
    lab.store.update_run(run_id, lab.clock.now(), status="awaiting_approval", outcome=record)
    lab.store.audit(
        "promotion.proposed",
        actor="pipeline",
        now=lab.clock.now(),
        run_id=run_id,
        trace_id=trace_id,
        detail={
            "artifact_version": state["steps"]["gate"]["artifact_version"],
            "decision": state["steps"]["gate"]["decision"],
        },
    )
    return "awaiting_approval"


def experiment_record(lab: Lab, run_id: str, state: dict[str, Any]) -> dict[str, Any]:
    """One document that ties the data, the features, the artifact, the code and the decision together."""
    steps = state["steps"]
    return {
        "run_id": run_id,
        "pipeline": state["pipeline"],
        "code_version": code_version(lab.settings.source_dir),
        "data": {
            "dataset_sha256": steps["ingest"]["dataset_sha"],
            "weeks": steps["ingest"]["weeks"],
            "network_sha256": lab.network.sha256,
            "generator": lab.network.version,
            "seed": lab.network.seed,
        },
        "features": steps["features"],
        "candidate": {"feature_set": state["request"]["candidate"], **steps["train"]},
        "benchmark": steps["evaluate"],
        "decision": steps["gate"],
    }


def write_experiment(lab: Lab, run_id: str, record: dict[str, Any]) -> None:
    """Keep a copy of the record as a file. The store holds the authoritative one."""
    try:
        lab.settings.experiment_dir.mkdir(parents=True, exist_ok=True)
        (lab.settings.experiment_dir / f"{run_id}.json").write_text(
            json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
    except OSError:
        pass  # a read-only file system; the record is still in the store


# -- the decision of a person -------------------------------------------------------------------
def decide(lab: Lab, run_id: str, principal: Principal, decision: Decision) -> str:
    """Record a reviewer's decision on the artifact a run proposes. Returns the approval id."""
    if "approver" not in principal.roles:
        raise AccessDenied(code="APPROVER_ROLE_REQUIRED")
    run = lab.store.get_run(run_id)
    if run["kind"] != "pipeline":
        raise InvalidRequest(code="NOT_A_PIPELINE_RUN")
    if run["requested_by"] == principal.principal_id:
        raise AccessDenied(code="SELF_APPROVAL_NOT_ALLOWED")
    if run["status"] != "awaiting_approval":
        raise InvalidRequest(code="RUN_NOT_AWAITING_APPROVAL")
    proposed = run["state"]["steps"]["gate"]["artifact_version"]
    if decision.artifact_version != proposed:
        raise InvalidRequest(code="ARTIFACT_NOT_THE_PROPOSED_ONE")
    now = lab.clock.now()
    approval_id = new_id("appr")
    with span(
        "approval.decide",
        traceparent=run["traceparent"],
        **{"run.id": run_id, "decision.action": decision.action},
    ):
        # A rejection ends the run only while it is still waiting. If an approval of the same
        # run was carried out a moment ago, the rejection comes too late and is refused.
        if decision.action == "reject" and not lab.store.update_run(
            run_id,
            now,
            status="rejected",
            outcome={**run["outcome"], "reason": "REJECTED_BY_REVIEWER"},
            expect_status="awaiting_approval",
        ):
            raise InvalidRequest(code="RUN_NOT_AWAITING_APPROVAL")
        lab.store.save_approval(
            {
                "approval_id": approval_id,
                "run_id": run_id,
                "artifact_version": proposed,
                "reviewer": principal.principal_id,
                "action": decision.action,
                "state": "active",
                "expires_at": (
                    now + timedelta(seconds=lab.settings.approval_ttl_seconds)
                ).isoformat(),
                "created_at": now.isoformat(),
            }
        )
        lab.store.audit(
            "decision.recorded",
            actor=principal.principal_id,
            now=now,
            run_id=run_id,
            trace_id=run["trace_id"],
            detail={
                "action": decision.action,
                "approval_id": approval_id,
                "artifact_version": proposed,
            },
        )
        if decision.action == "approve":
            lab.store.enqueue(run_id, "promote", {"approval_id": approval_id}, now)
    return approval_id


def promote(lab: Lab, approval_id: str, expected_run_id: str | None = None) -> dict[str, Any]:
    """Carry out an approved promotion. Every check is repeated here, at the moment of the write."""
    from datetime import datetime

    approval = lab.store.get_approval(approval_id)
    run = lab.store.get_run(approval["run_id"])
    now = lab.clock.now()
    trace_id = run["trace_id"]

    def refuse(code: str) -> ExecutionRefused:
        lab.store.audit(
            "promotion.refused",
            actor="executor",
            now=now,
            run_id=run["run_id"],
            trace_id=trace_id,
            detail={"code": code, "approval_id": approval_id},
        )
        return ExecutionRefused(code=code)

    with span("executor.promote", traceparent=run["traceparent"], **{"run.id": run["run_id"]}):
        if expected_run_id is not None and approval["run_id"] != expected_run_id:
            raise refuse("APPROVAL_FOR_ANOTHER_RUN")
        if approval["action"] != "approve":
            raise refuse("NOT_AN_APPROVAL")
        gate = run["state"]["steps"].get("gate")
        if gate is None or gate["artifact_version"] is None:
            raise refuse("PREREQUISITE_FAILED")
        effect_key = f"{run['run_id']}:{gate['artifact_version']}"
        prior = lab.store.get_promotion(effect_key)
        # A replay of the approval that was carried out reports the first result. Any other
        # approval goes through every check below.
        if prior is not None and prior["approval_id"] == approval_id:
            lab.store.audit(
                "promotion.duplicate",
                actor="executor",
                now=now,
                run_id=run["run_id"],
                trace_id=trace_id,
                detail={"effect_key": effect_key, "approval_id": approval_id},
            )
            return {**prior, "duplicate": True}
        if approval["state"] != "active":
            raise refuse(f"APPROVAL_{approval['state'].upper()}")
        if now >= datetime.fromisoformat(approval["expires_at"]):
            raise refuse("APPROVAL_EXPIRED")
        if run["status"] != "awaiting_approval":
            raise refuse("RUN_NOT_AWAITING_APPROVAL")
        if approval["artifact_version"] != gate["artifact_version"]:
            raise refuse("ARTIFACT_MISMATCH")
        if approval["reviewer"] == run["requested_by"]:
            raise refuse("SELF_APPROVAL_NOT_ALLOWED")
        # The decision is derived again from the stored benchmark. An approval of an artifact
        # that the benchmark does not put forward is refused.
        try:
            report = lab.store.get_artifact(run["state"]["steps"]["evaluate"]["benchmark_id"])
            again = benchmark.decide(report, run["state"]["request"]["candidate"])
            artifact = proposed_artifact(lab, run["state"], again)
            stored = lab.store.get_artifact(gate["artifact_version"])
        except (InvalidRequest, KeyError):
            raise refuse("PREREQUISITE_FAILED") from None
        if artifact["model_version"] != gate["artifact_version"] or stored != artifact:
            raise refuse("PREREQUISITE_FAILED")
        latest = lab.store.latest_dataset()
        if latest is None or latest["dataset_sha"] != artifact["data_sha256"]:
            raise refuse("DATA_CHANGED")
        try:
            effect = lab.store.promote(
                effect_key=effect_key,
                run_id=run["run_id"],
                approval_id=approval_id,
                artifact_version=gate["artifact_version"],
                expected_previous=gate["previous_champion"],
                now=now,
            )
        except ExecutionRefused as exc:
            raise refuse(exc.code) from None
        lab.fault_hook("after:promotion")
        lab.store.audit(
            "promotion.duplicate" if effect["duplicate"] else "promotion.applied",
            actor="executor",
            now=now,
            run_id=run["run_id"],
            trace_id=trace_id,
            detail={
                "effect_key": effect_key,
                "approval_id": approval_id,
                "artifact_version": gate["artifact_version"],
                "previous_version": effect["previous_version"],
            },
        )
        return effect


def finish_promotion(lab: Lab, run_id: str, approval_id: str) -> str:
    """The worker's side of a promotion job: promote, then record how the run ended."""
    run = lab.store.get_run(run_id)
    # The store marks the run promoted in the transaction that records the promotion. A run
    # that is promoted but has no promotion in its outcome was interrupted right after that
    # write; the replay below finds the recorded promotion and completes the outcome.
    if run["status"] in ("refused", "rejected") or "promotion" in run["outcome"]:
        return run["status"]
    try:
        effect = promote(lab, approval_id, expected_run_id=run_id)
    except ExecutionRefused as exc:
        # Only a run that is still waiting ends as refused. One that was promoted or rejected
        # in the meantime keeps that ending.
        refused = lab.store.update_run(
            run_id,
            lab.clock.now(),
            status="refused",
            outcome={**run["outcome"], "reason": exc.code},
            expect_status="awaiting_approval",
        )
        return "refused" if refused else lab.store.get_run(run_id)["status"]
    outcome = {
        **run["outcome"],
        "promotion": {
            "artifact_version": effect["artifact_version"],
            "previous_version": effect["previous_version"],
            "approval_id": effect["approval_id"],
            "promoted_at": effect["promoted_at"],
        },
    }
    lab.store.update_run(run_id, lab.clock.now(), status="promoted", outcome=outcome)
    write_experiment(lab, run_id, outcome)
    return "promoted"
