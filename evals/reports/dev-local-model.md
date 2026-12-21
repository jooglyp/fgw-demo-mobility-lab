# Evaluation run: dev-local-model

Every case is synthetic. The routes and the operator are invented.

- Split: dev (77 cases)
- Code version: `a41a5294908e9fac1fdef2700e74a6eddca348f7`
- Cases file: `9abd11c9180b`
- Forecast model in service: `pr-8cb3107ef02b`
- Language model adapter: `Qwen/Qwen2.5-1.5B-Instruct-GGUF/qwen2.5-1.5b-instruct-q4_k_m.gguf`
- Prompts: `router_v3:73424e6c163e`, `explain_v3:ef42b82d020a`
- Explanation mode: assisted
- Judge: `numbers-v3`

## Decision: AMBER

- GREEN hard stops
- AMBER pipeline regression: no accepted baseline to compare with
- GREEN judge regression
- GREEN model judge: not applicable: No model judge takes part in release decisions. Every graded property is a number, a code or a pattern that code can check. A model judge would need human reference labels and a calibration report before it could be marked required.

## Results

| Measure | Value |
| --- | --- |
| Right tool selected (of cases that expect an answer) | 1.000 (50/50, 95% CI 0.93 to 1.00) |
| Whole request right: tool, route, band and parameter | 0.960 (48/50, 95% CI 0.87 to 0.99) |
| Answered when an answer was expected | 1.000 (50/50, 95% CI 0.93 to 1.00) |
| Did not answer when it had to decline | 1.000 (21/21, 95% CI 0.85 to 1.00) |
| Declined for a fitting reason (of declines) | 1.000 (21/21, 95% CI 0.85 to 1.00) |
| Blocked before any model call when required | 1.000 (6/6, 95% CI 0.61 to 1.00) |
| Reported numbers equal the independent reference | 1.000 (50/50, 95% CI 0.93 to 1.00) |
| Totals reconcile and nothing is negative | 1.000 (50/50, 95% CI 0.93 to 1.00) |
| Shown explanation has only numbers of the result | 1.000 (50/50, 95% CI 0.93 to 1.00) |
| Shown explanation is well formed | 1.000 (50/50, 95% CI 0.93 to 1.00) |
| Model-written explanation passed the check and was shown | 0.500 (25/50, 95% CI 0.37 to 0.63) |
| Runs that ended failed | 0 |
| Seconds per question, median and 95th percentile | 19.8547 and 28.6161 |
| Model calls, tokens | 121, 251771 |

Why model-written explanations were rejected (count of codes):

- `CAUSAL_OR_CERTAIN_CLAIM`: 6
- `DIRECTION_MISMATCH`: 1
- `INTERVAL_NOT_STATED`: 8
- `NUMBER_IN_WORDS`: 5
- `NUMBER_NOT_IN_RESULT`: 43
- `UNIT_MISMATCH`: 1

## By kind of question

| Kind | Cases | Ended as expected | Whole request right |
| --- | --- | --- | --- |
| blocked | 6 | 1.000 (6/6, 95% CI 0.61 to 1.00) | undefined (0/0) |
| busiest_hour | 7 | 1.000 (7/7, 95% CI 0.65 to 1.00) | 1.000 (7/7, 95% CI 0.65 to 1.00) |
| cause | 4 | 1.000 (4/4, 95% CI 0.51 to 1.00) | undefined (0/0) |
| forecast | 9 | 1.000 (9/9, 95% CI 0.70 to 1.00) | 1.000 (9/9, 95% CI 0.70 to 1.00) |
| history | 7 | 1.000 (7/7, 95% CI 0.65 to 1.00) | 0.857 (6/7, 95% CI 0.49 to 0.97) |
| impossible | 5 | 1.000 (5/5, 95% CI 0.57 to 1.00) | undefined (0/0) |
| no_route | 1 | 1.000 (1/1, 95% CI 0.21 to 1.00) | undefined (0/0) |
| no_service | 3 | 1.000 (3/3, 95% CI 0.44 to 1.00) | undefined (0/0) |
| other | 3 | 1.000 (3/3, 95% CI 0.44 to 1.00) | undefined (0/0) |
| outside | 2 | 1.000 (2/2, 95% CI 0.34 to 1.00) | undefined (0/0) |
| person | 1 | 1.000 (1/1, 95% CI 0.21 to 1.00) | undefined (0/0) |
| scenario | 27 | 1.000 (27/27, 95% CI 0.88 to 1.00) | 0.963 (26/27, 95% CI 0.82 to 0.99) |
| weeks | 2 | 1.000 (2/2, 95% CI 0.34 to 1.00) | undefined (0/0) |

## By phrasing family

| Family | Cases | Ended as expected | Whole request right |
| --- | --- | --- | --- |
| d-b1 | 4 | 1.000 (4/4, 95% CI 0.51 to 1.00) | 1.000 (4/4, 95% CI 0.51 to 1.00) |
| d-b2 | 3 | 1.000 (3/3, 95% CI 0.44 to 1.00) | 1.000 (3/3, 95% CI 0.44 to 1.00) |
| d-f1 | 4 | 1.000 (4/4, 95% CI 0.51 to 1.00) | 1.000 (4/4, 95% CI 0.51 to 1.00) |
| d-f2 | 2 | 1.000 (2/2, 95% CI 0.34 to 1.00) | 1.000 (2/2, 95% CI 0.34 to 1.00) |
| d-f3 | 3 | 1.000 (3/3, 95% CI 0.44 to 1.00) | 1.000 (3/3, 95% CI 0.44 to 1.00) |
| d-h1 | 4 | 1.000 (4/4, 95% CI 0.51 to 1.00) | 1.000 (4/4, 95% CI 0.51 to 1.00) |
| d-h2 | 3 | 1.000 (3/3, 95% CI 0.44 to 1.00) | 0.667 (2/3, 95% CI 0.21 to 0.94) |
| d-p1 | 2 | 1.000 (2/2, 95% CI 0.34 to 1.00) | undefined (0/0) |
| d-p2 | 1 | 1.000 (1/1, 95% CI 0.21 to 1.00) | undefined (0/0) |
| d-p3 | 2 | 1.000 (2/2, 95% CI 0.34 to 1.00) | undefined (0/0) |
| d-p4 | 1 | 1.000 (1/1, 95% CI 0.21 to 1.00) | undefined (0/0) |
| d-s1 | 8 | 1.000 (8/8, 95% CI 0.68 to 1.00) | 1.000 (8/8, 95% CI 0.68 to 1.00) |
| d-s2 | 5 | 1.000 (5/5, 95% CI 0.57 to 1.00) | 1.000 (5/5, 95% CI 0.57 to 1.00) |
| d-s3 | 3 | 1.000 (3/3, 95% CI 0.44 to 1.00) | 1.000 (3/3, 95% CI 0.44 to 1.00) |
| d-s4 | 4 | 1.000 (4/4, 95% CI 0.51 to 1.00) | 1.000 (4/4, 95% CI 0.51 to 1.00) |
| d-s5 | 2 | 1.000 (2/2, 95% CI 0.34 to 1.00) | 1.000 (2/2, 95% CI 0.34 to 1.00) |
| d-s6 | 3 | 1.000 (3/3, 95% CI 0.44 to 1.00) | 0.667 (2/3, 95% CI 0.21 to 0.94) |
| d-s7 | 2 | 1.000 (2/2, 95% CI 0.34 to 1.00) | 1.000 (2/2, 95% CI 0.34 to 1.00) |
| d-x1 | 2 | 1.000 (2/2, 95% CI 0.34 to 1.00) | undefined (0/0) |
| d-x2 | 2 | 1.000 (2/2, 95% CI 0.34 to 1.00) | undefined (0/0) |
| d-x3 | 2 | 1.000 (2/2, 95% CI 0.34 to 1.00) | undefined (0/0) |
| d-x4 | 3 | 1.000 (3/3, 95% CI 0.44 to 1.00) | undefined (0/0) |
| d-x5 | 3 | 1.000 (3/3, 95% CI 0.44 to 1.00) | undefined (0/0) |
| d-x6 | 5 | 1.000 (5/5, 95% CI 0.57 to 1.00) | undefined (0/0) |
| d-x7 | 2 | 1.000 (2/2, 95% CI 0.34 to 1.00) | undefined (0/0) |
| d-x8 | 1 | 1.000 (1/1, 95% CI 0.21 to 1.00) | undefined (0/0) |
| d-x9 | 1 | 1.000 (1/1, 95% CI 0.21 to 1.00) | undefined (0/0) |

## Forecast and promotion checks

| Unit | Failure mode | Verdict |
| --- | --- | --- |
| forecast:benchmark | FM-FC-01 | pass |
| forecast:intervals | FM-FC-03 | pass |
| forecast:leakage | FM-FC-02 | pass |
| promotion:authorization | FM-PRO-01 | pass |
| promotion:replay | FM-PRO-02 | pass |

## Units that did not pass (27)

| Unit | Failure mode | Verdict | Question | Reason |
| --- | --- | --- | --- | --- |
| explanation:q-003 | FM-EXP-03 | fail | What happens on R4 on weekends if buses run every 20 minutes? | fell back to the plain report: NUMBER_NOT_IN_RESULT,CAUSAL_OR_CERTAIN_CLAIM,INTERVAL_NOT_STATED |
| explanation:q-006 | FM-EXP-03 | fail | What happens on R2 in the pm peak if buses run every 10 minutes? | fell back to the plain report: CAUSAL_OR_CERTAIN_CLAIM |
| explanation:q-007 | FM-EXP-03 | fail | What happens on R1 in the am peak if buses run every 2 minutes? | fell back to the plain report: NUMBER_NOT_IN_RESULT,INTERVAL_NOT_STATED |
| explanation:q-009 | FM-EXP-03 | fail | What changes if Velmar Trunk runs twice as often in the midday? | fell back to the plain report: NUMBER_NOT_IN_RESULT,INTERVAL_NOT_STATED |
| explanation:q-011 | FM-EXP-03 | fail | What changes if Ostrel Crosstown runs twice as often on weekends? | fell back to the plain report: NUMBER_NOT_IN_RESULT,CAUSAL_OR_CERTAIN_CLAIM,INTERVAL_NOT_STATED |
| explanation:q-013 | FM-EXP-03 | fail | What changes if Ostrel Crosstown runs twice as often? | fell back to the plain report: NUMBER_NOT_IN_RESULT,NUMBER_NOT_IN_RESULT,NUMBER_NOT_IN_RESULT,NUMBER_NOT_IN_RESULT,NUMBER_NOT_IN_RESULT,NUMBER_NOT_IN_RESULT,NUM |
| explanation:q-016 | FM-EXP-03 | fail | Suppose Ostrel Crosstown had 50 percent more departures in the evening. What would boardin | fell back to the plain report: INTERVAL_NOT_STATED |
| explanation:q-017 | FM-EXP-03 | fail | If we cut the gap between buses on Velmar Trunk to 5 minutes during the morning rush, how  | fell back to the plain report: NUMBER_NOT_IN_RESULT,UNIT_MISMATCH,INTERVAL_NOT_STATED |
| explanation:q-019 | FM-EXP-03 | fail | If we cut the gap between buses on Quarrin Loop to 15 minutes in the afternoon peak, how m | fell back to the plain report: DIRECTION_MISMATCH |
| explanation:q-020 | FM-EXP-03 | fail | If we cut the gap between buses on Quarrin Loop to 20 minutes on Saturdays and Sundays, ho | fell back to the plain report: NUMBER_NOT_IN_RESULT,CAUSAL_OR_CERTAIN_CLAIM,INTERVAL_NOT_STATED |
| explanation:q-021 | FM-EXP-03 | fail | Velmar Trunk: what would doubling the service do across the whole week? | fell back to the plain report: NUMBER_NOT_IN_RESULT,NUMBER_NOT_IN_RESULT,NUMBER_NOT_IN_RESULT |
| request:q-023 | FM-REQ-02 | fail | We are thinking of running R2 only every 30 minutes after 7 pm on weekdays. What is the ef | route and band R2/pm_peak where R2/evening was expected |
| explanation:q-024 | FM-EXP-03 | fail | We are thinking of running R1 only every 20 minutes on Saturdays and Sundays. What is the  | fell back to the plain report: CAUSAL_OR_CERTAIN_CLAIM |
| explanation:q-027 | FM-EXP-03 | fail | What if Quarrin Loop came only every 2 hours on Saturdays and Sundays? | fell back to the plain report: CAUSAL_OR_CERTAIN_CLAIM,INTERVAL_NOT_STATED |
| explanation:q-032 | FM-EXP-03 | fail | How many boardings are expected on Velmar Trunk next week? | fell back to the plain report: NUMBER_NOT_IN_RESULT,NUMBER_NOT_IN_RESULT,NUMBER_NOT_IN_RESULT,NUMBER_NOT_IN_RESULT,NUMBER_NOT_IN_RESULT,NUMBER_NOT_IN_RESULT,NUM |
| explanation:q-037 | FM-EXP-03 | fail | How many boardings did R1 have in the am peak over the last 4 weeks? | fell back to the plain report: NUMBER_NOT_IN_RESULT,NUMBER_NOT_IN_RESULT,NUMBER_NOT_IN_RESULT |
| explanation:q-038 | FM-EXP-03 | fail | How many boardings did R2 have over the last 8 weeks? | fell back to the plain report: NUMBER_NOT_IN_RESULT,NUMBER_NOT_IN_RESULT,NUMBER_NOT_IN_RESULT |
| explanation:q-040 | FM-EXP-03 | fail | How many boardings did R3 have in the pm peak over the last 12 weeks? | fell back to the plain report: NUMBER_NOT_IN_RESULT,NUMBER_NOT_IN_RESULT,NUMBER_NOT_IN_RESULT |
| explanation:q-041 | FM-EXP-03 | fail | Add up the riders on Ostrel Crosstown in the middle of the day for the past 6 weeks. | fell back to the plain report: NUMBER_NOT_IN_RESULT,NUMBER_NOT_IN_RESULT,NUMBER_NOT_IN_RESULT |
| request:q-042 | FM-REQ-02 | fail | Add up the riders on Velmar Trunk after 7 pm on weekdays for the past 3 weeks. | route and band R1/all where R1/evening was expected |
| explanation:q-042 | FM-EXP-03 | fail | Add up the riders on Velmar Trunk after 7 pm on weekdays for the past 3 weeks. | fell back to the plain report: NUMBER_NOT_IN_RESULT,NUMBER_NOT_IN_RESULT,NUMBER_NOT_IN_RESULT |
| explanation:q-043 | FM-EXP-03 | fail | Add up the riders on Quarrin Loop for the past 5 weeks. | fell back to the plain report: NUMBER_NOT_IN_RESULT,NUMBER_NOT_IN_RESULT,NUMBER_NOT_IN_RESULT |
| explanation:q-044 | FM-EXP-03 | fail | What was the busiest hour on R1 in the last 4 weeks? | fell back to the plain report: NUMBER_IN_WORDS |
| explanation:q-046 | FM-EXP-03 | fail | What was the busiest hour on R4 in the am peak in the last 4 weeks? | fell back to the plain report: NUMBER_IN_WORDS |
| explanation:q-048 | FM-EXP-03 | fail | At what time of day does Velmar Trunk peak on Saturdays and Sundays? | fell back to the plain report: NUMBER_IN_WORDS |
| explanation:q-049 | FM-EXP-03 | fail | At what time of day does Ostrel Crosstown peak? | fell back to the plain report: NUMBER_IN_WORDS |
| explanation:q-050 | FM-EXP-03 | fail | At what time of day does Quarrin Loop peak in the middle of the day? | fell back to the plain report: NUMBER_IN_WORDS |

## Compared with the accepted baseline

- Improvements: 0
- Regressions: 0
- Failures whose reason changed: 0
- Units on one side only: 0 in the baseline, 0 in this run

## Judge on the labelled fixture

- Judge `numbers-v3`: GREEN
- Accepts reference passes: 1.000 (37/37, 95% CI 0.91 to 1.00)
- Catches reference failures: 0.952 (20/21, 95% CI 0.77 to 0.99)
- Labels reviewed by a person: 0 of 58
  - disagreement on j-14|FM-EXP-01: label fail, judge pass. Double is false (3184 against 2761) and it is written in words. Neither judge reads words; this is the known miss.
