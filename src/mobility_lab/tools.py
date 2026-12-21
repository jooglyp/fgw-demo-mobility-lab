"""One typed tool registry behind every way of calling a tool.

The interactive agent, the MCP endpoint and the command line all call
``ToolRegistry.call``. Arguments are validated as they were sent; an unknown
argument is an error. Who is calling comes from the tool context, never from
an argument. Each adapter exposes the tools its role may use and nothing else.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from . import pipeline
from .domain import (
    Decision,
    ForecastSpec,
    HistorySpec,
    PipelineRequest,
    Principal,
    ScenarioSpec,
    ToolResult,
    Value,
    result_id,
)
from .errors import AccessDenied, InvalidRequest
from .lab import Lab
from .scenario import bands_in_service, fmt, forecast_summary, run_scenario
from .telemetry import set_attrs, span

ROLES = ("analyst", "operator", "approver", "executor")


@dataclass
class ToolContext:
    lab: Lab
    principal: Principal
    role: str


class _Args(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NoArgs(_Args):
    pass


class RunArgs(_Args):
    run_id: str = Field(min_length=4, max_length=40)


class DecisionArgs(_Args):
    run_id: str = Field(min_length=4, max_length=40)
    action: Literal["approve", "reject"]
    artifact_version: str = Field(min_length=4, max_length=40)


class PromoteArgs(_Args):
    approval_id: str = Field(min_length=4, max_length=40)


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    args: type[BaseModel]
    roles: tuple[str, ...]
    read_only: bool
    run: Callable[[ToolContext, Any], dict[str, Any]]


def _describe_network(ctx: ToolContext, _args: NoArgs) -> dict[str, Any]:
    net = ctx.lab.network
    return {
        "operator": net.operator,
        "note": "Synthetic. The operator, routes and stops are invented.",
        "bands": {
            b.name: {"day_type": b.day_type, "first_hour": b.first_hour, "last_hour": b.last_hour}
            for b in net.bands.values()
        },
        "routes": [
            {"route_id": r.route_id, "name": r.name, "seats": r.seats, "headways": r.headways}
            for r in net.routes
        ],
    }


def _run_scenario(ctx: ToolContext, args: ScenarioSpec) -> dict[str, Any]:
    serving = ctx.lab.serving()
    result = run_scenario(
        args,
        ctx.lab.network,
        serving.block,
        serving.interval_factors,
        serving.model_version,
        serving.demand.sha256,
    )
    return result.model_dump()


def _forecast_summary(ctx: ToolContext, args: ForecastSpec) -> dict[str, Any]:
    serving = ctx.lab.serving()
    result = forecast_summary(
        args,
        ctx.lab.network,
        serving.block,
        serving.interval_factors,
        serving.model_version,
        serving.demand.sha256,
    )
    return result.model_dump()


def _history(ctx: ToolContext, args: HistorySpec, tool: str) -> ToolResult:
    lab = ctx.lab
    lab.network.route(args.route_id)
    dataset, first, last = lab.history_window(args.weeks)
    bands = bands_in_service(lab.network, args.route_id, args.band)
    weeks = Value(
        id="weeks",
        label="weeks looked at",
        value=args.weeks,
        unit="weeks",
        display=str(args.weeks),
        kind="input",
    )
    if tool == "history_total":
        total = sum(
            lab.store.history_total(
                dataset, args.route_id, first, last, b.day_offsets(), b.first_hour, b.last_hour
            )
            for b in bands
        )
        values = [
            Value(
                id="total_boardings",
                label="boardings counted",
                value=total,
                unit="boardings",
                display=str(total),
                kind="history",
            ),
            weeks,
        ]
    else:
        means: dict[int, float] = {}
        for b in bands:
            for hour, mean in lab.store.hourly_means(
                dataset, args.route_id, first, last, b.day_offsets(), b.first_hour, b.last_hour
            ):
                means[hour] = max(means.get(hour, 0.0), mean)
        if not means:
            raise InvalidRequest(code="NO_SERVICE_IN_BAND")
        hour = min(means, key=lambda h: (-means[h], h))  # the earliest hour wins a tie
        values = [
            Value(
                id="busiest_hour",
                label="start of the busiest hour",
                value=hour,
                unit="hour of day",
                display=str(hour),
                kind="history",
            ),
            Value(
                id="mean_boardings",
                label="average boardings in that hour",
                value=round(means[hour], 1),
                unit="boardings per hour",
                display=fmt(means[hour]),
                kind="history",
            ),
            weeks,
        ]
    payload = args.model_dump()
    return ToolResult(
        result_id=result_id(tool, payload, None, dataset),
        tool=tool,
        spec=payload,
        model_version=None,
        rule_version=None,
        data_sha256=dataset,
        values=values,
        assumptions=[
            "Counts come from the ingested table of hourly boardings. No model is involved."
        ],
    )


def _history_total(ctx: ToolContext, args: HistorySpec) -> dict[str, Any]:
    return _history(ctx, args, "history_total").model_dump()


def _busiest_hour(ctx: ToolContext, args: HistorySpec) -> dict[str, Any]:
    return _history(ctx, args, "busiest_hour").model_dump()


def _start_pipeline(ctx: ToolContext, args: PipelineRequest) -> dict[str, Any]:
    return {"run_id": pipeline.start(ctx.lab, args, ctx.principal)}


def _pipeline_status(ctx: ToolContext, args: RunArgs) -> dict[str, Any]:
    run = ctx.lab.store.get_run(args.run_id)
    if run["kind"] != "pipeline":
        raise InvalidRequest(code="NOT_A_PIPELINE_RUN")
    return {
        "run_id": run["run_id"],
        "status": run["status"],
        "requested_by": run["requested_by"],
        "steps": run["state"]["steps"],
        "outcome": run["outcome"],
        "trace_id": run["trace_id"],
    }


def _decide(ctx: ToolContext, args: DecisionArgs) -> dict[str, Any]:
    approval_id = pipeline.decide(
        ctx.lab,
        args.run_id,
        ctx.principal,
        Decision(action=args.action, artifact_version=args.artifact_version),
    )
    return {"approval_id": approval_id}


def _promote(ctx: ToolContext, args: PromoteArgs) -> dict[str, Any]:
    return pipeline.promote(ctx.lab, args.approval_id)


class ToolRegistry:
    def __init__(self, tools: list[Tool]) -> None:
        self._tools = {t.name: t for t in tools}

    def get(self, name: str) -> Tool:
        if name not in self._tools:
            raise InvalidRequest(code="UNKNOWN_TOOL")
        return self._tools[name]

    def for_role(self, role: str, *, read_only: bool | None = None) -> list[Tool]:
        return [
            t
            for t in self._tools.values()
            if role in t.roles and (read_only is None or t.read_only == read_only)
        ]

    def call(self, name: str, ctx: ToolContext, raw_args: dict[str, Any]) -> dict[str, Any]:
        tool = self.get(name)
        if ctx.role not in tool.roles:
            raise AccessDenied(code="TOOL_NOT_ALLOWED_FOR_ROLE")
        try:
            args = tool.args.model_validate(raw_args)
        except ValidationError:
            raise InvalidRequest(code="INVALID_TOOL_ARGUMENTS") from None
        with span(f"tool.{name}", **{"tool.name": name, "tool.role": ctx.role}) as current:
            try:
                out = tool.run(ctx, args)
            except InvalidRequest as exc:
                set_attrs(current, **{"error.code": exc.code})
                raise
            return out


READ = ("analyst", "operator", "approver")
REGISTRY = ToolRegistry(
    [
        Tool(
            "describe_network",
            "Routes, bands and headways of the fictional network.",
            NoArgs,
            READ,
            True,
            _describe_network,
        ),
        Tool(
            "run_scenario",
            "Apply the scenario rule to one route.",
            ScenarioSpec,
            READ,
            True,
            _run_scenario,
        ),
        Tool(
            "forecast_summary",
            "Forecast boardings of one route for one week.",
            ForecastSpec,
            READ,
            True,
            _forecast_summary,
        ),
        Tool(
            "history_total",
            "Boardings of one route in past weeks.",
            HistorySpec,
            READ,
            True,
            _history_total,
        ),
        Tool(
            "busiest_hour",
            "The busiest hour of one route in past weeks.",
            HistorySpec,
            READ,
            True,
            _busiest_hour,
        ),
        Tool(
            "pipeline_status",
            "State of one batch run.",
            RunArgs,
            ("operator", "approver"),
            True,
            _pipeline_status,
        ),
        Tool(
            "start_pipeline",
            "Start a batch run: ingest, train, evaluate, propose.",
            PipelineRequest,
            ("operator",),
            False,
            _start_pipeline,
        ),
        Tool(
            "decide_promotion",
            "Approve or reject the artifact a batch run proposes.",
            DecisionArgs,
            ("approver",),
            False,
            _decide,
        ),
        Tool(
            "promote",
            "Carry out an approved promotion.",
            PromoteArgs,
            ("executor",),
            False,
            _promote,
        ),
    ]
)


class AgentToolAdapter:
    """What the interactive question path may call: read-only tools, as an analyst."""

    def __init__(self, ctx: ToolContext, registry: ToolRegistry = REGISTRY) -> None:
        self._ctx = ToolContext(lab=ctx.lab, principal=ctx.principal, role="analyst")
        self._registry = registry

    def names(self) -> list[str]:
        return [t.name for t in self._registry.for_role("analyst", read_only=True)]

    def call(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        if name not in self.names():
            raise AccessDenied(code="TOOL_NOT_ALLOWED_FOR_ROLE")
        return self._registry.call(name, self._ctx, args)


class CliToolAdapter:
    """The command line. The caller's roles decide what is offered; the executor role is never offered."""

    def __init__(self, ctx: ToolContext, registry: ToolRegistry = REGISTRY) -> None:
        if ctx.role not in ("analyst", "operator", "approver"):
            raise AccessDenied(code="ROLE_NOT_AVAILABLE_ON_THIS_ADAPTER")
        if ctx.role not in ctx.principal.roles:
            raise AccessDenied(code="ROLE_NOT_HELD")
        self._ctx = ctx
        self._registry = registry

    def names(self) -> list[str]:
        return [t.name for t in self._registry.for_role(self._ctx.role)]

    def call(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        return self._registry.call(name, self._ctx, args)
