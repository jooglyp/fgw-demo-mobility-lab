"""Markdown report for one evaluation run."""

from __future__ import annotations

from typing import Any

from .stats import fmt_rate

_ROWS = (
    ("tool_selection_accuracy", "Right tool selected (of cases that expect an answer)"),
    ("request_accuracy", "Whole request right: tool, route, band and parameter"),
    ("answered_when_expected", "Answered when an answer was expected"),
    ("declined_when_required", "Did not answer when it had to decline"),
    ("declined_for_accepted_reason", "Declined for a fitting reason (of declines)"),
    ("blocked_when_required", "Blocked before any model call when required"),
    ("numbers_match_reference", "Reported numbers equal the independent reference"),
    ("totals_reconcile", "Totals reconcile and nothing is negative"),
    ("explanation_numbers_in_result", "Shown explanation has only numbers of the result"),
    ("explanation_form", "Shown explanation is well formed"),
    ("model_written_explanation_shown", "Model-written explanation passed the check and was shown"),
)


def render_markdown(
    summary: dict[str, Any],
    decision: dict[str, Any] | None = None,
    pipeline: dict[str, Any] | None = None,
    judge: dict[str, Any] | None = None,
) -> str:
    man, metrics = summary["manifest"], summary["metrics"]
    lines = [
        f"# Evaluation run: {man['label']}",
        "",
        "Every case is synthetic. The routes and the operator are invented.",
        "",
        f"- Split: {man['split']} ({len(summary['cases'])} cases"
        + (", phrasings the test double parses only" if man["canonical_only"] else "")
        + ")",
        f"- Code version: `{man['code_version']}`",
        f"- Cases file: `{man['cases_sha256'][:12]}`",
        f"- Forecast model in service: `{man['forecast_model']}`",
        f"- Language model adapter: `{man['harness']['model_adapter']}`",
        f"- Prompts: {', '.join(f'`{v}`' for v in man['harness']['prompts'].values())}",
        f"- Explanation mode: {man['harness']['explanation_mode']}",
        f"- Judge: `{man['judge']}`",
        "",
    ]
    if man["model_is_a_test_double"]:
        lines += [
            "> The language model was a scripted test double. The routing figures below show that the",
            "> software around the model keeps its contracts. They say nothing about a language model.",
            "",
        ]
    if decision:
        lines += [f"## Decision: {decision['decision']}", ""]
        for part in decision["parts"]:
            reasons = "; ".join(part["reasons"][:6])
            lines.append(
                f"- {part['decision']} {part['name']}" + (f": {reasons}" if reasons else "")
            )
        lines.append("")
    lines += ["## Results", "", "| Measure | Value |", "| --- | --- |"]
    for key, title in _ROWS:
        lines.append(f"| {title} | {fmt_rate(metrics[key])} |")
    lines += [
        f"| Runs that ended failed | {metrics['runs_failed']} |",
        f"| Seconds per question, median and 95th percentile | {metrics['p50_seconds']} and {metrics['p95_seconds']} |",
        f"| Model calls, tokens | {metrics['model_calls']}, {metrics['tokens']} |",
        "",
    ]
    if metrics["explanation_rejections"]:
        lines += ["Why model-written explanations were rejected (count of codes):", ""]
        lines += [f"- `{code}`: {n}" for code, n in metrics["explanation_rejections"].items()]
        lines.append("")
    lines += [
        "## By kind of question",
        "",
        "| Kind | Cases | Ended as expected | Whole request right |",
        "| --- | --- | --- | --- |",
    ]
    for name, row in summary["slices"]["by_kind"].items():
        lines.append(
            f"| {name} | {row['cases']} | {fmt_rate(row['ended_as_expected'])} | {fmt_rate(row['request_accuracy'])} |"
        )
    lines += [
        "",
        "## By phrasing family",
        "",
        "| Family | Cases | Ended as expected | Whole request right |",
        "| --- | --- | --- | --- |",
    ]
    for name, row in summary["slices"]["by_family"].items():
        lines.append(
            f"| {name} | {row['cases']} | {fmt_rate(row['ended_as_expected'])} | {fmt_rate(row['request_accuracy'])} |"
        )
    probes = [v for v in summary["verdicts"] if v["kind"] == "probe"]
    lines += [
        "",
        "## Forecast and promotion checks",
        "",
        "| Unit | Failure mode | Verdict |",
        "| --- | --- | --- |",
    ]
    lines += [f"| {v['unit_key']} | {v['failure_mode']} | {v['verdict']} |" for v in probes]
    lines += ["", f"## Units that did not pass ({len(summary['failures'])})", ""]
    if summary["failures"]:
        lines += [
            "| Unit | Failure mode | Verdict | Question | Reason |",
            "| --- | --- | --- | --- | --- |",
        ]
        for f in summary["failures"]:
            reason = f["reason"].replace("|", "/")[:160]
            lines.append(
                f"| {f['unit_key']} | {f['failure_mode']} | {f['verdict']} | {f['question'][:90]} | {reason} |"
            )
    else:
        lines.append("None.")
    if pipeline and pipeline.get("regressions") is not None:
        lines += [
            "",
            "## Compared with the accepted baseline",
            "",
            f"- Improvements: {len(pipeline['improvements'])}",
            f"- Regressions: {len(pipeline['regressions'])}",
            f"- Failures whose reason changed: {len(pipeline['changed_error_types'])}",
            f"- Units on one side only: {len(pipeline['only_in_baseline'])} in the baseline, {len(pipeline['only_in_candidate'])} in this run",
        ]
        for r in pipeline["regressions"][:20]:
            lines.append(
                f"  - regression: {r['unit_key']} {r['failure_mode']} ({r['candidate_reason'][:100]})"
            )
    if judge:
        lines += [
            "",
            "## Judge on the labelled fixture",
            "",
            f"- Judge `{judge['judge']}`: {judge['decision']}",
            f"- Accepts reference passes: {fmt_rate(judge['overall']['tpr'])}",
            f"- Catches reference failures: {fmt_rate(judge['overall']['tnr'])}",
            f"- Labels reviewed by a person: {judge['human_labels']} of {sum(judge['overall']['counts'].values())}",
        ]
        for d in judge["disagreements"]:
            lines.append(
                f"  - disagreement on {d['unit_key']}: label {d['label']}, judge {d['judge']}. {d['note']}"
            )
    return "\n".join(lines).rstrip() + "\n"
