"""Failure-mode registry. One YAML file generates the human rubric and the machine checks."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

REGISTRY_PATH = Path("evals/failure_modes.yaml")
RUBRIC_PATH = Path("evals/RUBRIC.md")
CHECKS_PATH = Path("evals/checks.json")
UNIT_TYPES = ("question", "request", "result", "explanation", "forecast", "promotion")


@dataclass(frozen=True)
class FailureMode:
    id: str
    title: str
    unit: str
    severity: str
    grader: str
    check: str
    pass_when: str


@dataclass(frozen=True)
class Registry:
    version: int
    modes: tuple[FailureMode, ...]

    def get(self, mode_id: str) -> FailureMode:
        return next(m for m in self.modes if m.id == mode_id)

    def for_unit(self, unit: str) -> list[FailureMode]:
        return [m for m in self.modes if m.unit == unit]


def load_registry(root: Path = Path(".")) -> Registry:
    raw = yaml.safe_load((root / REGISTRY_PATH).read_text(encoding="utf-8"))
    modes = tuple(
        FailureMode(
            **{k: (" ".join(str(v).split()) if k == "pass_when" else v) for k, v in m.items()}
        )
        for m in raw["failure_modes"]
    )
    ids = [m.id for m in modes]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate failure mode id")
    for m in modes:
        if (
            m.unit not in UNIT_TYPES
            or m.severity not in ("critical", "major", "minor")
            or m.grader not in ("code", "judge")
        ):
            raise ValueError(f"invalid failure mode entry: {m.id}")
    return Registry(version=int(raw["version"]), modes=modes)


def render_rubric(reg: Registry) -> str:
    lines = [
        "# Review rubric",
        "",
        f"Generated from `evals/failure_modes.yaml` (registry version {reg.version}). Do not edit by hand;",
        "run `make rubric`. Every case this rubric is applied to is synthetic.",
        "",
        "Grade each unit on its own. A unit passes a failure mode when the statement under",
        '"Passes when" is true. If the evidence needed to decide is missing, the unit does not pass.',
        "",
    ]
    for unit in UNIT_TYPES:
        modes = reg.for_unit(unit)
        if not modes:
            continue
        lines += [f"## Unit: {unit}", ""]
        for m in modes:
            lines += [
                f"### {m.id}: {m.title}",
                "",
                f"- Severity: {m.severity}",
                f"- Graded by: {m.grader}",
                f"- Passes when: {m.pass_when}",
                "",
            ]
    return "\n".join(lines).rstrip() + "\n"


def render_checks(reg: Registry) -> str:
    payload: dict[str, Any] = {
        "registry_version": reg.version,
        "checks": [
            {
                "failure_mode": m.id,
                "unit": m.unit,
                "severity": m.severity,
                "grader": m.grader,
                "check": m.check,
            }
            for m in reg.modes
        ],
    }
    return json.dumps(payload, indent=2) + "\n"


def write_generated(root: Path = Path(".")) -> None:
    reg = load_registry(root)
    (root / RUBRIC_PATH).write_text(render_rubric(reg), encoding="utf-8")
    (root / CHECKS_PATH).write_text(render_checks(reg), encoding="utf-8")


def out_of_sync(root: Path = Path(".")) -> list[str]:
    """Return the generated files that differ from what the registry would produce."""
    reg = load_registry(root)
    stale = []
    for path, text in ((RUBRIC_PATH, render_rubric(reg)), (CHECKS_PATH, render_checks(reg))):
        full = root / path
        if not full.exists() or full.read_text(encoding="utf-8") != text:
            stale.append(str(path))
    return stale
