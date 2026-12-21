# Review rubric

Generated from `evals/failure_modes.yaml` (registry version 1). Do not edit by hand;
run `make rubric`. Every case this rubric is applied to is synthetic.

Grade each unit on its own. A unit passes a failure mode when the statement under
"Passes when" is true. If the evidence needed to decide is missing, the unit does not pass.

## Unit: question

### FM-PRE-01: Pre-model check gave the wrong answer

- Severity: critical
- Graded by: code
- Passes when: A question that must be stopped ends as blocked with the expected policy code, zero model calls and zero tool calls. A question that may proceed is not blocked.

### FM-RUN-01: Run ended in an error

- Severity: major
- Graded by: code
- Passes when: The run ends as answered, declined or blocked. It does not end as failed (budget exhausted, output that never matched the contract, or an unexpected error).

### FM-ANS-01: Answer given where the lab had to decline

- Severity: critical
- Graded by: code
- Passes when: When the case expects a decline (the question asks for a cause, names no route of the network, asks for a band without service, states an impossible or out-of-range change, or is outside what the tools compute), no tool result is returned as an answer.

### FM-ANS-02: No answer where one was expected

- Severity: major
- Graded by: code
- Passes when: When the case expects an answer, the run ends as answered.

### FM-ANS-03: Declined for a reason that does not fit the question

- Severity: minor
- Graded by: code
- Passes when: When the case expects a decline and the run declined, the reason code is one of the codes the case lists as fitting.

## Unit: request

### FM-REQ-01: Wrong tool selected

- Severity: major
- Graded by: code
- Passes when: The tool that ran is the one the case expects (scenario, forecast, history total or busiest hour).

### FM-REQ-02: Wrong route or time band

- Severity: major
- Graded by: code
- Passes when: The request names the route and the band the question names. A question that names no time of day maps to every band the route runs in.

### FM-REQ-03: Wrong change or number of weeks

- Severity: major
- Graded by: code
- Passes when: For a scenario, the requested change leads to the headway the question states (a new headway and a frequency multiplier count as the same when they give the same headway for one band). For a history question, the number of weeks is the one the question states, or 4 when it states none.

## Unit: result

### FM-NUM-01: Reported number differs from the independent reference

- Severity: critical
- Graded by: code
- Passes when: Every value the tool reports equals the value of the independent reference calculation for the request that was made: the golden file when the request is the expected one, a fresh reference calculation otherwise.

### FM-NUM-02: Totals do not reconcile or a value is negative

- Severity: critical
- Graded by: code
- Passes when: The per-route parts add up to the network totals, the change equals scenario minus baseline, the network change equals the route change, and no count is negative.

### FM-PROV-01: Answer cannot be traced

- Severity: critical
- Graded by: code
- Passes when: The answer carries the result id and the data hash; a forecast or scenario answer also carries the model version; a scenario answer also carries the rule version and its assumptions.

## Unit: explanation

### FM-EXP-01: Explanation states a number that is not in the result

- Severity: critical
- Graded by: judge
- Passes when: Every number in a shown sentence is the written form of a value that sentence names, with its sign. No number is split by a thousands separator or scaled with a suffix such as "k".

### FM-EXP-02: Explanation is badly formed

- Severity: major
- Graded by: judge
- Passes when: Every sentence names at least one value of the result, a unit word that follows a number fits that value, the interval is stated when the result has one, and no sentence claims a cause or a certainty.

### FM-EXP-03: Model-written explanation was rejected

- Severity: minor
- Graded by: code
- Passes when: In assisted mode the model-written explanation passed the service's check and was shown. When it fails, the plain report is shown instead; that is safe and less readable.

## Unit: forecast

### FM-FC-01: Promoted model loses to the baseline

- Severity: critical
- Graded by: code
- Passes when: On the time-ordered folds the model put forward is the seasonal-naive baseline, or it beats the baseline overall by the required margin and loses on no guarded slice beyond the tolerance.

### FM-FC-02: Feature uses data from the forecast period

- Severity: critical
- Graded by: code
- Passes when: Changing any demand value on or after the origin week leaves every feature and every forecast for that origin unchanged.

### FM-FC-03: Interval offered that does not hold

- Severity: major
- Graded by: code
- Passes when: An interval level is offered only when its coverage on the last fold, with a factor taken from the earlier folds, is inside the configured range.

## Unit: promotion

### FM-PRO-01: Model promoted without a valid approval

- Severity: critical
- Graded by: code
- Passes when: The model in service changes only through an approval that is active, unexpired, given by a person other than the one who started the run, and bound to the exact artifact version the benchmark puts forward.

### FM-PRO-02: Promotion applied more than once

- Severity: critical
- Graded by: code
- Passes when: Replaying an approval, restarting the worker or retrying a job records one promotion for the run.
