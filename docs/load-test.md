# Load test

Synthetic questions, scripted test double in place of a language model, one laptop. This measures the software around the model: the API, the screen, the router contract, the tools and the store. It says nothing about language model latency, and it is not a production measurement.

## How to run it

```bash
make load-test
# or: uv run python scripts/load_test.py --requests 200 --clients 8
```

The script starts the API in one process on a free local port with SQLite as the store. It runs one batch run and approves it through the service, so that a model is in service. Then eight clients send 200 questions from a fixed list: scenario, forecast, history and busiest-hour questions, questions that must be declined, and questions that must be blocked. The same questions are sent in the same order every time. The report is written to `var/load-test/report.json`.

## Result

Run on 2026-12-20, AMD Ryzen 7 8845HS, 12 logical processors available to WSL, nothing else running.

| Measure | Value |
| --- | --- |
| Requests, clients | 200, 8 |
| Wall time | 16.2 s |
| Throughput | 12.3 requests per second |
| Outcomes | 150 answered, 25 declined, 25 blocked |
| Failed requests | 0 |
| Spans with an error status | 0 |
| Time per request, as the client sees it | median 717 ms, 95th percentile 826 ms, maximum 1040 ms |
| First request, before the others start | 148 ms |

Time inside one question, from the trace spans:

| Span | Count | Median | 95th percentile |
| --- | --- | --- | --- |
| `question.ask` (the whole question in the service) | 201 | 567 ms | 661 ms |
| `question.screen` | 201 | 0.04 ms | 0.07 ms |
| `question.route` (draft and its validation) | 176 | 83 ms | 104 ms |
| `tool.run_scenario` | 76 | 4.6 ms | 6.4 ms |
| `tool.forecast_summary` | 25 | 4.3 ms | 5.1 ms |
| `tool.history_total` | 25 | 28 ms | 34 ms |
| `tool.busiest_hour` | 25 | 29 ms | 34 ms |
| `question.explain` (wording and its check) | 151 | 80 ms | 96 ms |
| `model.call` (test double) | 327 | 0.08 ms | 0.15 ms |

## What it shows

- One question alone takes about 0.15 s. With eight clients each waits about 0.7 s. The service is one Python process and the work is CPU-bound, so eight questions at once take turns. More processes would be the first change, not more threads.
- The named steps add up to less than half of `question.ask`. The rest is waiting for a turn and the writes of the run record and the audit events. This test does not break that part down.
- A blocked question costs almost nothing: the screen takes well under a millisecond and nothing else runs.
- The two history tools take about 30 ms because they read hourly rows from the store. The forecast and scenario tools compute from stored coefficients and take about 5 ms.
- With a real model these figures stop mattering. The local model needs about 20 s per question on this CPU (`evals/reports/dev-local-model.md`), and about 3 s when the explanation is the plain report and only the draft is a model call (`evals/reports/dev-local-model-plain.md`).

## Limits

- One machine, one process, SQLite. The compose stack with Postgres was not load tested.
- 200 requests from a fixed list is a small sample. The run takes about 20 seconds and can be repeated.
- Batch runs were not load tested. One run takes a few seconds and they are started by hand or on a schedule.
