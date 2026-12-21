# Sequences

All data is synthetic. Each sequence below is covered by a test named under it.

## Success path, a question

```mermaid
sequenceDiagram
    actor A as Analyst
    participant API
    participant P as Screen (code)
    participant R as Router
    participant M as Language model
    participant T as Tool registry
    participant S as Store
    participant E as Explanation check (code)
    A->>API: POST /api/questions
    API->>P: screen(question)
    P-->>API: ok
    API->>R: route(question)
    R->>M: fill RouterDraft (JSON schema)
    M-->>R: draft
    R->>R: resolve draft to a tool request, or decline
    R->>T: run_scenario(route, band, headway)
    T->>S: promoted artifact, hourly means (bound parameters)
    S-->>T: rows
    T-->>R: result: values with ids and units, result id, model version
    R->>M: word the selected values
    M-->>R: sentences, each naming value ids
    R->>E: check sentences against the result
    E-->>R: accepted, or reasons
    R-->>API: answer: sentences or plain report, values, footer
    API-->>A: 200
```

Tests: `tests/regression/test_question_path.py`.

## Success path, a batch run

```mermaid
sequenceDiagram
    actor O as Operator
    actor V as Approver
    participant API
    participant W as Worker
    participant S as Store
    O->>API: POST /api/pipeline/runs
    API->>S: run (queued), job (advance)
    W->>S: lease job
    loop ingest, features, train, evaluate, propose
        W->>S: save step output
    end
    W->>S: run awaiting_approval, proposed artifact version
    V->>API: POST decision (approve, artifact version)
    API->>S: approval (bound to run and version, expires), job (promote)
    W->>S: lease job
    W->>W: derive the decision again from the stored benchmark
    W->>S: in one transaction: promotion row with an effect key, new champion if the old one is unchanged, run promoted
    W->>S: outcome of the run with the promotion, experiment record
```

Tests: `tests/regression/test_pipeline_and_promotion.py`. The proposing step is called `gate` in the code and in stored run state.

## Failure and recovery paths

### The worker stops in the middle of a run

```mermaid
sequenceDiagram
    participant W1 as Worker 1
    participant S as Store
    participant W2 as Worker 2
    W1->>S: lease job, save ingest, features, train
    Note over W1: process killed
    Note over S: lease expires
    W2->>S: lease the same job
    W2->>S: read saved steps, skip them, run evaluate and propose
    W2->>S: run awaiting_approval
```

Each step is saved before the next one starts. A step that was saved is not run again. Test: `test_a_killed_worker_resumes_without_repeating_finished_steps`.

### The same approval arrives twice, or two workers promote at once

The promotion is recorded with an effect key made of the run id and the artifact version, under a unique constraint. The executor looks the key up before it starts and again inside the transaction that writes. A second attempt finds the first row, records an audit event that names it, and returns the first result. A worker killed right after the write finds the row on its next attempt and only finishes the bookkeeping. Tests: `test_the_same_approval_replayed_reports_the_first_result`, `test_a_worker_killed_right_after_the_promotion_does_not_promote_twice`, `test_a_second_executor_that_missed_the_first_promotion_records_nothing`. The last one simulates the race by making the first lookup miss. No test runs two worker processes against one database at the same time.

### The approval does not fit what the executor finds

| Situation | Result |
| --- | --- |
| The approver started the run | `SELF_APPROVAL_NOT_ALLOWED`, nothing recorded |
| The decision names another artifact version | `ARTIFACT_NOT_THE_PROPOSED_ONE`, nothing recorded |
| The approval has expired | run `refused` with `APPROVAL_EXPIRED`, model in service unchanged |
| The record is a rejection, or belongs to another run | `NOT_AN_APPROVAL`, `APPROVAL_FOR_ANOTHER_RUN` |
| The stored steps no longer produce the proposed artifact | run `refused` with `PREREQUISITE_FAILED` |
| A newer demand table was ingested after the run | run `refused` with `DATA_CHANGED` |
| Another model was promoted in the meantime | run `refused` with `CHAMPION_CHANGED` |
| The run proposes nothing (the candidate lost, or it is already in service) | run ends `no_change`; a decision is refused with `RUN_NOT_AWAITING_APPROVAL` |

Tests: `test_the_person_who_started_a_run_cannot_approve_it`, `test_an_approval_is_bound_to_the_exact_artifact_version`, `test_an_expired_approval_is_refused_and_a_fresh_one_works`, `test_a_rejection_or_a_review_label_cannot_authorize_a_promotion`, `test_the_executor_derives_the_decision_again`, `test_an_approval_given_before_new_data_arrived_is_refused`, `test_a_promotion_is_refused_when_another_model_was_promoted_meanwhile`, `test_proposing_the_model_already_in_service_ends_without_a_review`.

### The model output is malformed or unsupported

The router retries a malformed draft once, then the question ends `failed` with a `MALFORMED_OUTPUT` code and no tool is called. A draft with a field outside the contract is refused the same way. An explanation that fails the check is dropped and the plain report is shown, with the reason codes and the sentence they refer to stored in the run. No text and no number from a rejected explanation reaches the asker. Tests: `test_one_malformed_reply_is_retried_once`, `test_replies_that_never_parse_end_the_run_as_failed_without_a_tool_call`, `test_a_field_outside_the_contract_is_refused`, `test_a_bad_model_written_explanation_is_replaced_by_the_plain_report`.

### The language model or the database is unreachable

A model call that fails with a timeout or a 5xx is a transient failure. The question ends `failed` with the provider code and no answer text. A batch job that raises an unexpected error is tried up to three times, then the run fails with `RETRIES_EXHAUSTED`. `/readyz` reports the store and the worker separately. Tests: `tests/integration/test_models.py`, `tests/integration/test_api_and_telemetry.py`.
