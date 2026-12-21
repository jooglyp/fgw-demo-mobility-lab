# Observability

Synthetic data. What exists is local: spans written to files, an audit table and two health routes. Export to a collector and alerting are design only.

## What is implemented and tested

| Signal | Where | Notes |
| --- | --- | --- |
| Traces | OpenTelemetry SDK. Spans are written as JSON lines to `var/traces/spans-<service>-<pid>.jsonl` | One trace per question. A batch run keeps one trace across the API, the worker and the executor: the trace context is stored with the run and continued by whoever picks it up, also after a restart |
| Span names | `question.ask`, `question.screen`, `question.route`, `model.call`, `tool.<name>`, `question.explain`, `pipeline.submit`, `pipeline.job`, `approval.decide`, `executor.promote` | `model.call` carries the model id, its role (router or explain) and token counts. `tool.<name>` carries the role and, on a refusal, the reason code |
| What spans never hold | Question text, model output, tool results | Attributes are short scalars. A longer value is replaced by its length. Tested in `tests/regression/test_question_path.py` and `tests/integration/test_api_and_telemetry.py` |
| Audit trail | Table `audit`: event, actor, run id, trace id, time, a small detail record | Batch events: `pipeline.submitted`, one per pipeline step, `promotion.proposed`, `decision.recorded`, `promotion.applied`, `promotion.duplicate`, `promotion.refused`, `pipeline.failed`. Question events: `question.received`, `question.screened`, `question.routed`, `tool.completed`, `explanation.context`, `explanation.checked`, `question.finished` with the end state and reason code. None holds the question text |
| Usage per question | Stored with the run: steps, model calls, tool calls, tokens, seconds, assumed spend | The spend uses two invented prices and exists so that a budget can be enforced |
| Health | `/healthz` (the process answers), `/readyz` (store reachable, worker alive, whether a model is promoted) | The worker writes a heartbeat file that the compose health check reads |
| Local summary | `uv run mobility-lab trace` | Count, errors, median and 95th percentile per span name; model and tool call totals |

## A sample trace

One scenario question with the test double in place of a language model, printed by `uv run mobility-lab trace --trace-id <id>`:

```text
trace 5810290e2935f7ed63eb78b53e5ab21f
  - question.ask [cli] 193.6 ms UNSET run.status=answered
    - question.screen [cli] 0.071 ms UNSET
    - question.route [cli] 29.458 ms UNSET
      - model.call [cli] 0.182 ms UNSET model.id=scripted-double/1 model.role=router tokens.input=999 tokens.output=40 tool_calls.requested=0
    - tool.run_scenario [cli] 45.678 ms UNSET tool.name=run_scenario tool.role=analyst
    - question.explain [cli] 22.368 ms UNSET
      - model.call [cli] 0.106 ms UNSET model.id=scripted-double/1 model.role=explain tokens.input=779 tokens.output=121 tool_calls.requested=0
```

The times are from one laptop and one run. With the local language model the two `model.call` spans take seconds and everything else stays as it is.

## What is design only

- Export to a collector. The exporter is a file writer. Replacing it with an OTLP exporter is a change in `telemetry.init_tracing`; it has not been done or tested.
- Metrics. There are no counters or histograms, only what can be computed from spans and the audit table.
- Dashboards and alerts.
- Log shipping. The containers write to stdout; the Terraform example sends that to CloudWatch and has never been applied.

## Suggested alerts (design only)

These are starting points with no production history behind them.

| Condition | Why |
| --- | --- |
| Share of questions ending `failed` above a few percent over 15 minutes | The model or its endpoint has changed or is down |
| Share of answers shown as the plain report rises sharply | The model's wording stopped passing the number check. Answers are still correct, so this is a quality alert and not an outage |
| Any `promotion.refused` | Someone approved something the executor would not carry out. Worth a look every time |
| A run in `awaiting_approval` for longer than a working day | A model is waiting for a person |
| Worker heartbeat older than a minute | Batch jobs and promotions are not being processed |
| 95th percentile of `question.ask` above the budget's time limit | Runs are about to fail with `BUDGET_TIME` |
