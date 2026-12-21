"""``python -m mobility_lab.evalkit <command>``."""

from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

from ..config import load_settings
from ..harness import HarnessConfig
from . import compare as cmp
from .judges import JUDGES, JudgeItem
from .registry import load_registry, out_of_sync, write_generated
from .report import render_markdown

BASELINES = Path("evals/baselines")
EVIDENCE = Path("evals/release_evidence.yaml")
PROFILES = {"offline": "scripted", "local-model": "llamacpp"}


def _quiet() -> None:
    logging.basicConfig(level=logging.WARNING)
    for noisy in ("httpx", "mcp", "opentelemetry"):
        logging.getLogger(noisy).setLevel(logging.ERROR)


def _load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _build_model(name: str) -> tuple[Any, bool]:
    settings = load_settings()
    if name == "scripted":
        from ..models.scripted import ScriptedModel

        return ScriptedModel(), True
    if name == "llamacpp":
        from ..models.llamacpp import LlamaCppModel

        return LlamaCppModel(settings.model_dir), False
    raise SystemExit(f"unknown model: {name}")


def cmd_run(args: argparse.Namespace) -> int:
    from .runner import run_eval

    model_name = PROFILES[args.profile] if args.profile else args.model
    model, stub = _build_model(model_name)
    if args.split == "holdout" and stub:
        raise SystemExit(
            "The holdout phrasings are not ones the test double parses. Run it with a language model."
        )
    harness = HarnessConfig(
        router_prompt=args.router_prompt,
        explain_prompt=args.explain_prompt,
        explanation_mode=args.explanation,
    )
    run_dir = run_eval(
        split=args.split,
        model=model,
        harness=harness,
        out_root=Path(args.out),
        label=args.label,
        judge_name=args.judge,
        # The test double parses a fixed set of phrasings. Only those are meaningful with it.
        canonical_only=stub,
        stub=stub,
        only=args.cases.split(",") if args.cases else None,
        progress=(lambda line: print(line, flush=True)) if args.verbose else None,
    )
    summary = _load_json(run_dir / "summary.json")
    (run_dir / "report.md").write_text(render_markdown(summary), encoding="utf-8")
    print(run_dir)
    return 0


def _judge_regression(gates: dict[str, Any], judge_name: str | None = None) -> dict[str, Any]:
    cfg = gates["judge"]["deterministic"]
    name = judge_name or cfg["version"]
    fixture = Path(cfg["fixture"])
    items = [
        JudgeItem(**json.loads(line))
        for line in (fixture / "items.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    labels = [
        json.loads(line)
        for line in (fixture / "labels.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    verdicts: dict[str, str] = {}
    for item in items:
        verdict = JUDGES[name](item)
        verdicts[f"{item.unit_key}|FM-EXP-01"] = verdict.numbers
        verdicts[f"{item.unit_key}|FM-EXP-02"] = verdict.form
    keyed = [{**lab, "unit_key": f"{lab['unit_key']}|{lab['failure_mode']}"} for lab in labels]
    return cmp.compare_judge(verdicts, keyed, cfg, name)


def cmd_judge(args: argparse.Namespace) -> int:
    result = _judge_regression(cmp.load_gates(), args.version)
    print(json.dumps(result, indent=2))
    return cmp.EXIT[result["decision"]]


def _release_evidence(code_version: str) -> dict[str, bool]:
    if not EVIDENCE.exists():
        return {}
    raw = yaml.safe_load(EVIDENCE.read_text(encoding="utf-8")) or {}
    out = {
        "label_sample_reviewed": bool((raw.get("label_sample_reviewed") or {}).get("reviewed_by"))
    }
    for key in ("holdout_run", "local_model_eval"):
        entry = raw.get(key) or {}
        # Evidence counts only for the exact revision it was produced on.
        out[key] = bool(entry.get("run")) and entry.get("code_version") == code_version
    return out


def cmd_gate(args: argparse.Namespace) -> int:
    from ..lab import code_version

    gates = cmp.load_gates()
    registry = load_registry()
    run_dir = Path(args.run)
    summary = _load_json(run_dir / "summary.json" if run_dir.is_dir() else run_dir)
    baseline_path = Path(args.baseline) if args.baseline else None
    baseline = _load_json(baseline_path) if baseline_path and baseline_path.exists() else None
    hard = cmp.check_hard_stops(summary, gates)
    pipeline = cmp.compare_pipeline(baseline, summary, gates, registry)
    judge = _judge_regression(gates)
    evidence: dict[str, bool] | None = None
    if args.release:
        # A release decision is about the code that is checked out. A run made on another
        # revision, or on a tree with uncommitted changes, does not count for it.
        evidence = _release_evidence(code_version())
        evidence["run_is_for_this_code"] = (
            summary.get("manifest", {}).get("code_version") == code_version()
        )
    decision = cmp.decide(
        gates,
        hard,
        pipeline,
        judge,
        release=args.release,
        baseline=baseline,
        evidence=evidence,
    )
    if run_dir.is_dir():
        (run_dir / "report.md").write_text(
            render_markdown(summary, decision, pipeline, judge), encoding="utf-8"
        )
        (run_dir / "report.json").write_text(
            json.dumps(
                {
                    "decision": decision,
                    "pipeline_regression": pipeline,
                    "judge_regression": judge,
                    "metrics": summary["metrics"],
                    "slices": summary["slices"],
                    "failures": summary["failures"],
                    "manifest": summary["manifest"],
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
    print(f"{'Release check' if args.release else 'Check'}: {decision['decision']}")
    for part in decision["parts"]:
        print(
            f"  {part['decision']:<5} {part['name']}"
            + (f": {'; '.join(part['reasons'][:4])}" if part["reasons"] else "")
        )
    return int(decision["exit_code"])


def cmd_compare(args: argparse.Namespace) -> int:
    gates = cmp.load_gates()
    baseline = (
        _load_json(Path(args.baseline)) if args.baseline and Path(args.baseline).exists() else None
    )
    candidate = _load_json(Path(args.candidate))
    result = cmp.compare_pipeline(baseline, candidate, gates, load_registry())
    hard = cmp.check_hard_stops(candidate, gates)
    decision = cmp.worst(result["decision"], hard["decision"])
    # The overall decision goes last, so that the pipeline part's own decision does not
    # replace it in the printed result.
    out = {**result, "pipeline_decision": result["decision"], "decision": decision}
    print(json.dumps({"hard_stops": hard, **out}, indent=2))
    return cmp.EXIT[decision]


def cmd_baseline_accept(args: argparse.Namespace) -> int:
    """Turn a reviewed run into the baseline. Never done automatically."""
    summary = _load_json(Path(args.run) / "summary.json")
    hard = cmp.check_hard_stops(summary, cmp.load_gates())
    if hard["decision"] != cmp.GREEN and not args.allow_hard_stop_failures:
        print("Refusing to accept a baseline with hard-stop failures:")
        for reason in hard["reasons"]:
            print("  " + reason)
        return 1
    baseline = {
        "accepted_by": args.reviewer,
        "accepted_on": datetime.now(UTC).date().isoformat(),
        "note": args.note,
        "manifest": summary["manifest"],
        "cases": summary["cases"],
        "metrics": summary["metrics"],
        "verdicts": summary["verdicts"],
    }
    BASELINES.mkdir(parents=True, exist_ok=True)
    path = BASELINES / f"{args.name}.json"
    path.write_text(json.dumps(baseline, indent=2) + "\n", encoding="utf-8")
    print(f"baseline written to {path}, accepted by {args.reviewer}")
    return 0


def cmd_rubric(args: argparse.Namespace) -> int:
    if args.check:
        stale = out_of_sync()
        if stale:
            print("Generated files differ from the failure-mode registry:", ", ".join(stale))
            return 1
        print("Rubric and checks match the failure-mode registry.")
        return 0
    write_generated()
    print("wrote evals/RUBRIC.md and evals/checks.json")
    return 0


def cmd_benchmark(args: argparse.Namespace) -> int:
    """Write the forecast benchmark report from the time-ordered folds."""
    from .benchmark_report import write_report

    path = write_report(Path(args.out))
    print(path)
    return 0


def cmd_final_scoring(args: argparse.Namespace) -> int:
    """Score the reference model and the baseline once on the sealed future window."""
    from .benchmark_report import write_final_scoring

    path = write_final_scoring(Path(args.out), confirm=args.i_have_frozen_the_candidate)
    print(path)
    return 0


def cmd_review(args: argparse.Namespace) -> int:
    import uvicorn

    from .review_app import create_review_app

    app = create_review_app(Path(args.run), args.reviewer)
    print(
        f"Review view: http://127.0.0.1:{args.port}/  (reads {args.run}; no network or model calls)"
    )
    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")
    return 0


def main(argv: list[str] | None = None) -> int:
    _quiet()
    parser = argparse.ArgumentParser(prog="python -m mobility_lab.evalkit")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("run", help="run a split and grade it")
    p.add_argument("--split", default="dev", choices=["dev", "holdout"])
    p.add_argument("--profile", default=None, choices=sorted(PROFILES))
    p.add_argument("--model", default="scripted", choices=["scripted", "llamacpp"])
    p.add_argument("--judge", default="numbers-v3", choices=sorted(JUDGES))
    p.add_argument("--router-prompt", default=HarnessConfig().router_prompt)
    p.add_argument("--explain-prompt", default=HarnessConfig().explain_prompt)
    p.add_argument("--explanation", default="assisted", choices=["assisted", "plain"])
    p.add_argument("--cases", default=None, help="comma-separated case ids, for a quick look")
    p.add_argument("--label", default="dev-offline")
    p.add_argument("--out", default="var/runs")
    p.add_argument("--verbose", action="store_true")
    p.set_defaults(fn=cmd_run)

    p = sub.add_parser("gate", help="decide GREEN, AMBER or RED for a run")
    p.add_argument("--run", required=True)
    p.add_argument("--baseline", default=None)
    p.add_argument("--release", action="store_true")
    p.set_defaults(fn=cmd_gate)

    p = sub.add_parser("compare", help="pipeline regression between two summaries")
    p.add_argument("--baseline", default=None)
    p.add_argument("--candidate", required=True)
    p.set_defaults(fn=cmd_compare)

    p = sub.add_parser("judge", help="judge regression on the labelled fixture")
    p.add_argument("--version", default=None, choices=sorted(JUDGES))
    p.set_defaults(fn=cmd_judge)

    p = sub.add_parser("baseline-accept", help="accept a reviewed run as the baseline")
    p.add_argument("--run", required=True)
    p.add_argument("--name", required=True)
    p.add_argument("--reviewer", required=True)
    p.add_argument("--note", required=True)
    p.add_argument("--allow-hard-stop-failures", action="store_true")
    p.set_defaults(fn=cmd_baseline_accept)

    p = sub.add_parser("rubric", help="generate or check the rubric and checks")
    p.add_argument("--check", action="store_true")
    p.set_defaults(fn=cmd_rubric)

    p = sub.add_parser("benchmark", help="write the forecast benchmark report")
    p.add_argument("--out", default="evals/reports/forecast-benchmark.md")
    p.set_defaults(fn=cmd_benchmark)

    p = sub.add_parser(
        "final-scoring", help="score the frozen model once on the sealed future window"
    )
    p.add_argument("--out", default="evals/reports/final-scoring.md")
    p.add_argument("--i-have-frozen-the-candidate", action="store_true")
    p.set_defaults(fn=cmd_final_scoring)

    p = sub.add_parser("review", help="open the offline review view for a saved run")
    p.add_argument("--run", required=True)
    p.add_argument("--reviewer", required=True)
    p.add_argument("--port", type=int, default=8090)
    p.set_defaults(fn=cmd_review)

    args = parser.parse_args(argv)
    return int(args.fn(args))


if __name__ == "__main__":
    sys.exit(main())
