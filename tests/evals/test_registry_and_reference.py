"""The failure-mode registry, the generated files, the case set and the independent calculation."""

from __future__ import annotations

import ast
import json
import sys
from collections import Counter
from pathlib import Path

from mobility_lab.evalkit import compare as cmp
from mobility_lab.evalkit import registry as reg
from mobility_lab.evalkit.reference import Reference
from mobility_lab.evalkit.runner import TOLERANCE, reference_for
from mobility_lab.evalkit.stats import rate, wilson
from mobility_lab.evalkit.world import load_reference_model, reference_model_out_of_sync
from mobility_lab.synth import questions
from mobility_lab.tools import AgentToolAdapter, ToolContext
from tests.conftest import INES, Env


def test_rubric_and_checks_match_the_registry() -> None:
    assert reg.out_of_sync() == []


def test_every_mode_named_in_the_thresholds_exists_and_has_a_grader() -> None:
    registry = reg.load_registry()
    known = {m.id for m in registry.modes}
    gates = cmp.load_gates()
    named = set(gates["hard_stops"]["failure_modes"]) | set(
        gates["hard_stops"]["critical_case_failure_modes"]
    )
    assert named <= known
    assert all(m.grader in ("code", "judge", "probe") for m in registry.modes)
    assert all(m.unit in reg.UNIT_TYPES for m in registry.modes)


def test_cases_match_the_generator_and_the_splits_do_not_share_a_family() -> None:
    assert questions.out_of_sync() == []
    cases = questions.load_cases()
    by_split = Counter(c["split"] for c in cases)
    assert by_split["dev"] + by_split["holdout"] >= 60 and by_split["holdout"] >= 20
    families: dict[str, set[str]] = {}
    for case in cases:
        families.setdefault(case["family"], set()).add(case["split"])
    assert all(len(splits) == 1 for splits in families.values())
    assert all(c["synthetic"] is True for c in cases)
    assert len({c["question"] for c in cases}) == len(cases)


def test_holdout_and_few_shot_routes_never_appear_in_dev_questions() -> None:
    dev = [c for c in questions.load_cases(split="dev") if c["expect"]["status"] == "answered"]
    assert {c["expect"]["request"]["route_id"] for c in dev} <= {"R1", "R2", "R3", "R4"}
    for name in (
        "router_v1.txt",
        "explain_v1.txt",
        "router_v2.txt",
        "explain_v2.txt",
        "router_v3.txt",
        "explain_v3.txt",
    ):
        prompt = (Path("src/mobility_lab/prompts") / name).read_text(encoding="utf-8")
        for case in questions.load_cases():
            if case["split"] != "fewshot":
                assert case["question"] not in prompt


def test_the_reference_calculation_imports_nothing_from_the_package() -> None:
    tree = ast.parse(Path("src/mobility_lab/evalkit/reference.py").read_text(encoding="utf-8"))
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules |= {alias.name.split(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, "no relative import"
            modules.add((node.module or "").split(".")[0])
    assert modules <= set(sys.stdlib_module_names)
    assert "mobility_lab" not in modules and "numpy" not in modules


def test_the_committed_reference_model_is_the_one_the_pipeline_promotes(env: Env) -> None:
    assert reference_model_out_of_sync() == []
    assert env.service.model_view()["version"] == load_reference_model()["model_version"]


def test_tools_and_the_reference_calculation_agree_on_every_route_and_band(env: Env) -> None:
    ref = Reference(Path("fixtures"), load_reference_model())
    tools = AgentToolAdapter(ToolContext(lab=env.service.lab, principal=INES, role="analyst"))
    network = env.service.lab.network
    compared = refused = 0
    for route in network.routes:
        for band in [*network.bands, "all"]:
            requests = [
                ("forecast_summary", {"route_id": route.route_id, "band": band, "week": 2}),
                ("history_total", {"route_id": route.route_id, "band": band, "weeks": 4}),
                ("busiest_hour", {"route_id": route.route_id, "band": band, "weeks": 4}),
                ("run_scenario", {"route_id": route.route_id, "band": band, "headway_factor": 0.8}),
                ("run_scenario", {"route_id": route.route_id, "band": band, "headway_factor": 9.0}),
            ]
            if band != "all":
                requests.append(
                    (
                        "run_scenario",
                        {"route_id": route.route_id, "band": band, "headway_minutes": 9},
                    )
                )
            for tool, request in requests:
                try:
                    want = reference_for(ref, tool, request)
                except LookupError as refusal:
                    want = str(refusal)
                try:
                    got = {v["id"]: v["value"] for v in tools.call(tool, request)["values"]}
                except Exception as exc:
                    code = getattr(exc, "code", type(exc).__name__)
                    assert isinstance(want, str) and want == code, (tool, request, want, code)
                    refused += 1
                    continue
                assert not isinstance(want, str), (tool, request, want)
                assert set(want) == set(got), (tool, request)
                for key, value in want.items():
                    if value is None or got[key] is None:
                        assert value is None and got[key] is None, (tool, request, key)
                    else:
                        assert abs(float(value) - float(got[key])) <= TOLERANCE, (
                            tool,
                            request,
                            key,
                        )
                compared += 1
    assert compared > 150 and refused > 20


def test_golden_values_are_the_reference_values() -> None:
    ref = Reference(Path("fixtures"), load_reference_model())
    answered = [c for c in questions.load_cases() if c["expect"]["status"] == "answered"]
    assert len(answered) >= 60
    for case in answered:
        want = reference_for(ref, case["expect"]["tool"], case["expect"]["request"])
        assert case["expect"]["values"] == json.loads(json.dumps(want)), case["case_id"]


def test_a_rate_with_no_denominator_is_undefined_and_small_samples_have_wide_intervals() -> None:
    assert rate(0, 0)["value"] is None
    assert wilson(0, 0) is None
    low, high = wilson(5, 5) or (0.0, 0.0)
    assert low < 0.6 and high > 0.999
