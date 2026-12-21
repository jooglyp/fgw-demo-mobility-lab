"""The two paths of the application.

Interactive: ``ask`` takes one question and returns one answer in the same call.
Batch: ``start_pipeline`` queues a run and ``work_once`` advances queued runs.
The paths share the store and the promoted model, and nothing else.
"""

from __future__ import annotations

from typing import Any

from . import pipeline
from .clock import Clock
from .config import Settings
from .domain import Decision, PipelineRequest, Principal, Question, ToolResult
from .errors import (
    AccessDenied,
    AgentError,
    BudgetExceeded,
    InvalidRequest,
    MalformedOutput,
    NotFound,
)
from .explain import check, explain, plain_report, select_values
from .harness import HarnessConfig, RunBudget
from .lab import Lab
from .models.base import MeteredModel, ModelAdapter
from .policy import POLICY_VERSION, screen
from .router import resolve, route_question
from .telemetry import current_traceparent, set_attrs, span, trace_id_of
from .tools import AgentToolAdapter, ToolContext

MAX_JOB_ATTEMPTS = 3


class LabService:
    def __init__(
        self,
        settings: Settings,
        *,
        clock: Clock | None = None,
        model: ModelAdapter | None = None,
        harness: HarnessConfig | None = None,
        fault_hook: Any = None,
    ) -> None:
        self.lab = Lab(settings, clock=clock, model=model, harness=harness, fault_hook=fault_hook)
        self.settings = settings
        self.store = self.lab.store
        self.clock = self.lab.clock

    def close(self) -> None:
        self.lab.close()

    # -- interactive path ----------------------------------------------------------------
    def ask(self, question: Question, principal: Principal) -> dict[str, Any]:
        """Answer one question. Always returns an envelope; ``status`` says how it ended."""
        if "analyst" not in principal.roles:
            raise AccessDenied(code="ANALYST_ROLE_REQUIRED")
        lab = self.lab
        budget = RunBudget(lab.harness.limits)
        with span("question.ask") as current:
            traceparent = current_traceparent()
            trace_id = trace_id_of(traceparent)
            run_id = self.store.create_run(
                "question",
                principal.principal_id,
                self.clock.now(),
                traceparent=traceparent,
                trace_id=trace_id,
                state={"question": question.text},
                status="running",
            )
            set_attrs(current, **{"run.id": run_id})
            self._audit(
                run_id,
                trace_id,
                "question.received",
                principal.principal_id,
                {"chars": len(question.text)},
            )
            try:
                body = self._answer(question.text, principal, run_id, trace_id, budget)
            except BudgetExceeded as exc:
                body = {"status": "failed", "reason": exc.code}
            except MalformedOutput as exc:
                body = {"status": "failed", "reason": exc.code}
            except AgentError as exc:
                body = {"status": "failed", "reason": exc.code}
            except Exception as exc:
                # Only the class name is kept. A message could quote the question.
                body = {"status": "failed", "reason": f"UNEXPECTED_ERROR:{type(exc).__name__}"}
            envelope = {
                "run_id": run_id,
                "trace_id": trace_id,
                "status": body.pop("status"),
                "reason": body.pop("reason", None),
                **body,
                "usage": budget.snapshot(),
                "harness": lab.harness.manifest(lab.model.model_id),
            }
            set_attrs(
                current, **{"run.status": envelope["status"], "run.reason": envelope["reason"]}
            )
            self.store.update_run(
                run_id, self.clock.now(), status=envelope["status"], outcome=envelope
            )
            self._audit(
                run_id,
                trace_id,
                "question.finished",
                "service",
                {"status": envelope["status"], "reason": envelope["reason"]},
            )
        return envelope

    def _audit(
        self, run_id: str, trace_id: str | None, event: str, actor: str, detail: dict[str, Any]
    ) -> None:
        self.store.audit(
            event,
            actor=actor,
            now=self.clock.now(),
            run_id=run_id,
            trace_id=trace_id,
            detail=detail,
        )

    def _answer(
        self, text: str, principal: Principal, run_id: str, trace_id: str | None, budget: RunBudget
    ) -> dict[str, Any]:
        lab = self.lab
        harness = lab.harness
        with span("question.screen"):
            screening = screen(text)
        self._audit(
            run_id,
            trace_id,
            "question.screened",
            "policy",
            {
                "allowed": screening.allowed,
                "codes": list(screening.codes),
                "policy": POLICY_VERSION,
            },
        )
        if not screening.allowed:
            return {"status": "blocked", "reason": ",".join(screening.codes)}

        model = MeteredModel(lab.model, budget)
        budget.step()
        with span("question.route"):
            draft, attempts = route_question(
                model, text, lab.network, harness.router_prompt, harness.limits.max_output_retries
            )
        known_routes = {r.route_id for r in lab.network.routes}
        self._audit(
            run_id,
            trace_id,
            "question.routed",
            "router",
            {
                "intent": draft.intent,
                # The draft is model output and not yet checked. Only an id of the network is
                # written to the trail.
                "route_id": draft.route_id if draft.route_id in known_routes else None,
                "band": draft.band,
                "attempts": attempts,
            },
        )
        routed_fields = {"intent": draft.intent, "draft": draft.model_dump()}
        try:
            routed = resolve(draft, text, lab.network)
        except InvalidRequest as exc:
            return {"status": "declined", "reason": exc.code, **routed_fields}

        budget.step()
        budget.tool_call()
        adapter = AgentToolAdapter(ToolContext(lab=lab, principal=principal, role="analyst"))
        request = routed.spec.model_dump()
        try:
            result = ToolResult.model_validate(adapter.call(routed.tool, request))
        except InvalidRequest as exc:
            return {
                "status": "declined",
                "reason": exc.code,
                **routed_fields,
                "tool": routed.tool,
                "request": request,
            }
        self._audit(
            run_id,
            trace_id,
            "tool.completed",
            "tool",
            {
                "tool": result.tool,
                "result_id": result.result_id,
                "model_version": result.model_version,
            },
        )

        route_name = lab.network.route(request["route_id"]).name
        plain = plain_report(result, route_name)
        allowed, record = select_values(result)
        self._audit(run_id, trace_id, "explanation.context", "service", {"values": record})
        explanation: dict[str, Any] = {"source": "plain_report", "sentences": plain, "rejected": []}
        if harness.explanation_mode == "assisted":
            budget.step()
            try:
                with span("question.explain"):
                    written, allowed, _attempts = explain(
                        model,
                        result,
                        route_name,
                        harness.explain_prompt,
                        harness.limits.max_output_retries,
                    )
                issues = check(written, result, allowed)
                if issues:
                    explanation["rejected"] = [{"code": c, "detail": d} for c, d in issues]
                else:
                    explanation = {
                        "source": "assisted",
                        "sentences": [s.model_dump() for s in written.sentences],
                        "rejected": [],
                    }
            except (MalformedOutput, BudgetExceeded) as exc:
                explanation["rejected"] = [{"code": exc.code, "detail": ""}]
            self._audit(
                run_id,
                trace_id,
                "explanation.checked",
                "validator",
                {
                    "source": explanation["source"],
                    "codes": [r["code"] for r in explanation["rejected"]],
                },
            )
        return {
            "status": "answered",
            **routed_fields,
            "tool": routed.tool,
            "request": request,
            "result": result.model_dump(),
            "explanation": explanation,
            "plain_report": plain,
            "footer": {
                "result_id": result.result_id,
                "model_version": result.model_version,
                "rule_version": result.rule_version,
                "assumptions": result.assumptions,
                "notes": result.notes,
            },
        }

    def answer(self, run_id: str, viewer: Principal) -> dict[str, Any]:
        run = self.store.get_run(run_id)
        if run["kind"] != "question":
            raise NotFound(code="RUN_NOT_FOUND")
        if viewer.principal_id != run["requested_by"] and "operator" not in viewer.roles:
            raise AccessDenied(code="NOT_ALLOWED")
        return {**run["outcome"], "question": run["state"].get("question")}

    # -- batch path ----------------------------------------------------------------------
    def start_pipeline(self, request: PipelineRequest, principal: Principal) -> str:
        return pipeline.start(self.lab, request, principal)

    def decide(self, run_id: str, principal: Principal, decision: Decision) -> str:
        return pipeline.decide(self.lab, run_id, principal, decision)

    def pipeline_view(self, run_id: str, viewer: Principal) -> dict[str, Any]:
        if not {"operator", "approver"} & set(viewer.roles):
            raise AccessDenied(code="NOT_ALLOWED")
        run = self.store.get_run(run_id)
        if run["kind"] != "pipeline":
            raise NotFound(code="RUN_NOT_FOUND")
        view: dict[str, Any] = {
            "run_id": run_id,
            "status": run["status"],
            "requested_by": run["requested_by"],
            "trace_id": run["trace_id"],
            "steps": run["state"]["steps"],
            "outcome": run["outcome"],
            "approvals": [
                {k: a[k] for k in ("approval_id", "reviewer", "action", "state", "expires_at")}
                for a in self.store.approvals_for_run(run_id)
            ],
        }
        evaluate = run["state"]["steps"].get("evaluate")
        if evaluate:
            report = self.store.get_artifact(evaluate["benchmark_id"])
            view["benchmark"] = {
                name: {
                    "overall": m["pooled"]["overall"],
                    "by_fold": m["by_fold"],
                    "bands": {k: v for k, v in m["pooled"].items() if k.startswith("band:")},
                    "intervals": m["intervals"]["levels"],
                }
                for name, m in report["models"].items()
            }
        return view

    def list_pipeline_runs(self, viewer: Principal) -> list[dict[str, Any]]:
        if not {"operator", "approver"} & set(viewer.roles):
            raise AccessDenied(code="NOT_ALLOWED")
        return self.store.list_runs("pipeline")

    def model_view(self) -> dict[str, Any]:
        champion = self.store.champion()
        if champion is None:
            return {"promoted": False}
        artifact = self.store.get_artifact(champion["version"])
        return {
            "promoted": True,
            **champion,
            "kind": artifact["kind"],
            "features_version": artifact["features_version"],
            "origin_date": artifact["origin_date"],
            "data_sha256": artifact["data_sha256"],
            "interval_levels": sorted((artifact.get("intervals") or {}).get("factors") or {}),
        }

    def work_once(self, worker_id: str = "worker-1", kinds: tuple[str, ...] | None = None) -> bool:
        """Lease and process one batch job. Returns False when there was nothing to do."""
        job = self.store.lease_job(worker_id, self.clock.now(), kinds=kinds)
        if job is None:
            return False
        run = self.store.get_run(job["run_id"])
        try:
            with span(
                "pipeline.job",
                traceparent=run["traceparent"],
                **{
                    "run.id": job["run_id"],
                    "job.kind": job["kind"],
                    "job.attempt": job["attempts"],
                },
            ):
                if job["kind"] == "advance":
                    pipeline.advance(self.lab, job["run_id"])
                elif job["kind"] == "promote":
                    pipeline.finish_promotion(
                        self.lab, job["run_id"], job["payload"]["approval_id"]
                    )
                else:
                    raise InvalidRequest(code="UNKNOWN_JOB_KIND")
        except InvalidRequest as exc:
            # The same input would fail the same way. Not retried.
            self._fail(job, worker_id, exc.code)
            return True
        except Exception as exc:
            code = f"UNEXPECTED_ERROR:{type(exc).__name__}"
            if job["attempts"] >= MAX_JOB_ATTEMPTS:
                self._fail(job, worker_id, f"RETRIES_EXHAUSTED:{code}")
            else:
                self.store.requeue_job(job["job_id"], code)
            return True
        self.store.finish_job(job["job_id"], "done")
        return True

    def _fail(self, job: dict[str, Any], worker_id: str, code: str) -> None:
        run = self.store.get_run(job["run_id"])
        self.store.finish_job(job["job_id"], "failed", code[:120])
        self.store.update_run(
            job["run_id"],
            self.clock.now(),
            status="failed",
            outcome={**run["outcome"], "reason": code},
        )
        self.store.audit(
            "pipeline.failed",
            actor=worker_id,
            now=self.clock.now(),
            run_id=job["run_id"],
            trace_id=run["trace_id"],
            detail={"code": code, "attempts": job["attempts"]},
        )

    def drain(
        self, worker_id: str = "worker-1", max_jobs: int = 50, kinds: tuple[str, ...] | None = None
    ) -> int:
        done = 0
        while done < max_jobs and self.work_once(worker_id, kinds):
            done += 1
        return done
