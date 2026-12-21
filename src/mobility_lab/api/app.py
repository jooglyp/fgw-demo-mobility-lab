"""FastAPI application: the interactive question path and the review screen for batch runs.

Local identity: the demo trusts the ``X-Demo-User`` header and looks the user
up in ``fixtures/identities.json``. That is acceptable only because the demo
binds to 127.0.0.1. The target design puts an authenticating entry point in
front and maps verified claims to the same ``Principal`` type.
"""

from __future__ import annotations

import json
import threading
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Header, Request
from fastapi.responses import FileResponse, JSONResponse, Response

from ..chart import scenario_svg
from ..domain import Decision, PipelineRequest, Principal, Question, ToolResult
from ..errors import AccessDenied, AgentError, ExecutionRefused, InvalidRequest, NotFound
from ..mcp_server import build_mcp
from ..service import LabService
from ..telemetry import span
from ..worker import run_worker

STATIC = Path(__file__).parent / "static"


def load_identities(path: Path) -> dict[str, dict[str, Any]]:
    return {row["principal_id"]: row for row in json.loads(path.read_text(encoding="utf-8"))}


def create_app(
    service: LabService,
    *,
    identities_path: Path,
    embedded_worker: bool = True,
    embedded_mcp: bool = True,
    mcp_allowed_hosts: list[str] | None = None,
) -> FastAPI:
    identities = load_identities(identities_path)
    mcp_server, mcp_app = (None, None)
    if embedded_mcp:
        mcp_server, mcp_app = build_mcp(service.lab, allowed_hosts=mcp_allowed_hosts)
    state: dict[str, Any] = {"worker": None, "stop": threading.Event()}

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        if embedded_worker:
            state["worker"] = threading.Thread(
                target=run_worker, args=(service, state["stop"]), daemon=True
            )
            state["worker"].start()
        try:
            if mcp_server is not None:
                async with mcp_server.session_manager.run():
                    yield
            else:
                yield
        finally:
            # Graceful shutdown: let the job in progress finish, then stop polling.
            state["stop"].set()
            if state["worker"] is not None:
                state["worker"].join(timeout=30)

    app = FastAPI(
        title="fgw-demo-mobility-lab (synthetic data)", version="0.1.0", lifespan=lifespan
    )
    if mcp_app is not None:
        app.mount("/tools", mcp_app)

    def principal(x_demo_user: str = Header(default="")) -> Principal:
        row = identities.get(x_demo_user)
        if row is None:
            raise AccessDenied(code="UNKNOWN_DEMO_USER")
        return Principal(principal_id=row["principal_id"], roles=row["roles"])

    @app.exception_handler(AgentError)
    async def _agent_error(_request: Request, exc: AgentError) -> JSONResponse:
        status = 500
        if isinstance(exc, NotFound):
            status = 404
        elif isinstance(exc, AccessDenied):
            status = 403
        elif isinstance(exc, ExecutionRefused):
            status = 409
        elif isinstance(exc, InvalidRequest):
            status = 400
        return JSONResponse(status_code=status, content={"error": exc.code})

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "alive"}

    @app.get("/readyz")
    def readyz() -> JSONResponse:
        """Ready means: the store answers and the batch worker is alive.

        A missing promoted model does not make the service unready. Questions that
        need a forecast are then declined with NO_MODEL_PROMOTED, which is reported here.
        """
        checks: dict[str, Any] = {}
        try:
            checks["store"] = service.store.ping()
            checks["model_promoted"] = service.store.champion() is not None
        except Exception:
            checks["store"] = False
        worker = state["worker"]
        checks["worker"] = "external" if not embedded_worker else bool(worker and worker.is_alive())
        ready = bool(checks.get("store")) and checks["worker"] is not False
        return JSONResponse(
            status_code=200 if ready else 503, content={"ready": ready, "checks": checks}
        )

    @app.get("/")
    def index() -> FileResponse:
        return FileResponse(STATIC / "lab.html")

    @app.get("/api/identities")
    def list_identities() -> list[dict[str, Any]]:
        return list(identities.values())

    @app.get("/api/network")
    def network(_who: Principal = Depends(principal)) -> dict[str, Any]:
        net = service.lab.network
        return {
            "operator": net.operator,
            "synthetic": True,
            "routes": [{"route_id": r.route_id, "name": r.name} for r in net.routes],
            "bands": list(net.bands),
        }

    @app.get("/api/model")
    def model(_who: Principal = Depends(principal)) -> dict[str, Any]:
        return service.model_view()

    # -- interactive path ----------------------------------------------------------------
    @app.post("/api/questions")
    def ask(body: Question, who: Principal = Depends(principal)) -> dict[str, Any]:
        with span("api.ask"):
            return service.ask(body, who)

    @app.get("/api/questions/{run_id}")
    def answer(run_id: str, who: Principal = Depends(principal)) -> dict[str, Any]:
        return service.answer(run_id, who)

    @app.get("/api/questions/{run_id}/chart.svg")
    def chart(run_id: str, who: Principal = Depends(principal)) -> Response:
        envelope = service.answer(run_id, who)
        if envelope.get("tool") != "run_scenario" or envelope.get("status") != "answered":
            raise NotFound(code="NO_CHART_FOR_THIS_ANSWER")
        result = ToolResult.model_validate(envelope["result"])
        route = service.lab.network.route(result.spec["route_id"])
        return Response(scenario_svg(result, route.name), media_type="image/svg+xml")

    # -- batch path ----------------------------------------------------------------------
    @app.post("/api/pipeline/runs", status_code=202)
    def start(body: PipelineRequest, who: Principal = Depends(principal)) -> dict[str, str]:
        with span("api.pipeline.start"):
            return {"run_id": service.start_pipeline(body, who)}

    @app.get("/api/pipeline/runs")
    def runs(who: Principal = Depends(principal)) -> list[dict[str, Any]]:
        return service.list_pipeline_runs(who)

    @app.get("/api/pipeline/runs/{run_id}")
    def run(run_id: str, who: Principal = Depends(principal)) -> dict[str, Any]:
        return service.pipeline_view(run_id, who)

    @app.post("/api/pipeline/runs/{run_id}/decision", status_code=202)
    def decide(run_id: str, body: Decision, who: Principal = Depends(principal)) -> dict[str, str]:
        with span("api.pipeline.decide", **{"run.id": run_id}):
            return {"approval_id": service.decide(run_id, who, body)}

    @app.get("/api/pipeline/runs/{run_id}/audit")
    def audit(run_id: str, who: Principal = Depends(principal)) -> list[dict[str, Any]]:
        service.pipeline_view(run_id, who)
        return service.store.list_audit(run_id)

    return app
