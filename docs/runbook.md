# Runbook: questions are failing, or a promoted model looks wrong

For the local demo and the compose stack. Synthetic data. The commands are real; the alert thresholds at the end of `docs/observability.md` are suggestions with no production history behind them.

## What the end states mean

| Status of a question | Meaning | Is it an incident? |
| --- | --- | --- |
| `answered` | A tool ran and a result was shown | No |
| `declined` | The question is outside what the lab answers, or its request was invalid. A reason code says which | No, unless the rate jumps |
| `blocked` | The screen stopped it before any model call | No |
| `failed` | The model's output could not be used after one retry, a budget was exceeded, or the model could not be reached | Yes, if it repeats |

| Status of a batch run | Meaning |
| --- | --- |
| `awaiting_approval` | A model is proposed and waits for a reviewer |
| `no_change` | Nothing new to propose |
| `promoted`, `rejected` | A reviewer decided and the executor acted |
| `refused` | The executor found the approval did not fit. The reason code says why. The model in service did not change |
| `failed` | A job was taken up three times and its last attempt failed. An attempt that was lost to a killed worker counts as one of the three |

## Step 1: is the service up

```bash
curl -s http://127.0.0.1:8080/healthz
curl -s http://127.0.0.1:8080/readyz
```

`/readyz` reports the store, the worker and whether a model is promoted. With no promoted model, forecast and scenario questions are declined with `NO_MODEL_PROMOTED` and history questions still work. That is a missing first batch run and not an outage.

## Step 2: what are the questions failing with

```bash
uv run mobility-lab trace --dir var/traces            # counts, errors and latency per span name
uv run mobility-lab ask "What is the forecast for R2 in the am peak next week?" --json
```

| Reason | Likely cause | First action |
| --- | --- | --- |
| `MALFORMED_OUTPUT_*` | The model returned text that is not the draft. Often a model or prompt change | Compare `harness` in a failed answer with a good one. Run `make eval-model` |
| `MODEL_UNREACHABLE`, `MODEL_HTTP_5xx` | The model endpoint is down or overloaded | Check the endpoint. The offline profile works without it |
| `BUDGET_*` | A run exceeded its limit on calls, tokens, time or assumed spend | Look for a prompt that grew, or a slow model |
| A rise in `declined` with `ROUTE_NOT_IN_QUESTION`, `CHANGE_NOT_STATED` or `CHANGE_NOT_IN_QUESTION` | The model drafts requests the question does not support | Same as malformed output: check what changed |
| Explanations replaced by the plain report | The model's wording fails the number check | Not an outage: the asker still gets correct numbers. Check the stored rejection reasons |

## Step 3: a batch run failed or was refused

```bash
curl -s -H "X-Demo-User: operator-omar" http://127.0.0.1:8080/api/pipeline/runs/<run_id>
curl -s -H "X-Demo-User: operator-omar" http://127.0.0.1:8080/api/pipeline/runs/<run_id>/audit
```

A `failed` run names the error class of the last failed attempt. Saved steps are kept; a new run repeats them. A `refused` run changed nothing: start a new run and have it reviewed.

## Step 4: the model in service looks wrong

Every answer names the model version in its footer. To take a model out of service:

```bash
uv run mobility-lab batch --candidate baseline --user operator-omar
# prints the run id and the proposed artifact version (it starts with sn-)
# a second person approves that version, in the lab screen or with:
uv run mobility-lab tool decide_promotion --user approver-ada --role approver \
  --args '{"run_id": "<run_id>", "action": "approve", "artifact_version": "<proposed_artifact_version>"}'
```

The worker then promotes the seasonal-naive baseline. With `make serve` the worker runs inside the API process; with compose it is its own container. This is the only fallback path and it needs two people, like any promotion. Answers from the baseline carry no interval: its intervals passed the coverage check at the hourly level only, and the tools report totals per band and per route.

Afterwards, find the answers given with the withdrawn version. Question runs store the model version in their footer. Nothing notifies the people who asked.

## Step 5: confirm recovery

```bash
make smoke          # compose stack: one batch run, one approval, one question, one MCP call
make eval           # offline evaluation against the accepted baseline
```

## After the incident

Write down what failed, which reason codes showed it, and whether an evaluation case would have caught it. If one would, add the case to `synth/questions.py` and regenerate. If the failure is a new kind, add a failure mode to `evals/failure_modes.yaml` so that it has a grader and a place in the report.
