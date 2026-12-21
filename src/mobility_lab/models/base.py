"""The one interface every model sits behind.

Adapters receive plain messages and return text or tool calls plus token
counts. They hold no credentials for tools or stores: a model can only ask
for a tool call, and the agent runtime decides whether the call happens.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol

from ..harness import RunBudget
from ..telemetry import set_attrs, span


@dataclass(frozen=True)
class ToolCall:
    call_id: str
    name: str
    arguments: dict[str, Any]


@dataclass(frozen=True)
class ModelTurn:
    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0


class ModelAdapter(Protocol):
    model_id: str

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
        """Run one model turn.

        ``role`` names the caller ("router" or "explain"). Real adapters
        ignore it; the scripted test double uses it to pick a behaviour.
        ``messages`` use ``{"role": "user"|"assistant"|"tool", "content": str}``
        with optional ``tool_calls`` and ``tool_call_id``.
        """
        ...


class MeteredModel:
    """Wraps an adapter so every call is traced and charged to the run budget."""

    def __init__(self, inner: ModelAdapter, budget: RunBudget) -> None:
        self.inner = inner
        self.budget = budget
        self.model_id = inner.model_id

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
        self.budget.before_model_call()
        with span("model.call", **{"model.id": self.model_id, "model.role": role}) as current:
            turn = self.inner.chat(
                role=role,
                system=system,
                messages=messages,
                tools=tools,
                json_schema=json_schema,
                max_tokens=max_tokens,
            )
            set_attrs(
                current,
                **{
                    "tokens.input": turn.input_tokens,
                    "tokens.output": turn.output_tokens,
                    "tool_calls.requested": len(turn.tool_calls),
                },
            )
        self.budget.after_model_call(turn.input_tokens, turn.output_tokens)
        return turn
