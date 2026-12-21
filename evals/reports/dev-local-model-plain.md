# Evaluation run: dev-local-model-plain

Every case is synthetic. The routes and the operator are invented.

- Split: dev (77 cases)
- Code version: `a41a5294908e9fac1fdef2700e74a6eddca348f7`
- Cases file: `9abd11c9180b`
- Forecast model in service: `pr-8cb3107ef02b`
- Language model adapter: `Qwen/Qwen2.5-1.5B-Instruct-GGUF/qwen2.5-1.5b-instruct-q4_k_m.gguf`
- Prompts: `router_v3:73424e6c163e`
- Explanation mode: plain
- Judge: `numbers-v3`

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
| Model-written explanation passed the check and was shown | 0.000 (0/50, 95% CI 0.00 to 0.07) |
| Runs that ended failed | 0 |
| Seconds per question, median and 95th percentile | 3.0938 and 3.8434 |
| Model calls, tokens | 71, 164728 |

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

## Units that did not pass (2)

| Unit | Failure mode | Verdict | Question | Reason |
| --- | --- | --- | --- | --- |
| request:q-023 | FM-REQ-02 | fail | We are thinking of running R2 only every 30 minutes after 7 pm on weekdays. What is the ef | route and band R2/pm_peak where R2/evening was expected |
| request:q-042 | FM-REQ-02 | fail | Add up the riders on Velmar Trunk after 7 pm on weekdays for the past 3 weeks. | route and band R1/all where R1/evening was expected |
