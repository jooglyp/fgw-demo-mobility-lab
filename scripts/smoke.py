"""Container smoke test: one synthetic batch run and a few questions through the running stack.

Usage: python scripts/smoke.py http://127.0.0.1:8080 [--docker docker]

Checks, in order: readiness, a batch run that the worker takes to the point where a person
must approve, a refused decision by the operator who started the run, an approval by a
different person that promotes the model, a question answered from the promoted model, a
question that is declined, an unknown demo user, the tool list of the MCP endpoint, and the
user the containers run as. Exits non-zero on the first failed check.

It expects a fresh stack (`make smoke` starts one). Against a stack that already has a
promoted model, the batch run ends as `no_change` and the first check after it fails.
"""

from __future__ import annotations

import argparse
import asyncio
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import httpx
from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamable_http_client

ROOT = Path(__file__).resolve().parent.parent
QUESTION = {"text": "What happens on R2 in the am peak if buses run every 7 minutes?"}
DECLINED = {"text": "Why did boardings fall on R1 last month?"}
# Written out here, not imported: a tool added to the endpoint must fail this test.
MCP_TOOLS = [
    "busiest_hour",
    "describe_network",
    "forecast_summary",
    "history_total",
    "run_scenario",
]
SERVICES = ("api", "worker")


def check(condition: bool, label: str, detail: Any = "") -> None:
    print(
        f"  {'ok  ' if condition else 'FAIL'} {label}"
        + (f" ({detail})" if detail and not condition else "")
    )
    if not condition:
        sys.exit(1)


def as_user(name: str) -> dict[str, str]:
    return {"X-Demo-User": name}


def wait_ready(client: httpx.Client, seconds: float = 60) -> httpx.Response | None:
    deadline = time.monotonic() + seconds
    response = None
    while time.monotonic() < deadline:
        try:
            response = client.get("/readyz")
            if response.status_code == 200:
                return response
        except httpx.TransportError:
            pass
        time.sleep(0.5)
    return response


def wait_for(
    client: httpx.Client, run_id: str, user: str, done: set[str], seconds: float = 120
) -> dict[str, Any]:
    deadline = time.monotonic() + seconds
    view: dict[str, Any] = {}
    while time.monotonic() < deadline:
        view = client.get(f"/api/pipeline/runs/{run_id}", headers=as_user(user)).json()
        if view.get("status") in done:
            return view
        time.sleep(0.5)
    return view


def mcp_tools(base_url: str) -> tuple[list[str], bool]:
    """Tool names the MCP endpoint lists, and whether one read-only call returned an error."""

    async def go() -> tuple[list[str], bool]:
        async with (
            streamable_http_client(f"{base_url}/tools/mcp") as streams,
            ClientSession(streams[0], streams[1]) as session,
        ):
            await session.initialize()
            names = sorted(tool.name for tool in (await session.list_tools()).tools)
            result = await session.call_tool("describe_network", {})
            return names, bool(result.is_error)

    return asyncio.run(go())


def container_uid(docker: str, service: str) -> str:
    done = subprocess.run(
        [docker, "compose", "exec", "-T", service, "id", "-u"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=60,
    )
    return done.stdout.strip() or done.stderr.strip()


def container_python(docker: str, service: str, code: str) -> str:
    """Run a line of Python inside a running container and return what it printed."""
    done = subprocess.run(
        [docker, "compose", "exec", "-T", service, "python", "-c", code],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=60,
    )
    return done.stdout.strip() or done.stderr.strip()


WRITE_PROBE = (
    "import pathlib\n"
    "try:\n"
    "    pathlib.Path('/smoke-probe').write_text('x'); print('writable')\n"
    "except OSError:\n"
    "    print('read-only')"
)
CAPABILITIES = "print(next(line.split()[1] for line in open('/proc/self/status') if line.startswith('CapEff')))"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("base_url", nargs="?", default="http://127.0.0.1:8080")
    parser.add_argument("--docker", default="docker", help="docker command for the user check")
    args = parser.parse_args()
    base_url = args.base_url.rstrip("/")

    print(f"Smoke test against {base_url} (synthetic data)")
    with httpx.Client(base_url=base_url, timeout=30) as client:
        ready = wait_ready(client)
        check(
            ready is not None and ready.status_code == 200 and ready.json()["ready"],
            "service is ready",
            ready.text if ready is not None else "no answer",
        )

        omar, ada, ines = as_user("operator-omar"), as_user("approver-ada"), as_user("analyst-ines")
        started = client.post("/api/pipeline/runs", json={"candidate": "full"}, headers=omar)
        check(started.status_code == 202, "operator starts a batch run", started.text)
        run_id = started.json()["run_id"]
        view = wait_for(
            client, run_id, "approver-ada", {"awaiting_approval", "no_change", "failed"}
        )
        check(
            view.get("status") == "awaiting_approval",
            "worker takes the run to the approval step",
            {"status": view.get("status"), "reason": (view.get("outcome") or {}).get("reason")},
        )
        version = view["steps"]["gate"]["artifact_version"]
        body = {"action": "approve", "artifact_version": version}

        refused = client.post(f"/api/pipeline/runs/{run_id}/decision", json=body, headers=omar)
        check(
            refused.status_code == 403,
            "operator who started the run cannot approve it",
            refused.text,
        )

        approved = client.post(f"/api/pipeline/runs/{run_id}/decision", json=body, headers=ada)
        check(
            approved.status_code == 202, "approval by a different person is accepted", approved.text
        )
        view = wait_for(client, run_id, "approver-ada", {"promoted", "refused", "failed"})
        check(
            view.get("status") == "promoted",
            "approved model is promoted",
            {"status": view.get("status"), "reason": (view.get("outcome") or {}).get("reason")},
        )
        model = client.get("/api/model", headers=ines).json()
        check(
            model.get("promoted") is True and model.get("version") == version,
            "the model in service is the approved version",
            model,
        )

        answer = client.post("/api/questions", json=QUESTION, headers=ines).json()
        check(
            answer.get("status") == "answered",
            "scenario question is answered",
            {"status": answer.get("status"), "reason": answer.get("reason")},
        )
        check(
            answer["footer"]["model_version"] == version,
            "answer names the promoted model version",
            answer["footer"],
        )
        declined = client.post("/api/questions", json=DECLINED, headers=ines).json()
        check(
            declined.get("status") == "declined",
            "question about a cause is declined",
            {"status": declined.get("status"), "reason": declined.get("reason")},
        )

        unknown = client.post("/api/questions", json=QUESTION, headers=as_user("nobody-known"))
        check(unknown.status_code == 403, "unknown demo user is refused", unknown.text)

    names, is_error = mcp_tools(base_url)
    check(names == MCP_TOOLS, "MCP endpoint lists exactly the five read-only tools", names)
    check(not is_error, "a read-only tool call over MCP returns a result")

    for service in SERVICES:
        uid = container_uid(args.docker, service)
        check(uid.isdigit() and uid != "0", f"{service} container runs as a non-root user", uid)
        root_fs = container_python(args.docker, service, WRITE_PROBE)
        check(
            root_fs == "read-only",
            f"{service} container cannot write to its root file system",
            root_fs,
        )
        caps = container_python(args.docker, service, CAPABILITIES)
        check(caps.strip("0") == "", f"{service} container holds no Linux capability", caps)
    print("Smoke test passed.")


if __name__ == "__main__":
    main()
