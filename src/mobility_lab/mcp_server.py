"""MCP adapter: the read-only analyst tools over streamable HTTP.

It exposes exactly the tools the registry marks read-only for the analyst role
and calls them through the registry, so the argument checks are the ones every
other adapter gets. The caller is a fixed demo identity; the endpoint offers no
tool that writes.
"""

from __future__ import annotations

from typing import Any

from mcp.server.mcpserver import Context, MCPServer
from mcp.server.transport_security import TransportSecuritySettings

from .domain import Principal
from .lab import Lab
from .tools import REGISTRY, ToolContext, ToolRegistry

MCP_ROLE = "analyst"
MCP_PRINCIPAL = Principal(principal_id="mcp-client", roles=["analyst"])
EXPOSED = ("busiest_hour", "describe_network", "forecast_summary", "history_total", "run_scenario")


def build_mcp(
    lab: Lab, registry: ToolRegistry = REGISTRY, allowed_hosts: list[str] | None = None
) -> tuple[MCPServer, Any]:
    """Return the MCP server and its ASGI app (streamable HTTP at ``/mcp``)."""
    allowed = sorted(t.name for t in registry.for_role(MCP_ROLE, read_only=True))
    if allowed != sorted(EXPOSED):
        raise RuntimeError(f"MCP tools {sorted(EXPOSED)} do not match the registry {allowed}")
    server = MCPServer(
        "mobility-lab", instructions="Read-only scenario and forecast tools. Synthetic data."
    )

    def call(name: str, ctx: Context, parsed: dict[str, Any]) -> dict[str, Any]:
        # Validate the arguments exactly as the caller sent them. The MCP layer drops unknown
        # arguments before the tool function runs; the registry must see them to reject them.
        raw = (ctx.request_context.params or {}).get("arguments")
        args = dict(raw) if isinstance(raw, dict) else parsed
        return registry.call(
            name, ToolContext(lab=lab, principal=MCP_PRINCIPAL, role=MCP_ROLE), args
        )

    @server.tool(name="describe_network", description=registry.get("describe_network").description)
    def describe_network(ctx: Context) -> dict[str, Any]:
        return call("describe_network", ctx, {})

    @server.tool(name="run_scenario", description=registry.get("run_scenario").description)
    def run_scenario(
        route_id: str,
        band: str,
        ctx: Context,
        headway_factor: float | None = None,
        headway_minutes: float | None = None,
        week: int = 1,
    ) -> dict[str, Any]:
        return call(
            "run_scenario",
            ctx,
            {
                "route_id": route_id,
                "band": band,
                "headway_factor": headway_factor,
                "headway_minutes": headway_minutes,
                "week": week,
            },
        )

    @server.tool(name="forecast_summary", description=registry.get("forecast_summary").description)
    def forecast_summary(route_id: str, band: str, ctx: Context, week: int = 1) -> dict[str, Any]:
        return call("forecast_summary", ctx, {"route_id": route_id, "band": band, "week": week})

    @server.tool(name="history_total", description=registry.get("history_total").description)
    def history_total(route_id: str, band: str, ctx: Context, weeks: int = 4) -> dict[str, Any]:
        return call("history_total", ctx, {"route_id": route_id, "band": band, "weeks": weeks})

    @server.tool(name="busiest_hour", description=registry.get("busiest_hour").description)
    def busiest_hour(route_id: str, band: str, ctx: Context, weeks: int = 4) -> dict[str, Any]:
        return call("busiest_hour", ctx, {"route_id": route_id, "band": band, "weeks": weeks})

    security = TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=allowed_hosts or ["127.0.0.1:*", "localhost:*"],
        allowed_origins=["http://127.0.0.1:*", "http://localhost:*"],
    )
    app = server.streamable_http_app(
        stateless_http=True, json_response=True, transport_security=security
    )
    return server, app
