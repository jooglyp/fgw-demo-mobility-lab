"""Shared fixtures. Every test gets its own SQLite file and clock.

Fitting the model takes about a second, so one lab with a promoted model is
built once per session through the real path (batch run, review, promotion)
and each test works on a copy of its database file.
"""

from __future__ import annotations

import dataclasses
import shutil
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from mobility_lab import telemetry
from mobility_lab.clock import ManualClock
from mobility_lab.config import Settings
from mobility_lab.domain import Decision, PipelineRequest, Principal, Question
from mobility_lab.evalkit.world import promoted_service
from mobility_lab.harness import HarnessConfig
from mobility_lab.models.scripted import ScriptedModel
from mobility_lab.service import LabService

ROOT = Path(__file__).resolve().parents[1]
IDENTITIES = ROOT / "fixtures" / "identities.json"

INES = Principal(principal_id="analyst-ines", roles=["analyst"])
OMAR = Principal(principal_id="operator-omar", roles=["analyst", "operator"])
ADA = Principal(principal_id="approver-ada", roles=["analyst", "approver"])
LARS = Principal(principal_id="lead-lars", roles=["analyst", "operator", "approver"])

SCENARIO = "What happens on R2 in the am peak if buses run every 7 minutes?"


class Killed(BaseException):
    """Stands in for a killed process. Not an Exception, so the worker's handlers do not see it."""


def base_settings(workdir: Path) -> Settings:
    return dataclasses.replace(
        Settings(),
        database_url=f"sqlite:///{workdir}/lab.db",
        source_dir=ROOT,
        experiment_dir=workdir / "experiments",
        trace_dir=workdir / "traces",
        model_provider="scripted",
        clock="demo",
    )


@pytest.fixture(scope="session", autouse=True)
def _tracing() -> None:
    telemetry.init_tracing("tests", None)


@pytest.fixture(scope="session")
def promoted_template(tmp_path_factory: pytest.TempPathFactory) -> Path:
    workdir = tmp_path_factory.mktemp("promoted")
    service = promoted_service(workdir, model=ScriptedModel(), settings=base_settings(workdir))
    service.close()
    return workdir / "lab.db"


@dataclass
class Env:
    service: LabService
    clock: ManualClock
    settings: Settings
    new_service: Callable[..., LabService]

    def ask(self, text: str = SCENARIO, who: Principal = INES) -> dict[str, Any]:
        return self.service.ask(Question(text=text), who)

    def run_to_review(self, candidate: str = "full", who: Principal = OMAR) -> tuple[str, Any]:
        """Start a batch run and work it to the point where a person decides."""
        run_id = self.service.start_pipeline(PipelineRequest(candidate=candidate), who)  # type: ignore[arg-type]
        self.service.drain()
        gate = self.service.store.get_run(run_id)["state"]["steps"].get("gate") or {}
        return run_id, gate.get("artifact_version")

    def approve(self, run_id: str, version: str, who: Principal = ADA) -> str:
        return self.service.decide(
            run_id, who, Decision(action="approve", artifact_version=version)
        )


def _make_env(workdir: Path, template: Path | None) -> Iterator[Env]:
    if template is not None:
        shutil.copy(template, workdir / "lab.db")
    settings = base_settings(workdir)
    clock = ManualClock()
    opened: list[LabService] = []

    def new_service(**kwargs: Any) -> LabService:
        kwargs.setdefault("clock", clock)
        kwargs.setdefault("model", ScriptedModel())
        kwargs.setdefault("harness", HarnessConfig())
        service = LabService(kwargs.pop("settings", settings), **kwargs)
        opened.append(service)
        return service

    yield Env(service=new_service(), clock=clock, settings=settings, new_service=new_service)
    for service in opened:
        service.close()


@pytest.fixture
def env(tmp_path: Path, promoted_template: Path) -> Iterator[Env]:
    """A lab whose model is already promoted."""
    yield from _make_env(tmp_path, promoted_template)


@pytest.fixture
def empty_env(tmp_path: Path) -> Iterator[Env]:
    """A lab with an empty store: no data ingested, no model."""
    yield from _make_env(tmp_path, None)
