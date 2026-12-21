"""Provider swap: the question path works on a second provider behind the same interface."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

from mobility_lab.domain import Question, RouterDraft
from mobility_lab.errors import TransientFailure
from mobility_lab.models.llamacpp import grammar_schema
from mobility_lab.models.openai_compat import OpenAICompatModel
from mobility_lab.models.scripted import ScriptedModel
from tests.conftest import INES, SCENARIO, Env


def _fake_server(fail_first: int = 0) -> tuple[httpx.Client, list[dict[str, Any]]]:
    """An OpenAI-style endpoint that answers by delegating to the scripted double."""
    brain = ScriptedModel()
    seen: list[dict[str, Any]] = []
    state = {"failures": fail_first}

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        seen.append(body)
        if state["failures"] > 0:
            state["failures"] -= 1
            return httpx.Response(503, json={"error": "busy"})
        payload = json.loads(body["messages"][1]["content"])
        role = "router" if "question" in payload else "explain"
        turn = brain.chat(
            role=role,
            system=body["messages"][0]["content"],
            messages=[{"role": "user", "content": body["messages"][1]["content"]}],
        )
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"role": "assistant", "content": turn.text}}],
                "usage": {
                    "prompt_tokens": turn.input_tokens,
                    "completion_tokens": turn.output_tokens,
                },
            },
        )

    return httpx.Client(transport=httpx.MockTransport(handler)), seen


def test_a_question_is_answered_on_the_openai_compatible_provider(env: Env) -> None:
    client, seen = _fake_server()
    service = env.new_service(
        model=OpenAICompatModel("http://model.invalid/v1", "fake-model", client=client)
    )
    out = service.ask(Question(text=SCENARIO), INES)
    reference = env.ask()
    assert out["status"] == "answered"
    assert out["harness"]["model_adapter"] == "openai-compatible/fake-model"
    assert out["result"]["values"] == reference["result"]["values"]
    assert out["explanation"]["source"] == "assisted"
    assert len(seen) == 2 and all("response_format" in body for body in seen)
    assert all(body["temperature"] == 0 for body in seen)


def test_provider_errors_are_transient_and_carry_no_response_text() -> None:
    client, _seen = _fake_server(fail_first=1)
    model = OpenAICompatModel("http://model.invalid/v1", "fake-model", client=client)
    with pytest.raises(TransientFailure) as err:
        model.chat(role="router", system="s", messages=[{"role": "user", "content": "{}"}])
    assert err.value.code == "MODEL_HTTP_503"
    assert "busy" not in str(err.value)


def test_a_provider_outage_fails_the_question_without_an_answer(env: Env) -> None:
    client, _seen = _fake_server(fail_first=50)
    service = env.new_service(
        model=OpenAICompatModel("http://model.invalid/v1", "fake-model", client=client)
    )
    out = service.ask(Question(text=SCENARIO), INES)
    assert out["status"] == "failed" and out.get("result") is None
    assert out["reason"].startswith("MODEL_")


def test_api_key_is_sent_only_as_a_header(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["auth"] = request.headers.get("authorization")
        captured["body"] = request.content.decode()
        return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}], "usage": {}})

    monkeypatch.setenv("MOBILITY_LAB_MODEL_API_KEY", "placeholder-value")
    model = OpenAICompatModel(
        "http://model.invalid/v1", "m", client=httpx.Client(transport=httpx.MockTransport(handler))
    )
    model.chat(role="router", system="s", messages=[{"role": "user", "content": "hello"}])
    assert captured["auth"] == "Bearer placeholder-value"
    assert "placeholder-value" not in captured["body"]


def test_string_length_limits_are_removed_from_the_grammar_schema_only() -> None:
    schema = RouterDraft.model_json_schema()
    stripped = grammar_schema(schema)
    assert "maxLength" not in str(stripped) and "minLength" not in str(stripped)
    assert stripped.get("required") == schema.get("required")
