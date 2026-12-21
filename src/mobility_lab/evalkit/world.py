"""A lab with a promoted model, built through the real path: batch run, review, promotion.

Evaluation runs and tests use this instead of writing a model into the store
by hand. There is no way to put a model in service that skips the approval.
"""

from __future__ import annotations

import dataclasses
import json
import tempfile
from pathlib import Path
from typing import Any

from ..clock import ManualClock
from ..config import Settings, load_settings
from ..domain import Decision, PipelineRequest, Principal
from ..harness import HarnessConfig
from ..models.base import ModelAdapter
from ..service import LabService

ANALYST = Principal(principal_id="analyst-ines", roles=["analyst"])
OPERATOR = Principal(principal_id="operator-omar", roles=["analyst", "operator"])
APPROVER = Principal(principal_id="approver-ada", roles=["analyst", "approver"])
REFERENCE_MODEL = Path("evals/golden/reference_model.json")


def promoted_service(
    workdir: Path,
    *,
    model: ModelAdapter | None = None,
    harness: HarnessConfig | None = None,
    candidate: str = "full",
    settings: Settings | None = None,
) -> LabService:
    """Run the batch pipeline in ``workdir`` and promote what it proposes."""
    base = settings or load_settings()
    settings = dataclasses.replace(
        base,
        database_url=f"sqlite:///{workdir}/lab.db",
        experiment_dir=workdir / "experiments",
    )
    service = LabService(settings, clock=ManualClock(), model=model, harness=harness)
    run_id = service.start_pipeline(PipelineRequest(candidate=candidate), OPERATOR)  # type: ignore[arg-type]
    service.drain()
    run = service.store.get_run(run_id)
    if run["status"] != "awaiting_approval":
        raise RuntimeError(f"pipeline ended as {run['status']}: {run['outcome'].get('reason')}")
    version = run["state"]["steps"]["gate"]["artifact_version"]
    service.decide(run_id, APPROVER, Decision(action="approve", artifact_version=version))
    service.drain()
    if service.store.get_run(run_id)["status"] != "promoted":
        raise RuntimeError("promotion did not complete")
    return service


def build_reference_model() -> dict[str, Any]:
    """The artifact the pipeline promotes from the committed fixtures."""
    with tempfile.TemporaryDirectory() as tmp:
        service = promoted_service(
            Path(tmp), settings=dataclasses.replace(load_settings(), model_provider="scripted")
        )
        try:
            champion = service.store.champion()
            assert champion is not None
            return service.store.get_artifact(champion["version"])
        finally:
            service.close()


def render_reference_model() -> str:
    return json.dumps(build_reference_model(), indent=1, sort_keys=True) + "\n"


def load_reference_model(root: Path = Path(".")) -> dict[str, Any]:
    return json.loads((root / REFERENCE_MODEL).read_text(encoding="utf-8"))


def reference_model_out_of_sync(root: Path = Path(".")) -> list[str]:
    path = root / REFERENCE_MODEL
    if not path.exists() or path.read_text(encoding="utf-8") != render_reference_model():
        return [str(REFERENCE_MODEL)]
    return []
