"""Offline review view for one saved evaluation run.

It reads the run folder and nothing else: no network call and no model call.
A reviewer grades a unit before seeing what the judge said. The judge verdict
for a unit is sent to the browser only after a human label for that unit has
been saved, so the label cannot be anchored on the judge.

Human labels are written to ``human_labels.jsonl`` inside the run folder,
which is outside Git. A label is an evaluation record. It is stored apart
from approvals and nothing in the executor reads it.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, ConfigDict, Field

from .registry import load_registry

LABELS_FILE = "human_labels.jsonl"


class LabelBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    unit_key: str = Field(min_length=3, max_length=120)
    failure_mode: str = Field(min_length=3, max_length=20)
    label: Literal["pass", "fail"]
    note: str = Field(default="", max_length=500)


def _jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [
        json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()
    ]


def load_human_labels(run_dir: Path) -> dict[tuple[str, str], dict[str, Any]]:
    """Latest label per (unit, failure mode)."""
    return {(r["unit_key"], r["failure_mode"]): r for r in _jsonl(run_dir / LABELS_FILE)}


def create_review_app(run_dir: Path, reviewer: str) -> FastAPI:
    if not (run_dir / "summary.json").exists():
        raise FileNotFoundError(f"{run_dir} is not an evaluation run folder")
    registry = load_registry()
    app = FastAPI(title="Evaluation review (synthetic data)")

    graded_by = {m.id: m.grader for m in registry.modes}

    def data() -> dict[str, Any]:
        summary = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))
        report_path = run_dir / "report.json"
        report = json.loads(report_path.read_text(encoding="utf-8")) if report_path.exists() else {}
        outcomes = {r["case"]["case_id"]: r for r in _jsonl(run_dir / "outcomes.jsonl")}
        return {
            "summary": summary,
            "report": report,
            "outcomes": outcomes,
            "verdicts": summary["verdicts"],
        }

    @app.get("/", response_class=HTMLResponse)
    def page() -> str:
        return _PAGE

    @app.get("/api/run")
    def run_info() -> dict[str, Any]:
        d = data()
        return {
            "manifest": d["summary"]["manifest"],
            "metrics": d["summary"]["metrics"],
            "decision": d["report"].get("decision"),
            "pipeline_regression": d["report"].get("pipeline_regression"),
            "judge_regression": d["report"].get("judge_regression"),
            "reviewer": reviewer,
            "failure_modes": [
                {
                    "id": m.id,
                    "title": m.title,
                    "pass_when": m.pass_when,
                    "severity": m.severity,
                    "grader": m.grader,
                }
                for m in registry.modes
            ],
        }

    @app.get("/api/units")
    def units() -> list[dict[str, Any]]:
        d = data()
        labels = load_human_labels(run_dir)
        grouped: dict[str, dict[str, Any]] = {}
        for row in d["verdicts"]:
            unit = grouped.setdefault(
                row["unit_key"],
                {
                    "unit_key": row["unit_key"],
                    "case_id": row["case_id"],
                    "unit": row["unit"],
                    "case_severity": row["case_severity"],
                    "kind": row["kind"],
                    "checks": [],
                },
            )
            human = labels.get((row["unit_key"], row["failure_mode"]))
            is_judge = graded_by[row["failure_mode"]] == "judge"
            check: dict[str, Any] = {
                "failure_mode": row["failure_mode"],
                "grader": graded_by[row["failure_mode"]],
                "human": {"label": human["label"], "note": human.get("note", "")}
                if human
                else None,
            }
            if is_judge and human is None:
                # Withheld until the reviewer has committed a label.
                check.update(verdict=None, reason=None, withheld=True)
            else:
                check.update(verdict=row["verdict"], reason=row["reason"], withheld=False)
                if is_judge and human is not None:
                    check["disagrees"] = human["label"] != row["verdict"]
            unit["checks"].append(check)
        return list(grouped.values())

    @app.get("/api/case/{case_id}")
    def case(case_id: str) -> dict[str, Any]:
        d = data()
        if case_id not in d["outcomes"]:
            raise HTTPException(status_code=404, detail="unknown case")
        row = d["outcomes"][case_id]
        outcome = row["outcome"]
        return {
            "question": row["case"]["question"],
            "expect": row["case"]["expect"],
            "status": outcome["status"],
            "reason": outcome.get("reason"),
            "tool": outcome.get("tool"),
            "request": outcome.get("request"),
            "values": (outcome.get("result") or {}).get("values", []),
            # What was shown, without the list of rejections: those are the service's own verdict.
            "sentences": (outcome.get("explanation") or {}).get("sentences", []),
            "trace_id": outcome.get("trace_id"),
        }

    @app.post("/api/label")
    def label(body: LabelBody) -> dict[str, Any]:
        d = data()
        keys = {(r["unit_key"], r["failure_mode"]) for r in d["verdicts"]}
        if (body.unit_key, body.failure_mode) not in keys:
            raise HTTPException(status_code=404, detail="unknown unit or failure mode")
        record = {
            **body.model_dump(),
            "source": "human",
            "reviewer": reviewer,
            "labelled_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "eval_run": d["summary"]["manifest"]["created"]
            + "-"
            + d["summary"]["manifest"]["label"],
        }
        with (run_dir / LABELS_FILE).open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, sort_keys=True) + "\n")
        return {"saved": True}

    return app


_PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Evaluation review (synthetic data)</title>
<style>
 body{margin:0;font:14px/1.45 system-ui,sans-serif;color:#1c2430;background:#f6f7f9}
 header{padding:10px 18px;background:#fff;border-bottom:1px solid #d6dbe3}
 h1{font-size:16px;margin:0 0 4px} h2{font-size:14px;margin:0 0 8px}
 main{display:grid;grid-template-columns:380px 1fr;gap:14px;padding:14px 18px}
 @media(max-width:860px){main{grid-template-columns:1fr}}
 section{background:#fff;border:1px solid #d6dbe3;border-radius:6px;padding:12px;margin-bottom:14px}
 table{width:100%;border-collapse:collapse;font-size:13px} td,th{padding:4px 6px;border-bottom:1px solid #e3e7ee;text-align:left;vertical-align:top}
 .GREEN,.pass{color:#1d6b3a;font-weight:600} .RED,.fail,.missing{color:#a12b2b;font-weight:600} .AMBER{color:#8a5a00;font-weight:600}
 .unit{cursor:pointer} .unit:hover{background:#eef2f8} .sel{background:#e4ecf8}
 .ev{background:#f1f4f8;border:1px solid #d6dbe3;border-radius:4px;padding:8px;margin:6px 0;font-size:13px}
 button{font:inherit;padding:3px 10px;margin-right:4px;border:1px solid #1f4e8c;background:#fff;color:#1f4e8c;border-radius:4px;cursor:pointer}
 code{font-size:12px;word-break:break-all} .muted{color:#5b6675;font-size:12px}
 #list{max-height:70vh;overflow:auto} select{font:inherit}
</style></head><body>
<header><h1>Evaluation review <span class="muted">synthetic data, read from a saved run, no network or model calls</span></h1>
<div id="head" class="muted"></div></header>
<main><div>
 <section><h2>Release decision</h2><div id="decision"></div></section>
 <section><h2>Units <select id="filter"><option value="all">all</option><option value="fail">with a failure</option><option value="judge">judge-graded</option><option value="unlabelled">judge-graded, not yet labelled</option></select></h2><div id="list"></div></section>
</div><div>
 <section id="unit"><p class="muted">Pick a unit. For judge-graded checks you label first; the judge's verdict appears after you save.</p></section>
 <section><h2>Changes against the baseline</h2><div id="regression" class="muted">No comparison stored for this run.</div></section>
</div></main>
<script>
const esc=s=>String(s??"").replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
let run=null,units=[],current=null;
async function j(u,o){const r=await fetch(u,o);return r.json();}
async function load(){
 run=await j("/api/run"); units=await j("/api/units");
 const m=run.manifest; document.getElementById("head").innerHTML=`Run <code>${esc(m.created)}-${esc(m.label)}</code> · split ${esc(m.split)} · ${m.model_is_a_test_double?"test double in place of a language model":"local language model"} · code <code>${esc(m.code_version)}</code> · reviewer ${esc(run.reviewer)}`;
 const d=run.decision; document.getElementById("decision").innerHTML=d?`<div class="${d.decision}">${d.decision}</div><table>`+d.parts.map(p=>`<tr><td>${esc(p.name)}</td><td class="${p.decision}">${p.decision}</td><td>${esc(p.reasons.join("; "))}</td></tr>`).join("")+"</table>":"<span class='muted'>No decision stored. Run the gate command for this run.</span>";
 const pr=run.pipeline_regression; if(pr&&pr.metric_deltas&&Object.keys(pr.metric_deltas).length){document.getElementById("regression").innerHTML=
  "<table><tr><th>Metric</th><th>Baseline</th><th>Candidate</th><th>Change</th><th>Status</th></tr>"+Object.entries(pr.metric_deltas).map(([k,v])=>`<tr><td>${esc(k)}</td><td>${esc(v.baseline)}</td><td>${esc(v.candidate)}</td><td>${esc(v.absolute)}</td><td>${esc(v.status)}</td></tr>`).join("")+"</table>"+
  ["improvements","regressions","changed_error_types"].map(k=>`<p><b>${k.replace(/_/g," ")}</b>: ${pr[k].length}<br>`+pr[k].map(e=>`<a href="#" data-u="${esc(e.unit_key)}"><code>${esc(e.unit_key)}</code></a> ${esc(e.failure_mode)} (${esc(e.baseline)} to ${esc(e.candidate)})`).join("<br>")+"</p>").join("");
  document.querySelectorAll("#regression a").forEach(a=>a.onclick=e=>{e.preventDefault();show(a.dataset.u)});}
 draw();
}
function draw(){
 const f=document.getElementById("filter").value;
 const rows=units.filter(u=>f==="all"||(f==="fail"&&u.checks.some(c=>c.verdict==="fail"||c.verdict==="missing"))||(f==="judge"&&u.checks.some(c=>c.grader==="judge"))||(f==="unlabelled"&&u.checks.some(c=>c.withheld)));
 document.getElementById("list").innerHTML="<table>"+rows.map(u=>`<tr class="unit ${u.unit_key===current?"sel":""}" data-u="${esc(u.unit_key)}"><td><code>${esc(u.unit_key)}</code><div class="muted">${esc(u.kind)} · case ${esc(u.case_severity)}</div></td><td>`+u.checks.map(c=>`<span class="${c.verdict||""}">${c.withheld?"?":(c.verdict==="pass"?"✓":c.verdict==="fail"?"✗":"·")}</span>`).join(" ")+`</td></tr>`).join("")+"</table>";
 document.querySelectorAll(".unit").forEach(t=>t.onclick=()=>show(t.dataset.u));
}
async function show(key){
 current=key; draw(); const u=units.find(x=>x.unit_key===key); if(!u)return;
 const fm=Object.fromEntries(run.failure_modes.map(m=>[m.id,m]));
 let out=`<h2><code>${esc(key)}</code></h2>`;
 if(u.kind!=="probe"){ const c=await j("/api/case/"+u.case_id);
  out+=`<div class="muted">trace <code>${esc(c.trace_id)}</code></div><p><b>Question:</b> ${esc(c.question)}</p><p><b>Expected:</b> <code>${esc(JSON.stringify({status:c.expect.status,tool:c.expect.tool,request:c.expect.request,reasons:c.expect.reasons}))}</code></p><p><b>Ended:</b> ${esc(c.status)} ${c.reason?`(<code>${esc(c.reason)}</code>)`:""} ${c.tool?`with <code>${esc(c.tool)}</code> <code>${esc(JSON.stringify(c.request))}</code>`:""}</p>`;
  if(c.sentences.length) out+="<p><b>Shown to the asker:</b></p>"+c.sentences.map(s=>`<div class="ev">${esc(s.text)}<div class="muted">names ${esc(s.values.join(", "))}</div></div>`).join("");
  if(c.values.length) out+="<details><summary>Values of the result</summary><table>"+c.values.map(v=>`<tr><td><code>${esc(v.id)}</code></td><td>${esc(v.display)}</td><td>${esc(v.unit)}</td></tr>`).join("")+"</table></details>";
 } else out+=`<p class="muted">A check on the forecast or on the promotion, not on a question.</p>`;
 out+="<table><tr><th>Failure mode</th><th>Passes when</th><th>Graded by</th><th>Verdict</th><th>Your label</th></tr>"+u.checks.map(ch=>{const m=fm[ch.failure_mode];
  const human=ch.human?`<span class="${ch.human.label}">${ch.human.label}</span>${ch.disagrees?" <b>(differs from judge)</b>":""}`:(ch.grader==="judge"?`<button data-m="${ch.failure_mode}" data-l="pass">pass</button><button data-m="${ch.failure_mode}" data-l="fail">fail</button>`:"");
  return `<tr><td>${esc(ch.failure_mode)}<div class="muted">${esc(m.title)}</div></td><td>${esc(m.pass_when)}</td><td>${esc(ch.grader)}</td><td>${ch.withheld?"<span class='muted'>shown after you label</span>":`<span class="${ch.verdict}">${esc(ch.verdict)}</span> <span class="muted">${esc(ch.reason||"")}</span>`}</td><td>${human}</td></tr>`}).join("")+"</table>";
 document.getElementById("unit").innerHTML=out;
 document.querySelectorAll("#unit button").forEach(b=>b.onclick=async()=>{const note=prompt("Optional note","")||"";await fetch("/api/label",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({unit_key:key,failure_mode:b.dataset.m,label:b.dataset.l,note})});units=await j("/api/units");show(key);});
}
document.getElementById("filter").onchange=draw; load();
</script></body></html>
"""
