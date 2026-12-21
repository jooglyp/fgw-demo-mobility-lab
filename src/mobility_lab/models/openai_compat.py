"""Second provider: any server that speaks the OpenAI chat-completions wire format.

This covers local servers (llama.cpp server, Ollama, vLLM) and hosted ones.
The default demo does not use it. If a key is needed it is read from
``MOBILITY_LAB_MODEL_API_KEY`` by this adapter only; it is never placed in
a prompt, a tool argument, a span or the audit trail.
"""

from __future__ import annotations

import json
import os
from typing import Any

import httpx

from ..errors import TransientFailure
from .base import ModelTurn, ToolCall


class OpenAICompatModel:
    def __init__(
        self, base_url: str, model: str, client: httpx.Client | None = None, timeout: float = 60.0
    ) -> None:
        self.model_id = f"openai-compatible/{model}"
        self._model = model
        self._url = base_url.rstrip("/") + "/chat/completions"
        self._client = client or httpx.Client(timeout=timeout)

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
        wire: list[dict[str, Any]] = [{"role": "system", "content": system}]
        for m in messages:
            if m["role"] == "tool":
                wire.append(
                    {
                        "role": "tool",
                        "tool_call_id": m.get("tool_call_id", ""),
                        "content": str(m["content"]),
                    }
                )
            elif m["role"] == "assistant" and m.get("tool_calls"):
                wire.append(
                    {
                        "role": "assistant",
                        "content": None,
                        "tool_calls": [
                            {
                                "id": c["call_id"],
                                "type": "function",
                                "function": {
                                    "name": c["name"],
                                    "arguments": json.dumps(c["arguments"]),
                                },
                            }
                            for c in m["tool_calls"]
                        ],
                    }
                )
            else:
                wire.append({"role": m["role"], "content": str(m["content"])})
        body: dict[str, Any] = {
            "model": self._model,
            "messages": wire,
            "temperature": 0,
            "max_tokens": max_tokens,
        }
        if tools:
            body["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": t["name"],
                        "description": t["description"],
                        "parameters": t["input_schema"],
                    },
                }
                for t in tools
            ]
        elif json_schema is not None:
            body["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": "output", "schema": json_schema},
            }
        headers = {}
        key = os.environ.get("MOBILITY_LAB_MODEL_API_KEY")
        if key:
            headers["Authorization"] = f"Bearer {key}"
        try:
            response = self._client.post(self._url, json=body, headers=headers)
        except httpx.HTTPError as exc:
            raise TransientFailure(code="MODEL_UNREACHABLE") from exc
        if response.status_code in (408, 429) or response.status_code >= 500:
            raise TransientFailure(code=f"MODEL_HTTP_{response.status_code}")
        response.raise_for_status()
        data = response.json()
        message = data["choices"][0]["message"]
        calls = [
            ToolCall(
                call_id=c.get("id", ""),
                name=c["function"]["name"],
                arguments=json.loads(c["function"].get("arguments") or "{}"),
            )
            for c in (message.get("tool_calls") or [])
        ]
        usage = data.get("usage", {})
        return ModelTurn(
            text=message.get("content") or "",
            tool_calls=calls,
            input_tokens=int(usage.get("prompt_tokens", 0)),
            output_tokens=int(usage.get("completion_tokens", 0)),
        )
