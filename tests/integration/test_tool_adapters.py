"""One tool registry behind three adapters: MCP over HTTP, the question path, and the CLI."""

from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest
from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamable_http_client

from mobility_lab.api.app import create_app
from mobility_lab.errors import AccessDenied, InvalidRequest
from mobility_lab.localserver import serve_in_thread
from mobility_lab.mcp_server import EXPOSED
from mobility_lab.tools import REGISTRY, AgentToolAdapter, CliToolAdapter, ToolContext
from tests.conftest import ADA, IDENTITIES, INES, OMAR, Env

SCENARIO_ARGS = {"route_id": "R2", "band": "am_peak", "headway_minutes": 7}


def _mcp(env: Env, calls: list[tuple[str, dict[str, Any]]]) -> tuple[list[str], list[Any]]:
    """Call tools over real MCP streamable HTTP. Returns the tool names and (is_error, payload) pairs."""
    app = create_app(env.service, identities_path=IDENTITIES, embedded_worker=False)

    async def go(base_url: str) -> tuple[list[str], list[Any]]:
        async with (
            streamable_http_client(f"{base_url}/tools/mcp") as streams,
            ClientSession(streams[0], streams[1]) as session,
        ):
            await session.initialize()
            names = [t.name for t in (await session.list_tools()).tools]
            out = []
            for name, args in calls:
                result = await session.call_tool(name, args)
                text = result.content[0].text if result.content else ""  # type: ignore[union-attr]
                try:
                    payload = json.loads(text)
                except json.JSONDecodeError:
                    payload = text
                out.append((bool(result.is_error), payload))
            return names, out

    with serve_in_thread(app) as base_url:
        return asyncio.run(go(base_url))


def _ctx(env: Env, who: Any, role: str) -> ToolContext:
    return ToolContext(lab=env.service.lab, principal=who, role=role)


def test_mcp_lists_only_the_read_only_tools_and_agrees_with_the_other_adapters(env: Env) -> None:
    names, results = _mcp(env, [("run_scenario", SCENARIO_ARGS)])
    assert sorted(names) == sorted(EXPOSED)
    assert sorted(names) == sorted(t.name for t in REGISTRY.for_role("analyst", read_only=True))
    is_error, over_mcp = results[0]
    assert not is_error
    agent = AgentToolAdapter(_ctx(env, INES, "analyst")).call("run_scenario", SCENARIO_ARGS)
    cli = CliToolAdapter(_ctx(env, INES, "analyst")).call("run_scenario", SCENARIO_ARGS)
    assert over_mcp["result_id"] == agent["result_id"] == cli["result_id"]
    assert over_mcp["values"] == agent["values"] == cli["values"]


def test_bad_arguments_are_rejected_the_same_way_everywhere(env: Env) -> None:
    bad: list[tuple[str, dict[str, Any]]] = [
        (
            "run_scenario",
            {**SCENARIO_ARGS, "elasticity": 2.0},
        ),  # an argument the tool does not take
        ("run_scenario", {**SCENARIO_ARGS, "headway_minutes": -5}),
        ("run_scenario", {"route_id": "R2", "band": "am_peak"}),  # neither a headway nor a change
        ("forecast_summary", {"route_id": "R2", "band": "am_peak", "week": 9}),
        ("history_total", {"route_id": "R2; DROP TABLE runs", "band": "am_peak"}),
    ]
    _names, results = _mcp(env, bad)
    assert all(is_error for is_error, _payload in results)
    for name, args in bad:
        for adapter in (
            AgentToolAdapter(_ctx(env, INES, "analyst")),
            CliToolAdapter(_ctx(env, INES, "analyst")),
        ):
            with pytest.raises(InvalidRequest):
                adapter.call(name, args)


def test_no_state_changing_tool_is_reachable_over_mcp_or_by_the_question_path(env: Env) -> None:
    _names, results = _mcp(
        env,
        [
            ("start_pipeline", {}),
            ("promote", {"run_id": "x", "approval_id": "y"}),
            ("decide_promotion", {"run_id": "x", "action": "approve", "artifact_version": "v"}),
        ],
    )
    assert all(is_error for is_error, _payload in results)
    agent = AgentToolAdapter(_ctx(env, INES, "analyst"))
    assert sorted(agent.names()) == sorted(EXPOSED)
    for name in ("start_pipeline", "promote", "decide_promotion"):
        with pytest.raises(AccessDenied):
            agent.call(name, {})


def test_the_cli_adapter_enforces_roles_and_cannot_promote(env: Env) -> None:
    with pytest.raises(AccessDenied):
        CliToolAdapter(_ctx(env, INES, "operator"))  # Ines does not hold the operator role
    operator = CliToolAdapter(_ctx(env, OMAR, "operator"))
    assert "start_pipeline" in operator.names() and "decide_promotion" not in operator.names()
    approver = CliToolAdapter(_ctx(env, ADA, "approver"))
    assert "decide_promotion" in approver.names() and "promote" not in approver.names()
    with pytest.raises(AccessDenied):
        CliToolAdapter(_ctx(env, ADA, "executor"))


def test_the_mcp_endpoint_refuses_a_request_under_another_host_name(env: Env) -> None:
    """DNS rebinding: a page on another site makes the browser call this endpoint under its own name."""
    import httpx

    app = create_app(env.service, identities_path=IDENTITIES, embedded_worker=False)
    hello = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2025-03-26",
            "capabilities": {},
            "clientInfo": {"name": "test", "version": "0"},
        },
    }
    headers = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}
    with serve_in_thread(app) as base_url:
        allowed = httpx.post(f"{base_url}/tools/mcp", json=hello, headers=headers, timeout=10)
        refused = httpx.post(
            f"{base_url}/tools/mcp",
            json=hello,
            headers={**headers, "Host": "rebound.example"},
            timeout=10,
        )
    assert allowed.status_code == 200, allowed.text
    assert refused.status_code in (403, 421), refused.status_code
