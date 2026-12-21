"""The HTTP routes, their status codes, and what the traces hold."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from mobility_lab import telemetry
from mobility_lab.api.app import create_app
from tests.conftest import IDENTITIES, SCENARIO, Env


def _as(user: str) -> dict[str, str]:
    return {"X-Demo-User": user}


@pytest.fixture
def client(env: Env) -> Iterator[TestClient]:
    app = create_app(
        env.service, identities_path=IDENTITIES, embedded_worker=False, embedded_mcp=False
    )
    with TestClient(app) as http:
        yield http


def test_health_and_readiness(client: TestClient) -> None:
    assert client.get("/healthz").json() == {"status": "alive"}
    ready = client.get("/readyz")
    assert ready.status_code == 200
    assert ready.json()["checks"] == {"store": True, "model_promoted": True, "worker": "external"}


def test_the_lab_screen_is_served_and_says_the_data_is_synthetic(client: TestClient) -> None:
    page = client.get("/")
    assert page.status_code == 200
    assert "synthetic" in page.text.lower()


def test_an_unknown_demo_user_is_refused(client: TestClient) -> None:
    assert client.get("/api/network").status_code == 403
    response = client.post("/api/questions", json={"text": SCENARIO}, headers=_as("nobody"))
    assert response.status_code == 403
    assert response.json() == {"error": "UNKNOWN_DEMO_USER"}


def test_a_question_is_answered_and_can_be_read_back_with_its_chart(client: TestClient) -> None:
    asked = client.post("/api/questions", json={"text": SCENARIO}, headers=_as("analyst-ines"))
    assert asked.status_code == 200
    body = asked.json()
    assert body["status"] == "answered" and body["tool"] == "run_scenario"
    again = client.get(f"/api/questions/{body['run_id']}", headers=_as("analyst-ines"))
    assert again.json()["result"] == body["result"]
    chart = client.get(f"/api/questions/{body['run_id']}/chart.svg", headers=_as("analyst-ines"))
    assert chart.status_code == 200
    assert chart.headers["content-type"].startswith("image/svg+xml")
    assert "Synthetic data" in chart.text and body["footer"]["result_id"] in chart.text


def test_a_declined_question_has_no_chart_and_an_unknown_one_is_not_found(
    client: TestClient,
) -> None:
    asked = client.post(
        "/api/questions",
        json={"text": "Why did boardings fall on R1 last month?"},
        headers=_as("analyst-ines"),
    ).json()
    assert asked["status"] == "declined"
    chart = client.get(f"/api/questions/{asked['run_id']}/chart.svg", headers=_as("analyst-ines"))
    assert chart.status_code == 404
    assert client.get("/api/questions/q_missing", headers=_as("analyst-ines")).status_code == 404


def test_question_bodies_with_extra_fields_or_no_text_are_rejected(client: TestClient) -> None:
    for body in ({"text": SCENARIO, "route_id": "R1"}, {"text": ""}, {}):
        assert (
            client.post("/api/questions", json=body, headers=_as("analyst-ines")).status_code == 422
        )


def test_only_an_operator_starts_a_batch_run_and_only_an_approver_decides(
    client: TestClient, env: Env
) -> None:
    refused = client.post("/api/pipeline/runs", json={}, headers=_as("analyst-ines"))
    assert refused.status_code == 403
    started = client.post(
        "/api/pipeline/runs", json={"candidate": "hour_only"}, headers=_as("operator-omar")
    )
    assert started.status_code == 202
    run_id = started.json()["run_id"]
    env.service.drain()
    view = client.get(f"/api/pipeline/runs/{run_id}", headers=_as("operator-omar")).json()
    assert view["status"] == "no_change"
    decision = client.post(
        f"/api/pipeline/runs/{run_id}/decision",
        json={"action": "approve", "artifact_version": "pr-000000000000"},
        headers=_as("operator-omar"),
    )
    assert decision.status_code == 403
    late = client.post(
        f"/api/pipeline/runs/{run_id}/decision",
        json={"action": "approve", "artifact_version": "pr-000000000000"},
        headers=_as("approver-ada"),
    )
    assert late.status_code == 400, "a run that proposes nothing cannot be approved"
    assert late.json() == {"error": "RUN_NOT_AWAITING_APPROVAL"}
    audit = client.get(f"/api/pipeline/runs/{run_id}/audit", headers=_as("operator-omar")).json()
    assert audit and all("ts" in row for row in audit)


def test_the_trace_of_a_question_names_each_step_and_holds_no_question_text(env: Env) -> None:
    before = len(telemetry.memory_spans())
    secret = "What happens on R2 in the am peak if buses run every 9 minutes? zebra-marker"
    out = env.ask(secret)
    spans = telemetry.memory_spans()[before:]
    names = {s.name for s in spans}
    assert {"question.ask", "question.screen", "question.route", "model.call"} <= names
    trace_ids = {format(s.context.trace_id, "032x") for s in spans if s.context}
    assert trace_ids == {out["trace_id"]}
    for s in spans:
        for value in (s.attributes or {}).values():
            assert "zebra-marker" not in str(value)
    stored = env.service.store.list_audit(out["run_id"])
    assert stored and all("zebra-marker" not in str(row) for row in stored)


def test_long_attribute_values_are_replaced_by_their_length() -> None:
    kept = telemetry.safe_attrs({"a": "short", "b": "x" * 5000, "c": {"k": 1}, "d": None})
    assert kept["a"] == "short" and kept["b"] == "<5000 chars withheld>"
    assert kept["c"] == "<dict withheld>" and "d" not in kept


def test_the_trace_summary_counts_model_and_tool_calls(env: Env, tmp_path) -> None:  # type: ignore[no-untyped-def]
    telemetry.init_tracing("tests-file", tmp_path)
    try:
        env.ask()
        env.ask("Why did boardings fall on R1 last month?")
    finally:
        telemetry.init_tracing("tests", None)
    summary = telemetry.summarise(telemetry.load_spans(tmp_path))
    assert summary["tool_calls"] == 1 and summary["tool_errors"] == 0
    assert summary["model_calls"] == 3, "router twice, explanation once"
    assert summary["spans"]["question.ask"]["count"] == 2
