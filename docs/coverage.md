# Coverage

What this repository demonstrates, where to find it, and how far each part goes. All data is synthetic.

Status values:

- **Tested**: implemented and covered by tests or an evaluation that runs in `make verify`.
- **Validated**: scaffolded and checked by a tool (for example `terraform validate`), never run against a real target.
- **Design**: described in the documentation only.

## Forecasting

| Topic | Where | Status |
| --- | --- | --- |
| Seeded generator for a fictional network, schedule and hourly demand | `synth/generator.py`, `fixtures/SCHEMA.md` | Tested: regenerating gives the same files byte for byte |
| Seasonal-naive baseline and a Poisson regression | `forecast.py` | Tested |
| Features that use nothing from the forecast origin on | `features.py`, probe FM-FC-02, `tests/unit/test_data_and_features.py` | Tested: changing every value from the origin on leaves the features unchanged |
| Time-ordered folds, error by band, route and week of horizon | `benchmark.py`, `evals/reports/forecast-benchmark.md` | Tested |
| A slice with a zero denominator is reported as undefined | `benchmark.py`, `test_a_slice_with_no_actual_demand_has_an_undefined_wape_not_zero` | Tested |
| Intervals sized from past errors, with coverage checked on a later fold | `benchmark.py` | Tested |
| A candidate that loses to the baseline is not put forward | `benchmark.decide`, `test_a_candidate_that_loses_to_the_baseline_is_not_put_forward` | Tested with a deliberately weak candidate |
| A sealed future window scored once | `data.load_future_window`, `evalkit/benchmark_report.py` | Sealed by convention: the loader demands a stated purpose and a test checks that no other module names the file. The generator writes it and compares its bytes. The scoring run is recorded in `evals/reports/final-scoring.md` |
| Versioned features, artifacts named by content hash, an experiment record per run | `features.py`, `forecast.py`, `pipeline.py` | Tested |
| Hyperparameter search, model families beyond the two, probabilistic forecasts | Not built | Out of scope |

## Scenario analysis

| Topic | Where | Status |
| --- | --- | --- |
| A stated rule with its assumptions and validity range in every result | `scenario.py` | Tested |
| No-change scenario returns the forecast; outputs are never negative; route parts add up to network totals | `tests/regression/test_scenario_rule.py` | Tested |
| Impossible inputs, a route without service in a band, a missing link | same file | Tested: refused with a reason code |
| A chart of one scenario | `chart.py`, `/api/questions/{id}/chart.svg` | Tested that it renders and names its result. Looked at by the author; no automated visual check |
| A scenario is a calculation and is never presented as an observed effect | Assumptions in every result, wording check in `explain.py`, chart footer | Tested for the wording check |

## Question path

| Topic | Where | Status |
| --- | --- | --- |
| Screen before any model call | `policy.py`, FM-PRE-01 | Tested |
| Model fills a typed draft, code resolves it to a validated request | `router.py`, ADR 0001 | Tested |
| Code overrides the draft where the question states a route, a band or a number of weeks, and refuses a change the question does not state or a question about a cause | `router.resolve`, `tests/regression/test_question_path.py` | Tested |
| Typed tool registry with three adapters: question path, MCP over HTTP, command line | `tools.py`, `mcp_server.py`, `tests/integration/test_tool_adapters.py` | Tested |
| Fixed statements with bound parameters; no generated query text | `store.py`, `tools.py` | Tested |
| Explanation worded by the model and checked by code, with a plain report as fallback | `explain.py` | Tested |
| Versioned harness manifest and budgets on steps, calls, tokens, time and assumed spend | `harness.py` | Tested |
| Two model providers behind one interface | `models/llamacpp.py`, `models/openai_compat.py` | llama.cpp: run with a real local model. OpenAI-compatible: tested against a local fake endpoint only |
| Free tool calling by the model, multi-step plans, memory across questions | Not built | Out of scope, see ADR 0001 |

## Batch path, approval and promotion

| Topic | Where | Status |
| --- | --- | --- |
| Batch run as saved steps that resume after a kill without repeating a finished step | `pipeline.py`, `test_a_killed_worker_resumes_without_repeating_finished_steps` | Tested at four kill points |
| Retries with a limit | `service.work_once`, `test_a_step_that_keeps_failing_is_tried_three_times_and_then_the_run_fails` | Tested |
| Approval by a second person, bound to run and artifact version, with expiry | `pipeline.decide` | Tested |
| Executor derives the decision again and promotes once under a unique key | `pipeline.promote`, `store.promote`, ADR 0002 | Tested, including a replay, a kill right after the write and a simulated race |
| Fallback to the baseline through the same review | `test_an_operator_can_fall_back_to_the_baseline_through_the_same_review` | Tested |
| Batch and interactive paths as separate processes | `compose.yaml`, `make smoke` | Tested locally on Postgres |
| Scheduled runs | `infra/aws` (EventBridge to Step Functions to an ECS task) | Validated. The rule is disabled by default and nothing has been applied |

## Evaluation

| Topic | Where | Status |
| --- | --- | --- |
| Failure-mode registry that generates the rubric and the check list | `evals/failure_modes.yaml`, `evalkit/registry.py` | Tested |
| Graded units with keys, compared unit by unit with an accepted baseline | `evalkit/runner.py`, `evalkit/compare.py` | Tested on frozen fixtures whose answer is known by hand |
| GREEN, AMBER, RED with hard stops; no baseline is never GREEN | `evalkit/compare.py`, `tests/evals/test_comparisons.py` | Tested |
| Numerical fidelity against a second implementation | `evalkit/reference.py`, ADR 0003 | Tested |
| A code judge scored against hand labels, with an earlier version that fails | `evalkit/judges.py`, `evals/judge_fixture/` | Tested. Labels by the author only |
| Development and held-out splits by phrasing family and by route | `synth/questions.py` | Tested that no family is in two splits |
| Review view that withholds judge verdicts until the reviewer has labelled | `evalkit/review_app.py` | Tested |
| A language model as judge | Not built | No release decision depends on one |

## Operations

| Topic | Where | Status |
| --- | --- | --- |
| Tracing across API, worker and executor | `telemetry.py`, `docs/observability.md` | Tested locally, written to files. Export to a collector: Design |
| Audit trail without question text | `store.audit` | Tested |
| Health and readiness routes | `api/app.py` | Tested |
| Non-root image, read-only file system, compose stack | `Dockerfile`, `compose.yaml` | Tested by `make smoke` |
| CI workflow | `.github/workflows/ci.yml` | Validated with actionlint. It has not run on GitHub |
| Terraform for AWS | `infra/aws` | Validated with `terraform validate`. Never planned or applied |
| Azure and Google Cloud mapping | `infra/README.md` | Design |
| A delivery pipeline with short-lived credentials, sign-in at the load balancer, storage by purpose | `infra/README.md` | Design |
| Load test | `scripts/load_test.py`, `docs/load-test.md` | Run locally with the test double |
| Runbook | `docs/runbook.md` | Its commands were run once on a scratch database |
| Alerts, dashboards, retention, migrations, sign-in | Not built | Listed in `SECURITY.md` and `docs/architecture/data-and-operations.md` |

## What this repository does not show

- Anything about a real transit system, a real rider or a real schedule.
- A forecast method beyond two textbook ones, or evidence that the scenario rule holds anywhere.
- Production use, cloud deployment, cost or scale.
- Review by a second person of the labels and expected values.
