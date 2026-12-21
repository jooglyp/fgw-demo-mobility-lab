from __future__ import annotations

import pytest

from tests.conftest import ROOT


@pytest.fixture(autouse=True)
def _repo_root(monkeypatch: pytest.MonkeyPatch) -> None:
    """The evaluation kit reads ``evals/`` and ``fixtures/`` relative to the repository root."""
    monkeypatch.chdir(ROOT)
