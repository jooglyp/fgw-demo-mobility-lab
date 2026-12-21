"""Model adapters. Every adapter implements ``base.ModelAdapter``."""

from __future__ import annotations

from ..config import Settings
from .base import ModelAdapter


def make_model(settings: Settings) -> ModelAdapter:
    provider = settings.model_provider
    if provider == "scripted":
        from .scripted import ScriptedModel

        return ScriptedModel()
    if provider == "llamacpp":
        from .llamacpp import LlamaCppModel

        return LlamaCppModel(settings.model_dir)
    if provider == "openai-compatible":
        from .openai_compat import OpenAICompatModel

        return OpenAICompatModel(settings.model_base_url, settings.model_name)
    raise ValueError(f"unknown model provider: {provider}")
