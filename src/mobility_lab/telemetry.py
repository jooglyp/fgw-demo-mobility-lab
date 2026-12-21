"""Tracing.

One trace follows a run through the API, the supervisor, model calls, MCP
tool calls, the review decision and the executor. Spans are written to local
JSONL files. Span attributes carry identifiers, counts, versions and reason
codes only. ``safe_attrs`` enforces that: free text never becomes an attribute.
"""

from __future__ import annotations

import json
import os
import threading
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from opentelemetry import context as otel_context
from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor, SpanExporter, SpanExportResult
from opentelemetry.trace import Span, Status, StatusCode
from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator

_PROPAGATOR = TraceContextTextMapPropagator()
_MAX_ATTR_CHARS = 120


class JsonlSpanExporter(SpanExporter):
    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.Lock()
        path.parent.mkdir(parents=True, exist_ok=True)

    def export(self, spans: Sequence[ReadableSpan]) -> SpanExportResult:
        lines = []
        for span in spans:
            ctx = span.get_span_context()
            if ctx is None:
                continue
            lines.append(
                json.dumps(
                    {
                        "trace_id": f"{ctx.trace_id:032x}",
                        "span_id": f"{ctx.span_id:016x}",
                        "parent_id": f"{span.parent.span_id:016x}" if span.parent else None,
                        "name": span.name,
                        "service": span.resource.attributes.get("service.name"),
                        "start_ns": span.start_time,
                        "end_ns": span.end_time,
                        "duration_ms": round(
                            ((span.end_time or 0) - (span.start_time or 0)) / 1e6, 3
                        ),
                        "status": span.status.status_code.name,
                        "attributes": dict(span.attributes or {}),
                    },
                    sort_keys=True,
                )
            )
        with self._lock, self.path.open("a", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")
        return SpanExportResult.SUCCESS

    def shutdown(self) -> None:
        return None


class MemorySpanExporter(SpanExporter):
    def __init__(self) -> None:
        self.spans: list[ReadableSpan] = []

    def export(self, spans: Sequence[ReadableSpan]) -> SpanExportResult:
        self.spans.extend(spans)
        return SpanExportResult.SUCCESS

    def shutdown(self) -> None:
        return None


_provider: TracerProvider | None = None
_memory: MemorySpanExporter | None = None


def init_tracing(service: str, trace_dir: Path | None) -> None:
    """Set up the process tracer. With ``trace_dir=None`` spans are kept in memory (tests)."""
    global _provider, _memory
    provider = TracerProvider(resource=Resource.create({"service.name": service}))
    if trace_dir is None:
        _memory = MemorySpanExporter()
        provider.add_span_processor(SimpleSpanProcessor(_memory))
    else:
        path = trace_dir / f"spans-{service}-{os.getpid()}.jsonl"
        provider.add_span_processor(SimpleSpanProcessor(JsonlSpanExporter(path)))
    _provider = provider


def memory_spans() -> list[ReadableSpan]:
    return list(_memory.spans) if _memory else []


def _tracer() -> trace.Tracer:
    if _provider is None:
        init_tracing("mobility-lab", None)
    assert _provider is not None
    return _provider.get_tracer("mobility_lab")


def safe_attrs(attrs: dict[str, Any]) -> dict[str, Any]:
    """Keep only short scalar values. Anything long is replaced by its length."""
    out: dict[str, Any] = {}
    for key, value in attrs.items():
        if value is None:
            continue
        if isinstance(value, bool | int | float):
            out[key] = value
        elif isinstance(value, str):
            out[key] = value if len(value) <= _MAX_ATTR_CHARS else f"<{len(value)} chars withheld>"
        elif isinstance(value, list | tuple):
            out[key] = [str(v)[:_MAX_ATTR_CHARS] for v in value][:40]
        else:
            out[key] = f"<{type(value).__name__} withheld>"
    return out


@contextmanager
def span(name: str, traceparent: str | None = None, **attrs: Any) -> Iterator[Span]:
    """Start a span. ``traceparent`` continues a trace that began in another process."""
    parent = None
    if traceparent:
        active = trace.get_current_span().get_span_context()
        # Keep the active span as parent when it already belongs to the same trace.
        if not (active.is_valid and f"{active.trace_id:032x}" == trace_id_of(traceparent)):
            parent = _PROPAGATOR.extract({"traceparent": traceparent})
    token = otel_context.attach(parent) if parent is not None else None
    try:
        with _tracer().start_as_current_span(name, attributes=safe_attrs(attrs)) as current:
            try:
                yield current
            except Exception as exc:
                code = getattr(exc, "code", type(exc).__name__)
                current.set_attribute("error.code", str(code))
                current.set_status(Status(StatusCode.ERROR))
                raise
    finally:
        if token is not None:
            otel_context.detach(token)


def set_attrs(current: Span, **attrs: Any) -> None:
    for key, value in safe_attrs(attrs).items():
        current.set_attribute(key, value)


def current_traceparent() -> str | None:
    carrier: dict[str, str] = {}
    _PROPAGATOR.inject(carrier)
    return carrier.get("traceparent")


def trace_id_of(traceparent: str | None) -> str | None:
    if not traceparent:
        return None
    parts = traceparent.split("-")
    return parts[1] if len(parts) >= 3 else None


def load_spans(trace_dir: Path) -> list[dict[str, Any]]:
    spans: list[dict[str, Any]] = []
    for path in sorted(trace_dir.glob("spans-*.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                spans.append(json.loads(line))
    return spans


def percentile(values: list[float], q: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    pos = (len(ordered) - 1) * q
    lo, hi = int(pos), min(int(pos) + 1, len(ordered) - 1)
    return ordered[lo] + (ordered[hi] - ordered[lo]) * (pos - lo)


def summarise(spans: list[dict[str, Any]]) -> dict[str, Any]:
    """Latency and counts per span name, plus model and tool totals."""
    by_name: dict[str, list[dict[str, Any]]] = {}
    for s in spans:
        by_name.setdefault(s["name"], []).append(s)
    table = {}
    for name, group in sorted(by_name.items()):
        durations = [g["duration_ms"] for g in group]
        table[name] = {
            "count": len(group),
            "errors": sum(1 for g in group if g["status"] == "ERROR"),
            "p50_ms": round(percentile(durations, 0.5), 2),
            "p95_ms": round(percentile(durations, 0.95), 2),
        }
    model = by_name.get("model.call", [])
    return {
        "spans": table,
        "model_calls": len(model),
        "input_tokens": sum(int(m["attributes"].get("tokens.input", 0)) for m in model),
        "output_tokens": sum(int(m["attributes"].get("tokens.output", 0)) for m in model),
        "tool_calls": sum(v["count"] for k, v in table.items() if k.startswith("mcp.tool.")),
        "tool_errors": sum(v["errors"] for k, v in table.items() if k.startswith("mcp.tool.")),
    }
