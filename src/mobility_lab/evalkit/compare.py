"""Two comparisons and the release decision.

Pipeline regression: the pipeline changed, the cases did not. Baseline and
candidate verdicts are matched by (unit key, failure mode).

Judge regression: the judge changed, the graded outputs did not. Judge
verdicts are matched to reference labels by (unit key, failure mode).

Decision contract: GREEN, AMBER or RED. RED wins over AMBER. Only GREEN exits 0.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from .registry import Registry
from .stats import rate

GREEN, AMBER, RED = "GREEN", "AMBER", "RED"
EXIT = {GREEN: 0, RED: 1, AMBER: 2}
_ORDER = {GREEN: 0, AMBER: 1, RED: 2}


def load_gates(path: Path = Path("evals/gates.yaml")) -> dict[str, Any]:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def worst(*decisions: str) -> str:
    return max(decisions, key=lambda d: _ORDER[d])


def _index(summary: dict[str, Any]) -> dict[tuple[str, str], dict[str, Any]]:
    return {(v["unit_key"], v["failure_mode"]): v for v in summary["verdicts"]}


def _metric_value(summary: dict[str, Any], name: str) -> float | None:
    metric = summary["metrics"].get(name)
    if isinstance(metric, dict):
        return metric.get("value")
    return metric


# -- hard stops on a single run -------------------------------------------------
def check_hard_stops(summary: dict[str, Any], gates: dict[str, Any]) -> dict[str, Any]:
    cfg = gates["hard_stops"]
    reasons: list[str] = []
    failing = [v for v in summary["verdicts"] if v["verdict"] == "fail"]
    for v in failing:
        if v["failure_mode"] in cfg["failure_modes"]:
            reasons.append(f"hard stop {v['failure_mode']} failed on {v['unit_key']}")
        elif (
            v["case_severity"] == "critical"
            and v["failure_mode"] in cfg["critical_case_failure_modes"]
        ):
            reasons.append(f"critical case failed {v['failure_mode']} on {v['unit_key']}")
    missing = summary.get("missing_required_results", 0)
    if missing > cfg["missing_required_results_allowed"]:
        reasons.append(f"{missing} required result(s) missing")
    return {"decision": RED if reasons else GREEN, "reasons": reasons}


# -- pipeline regression -----------------------------------------------------------
def compare_pipeline(
    baseline: dict[str, Any] | None,
    candidate: dict[str, Any],
    gates: dict[str, Any],
    registry: Registry,
) -> dict[str, Any]:
    if baseline is None:
        return {
            "decision": AMBER,
            "reasons": ["no accepted baseline to compare with"],
            "improvements": [],
            "regressions": [],
            "changed_error_types": [],
            "only_in_baseline": [],
            "only_in_candidate": [],
            "metric_deltas": {},
        }
    cfg = gates["pipeline_regression"]
    base, cand = _index(baseline), _index(candidate)
    improvements, regressions, changed = [], [], []
    for key in sorted(base.keys() & cand.keys()):
        b, c = base[key], cand[key]
        entry = {
            "unit_key": key[0],
            "failure_mode": key[1],
            "severity": registry.get(key[1]).severity,
            "case_severity": c["case_severity"],
            "baseline": b["verdict"],
            "candidate": c["verdict"],
            "baseline_reason": b["reason"],
            "candidate_reason": c["reason"],
        }
        if b["verdict"] == "fail" and c["verdict"] == "pass":
            improvements.append(entry)
        elif b["verdict"] == "pass" and c["verdict"] in ("fail", "missing"):
            regressions.append(entry)
        elif b["verdict"] == c["verdict"] == "fail" and b["reason"] != c["reason"]:
            changed.append(entry)
    base_units = {k[0] for k in base}
    cand_units = {k[0] for k in cand}
    only_base, only_cand = sorted(base_units - cand_units), sorted(cand_units - base_units)

    reasons: list[str] = []
    decision = GREEN
    blocking = [
        r
        for r in regressions
        if r["severity"] in cfg["block_on_regressed_severity"]
        or r["case_severity"] in cfg["block_on_regressed_severity"]
    ]
    for r in blocking:
        decision = RED
        reasons.append(
            f"regression on {r['unit_key']} ({r['failure_mode']}, case severity {r['case_severity']})"
        )
    others = len(regressions) - len(blocking)
    if others:
        # A unit that passed before and fails now is never a pass, even when an average is
        # unchanged because another unit improved. Below the blocking severities a person
        # has to look at it.
        decision = worst(decision, AMBER)
        reasons.append(f"{others} unit(s) below the blocking severities passed before and fail now")

    deltas: dict[str, Any] = {}
    for name, rule in cfg["metrics"].items():
        b, c = _metric_value(baseline, name), _metric_value(candidate, name)
        entry: dict[str, Any] = {
            "baseline": b,
            "candidate": c,
            "absolute": None,
            "relative": None,
            "status": "ok",
        }
        if b is None or c is None:
            entry["status"] = "undefined"
            decision = worst(decision, AMBER)
            reasons.append(f"{name} is undefined on one side")
        else:
            entry["absolute"] = round(c - b, 6)
            entry["relative"] = round((c - b) / b, 6) if b else None
            worse = (b - c) if rule["direction"] == "higher_is_better" else (c - b)
            limit_abs = rule.get("max_absolute_drop", rule.get("max_absolute_rise"))
            limit_rel = rule.get("max_relative_rise")
            over_abs = limit_abs is not None and worse > limit_abs + 1e-12
            over_rel = limit_rel is not None and b > 0 and worse / b > limit_rel + 1e-12
            if over_abs or over_rel:
                entry["status"] = "regressed"
                decision = RED
                reasons.append(f"{name} moved from {b:.4f} to {c:.4f}, beyond the tolerance")
        deltas[name] = entry
    if len(only_base) + len(only_cand) > cfg["max_units_on_one_side_only"]:
        # Units appear or disappear when a case gains or loses a proposal. That is
        # reported, and it is inconclusive rather than a pass.
        decision = worst(decision, AMBER)
        reasons.append(
            f"{len(only_base)} unit(s) only in baseline, {len(only_cand)} only in candidate"
        )
    return {
        "decision": decision,
        "reasons": reasons,
        "improvements": improvements,
        "regressions": regressions,
        "changed_error_types": changed,
        "only_in_baseline": only_base,
        "only_in_candidate": only_cand,
        "metric_deltas": deltas,
    }


# -- judge regression ------------------------------------------------------------
def compare_judge(
    verdicts: dict[str, str], labels: list[dict[str, Any]], cfg: dict[str, Any], judge_name: str
) -> dict[str, Any]:
    """Score a judge against reference labels. Pass is the positive class."""
    matched = [lab for lab in labels if lab["unit_key"] in verdicts]
    unmatched_labels = sorted(lab["unit_key"] for lab in labels if lab["unit_key"] not in verdicts)
    unmatched_verdicts = sorted(set(verdicts) - {lab["unit_key"] for lab in labels})

    def confusion(rows: list[dict[str, Any]]) -> dict[str, Any]:
        tp = sum(1 for r in rows if r["label"] == "pass" and verdicts[r["unit_key"]] == "pass")
        fn = sum(1 for r in rows if r["label"] == "pass" and verdicts[r["unit_key"]] != "pass")
        tn = sum(1 for r in rows if r["label"] == "fail" and verdicts[r["unit_key"]] == "fail")
        fp = sum(1 for r in rows if r["label"] == "fail" and verdicts[r["unit_key"]] != "fail")
        return {
            "counts": {
                "reference_pass_accepted": tp,
                "reference_pass_rejected": fn,
                "reference_fail_caught": tn,
                "reference_fail_missed": fp,
            },
            "tpr": rate(tp, tp + fn),
            "tnr": rate(tn, tn + fp),
        }

    overall = confusion(matched)
    by_mode = {
        mode: confusion([r for r in matched if r["failure_mode"] == mode])
        for mode in sorted({r["failure_mode"] for r in matched})
    }
    sources = sorted({r.get("source", "unknown") for r in labels})
    reasons: list[str] = []
    decision = GREEN
    if len(unmatched_labels) + len(unmatched_verdicts) > cfg["max_unmatched_labels"]:
        decision = AMBER
        reasons.append(
            f"{len(unmatched_labels)} label(s) and {len(unmatched_verdicts)} verdict(s) have no match"
        )
    for name, floor in (("tpr", cfg["min_tpr"]), ("tnr", cfg["min_tnr"])):
        value = overall[name]["value"]
        if value is None:
            decision = worst(decision, AMBER)
            reasons.append(
                f"{name.upper()} is undefined: no reference {'passes' if name == 'tpr' else 'failures'}"
            )
        elif value < floor:
            decision = RED
            reasons.append(f"{name.upper()} {value:.3f} is below the required {floor:.2f}")
    return {
        "judge": judge_name,
        "decision": decision,
        "reasons": reasons,
        "label_sources": sources,
        "human_labels": sum(1 for r in labels if r.get("source") == "human"),
        "overall": overall,
        "by_failure_mode": by_mode,
        "disagreements": [
            {
                "unit_key": r["unit_key"],
                "label": r["label"],
                "judge": verdicts[r["unit_key"]],
                "note": r.get("note", ""),
            }
            for r in matched
            if r["label"] != verdicts[r["unit_key"]]
        ],
        "unmatched_labels": unmatched_labels,
        "unmatched_verdicts": unmatched_verdicts,
    }


# -- overall decision --------------------------------------------------------------
def decide(
    gates: dict[str, Any],
    hard_stops: dict[str, Any],
    pipeline: dict[str, Any],
    judge: dict[str, Any] | None,
    *,
    release: bool = False,
    baseline: dict[str, Any] | None = None,
    evidence: dict[str, bool] | None = None,
) -> dict[str, Any]:
    parts: list[tuple[str, str, list[str]]] = [
        ("hard stops", hard_stops["decision"], hard_stops["reasons"]),
        ("pipeline regression", pipeline["decision"], pipeline["reasons"]),
    ]
    det = gates["judge"]["deterministic"]
    if det["status"] == "required":
        if judge is None:
            parts.append(("judge regression", AMBER, ["required judge comparison was not run"]))
        else:
            parts.append(("judge regression", judge["decision"], judge["reasons"]))
    model_judge = gates["judge"]["model"]
    parts.append(
        ("model judge", GREEN, [f"not applicable: {model_judge['reason']}"])
        if model_judge["status"] == "not_applicable"
        else ("model judge", AMBER, ["model judge is required but has no calibration evidence"])
    )
    if release:
        rel = gates["release"]
        evidence = evidence or {}
        accepted_by = (baseline or {}).get("accepted_by")
        if accepted_by not in rel["baseline_must_be_accepted_by"]:
            parts.append(
                (
                    "baseline review",
                    AMBER,
                    [
                        f"baseline accepted by {accepted_by!r}; needs one of {rel['baseline_must_be_accepted_by']}"
                    ],
                )
            )
        for flag, name, message in (
            (
                "require_reviewed_label_sample",
                "label_sample_reviewed",
                "reference label sample has not been reviewed by a person",
            ),
            (
                "require_holdout_run_for_candidate",
                "holdout_run",
                "no holdout run recorded for this candidate",
            ),
            (
                "require_local_model_eval_for_candidate",
                "local_model_eval",
                "no local model evaluation recorded for this candidate",
            ),
        ):
            if rel[flag] and not evidence.get(name):
                parts.append((name.replace("_", " "), AMBER, [message]))
        if evidence.get("run_is_for_this_code") is False:
            parts.append(
                (
                    "run under review",
                    AMBER,
                    ["the run was made on another code version than the one checked out"],
                )
            )
    decision = worst(*(p[1] for p in parts))
    return {
        "decision": decision,
        "exit_code": EXIT[decision],
        "release_check": release,
        "parts": [{"name": n, "decision": d, "reasons": r} for n, d, r in parts],
    }
