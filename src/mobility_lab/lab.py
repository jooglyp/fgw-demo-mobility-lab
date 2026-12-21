"""Shared state of one process: store, clock, network, model, and the model being served."""

from __future__ import annotations

import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np

from .clock import Clock, make_clock
from .config import Settings
from .data import HOURS, Demand, Network, load_network
from .errors import InvalidRequest
from .forecast import predict
from .harness import HarnessConfig
from .models import make_model
from .models.base import ModelAdapter
from .store import Store


def _noop(_: str) -> None:
    return None


def code_version(root: Path = Path(".")) -> str:
    """Git revision of the working tree, with a marker when it has uncommitted changes."""
    try:
        rev = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True, check=True
        ).stdout.strip()
        dirty = subprocess.run(
            ["git", "status", "--porcelain"], cwd=root, capture_output=True, text=True, check=True
        ).stdout.strip()
        return rev + ("+uncommitted" if dirty else "")
    except (OSError, subprocess.CalledProcessError):
        return "no-git-revision"


@dataclass(frozen=True)
class Serving:
    """What the interactive path answers from: one promoted model and the data it was fitted on."""

    artifact: dict[str, Any]
    demand: Demand
    block: np.ndarray  # forecast (routes, weeks, 7, hours) for the four weeks after the data

    @property
    def model_version(self) -> str:
        return str(self.artifact["model_version"])

    @property
    def interval_factors(self) -> dict[str, float]:
        return dict((self.artifact.get("intervals") or {}).get("factors") or {})


class Lab:
    def __init__(
        self,
        settings: Settings,
        *,
        clock: Clock | None = None,
        model: ModelAdapter | None = None,
        harness: HarnessConfig | None = None,
        fault_hook: Callable[[str], None] | None = None,
    ) -> None:
        self.settings = settings
        self.store = Store(settings.database_url)
        self.store.create_all()
        self.clock: Clock = clock or make_clock(settings.clock, self.store)
        self.network: Network = load_network(settings.source_dir)
        self.model: ModelAdapter = model or make_model(settings)
        self.harness = harness or HarnessConfig()
        self.fault_hook = fault_hook or _noop
        self._demand: dict[str, Demand] = {}
        self._serving: dict[tuple[str, str], Serving] = {}

    def close(self) -> None:
        self.store.close()

    def demand(self, dataset_sha: str | None = None) -> Demand:
        """The ingested demand table, by default the latest one."""
        info = self.store.latest_dataset()
        if info is None:
            raise InvalidRequest(code="NO_DATA_INGESTED")
        sha = dataset_sha or info["dataset_sha"]
        if sha not in self._demand:
            self._demand[sha] = self.store.load_demand(sha, self.network.route_ids, len(HOURS))
        return self._demand[sha]

    def serving(self) -> Serving:
        """The promoted model, checked against the data now in the store.

        A model fitted on an older table is not used: its lags and its origin week
        belong to that table. The answer is a refusal until a new model is promoted.
        """
        champion = self.store.champion()
        if champion is None:
            raise InvalidRequest(code="NO_MODEL_PROMOTED")
        demand = self.demand()
        key = (champion["version"], demand.sha256)
        if key not in self._serving:
            artifact = self.store.get_artifact(champion["version"])
            if artifact["data_sha256"] != demand.sha256 or artifact["origin_week"] != demand.weeks:
                raise InvalidRequest(code="STALE_MODEL")
            if artifact["network_sha256"] != self.network.sha256:
                raise InvalidRequest(code="STALE_MODEL")
            block = predict(artifact, demand, self.network, demand.weeks)
            self._serving[key] = Serving(artifact=artifact, demand=demand, block=block)
        return self._serving[key]

    def history_window(self, weeks: int) -> tuple[str, date, date]:
        """(dataset id, first day, last day) of the last ``weeks`` weeks of ingested demand."""
        demand = self.demand()
        if weeks > demand.weeks:
            raise InvalidRequest(code="WEEKS_OUT_OF_RANGE")
        return demand.sha256, demand.day(demand.days - 7 * weeks), demand.day(demand.days - 1)
