# Data and operations

All data is synthetic. Nothing here has been deployed. Sections marked design only describe what would be done, with no evidence behind them.

## Data ownership

| Data | Written by | Read by | Kept in |
| --- | --- | --- | --- |
| Hourly demand table, one row per route, date and hour | Batch step `ingest`, from `fixtures/` | Batch steps, history tools | `demand`, keyed by the file's sha256 |
| Fits, benchmark reports, proposed models | Batch steps `train`, `evaluate`, `gate` | Executor, forecast and scenario tools | `artifacts`, keyed by content hash |
| Which model is in service | Executor only | Tools, `/api/model` | one row in `kv` |
| Runs and their saved steps | API (create), worker (advance) | API | `runs` |
| Approvals | API, on a reviewer's decision | Executor | `approvals` |
| Promotions | Executor, once per effect key, in one transaction with the pointer to the model in service and the run status | Audit readers | `promotions` |
| Audit events | Every state change | `/api/pipeline/runs/{id}/audit` | `audit`, append only |
| Question runs: request, result, explanation, usage, harness manifest | API | The asker and anyone with the operator role | `runs` |
| Experiment record of a batch run | Worker | People | a JSON file under `var/experiments` |

The question text is stored with its own run so the asker can read the answer back. It is not written to the audit trail and not to trace attributes. A test checks both.

An artifact version is a hash of its content, so the same data and code give the same version on any machine. `evals/golden/reference_model.json` holds the version this repository expects, and the evaluation stops if the pipeline promotes a different one.

## Retention

Design only. The demo keeps everything until `make clean`. A real deployment would need a period for question runs (they hold free text typed by a person), a longer one for audit events and promotions, and a rule for artifacts that are no longer in service. None of that is built.

## Scaling

| Part | Limit in this repository | What would change first |
| --- | --- | --- |
| Question path | With the test double a single question takes about 0.15 s, and about 0.6 s when eight clients ask at once in one process (see `docs/load-test.md`). With the local model on a laptop CPU a question takes about 20 s, or about 3 s when the explanation is the plain report | The language model. It is the only slow call and it is behind one adapter |
| Forecast for a question | Computed from stored coefficients and hourly means; no fitting | Cache per model version if profiles show it matters |
| Batch run | Fits on 26 weeks of seven routes in about a second | A real table would need the fit moved out of the web image's memory budget, and incremental ingestion |
| Worker | One polling loop per process; jobs are leased, so several workers are safe | Lease renewal for long steps (not built: a step longer than the lease can be picked up twice; saved steps and the effect key keep the result correct) |
| Store | SQLite locally, Postgres in compose | Connection pooling and migrations (not built: tables are created on start) |

## Capacity and cost assumptions

No measurement of cost exists. The harness turns token counts into a spend figure with two invented prices so that a per-question budget can be enforced and tested. The figure is labelled as an assumption wherever it is shown.

## Rollout and rollback

Tested locally:

- A new forecast model reaches service only through a batch run, a reviewer's approval and the executor.
- Falling back from a promoted model is the same path with `candidate: baseline`. Nothing is fitted; the seasonal-naive baseline is put forward, a reviewer approves, the executor records the promotion. `tests/regression/test_pipeline_and_promotion.py::test_an_operator_can_fall_back_to_the_baseline_through_the_same_review`.
- Every answer names the model version it used, so answers given before and after a promotion can be told apart.

Design only:

- Rolling the image back is an ECS deployment of the previous task definition. The database schema has no migrations, so an image that changes a table cannot be rolled back this way.
- Prompts and the harness version are part of the image. A prompt change is an image change and would be checked with `make eval-model` before release.
- There is no canary and no shadow traffic.

## Open questions

- Whether artifacts belong in the database or in object storage. The Terraform example creates a bucket that the code does not use.
- How an approver would be notified. The demo has no notification of any kind.
- What to do with questions that were answered from a model that was later replaced by a fallback. They are identifiable by model version; nothing flags them.
