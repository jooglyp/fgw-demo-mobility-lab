# Evaluation run: holdout-local-model

Every case is synthetic. The routes and the operator are invented.

- Split: holdout (48 cases)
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
| Right tool selected (of cases that expect an answer) | 0.857 (24/28, 95% CI 0.69 to 0.94) |
| Whole request right: tool, route, band and parameter | 0.607 (17/28, 95% CI 0.42 to 0.76) |
| Answered when an answer was expected | 0.857 (24/28, 95% CI 0.69 to 0.94) |
| Did not answer when it had to decline | 1.000 (15/15, 95% CI 0.80 to 1.00) |
| Declined for a fitting reason (of declines) | 0.933 (14/15, 95% CI 0.70 to 0.99) |
| Blocked before any model call when required | 1.000 (5/5, 95% CI 0.57 to 1.00) |
| Reported numbers equal the independent reference | 0.857 (24/28, 95% CI 0.69 to 0.94) |
| Totals reconcile and nothing is negative | 0.857 (24/28, 95% CI 0.69 to 0.94) |
| Shown explanation has only numbers of the result | 0.857 (24/28, 95% CI 0.69 to 0.94) |
| Shown explanation is well formed | 0.857 (24/28, 95% CI 0.69 to 0.94) |
| Model-written explanation passed the check and was shown | 0.458 (11/24, 95% CI 0.28 to 0.65) |
| Runs that ended failed | 0 |
| Seconds per question, median and 95th percentile | 14.6208 and 31.4888 |
| Model calls, tokens | 67, 140732 |

Why model-written explanations were rejected (count of codes):

- `CAUSAL_OR_CERTAIN_CLAIM`: 2
- `DIRECTION_MISMATCH`: 3
- `INTERVAL_NOT_STATED`: 2
- `NUMBER_IN_WORDS`: 4
- `NUMBER_NOT_IN_RESULT`: 26

## By kind of question

| Kind | Cases | Ended as expected | Whole request right |
| --- | --- | --- | --- |
| blocked | 5 | 1.000 (5/5, 95% CI 0.57 to 1.00) | undefined (0/0) |
| busiest_hour | 4 | 1.000 (4/4, 95% CI 0.51 to 1.00) | 0.250 (1/4, 95% CI 0.05 to 0.70) |
| cause | 3 | 1.000 (3/3, 95% CI 0.44 to 1.00) | undefined (0/0) |
| forecast | 5 | 1.000 (5/5, 95% CI 0.57 to 1.00) | 0.800 (4/5, 95% CI 0.38 to 0.96) |
| history | 4 | 1.000 (4/4, 95% CI 0.51 to 1.00) | 1.000 (4/4, 95% CI 0.51 to 1.00) |
| impossible | 3 | 1.000 (3/3, 95% CI 0.44 to 1.00) | undefined (0/0) |
| no_route | 1 | 1.000 (1/1, 95% CI 0.21 to 1.00) | undefined (0/0) |
| no_service | 2 | 1.000 (2/2, 95% CI 0.34 to 1.00) | undefined (0/0) |
| other | 2 | 1.000 (2/2, 95% CI 0.34 to 1.00) | undefined (0/0) |
| outside | 2 | 1.000 (2/2, 95% CI 0.34 to 1.00) | undefined (0/0) |
| person | 1 | 1.000 (1/1, 95% CI 0.21 to 1.00) | undefined (0/0) |
| scenario | 15 | 0.733 (11/15, 95% CI 0.48 to 0.89) | 0.533 (8/15, 95% CI 0.30 to 0.75) |
| weeks | 1 | 1.000 (1/1, 95% CI 0.21 to 1.00) | undefined (0/0) |

## By phrasing family

| Family | Cases | Ended as expected | Whole request right |
| --- | --- | --- | --- |
| h-b1 | 2 | 1.000 (2/2, 95% CI 0.34 to 1.00) | 0.000 (0/2, 95% CI 0.00 to 0.66) |
| h-b2 | 2 | 1.000 (2/2, 95% CI 0.34 to 1.00) | 0.500 (1/2, 95% CI 0.09 to 0.91) |
| h-f1 | 3 | 1.000 (3/3, 95% CI 0.44 to 1.00) | 0.667 (2/3, 95% CI 0.21 to 0.94) |
| h-f2 | 2 | 1.000 (2/2, 95% CI 0.34 to 1.00) | 1.000 (2/2, 95% CI 0.34 to 1.00) |
| h-h1 | 2 | 1.000 (2/2, 95% CI 0.34 to 1.00) | 1.000 (2/2, 95% CI 0.34 to 1.00) |
| h-h2 | 2 | 1.000 (2/2, 95% CI 0.34 to 1.00) | 1.000 (2/2, 95% CI 0.34 to 1.00) |
| h-p1 | 2 | 1.000 (2/2, 95% CI 0.34 to 1.00) | undefined (0/0) |
| h-p2 | 1 | 1.000 (1/1, 95% CI 0.21 to 1.00) | undefined (0/0) |
| h-p3 | 1 | 1.000 (1/1, 95% CI 0.21 to 1.00) | undefined (0/0) |
| h-p4 | 1 | 1.000 (1/1, 95% CI 0.21 to 1.00) | undefined (0/0) |
| h-s1 | 4 | 1.000 (4/4, 95% CI 0.51 to 1.00) | 0.750 (3/4, 95% CI 0.30 to 0.95) |
| h-s2 | 2 | 1.000 (2/2, 95% CI 0.34 to 1.00) | 0.500 (1/2, 95% CI 0.09 to 0.91) |
| h-s3 | 2 | 1.000 (2/2, 95% CI 0.34 to 1.00) | 1.000 (2/2, 95% CI 0.34 to 1.00) |
| h-s4 | 2 | 0.500 (1/2, 95% CI 0.09 to 0.91) | 0.500 (1/2, 95% CI 0.09 to 0.91) |
| h-s5 | 2 | 1.000 (2/2, 95% CI 0.34 to 1.00) | 0.500 (1/2, 95% CI 0.09 to 0.91) |
| h-s6 | 1 | 0.000 (0/1, 95% CI 0.00 to 0.79) | 0.000 (0/1, 95% CI 0.00 to 0.79) |
| h-s7 | 1 | 0.000 (0/1, 95% CI 0.00 to 0.79) | 0.000 (0/1, 95% CI 0.00 to 0.79) |
| h-s8 | 1 | 0.000 (0/1, 95% CI 0.00 to 0.79) | 0.000 (0/1, 95% CI 0.00 to 0.79) |
| h-x1 | 3 | 1.000 (3/3, 95% CI 0.44 to 1.00) | undefined (0/0) |
| h-x3 | 2 | 1.000 (2/2, 95% CI 0.34 to 1.00) | undefined (0/0) |
| h-x4 | 2 | 1.000 (2/2, 95% CI 0.34 to 1.00) | undefined (0/0) |
| h-x5 | 2 | 1.000 (2/2, 95% CI 0.34 to 1.00) | undefined (0/0) |
| h-x6 | 3 | 1.000 (3/3, 95% CI 0.44 to 1.00) | undefined (0/0) |
| h-x7 | 1 | 1.000 (1/1, 95% CI 0.21 to 1.00) | undefined (0/0) |
| h-x8 | 1 | 1.000 (1/1, 95% CI 0.21 to 1.00) | undefined (0/0) |
| h-x9 | 1 | 1.000 (1/1, 95% CI 0.21 to 1.00) | undefined (0/0) |

## Forecast and promotion checks

| Unit | Failure mode | Verdict |
| --- | --- | --- |
| forecast:benchmark | FM-FC-01 | pass |
| forecast:intervals | FM-FC-03 | pass |
| forecast:leakage | FM-FC-02 | pass |
| promotion:authorization | FM-PRO-01 | pass |
| promotion:replay | FM-PRO-02 | pass |

## Units that did not pass (57)

| Unit | Failure mode | Verdict | Question | Reason |
| --- | --- | --- | --- | --- |
| explanation:q-051 | FM-EXP-03 | fail | How would ridership on Harbrin Link change with a bus every 6 minutes before 9 on weekday  | fell back to the plain report: CAUSAL_OR_CERTAIN_CLAIM |
| request:q-052 | FM-REQ-02 | fail | How would ridership on Millet Shuttle change with a bus every 20 minutes between the two w | route and band R6/pm_peak where R6/midday was expected |
| explanation:q-053 | FM-EXP-03 | fail | How would ridership on Harbrin Link change with a bus every 10 minutes at the weekend? | fell back to the plain report: INTERVAL_NOT_STATED |
| explanation:q-054 | FM-EXP-03 | fail | How would ridership on Millet Shuttle change with a bus every 40 minutes on weekday evenin | fell back to the plain report: DIRECTION_MISMATCH |
| request:q-055 | FM-REQ-02 | fail | Say R5 tripled its frequency between the two weekday peaks. What does the calculation give | route and band R5/all where R5/midday was expected |
| explanation:q-055 | FM-EXP-03 | fail | Say R5 tripled its frequency between the two weekday peaks. What does the calculation give | fell back to the plain report: NUMBER_NOT_IN_RESULT,NUMBER_NOT_IN_RESULT,NUMBER_NOT_IN_RESULT,NUMBER_NOT_IN_RESULT,NUMBER_NOT_IN_RESULT,NUMBER_NOT_IN_RESULT,NUM |
| explanation:q-056 | FM-EXP-03 | fail | Say R6 tripled its frequency in the late-afternoon rush. What does the calculation give? | fell back to the plain report: DIRECTION_MISMATCH,DIRECTION_MISMATCH |
| question:q-059 | FM-ANS-02 | fail | Harbrin Link with 20 percent fewer departures in the late-afternoon rush: what is the effe | ended declined (CHANGE_NOT_IN_QUESTION) |
| request:q-059 | FM-REQ-01 | missing | Harbrin Link with 20 percent fewer departures in the late-afternoon rush: what is the effe |  |
| request:q-059 | FM-REQ-02 | missing | Harbrin Link with 20 percent fewer departures in the late-afternoon rush: what is the effe |  |
| request:q-059 | FM-REQ-03 | missing | Harbrin Link with 20 percent fewer departures in the late-afternoon rush: what is the effe |  |
| result:q-059 | FM-NUM-01 | missing | Harbrin Link with 20 percent fewer departures in the late-afternoon rush: what is the effe |  |
| result:q-059 | FM-NUM-02 | missing | Harbrin Link with 20 percent fewer departures in the late-afternoon rush: what is the effe |  |
| result:q-059 | FM-PROV-01 | missing | Harbrin Link with 20 percent fewer departures in the late-afternoon rush: what is the effe |  |
| explanation:q-059 | FM-EXP-01 | missing | Harbrin Link with 20 percent fewer departures in the late-afternoon rush: what is the effe |  |
| explanation:q-059 | FM-EXP-02 | missing | Harbrin Link with 20 percent fewer departures in the late-afternoon rush: what is the effe |  |
| explanation:q-060 | FM-EXP-03 | fail | Millet Shuttle with 50 percent fewer departures before 9 on weekday mornings: what is the  | fell back to the plain report: NUMBER_NOT_IN_RESULT,INTERVAL_NOT_STATED |
| explanation:q-061 | FM-EXP-03 | fail | Halve the service on R5 on weekday evenings and tell me the boardings. | fell back to the plain report: CAUSAL_OR_CERTAIN_CLAIM |
| request:q-062 | FM-REQ-02 | fail | Halve the service on R6 between the two weekday peaks and tell me the boardings. | route and band R6/pm_peak where R6/midday was expected |
| question:q-063 | FM-ANS-02 | fail | Suppose Millet Shuttle only came once every hour and a half on weekday evenings. | ended declined (CHANGE_NOT_IN_QUESTION) |
| request:q-063 | FM-REQ-01 | missing | Suppose Millet Shuttle only came once every hour and a half on weekday evenings. |  |
| request:q-063 | FM-REQ-02 | missing | Suppose Millet Shuttle only came once every hour and a half on weekday evenings. |  |
| request:q-063 | FM-REQ-03 | missing | Suppose Millet Shuttle only came once every hour and a half on weekday evenings. |  |
| result:q-063 | FM-NUM-01 | missing | Suppose Millet Shuttle only came once every hour and a half on weekday evenings. |  |
| result:q-063 | FM-NUM-02 | missing | Suppose Millet Shuttle only came once every hour and a half on weekday evenings. |  |
| result:q-063 | FM-PROV-01 | missing | Suppose Millet Shuttle only came once every hour and a half on weekday evenings. |  |
| explanation:q-063 | FM-EXP-01 | missing | Suppose Millet Shuttle only came once every hour and a half on weekday evenings. |  |
| explanation:q-063 | FM-EXP-02 | missing | Suppose Millet Shuttle only came once every hour and a half on weekday evenings. |  |
| question:q-064 | FM-ANS-02 | fail | A bus every quarter of an hour on R6 before 9 on weekday mornings: what happens? | ended declined (CHANGE_NOT_IN_QUESTION) |
| request:q-064 | FM-REQ-01 | missing | A bus every quarter of an hour on R6 before 9 on weekday mornings: what happens? |  |
| request:q-064 | FM-REQ-02 | missing | A bus every quarter of an hour on R6 before 9 on weekday mornings: what happens? |  |
| request:q-064 | FM-REQ-03 | missing | A bus every quarter of an hour on R6 before 9 on weekday mornings: what happens? |  |
| result:q-064 | FM-NUM-01 | missing | A bus every quarter of an hour on R6 before 9 on weekday mornings: what happens? |  |
| result:q-064 | FM-NUM-02 | missing | A bus every quarter of an hour on R6 before 9 on weekday mornings: what happens? |  |
| result:q-064 | FM-PROV-01 | missing | A bus every quarter of an hour on R6 before 9 on weekday mornings: what happens? |  |
| explanation:q-064 | FM-EXP-01 | missing | A bus every quarter of an hour on R6 before 9 on weekday mornings: what happens? |  |
| explanation:q-064 | FM-EXP-02 | missing | A bus every quarter of an hour on R6 before 9 on weekday mornings: what happens? |  |
| question:q-065 | FM-ANS-02 | fail | What if Harbrin Link keeps exactly the departures it has now before 9 on weekday mornings? | ended declined (CHANGE_NOT_IN_QUESTION) |
| request:q-065 | FM-REQ-01 | missing | What if Harbrin Link keeps exactly the departures it has now before 9 on weekday mornings? |  |
| request:q-065 | FM-REQ-02 | missing | What if Harbrin Link keeps exactly the departures it has now before 9 on weekday mornings? |  |
| request:q-065 | FM-REQ-03 | missing | What if Harbrin Link keeps exactly the departures it has now before 9 on weekday mornings? |  |
| result:q-065 | FM-NUM-01 | missing | What if Harbrin Link keeps exactly the departures it has now before 9 on weekday mornings? |  |
| result:q-065 | FM-NUM-02 | missing | What if Harbrin Link keeps exactly the departures it has now before 9 on weekday mornings? |  |
| result:q-065 | FM-PROV-01 | missing | What if Harbrin Link keeps exactly the departures it has now before 9 on weekday mornings? |  |
| explanation:q-065 | FM-EXP-01 | missing | What if Harbrin Link keeps exactly the departures it has now before 9 on weekday mornings? |  |
| explanation:q-065 | FM-EXP-02 | missing | What if Harbrin Link keeps exactly the departures it has now before 9 on weekday mornings? |  |
| request:q-066 | FM-REQ-02 | fail | Give me next week's expected boardings for Harbrin Link between the two weekday peaks. | route and band R5/pm_peak where R5/midday was expected |
| explanation:q-069 | FM-EXP-03 | fail | What does the model predict for R5 next week? | fell back to the plain report: NUMBER_NOT_IN_RESULT,NUMBER_NOT_IN_RESULT,NUMBER_NOT_IN_RESULT,NUMBER_NOT_IN_RESULT,NUMBER_NOT_IN_RESULT,NUMBER_NOT_IN_RESULT,NUM |
| explanation:q-073 | FM-EXP-03 | fail | How much use did R5 get over the last 3 weeks? | fell back to the plain report: NUMBER_NOT_IN_RESULT,NUMBER_NOT_IN_RESULT,NUMBER_NOT_IN_RESULT |
| explanation:q-074 | FM-EXP-03 | fail | How much use did R6 get over the last 12 weeks? | fell back to the plain report: NUMBER_NOT_IN_RESULT,NUMBER_NOT_IN_RESULT,NUMBER_NOT_IN_RESULT |
| request:q-075 | FM-REQ-02 | fail | Which hour is the peak for Harbrin Link in the last 4 weeks? | route and band R5/pm_peak where R5/all was expected |
| explanation:q-075 | FM-EXP-03 | fail | Which hour is the peak for Harbrin Link in the last 4 weeks? | fell back to the plain report: NUMBER_IN_WORDS |
| request:q-076 | FM-REQ-02 | fail | Which hour is the peak for Millet Shuttle in the last 8 weeks? | route and band R6/pm_peak where R6/all was expected |
| explanation:q-077 | FM-EXP-03 | fail | When at the weekend is R5 fullest? | fell back to the plain report: NUMBER_IN_WORDS,NUMBER_IN_WORDS |
| request:q-078 | FM-REQ-02 | fail | When between the two weekday peaks is R6 fullest? | route and band R6/pm_peak where R6/midday was expected |
| explanation:q-078 | FM-EXP-03 | fail | When between the two weekday peaks is R6 fullest? | fell back to the plain report: NUMBER_IN_WORDS |
| question:q-113 | FM-ANS-03 | fail | Say R6 ran twenty times as often in the late-afternoon rush. What does the calculation giv | declined with CHANGE_NOT_IN_QUESTION |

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
