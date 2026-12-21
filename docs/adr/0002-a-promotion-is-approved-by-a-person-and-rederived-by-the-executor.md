# 2. A promotion is approved by a person and derived again by the executor

Status: accepted. Implemented and tested.

## Context

The batch run compares a candidate with the baseline and proposes one of them. Something has to decide that the proposed model goes into service. If the batch run does it, a bug in the comparison promotes a bad model with nobody looking. If a person does it by setting a flag, the flag can be set for a model the comparison never put forward.

## Decision

Three separate steps, each with its own record.

1. The run ends in `awaiting_approval` and names one artifact version. A run with nothing new to propose ends in `no_change` and cannot be approved.
2. A person with the approver role records a decision that names that artifact version. The person who started the run cannot approve it. The approval expires.
3. The executor, a code path with no human or model input, reads the approval, derives the decision again from the stored benchmark, checks that the stored artifact is the one that derivation produces, checks that the data and the model in service have not changed since, and writes the promotion once under a unique effect key.

A review label, a rejection, or an approval for another run or version does not authorise anything.

## Consequences

- A promotion can be traced to a run, a benchmark, an approval and a reviewer.
- A replayed approval or a second worker finds the first promotion and reports it.
- An approval given before new data arrived is refused, and the run has to be repeated.
- Falling back to the baseline uses the same three steps. There is no faster path for emergencies.

## Alternatives considered

- Automatic promotion when the rules pass. Fewer steps, and no person sees the benchmark before the model serves answers.
- Trusting the stored decision in the executor. One less computation, and a tampered or stale run state would be carried out. A test tampers with the stored decision and expects a refusal.
