"""The forecast benchmark report, and the one-time scoring on the sealed future window.

The benchmark report uses the history only: four time-ordered folds, the
seasonal-naive baseline against the two candidate feature sets. The final
scoring is the only code that reads ``fixtures/future_window.csv`` as data to
score against. The generator writes that file and compares its bytes when
asked whether the fixtures are current; no fitting, benchmark or tool code
reads it. That is kept by a loader that demands a stated purpose and by a
test over the source files, not by access control.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .. import benchmark
from ..data import load_future_window, load_history, load_network
from ..forecast import naive_artifact
from ..lab import code_version
from .world import load_reference_model

FINAL_RECORD = Path("evals/reports/final-scoring.json")


def _cell(entry: dict[str, Any], key: str = "wape") -> str:
    value = entry.get(key)
    return (
        f"undefined ({entry.get('undefined', '').lower().replace('_', ' ')})"
        if value is None
        else f"{value:.3f}"
    )


def render_benchmark(
    report: dict[str, Any], decisions: dict[str, dict[str, Any]], data_sha: str
) -> str:
    models = list(report["models"])
    lines = [
        "# Forecast benchmark",
        "",
        "Synthetic data from an invented network. Nothing here is a finding about a real transit system.",
        "",
        f"- Data: `fixtures/demand_history.csv`, sha256 `{data_sha[:12]}`, {report['weeks']} weeks of hourly boardings on seven routes",
        f"- Folds: origin weeks {', '.join(str(o) for o in report['fold_origins'])}; each fold forecasts the {report['horizon_weeks']} weeks from its origin using only earlier weeks",
        f"- Code version: `{code_version()}`",
        "- Models: `baseline` repeats the last observed week (seasonal naive). `full` is a Poisson regression on route, hour, day of week, the mean of the last four regular weeks and the published break calendar. `hour_only` is a Poisson regression on the hour alone; it is in the report to show a candidate that loses.",
        "- WAPE is the sum of absolute errors divided by the sum of actual boardings. MAE is in boardings per route and hour. Lower is better for both.",
        "",
        "## Overall, pooled over the four folds",
        "",
        "| Model | WAPE | MAE | Bias | "
        + " | ".join(f"WAPE fold {o}" for o in report["fold_origins"])
        + " |",
        "| --- | --- | --- | --- | " + " | ".join("---" for _ in report["fold_origins"]) + " |",
    ]
    for name in models:
        m = report["models"][name]
        overall = m["pooled"]["overall"]
        lines.append(
            f"| {name} | {_cell(overall)} | {_cell(overall, 'mae')} | {_cell(overall, 'bias')} | "
            + " | ".join(f"{f['wape']:.3f}" for f in m["by_fold"])
            + " |"
        )
    for title, prefix in (
        ("By time band", "band:"),
        ("By route", "route:"),
        ("By week of the horizon", "horizon_week:"),
    ):
        keys = [k for k in report["models"]["baseline"]["pooled"] if k.startswith(prefix)]
        lines += [
            "",
            f"## {title} (WAPE)",
            "",
            "| Slice | " + " | ".join(models) + " |",
            "| --- | " + " | ".join("---" for _ in models) + " |",
        ]
        for key in keys:
            lines.append(
                f"| {key.split(':', 1)[1]} | "
                + " | ".join(_cell(report["models"][n]["pooled"][key]) for n in models)
                + " |"
            )
    undefined = sorted(
        k for k, v in report["models"]["baseline"]["pooled"].items() if v["wape"] is None
    )
    lines += [
        "",
        "## Slices with no defined WAPE",
        "",
        "A slice with no scheduled service has no boardings and no forecast, so its WAPE has a zero denominator. "
        "It is reported as undefined. It is not counted as zero error and not as a pass.",
        "",
        *(f"- `{k}`: {report['models']['baseline']['pooled'][k]['undefined']}" for k in undefined),
        "",
        "## Intervals",
        "",
        "An interval around a forecast total S is S plus or minus q times the square root of S + 1. "
        "The factor q is the 80th percentile of the scaled absolute errors of earlier forecasts at the same level. "
        "The check below takes q from folds 1 to 3 and counts how often the interval holds the actual total in fold 4. "
        "The last column is the same count for an interval of plain Poisson width, which assumes no day-to-day variation.",
        "",
        "| Model | Level | q from folds 1 to 3 | Coverage in fold 4 | Plain Poisson coverage in fold 4 |",
        "| --- | --- | --- | --- | --- |",
    ]
    for name in models:
        for level, entry in report["models"][name]["intervals"]["levels"].items():
            cov, plain = (
                entry["coverage_on_last_fold"],
                entry["plain_poisson_coverage_on_last_fold"],
            )
            lines.append(
                f"| {name} | {level} | {entry['factor_from_earlier_folds']} | {cov['value']:.3f} ({cov['inside']}/{cov['n']}) | "
                f"{plain['value']:.3f} |"
            )
    rules = benchmark.PROMOTION_RULES
    lines += [
        "",
        "## Decision for each candidate",
        "",
        f"Rules `{rules['version']}`: the candidate must lower the pooled WAPE by at least {rules['min_relative_wape_gain']:.0%} of the baseline's, "
        f"must not be worse than the baseline by more than {rules['max_slice_relative_loss']:.0%} in any band or route, and an interval level is offered "
        f"only when its fold 4 coverage is between {rules['coverage_low']:.2f} and {rules['coverage_high']:.2f}.",
        "",
    ]
    for name, decision in decisions.items():
        offered = (
            f" Intervals offered at: {', '.join(decision['interval_levels_offered']) or 'no level'}."
            if decision["decision"] == "promote_candidate"
            else ""
        )
        lines.append(f"- `{name}`: **{decision['decision']}**.{offered}")
        lines += [f"  - {reason}" for reason in decision["reasons"][:4]]
        if len(decision["reasons"]) > 4:
            lines.append(f"  - and {len(decision['reasons']) - 4} more slices")
    lines += [
        "",
        "## What this does not show",
        "",
        "- The data comes from a generator with a weekly pattern, a trend, break weeks and noise that were typed in. A model that fits it well has learned the generator.",
        "- The folds are four windows of one 26-week series. They overlap in their training data and are not independent samples.",
        "- The four weeks after the history are kept sealed. `evals/reports/final-scoring.md` holds the one scoring run on them, if it has been done.",
    ]
    return "\n".join(lines) + "\n"


def write_report(out: Path) -> Path:
    network = load_network()
    history = load_history(network)
    report = benchmark.run_folds(history, network, ("full", "hour_only"))
    report["weeks"] = history.weeks
    decisions = {name: benchmark.decide(report, name) for name in ("full", "hour_only")}
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render_benchmark(report, decisions, history.sha256), encoding="utf-8")
    out.with_suffix(".json").write_text(
        json.dumps({"report": report, "decisions": decisions}, indent=1, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return out


def write_final_scoring(out: Path, *, confirm: bool) -> Path:
    """Open the sealed window once. Refuses when a scoring record already exists."""
    if not confirm:
        raise SystemExit(
            "This opens the sealed future window. Pass --i-have-frozen-the-candidate to go on."
        )
    if FINAL_RECORD.exists():
        raise SystemExit(
            f"{FINAL_RECORD} exists. The future window has been scored once already and is not scored again."
        )
    network = load_network()
    history = load_history(network)
    reference = load_reference_model()
    if reference["data_sha256"] != history.sha256:
        raise SystemExit("The reference model was not fitted on the committed history.")
    future = load_future_window(network, purpose="final-scoring")
    baseline = naive_artifact(history, network, history.weeks)
    scored = benchmark.final_scoring(
        history, future, network, {"baseline": baseline, "candidate": reference}
    )
    record = {
        "synthetic": True,
        "code_version": code_version(),
        "history_sha256": history.sha256,
        "future_sha256": future.sha256,
        "candidate": reference["model_version"],
        "baseline": baseline["model_version"],
        "result": scored,
    }
    FINAL_RECORD.parent.mkdir(parents=True, exist_ok=True)
    FINAL_RECORD.write_text(json.dumps(record, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    cand, base = scored["models"]["candidate"], scored["models"]["baseline"]
    lines = [
        "# Final scoring on the sealed future window",
        "",
        "Synthetic data. This file is written once. The four weeks it scores were generated together with the history and were not read by any fitting, benchmark or evaluation code before this run.",
        "",
        f"- Candidate: `{reference['model_version']}` (Poisson regression, fitted on the 26 weeks of history)",
        f"- Baseline: `{baseline['model_version']}` (seasonal naive)",
        f"- Test weeks: {scored['test_weeks'][0]} to {scored['test_weeks'][1]}, counted from the start of the history; the third of them is a published break week",
        f"- Code version: `{record['code_version']}`",
        "",
        "| Slice | Baseline WAPE | Candidate WAPE |",
        "| --- | --- | --- |",
    ]
    for key in base["metrics"]:
        if key == "overall" or key.startswith(("band:", "route:", "horizon_week:")):
            lines.append(
                f"| {key} | {_cell(base['metrics'][key])} | {_cell(cand['metrics'][key])} |"
            )
    lines += [
        "",
        "## Interval coverage of the candidate",
        "",
        "The intervals are sized to hold the actual total about 8 times in 10.",
        "",
        "| Level | Coverage |",
        "| --- | --- |",
    ]
    for level, cov in cand["interval_coverage"].items():
        lines.append(f"| {level} | {cov['value']:.3f} ({cov['inside']}/{cov['n']}) |")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out
