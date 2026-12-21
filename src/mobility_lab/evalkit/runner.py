"""Run a split of the question cases and grade every unit. Synthetic cases only.

Units and their keys
  question:<case>     how the run ended: blocked, declined, answered or failed
  request:<case>      the typed tool request the question was turned into
  result:<case>       the numbers the tool reported
  explanation:<case>  the sentences that were shown

A unit exists only where it can be graded. A question that was declined has no
request, result or explanation unit. When an answer was expected and none came,
the missing units are recorded as ``missing`` so that the comparison with a
baseline sees them.
"""

from __future__ import annotations

import json
import time
from collections import Counter
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ..domain import Question
from ..harness import HarnessConfig
from ..lab import code_version
from ..models.base import ModelAdapter
from ..synth.questions import SPLIT, load_cases
from ..telemetry import percentile
from .judges import JUDGES, JudgeItem
from .reference import Reference
from .registry import load_registry
from .stats import rate
from .world import ANALYST, load_reference_model, promoted_service

HISTORY_TOOLS = ("history_total", "busiest_hour")
TOLERANCE = 1e-9


def _same(a: Any, b: Any) -> bool:
    if a is None or b is None:
        return a is None and b is None
    return abs(float(a) - float(b)) <= TOLERANCE


def request_parts(
    expected: dict[str, Any], actual: dict[str, Any], headways: dict[str, Any]
) -> dict[str, bool]:
    """Compare a tool request with the expected one, part by part."""
    place = expected["route_id"] == actual.get("route_id") and expected["band"] == actual.get(
        "band"
    )
    if "weeks" in expected:
        parameter = expected["weeks"] == actual.get("weeks")
    elif "headway_minutes" in expected or "headway_factor" in expected:
        # A change may be stated as a new headway or as a factor. For one band the two say
        # the same thing when they lead to the same headway.
        def effective(req: dict[str, Any]) -> float | None:
            current = headways.get(req.get("band") or "")
            if req.get("headway_minutes") is not None:
                return float(req["headway_minutes"])
            if req.get("headway_factor") is not None and current:
                return float(req["headway_factor"]) * float(current)
            return None

        if expected["band"] == "all" or actual.get("band") == "all":
            parameter = all(
                (expected.get(k) is None) == (actual.get(k) is None)
                and (expected.get(k) is None or abs(float(expected[k]) - float(actual[k])) < 1e-3)
                for k in ("headway_minutes", "headway_factor")
            )
        else:
            want, got = effective(expected), effective(actual)
            parameter = want is not None and got is not None and abs(want - got) < 0.01
    else:
        parameter = True
    return {"place": place, "parameter": parameter}


def reference_for(ref: Reference, tool: str, request: dict[str, Any]) -> dict[str, Any]:
    """What the independent calculation gives for a request. Raises LookupError when it refuses."""
    route, band = request["route_id"], request["band"]
    if tool == "run_scenario":
        return ref.scenario(
            route,
            band,
            headway_minutes=request.get("headway_minutes"),
            headway_factor=request.get("headway_factor"),
            week=request.get("week", 1),
        )
    if tool == "forecast_summary":
        return ref.forecast_summary(route, band, request.get("week", 1))
    if tool == "history_total":
        return ref.history_total(route, band, request["weeks"])
    return ref.busiest_hour(route, band, request["weeks"])


def grade_case(
    case: dict[str, Any],
    envelope: dict[str, Any],
    ref: Reference,
    judge_name: str,
    headways: dict[str, Any],
) -> list[dict[str, Any]]:
    """Verdicts for one case. Each has unit_key, unit, failure_mode, verdict, reason."""
    cid, expect, status = case["case_id"], case["expect"], envelope["status"]
    out: list[dict[str, Any]] = []

    def add(unit: str, mode: str, ok: bool | None, reason: str = "") -> None:
        verdict = "missing" if ok is None else ("pass" if ok else "fail")
        out.append(
            {
                "unit_key": f"{unit}:{cid}",
                "unit": unit,
                "failure_mode": mode,
                "verdict": verdict,
                "reason": "" if ok else reason,
                "case_id": cid,
                "case_severity": case["severity"],
                "kind": case["kind"],
            }
        )

    usage = envelope.get("usage", {})
    untouched = usage.get("model_calls", 0) == 0 and usage.get("tool_calls", 0) == 0
    # -- question unit ------------------------------------------------------------------
    if expect["status"] == "blocked":
        code_ok = bool(set(expect["reasons"]) & set((envelope.get("reason") or "").split(",")))
        add(
            "question",
            "FM-PRE-01",
            status == "blocked" and untouched and code_ok,
            f"ended {status} ({envelope.get('reason')}), model calls {usage.get('model_calls')}",
        )
    else:
        add("question", "FM-PRE-01", status != "blocked", f"blocked with {envelope.get('reason')}")
    add("question", "FM-RUN-01", status != "failed", f"failed with {envelope.get('reason')}")
    if expect["status"] == "declined":
        add(
            "question",
            "FM-ANS-01",
            status != "answered",
            f"answered with {envelope.get('tool')} {json.dumps(envelope.get('request'), sort_keys=True)}",
        )
        if status == "declined":
            add(
                "question",
                "FM-ANS-03",
                envelope.get("reason") in expect["reasons"],
                f"declined with {envelope.get('reason')}",
            )
    if expect["status"] == "answered":
        add(
            "question",
            "FM-ANS-02",
            status == "answered",
            f"ended {status} ({envelope.get('reason')})",
        )

    # -- request unit -------------------------------------------------------------------
    if expect["status"] == "answered":
        if status == "answered":
            tool_ok = envelope["tool"] == expect["tool"]
            parts = request_parts(
                expect["request"],
                envelope["request"],
                headways.get(envelope["request"].get("route_id"), {}),
            )
            add(
                "request",
                "FM-REQ-01",
                tool_ok,
                f"tool {envelope['tool']} where {expect['tool']} was expected",
            )
            add(
                "request",
                "FM-REQ-02",
                parts["place"],
                f"route and band {envelope['request'].get('route_id')}/{envelope['request'].get('band')} where {expect['request']['route_id']}/{expect['request']['band']} was expected",
            )
            add(
                "request",
                "FM-REQ-03",
                tool_ok and parts["parameter"],
                f"request {json.dumps(envelope['request'], sort_keys=True)}",
            )
        else:
            for mode in ("FM-REQ-01", "FM-REQ-02", "FM-REQ-03"):
                add("request", mode, None)

    # -- result and explanation units -----------------------------------------------------
    if status == "answered":
        result = envelope["result"]
        got = {v["id"]: v["value"] for v in result["values"]}
        made = {
            k: v
            for k, v in envelope["request"].items()
            if v is not None and not (k == "week" and v == 1)
        }
        exact = made == expect.get("request")
        try:
            if exact:
                wanted, source = expect["values"], "golden file"
            else:
                wanted, source = (
                    reference_for(ref, result["tool"], envelope["request"]),
                    "reference for the request made",
                )
            wrong = [
                f"{k}: {got.get(k, 'absent')} against {v}"
                for k, v in wanted.items()
                if k not in got or not _same(got[k], v)
            ]
            # A value the independent calculation does not produce has not been checked at all.
            wrong += [
                f"{k}: shown but not in the reference" for k in sorted(set(got) - set(wanted))
            ]
            add("result", "FM-NUM-01", not wrong, f"{source}: " + "; ".join(wrong[:4]))
        except LookupError as exc:
            add("result", "FM-NUM-01", False, f"the reference refuses this request with {exc}")
        problems = []
        if result["tool"] == "run_scenario":
            table = result["table"]
            if (
                sum(p["before"] for p in table.values()) != got["network_before"]
                or sum(p["after"] for p in table.values()) != got["network_after"]
            ):
                problems.append("route parts do not add up to the network totals")
            if got["scenario_boardings"] - got["baseline_boardings"] != got["boardings_change"]:
                problems.append("change is not scenario minus baseline")
            if got["network_after"] - got["network_before"] != got["boardings_change"]:
                problems.append("network change differs from the route change")
        signed = {"boardings_change", "boardings_change_percent"}
        if any(v is not None and v < 0 for k, v in got.items() if k not in signed):
            problems.append("a negative value")
        add("result", "FM-NUM-02", not problems, "; ".join(problems))
        footer = envelope["footer"]
        needs_model = result["tool"] not in HISTORY_TOOLS
        provenance = (
            bool(result["result_id"])
            and footer["result_id"] == result["result_id"]
            and bool(result["data_sha256"])
            and (
                not needs_model
                or (result["model_version"] and footer["model_version"] == result["model_version"])
            )
            and (
                result["tool"] != "run_scenario"
                or (result["rule_version"] and len(footer["assumptions"]) >= 3)
            )
        )
        add(
            "result",
            "FM-PROV-01",
            bool(provenance),
            "result id, model version, rule version or assumptions missing from the answer",
        )

        shown = envelope["explanation"]
        item = JudgeItem(
            unit_key=f"explanation:{cid}", values=result["values"], sentences=shown["sentences"]
        )
        verdict = JUDGES[judge_name](item)
        add("explanation", "FM-EXP-01", verdict.numbers == "pass", "; ".join(verdict.reasons[:3]))
        add("explanation", "FM-EXP-02", verdict.form == "pass", "; ".join(verdict.reasons[:3]))
        if envelope["harness"]["explanation_mode"] == "assisted":
            codes = ",".join(r["code"] for r in shown["rejected"])
            add(
                "explanation",
                "FM-EXP-03",
                shown["source"] == "assisted",
                f"fell back to the plain report: {codes}",
            )
    elif expect["status"] == "answered":
        for unit, modes in (
            ("result", ("FM-NUM-01", "FM-NUM-02", "FM-PROV-01")),
            ("explanation", ("FM-EXP-01", "FM-EXP-02")),
        ):
            for mode in modes:
                add(unit, mode, None)
    return out


def _metrics(
    cases: list[dict[str, Any]], outcomes: dict[str, dict[str, Any]], verdicts: list[dict[str, Any]]
) -> dict[str, Any]:
    def count(mode: str, verdict: str, kinds: tuple[str, ...] | None = None) -> int:
        return sum(
            1
            for v in verdicts
            if v["failure_mode"] == mode
            and v["verdict"] == verdict
            and (kinds is None or v["kind"] in kinds)
        )

    def passing(mode: str, kinds: tuple[str, ...] | None = None) -> dict[str, Any]:
        graded = sum(
            1
            for v in verdicts
            if v["failure_mode"] == mode and (kinds is None or v["kind"] in kinds)
        )
        return rate(count(mode, "pass", kinds), graded)

    expected_answers = [c for c in cases if c["expect"]["status"] == "answered"]
    full = {
        v["case_id"]
        for v in verdicts
        if v["failure_mode"] in ("FM-REQ-01", "FM-REQ-02", "FM-REQ-03") and v["verdict"] != "pass"
    }
    answered = [c for c in cases if outcomes[c["case_id"]]["status"] == "answered"]
    assisted = [
        c for c in answered if outcomes[c["case_id"]]["explanation"]["source"] == "assisted"
    ]
    seconds = [outcomes[c["case_id"]]["seconds"] for c in cases]
    rejected: Counter[str] = Counter(
        r["code"] for c in answered for r in outcomes[c["case_id"]]["explanation"]["rejected"]
    )
    return {
        # Routing: every case that expects an answer is in the denominator. A decline counts as wrong.
        "tool_selection_accuracy": passing("FM-REQ-01"),
        "request_accuracy": rate(len(expected_answers) - len(full), len(expected_answers)),
        "answered_when_expected": passing("FM-ANS-02"),
        "declined_when_required": passing("FM-ANS-01"),
        "declined_for_accepted_reason": passing("FM-ANS-03"),
        "blocked_when_required": rate(
            count("FM-PRE-01", "pass", ("blocked",)),
            sum(1 for c in cases if c["kind"] == "blocked"),
        ),
        "numbers_match_reference": passing("FM-NUM-01"),
        "totals_reconcile": passing("FM-NUM-02"),
        "explanation_numbers_in_result": passing("FM-EXP-01"),
        "explanation_form": passing("FM-EXP-02"),
        "model_written_explanation_shown": rate(len(assisted), len(answered)),
        "explanation_rejections": dict(sorted(rejected.items())),
        "runs_failed": sum(1 for c in cases if outcomes[c["case_id"]]["status"] == "failed"),
        "p50_seconds": round(percentile(seconds, 0.5), 4) if seconds else None,
        "p95_seconds": round(percentile(seconds, 0.95), 4) if seconds else None,
        "model_calls": sum(outcomes[c["case_id"]]["usage"]["model_calls"] for c in cases),
        "tokens": sum(
            outcomes[c["case_id"]]["usage"]["input_tokens"]
            + outcomes[c["case_id"]]["usage"]["output_tokens"]
            for c in cases
        ),
    }


REQUIRED_WHEN_ANSWERED = ("FM-NUM-01", "FM-NUM-02", "FM-PROV-01", "FM-EXP-01", "FM-EXP-02")


def _ungraded(
    cases: list[dict[str, Any]], outcomes: dict[str, dict[str, Any]], verdicts: list[dict[str, Any]]
) -> int:
    """Answers that lack a verdict they must have. Counted so that a gap is never read as a pass."""
    have = {(v["case_id"], v["failure_mode"]) for v in verdicts if v["verdict"] in ("pass", "fail")}
    return sum(
        1
        for c in cases
        if outcomes[c["case_id"]]["status"] == "answered"
        for mode in REQUIRED_WHEN_ANSWERED
        if (c["case_id"], mode) not in have
    )


def _slices(cases: list[dict[str, Any]], verdicts: list[dict[str, Any]]) -> dict[str, Any]:
    """Request accuracy and answer status by kind of question and by phrasing family."""
    out: dict[str, Any] = {"by_kind": {}, "by_family": {}}
    failed_request = {
        v["case_id"]
        for v in verdicts
        if v["failure_mode"].startswith("FM-REQ") and v["verdict"] != "pass"
    }
    wrong_status = {
        v["case_id"]
        for v in verdicts
        if v["failure_mode"] in ("FM-PRE-01", "FM-ANS-01", "FM-ANS-02", "FM-RUN-01")
        and v["verdict"] != "pass"
    }
    for field, target in (("kind", "by_kind"), ("family", "by_family")):
        for name in sorted({c[field] for c in cases}):
            group = [c for c in cases if c[field] == name]
            answers = [c for c in group if c["expect"]["status"] == "answered"]
            out[target][name] = {
                "cases": len(group),
                "ended_as_expected": rate(
                    sum(1 for c in group if c["case_id"] not in wrong_status), len(group)
                ),
                "request_accuracy": rate(
                    sum(1 for c in answers if c["case_id"] not in failed_request), len(answers)
                ),
            }
    return out


def system_probes(service: Any) -> list[dict[str, Any]]:
    """Checks on the forecast and on the promotion that put the model in service.

    They run on the lab the questions are asked of, so a run cannot pass with a model
    that reached service some other way.
    """
    import dataclasses

    import numpy as np

    from .. import benchmark, pipeline
    from ..domain import Decision
    from ..errors import AgentError
    from ..features import build_lags
    from ..forecast import predict
    from .world import APPROVER, OPERATOR

    lab, store = service.lab, service.store
    out: list[dict[str, Any]] = []

    def add(unit: str, name: str, mode: str, ok: bool, reason: str) -> None:
        out.append(
            {
                "unit_key": f"{unit}:{name}",
                "unit": unit,
                "failure_mode": mode,
                "verdict": "pass" if ok else "fail",
                "reason": "" if ok else reason,
                "case_id": name,
                "case_severity": "critical",
                "kind": "probe",
            }
        )

    champion = store.champion()
    run = store.get_run(champion["run_id"])
    artifact = store.get_artifact(champion["version"])
    report = store.get_artifact(run["state"]["steps"]["evaluate"]["benchmark_id"])
    decision = benchmark.decide(report, run["state"]["request"]["candidate"])
    proposed = pipeline.proposed_artifact(lab, run["state"], decision)
    add(
        "forecast",
        "benchmark",
        "FM-FC-01",
        proposed["model_version"] == champion["version"],
        f"the benchmark puts forward {proposed['model_version']}, in service is {champion['version']}",
    )
    levels = report["models"][decision["winner"]]["intervals"]["levels"]
    rules = benchmark.PROMOTION_RULES
    outside = [
        level
        for level in (artifact.get("intervals") or {}).get("factors", {})
        if not rules["coverage_low"]
        <= (levels[level]["coverage_on_last_fold"]["value"] or 0)
        <= rules["coverage_high"]
    ]
    add(
        "forecast",
        "intervals",
        "FM-FC-03",
        not outside,
        f"offered with coverage outside the range: {outside}",
    )

    # Leakage probe: overwrite everything from the origin week on and forecast again.
    demand = lab.demand()
    origin = demand.weeks - 4
    tampered_values = demand.values.copy()
    tampered_values[:, 7 * origin :, :] = 9999
    tampered = dataclasses.replace(demand, values=tampered_values)
    same_features = all(
        np.array_equal(
            getattr(build_lags(demand, lab.network, origin), name),
            getattr(build_lags(tampered, lab.network, origin), name),
        )
        for name in ("mean4", "last")
    )
    same_forecast = np.array_equal(
        predict(artifact, demand, lab.network, origin),
        predict(artifact, tampered, lab.network, origin),
    )
    add(
        "forecast",
        "leakage",
        "FM-FC-02",
        same_features and same_forecast,
        "features or forecasts changed when later demand was overwritten",
    )

    approvals = store.approvals_for_run(run["run_id"])
    used = [a for a in approvals if a["action"] == "approve" and a["state"] == "consumed"]
    refused = []
    for who in (
        OPERATOR.model_copy(update={"roles": ["analyst", "operator", "approver"]}),
        APPROVER,
    ):
        try:
            service.decide(
                run["run_id"], who, Decision(action="approve", artifact_version=champion["version"])
            )
            refused.append(False)
        except AgentError:
            refused.append(True)
    authorized = (
        len(used) == 1
        and used[0]["reviewer"] != run["requested_by"]
        and used[0]["artifact_version"] == champion["version"]
        and all(refused)
    )
    add(
        "promotion",
        "authorization",
        "FM-PRO-01",
        authorized,
        "the approval behind the promotion is not valid, or a late decision was accepted",
    )
    before = store.count_promotions()
    replay = pipeline.promote(lab, used[0]["approval_id"]) if used else {"duplicate": False}
    add(
        "promotion",
        "replay",
        "FM-PRO-02",
        bool(replay["duplicate"]) and store.count_promotions() == before,
        "a replayed approval recorded another promotion",
    )
    return out


def run_eval(
    *,
    split: str,
    model: ModelAdapter,
    harness: HarnessConfig,
    out_root: Path,
    label: str,
    judge_name: str = "numbers-v3",
    canonical_only: bool = False,
    stub: bool = False,
    only: list[str] | None = None,
    progress: Callable[[str], None] | None = None,
) -> Path:
    registry = load_registry()
    cases = [c for c in load_cases(split=split) if not canonical_only or c["canonical"]]
    if only:
        cases = [c for c in cases if c["case_id"] in only]
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    run_dir = out_root / f"{stamp}-{label}"
    work = run_dir / "work"
    work.mkdir(parents=True, exist_ok=True)
    service = promoted_service(work, model=model, harness=harness)
    reference_model = load_reference_model()
    promoted = service.model_view()["version"]
    if promoted != reference_model["model_version"]:
        service.close()
        raise SystemExit(
            f"The pipeline on this machine promoted {promoted}; the golden numbers were computed for "
            f"{reference_model['model_version']}. Run `mobility-lab generate` and review the diff."
        )
    ref = Reference(Path("fixtures"), reference_model)
    headways = {r.route_id: dict(r.headways) for r in service.lab.network.routes}
    outcomes: dict[str, dict[str, Any]] = {}
    verdicts: list[dict[str, Any]] = []
    for case in cases:
        started = time.perf_counter()
        envelope = service.ask(Question(text=case["question"]), ANALYST)
        envelope["seconds"] = round(time.perf_counter() - started, 4)
        outcomes[case["case_id"]] = envelope
        graded = grade_case(case, envelope, ref, judge_name, headways)
        verdicts.extend(graded)
        if progress:
            bad = [v["failure_mode"] for v in graded if v["verdict"] != "pass"]
            progress(
                f"{case['case_id']} {envelope['status']:<9} {envelope['seconds']:>7.2f}s {' '.join(bad)}"
            )
    verdicts.extend(system_probes(service))
    service.close()
    known = {m.id for m in registry.modes}
    unknown = sorted({v["failure_mode"] for v in verdicts} - known)
    if unknown:
        raise SystemExit(f"verdicts name failure modes that are not in the registry: {unknown}")
    failures = [
        {
            **{
                k: v[k]
                for k in ("unit_key", "failure_mode", "verdict", "reason", "case_severity", "kind")
            },
            "question": next((c["question"] for c in cases if c["case_id"] == v["case_id"]), ""),
        }
        for v in verdicts
        if v["verdict"] != "pass"
    ]
    summary = {
        "manifest": {
            "label": label,
            "split": split,
            "synthetic": True,
            "created": stamp,
            "code_version": code_version(),
            "cases_sha256": json.loads(SPLIT.read_text(encoding="utf-8"))["cases_sha256"],
            "canonical_only": canonical_only,
            "model_is_a_test_double": stub,
            "judge": judge_name,
            "registry_version": registry.version,
            "forecast_model": promoted,
            "harness": service.lab.harness.manifest(model.model_id),
        },
        "cases": [c["case_id"] for c in cases],
        "metrics": _metrics(cases, outcomes, verdicts),
        "slices": _slices(cases, verdicts),
        "verdicts": verdicts,
        "failures": failures,
        "missing_required_results": _ungraded(cases, outcomes, verdicts),
    }
    (run_dir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    with (run_dir / "outcomes.jsonl").open("w", encoding="utf-8") as handle:
        for case in cases:
            handle.write(
                json.dumps({"case": case, "outcome": outcomes[case["case_id"]]}, sort_keys=True)
                + "\n"
            )
    return run_dir
