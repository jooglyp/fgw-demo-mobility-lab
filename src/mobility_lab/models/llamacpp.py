"""Local open model through llama.cpp. Needs the ``local-model`` extra and ``make model-bootstrap``.

The model file is downloaded once from a pinned revision and then loaded from
disk. No network call is made at inference time.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from ..errors import BudgetExceeded
from .base import ModelTurn, ToolCall

LLM_REPO_ID = "Qwen/Qwen2.5-1.5B-Instruct-GGUF"
LLM_FILENAME = "qwen2.5-1.5b-instruct-q4_k_m.gguf"
LLM_REVISION = "91cad51170dc346986eccefdc2dd33a9da36ead9"
LLM_LICENSE = "Apache-2.0"


def tool_choice_schema(tools: list[dict[str, Any]]) -> dict[str, Any]:
    """JSON schema that lets the model either call one tool or finish."""
    options: list[dict[str, Any]] = [
        {
            "type": "object",
            "properties": {"tool": {"const": t["name"]}, "arguments": t["input_schema"]},
            "required": ["tool", "arguments"],
        }
        for t in tools
    ]
    options.append(
        {"type": "object", "properties": {"tool": {"const": "finish"}}, "required": ["tool"]}
    )
    return {"anyOf": options}


_LENGTH_KEYWORDS = ("maxLength", "minLength")


def grammar_schema(schema: Any) -> Any:
    """Copy of a JSON schema without string length limits.

    llama.cpp turns ``maxLength: 400`` into a grammar rule nested 400 levels
    deep and then rejects the grammar (its limit is 256). The limits are still
    enforced after generation, when the reply is parsed into the typed model.
    """
    if isinstance(schema, dict):
        return {k: grammar_schema(v) for k, v in schema.items() if k not in _LENGTH_KEYWORDS}
    if isinstance(schema, list):
        return [grammar_schema(v) for v in schema]
    return schema


class LlamaCppModel:
    def __init__(self, model_dir: Path, n_ctx: int = 4096) -> None:
        from llama_cpp import Llama  # pyright: ignore[reportMissingImports]

        path = model_dir / LLM_FILENAME
        if not path.exists():
            raise FileNotFoundError(f"{path} is missing. Run `make model-bootstrap` first.")
        self.model_id = f"{LLM_REPO_ID}/{LLM_FILENAME}"
        self._calls = 0
        self._llm = Llama(
            model_path=str(path),
            n_ctx=n_ctx,
            n_threads=int(os.environ.get("MOBILITY_LAB_MODEL_THREADS", str(os.cpu_count() or 4))),
            n_gpu_layers=int(os.environ.get("MOBILITY_LAB_MODEL_GPU_LAYERS", "0")),
            seed=0,
            verbose=False,
        )

    def chat(
        self,
        *,
        role: str,
        system: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        json_schema: dict[str, Any] | None = None,
        max_tokens: int = 512,
    ) -> ModelTurn:
        chat: list[dict[str, Any]] = [{"role": "system", "content": system}]
        for m in messages:
            if m["role"] == "tool":
                chat.append({"role": "user", "content": "Tool result:\n" + str(m["content"])})
            elif m["role"] == "assistant" and m.get("tool_calls"):
                chat.append(
                    {
                        "role": "assistant",
                        "content": json.dumps(
                            {
                                "tool": m["tool_calls"][0]["name"],
                                "arguments": m["tool_calls"][0]["arguments"],
                            }
                        ),
                    }
                )
            else:
                chat.append({"role": m["role"], "content": str(m["content"])})
        schema = json_schema
        if tools:
            schema = tool_choice_schema(tools)
            chat[0]["content"] += (
                '\nReply with JSON: {"tool": <tool name>, "arguments": {...}} to call a tool, '
                'or {"tool": "finish"} when you are done. Tools: '
                + json.dumps([{"name": t["name"], "description": t["description"]} for t in tools])
            )
        kwargs: dict[str, Any] = {"messages": chat, "temperature": 0.0, "max_tokens": max_tokens}
        if schema is not None:
            kwargs["response_format"] = {"type": "json_object", "schema": grammar_schema(schema)}
        try:
            result: Any = self._llm.create_chat_completion(**kwargs)
        except ValueError as exc:
            if "context window" in str(exc):
                # The same prompt would overflow again, so this is a budget stop and is not retried.
                raise BudgetExceeded(code="BUDGET_CONTEXT_WINDOW") from exc
            raise
        self._calls += 1
        text = result["choices"][0]["message"].get("content") or ""
        usage = result.get("usage", {})
        calls: list[ToolCall] = []
        if tools:
            try:
                parsed: dict[str, Any] = json.loads(text)
            except json.JSONDecodeError:
                parsed = {"tool": "finish"}
            if parsed.get("tool") and parsed["tool"] != "finish":
                calls.append(
                    ToolCall(
                        call_id=f"call_{self._calls}",
                        name=str(parsed["tool"]),
                        arguments=dict(parsed.get("arguments") or {}),
                    )
                )
                text = ""
            else:
                text = "DONE"
        return ModelTurn(
            text=text,
            tool_calls=calls,
            input_tokens=int(usage.get("prompt_tokens", 0)),
            output_tokens=int(usage.get("completion_tokens", 0)),
        )
