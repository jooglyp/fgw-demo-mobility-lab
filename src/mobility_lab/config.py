"""Runtime settings read from the environment. No secrets are needed for the default demo."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def _env(name: str, default: str) -> str:
    return os.environ.get(f"MOBILITY_LAB_{name}", default)


# A profile names a tested combination of model adapter and prompts.
#   offline      scripted stand-in for the router and the explanation. Contract tests only.
#   local-model  llama.cpp with a small open model. Needs `make model-bootstrap`.
PROFILE_DEFAULTS: dict[str, dict[str, str]] = {
    "offline": {"MODEL_PROVIDER": "scripted"},
    "local-model": {"MODEL_PROVIDER": "llamacpp"},
}


def _profile_env(name: str) -> str:
    profile = _env("PROFILE", "offline")
    if profile not in PROFILE_DEFAULTS:
        raise ValueError(f"unknown MOBILITY_LAB_PROFILE: {profile}")
    return _env(name, PROFILE_DEFAULTS[profile][name])


@dataclass(frozen=True)
class Settings:
    database_url: str = field(default_factory=lambda: _env("DATABASE_URL", "sqlite:///var/demo.db"))
    host: str = field(default_factory=lambda: _env("HOST", "127.0.0.1"))
    port: int = field(default_factory=lambda: int(_env("PORT", "8080")))
    # "embedded": the API process also runs batch jobs (single process, SQLite).
    # "external": a separate worker process runs them (compose, Postgres).
    worker_mode: str = field(default_factory=lambda: _env("WORKER_MODE", "embedded"))
    clock: str = field(default_factory=lambda: _env("CLOCK", "demo"))
    profile: str = field(default_factory=lambda: _env("PROFILE", "offline"))
    model_provider: str = field(default_factory=lambda: _profile_env("MODEL_PROVIDER"))
    model_base_url: str = field(
        default_factory=lambda: _env("MODEL_BASE_URL", "http://127.0.0.1:11434/v1")
    )
    model_name: str = field(default_factory=lambda: _env("MODEL_NAME", ""))
    model_dir: Path = field(default_factory=lambda: Path(_env("MODEL_DIR", "var/models")))
    trace_dir: Path = field(default_factory=lambda: Path(_env("TRACE_DIR", "var/traces")))
    # Where the batch pipeline reads its input files from. Stands in for an external feed.
    source_dir: Path = field(default_factory=lambda: Path(_env("SOURCE_DIR", ".")))
    experiment_dir: Path = field(
        default_factory=lambda: Path(_env("EXPERIMENT_DIR", "var/experiments"))
    )
    approval_ttl_seconds: int = field(
        default_factory=lambda: int(_env("APPROVAL_TTL_SECONDS", "900"))
    )
    mcp_allowed_hosts: str = field(default_factory=lambda: _env("MCP_ALLOWED_HOSTS", ""))


def load_settings() -> Settings:
    return Settings()
