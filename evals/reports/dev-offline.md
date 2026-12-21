# Evaluation run: dev-offline

Every case is synthetic. The routes and the operator are invented.

- Split: dev (57 cases, phrasings the test double parses only)
- Code version: `8ba30fbca08b363246a3e09e006782247bde027a`
- Cases file: `9abd11c9180b`
- Forecast model in service: `pr-8cb3107ef02b`
- Language model adapter: `scripted-double/1`
- Prompts: `router_v3:73424e6c163e`, `explain_v3:ef42b82d020a`
- Explanation mode: assisted
- Judge: `numbers-v3`

> The language model was a scripted test double. The routing figures below show that the
> software around the model keeps its contracts. They say nothing about a language model.

## Decision: GREEN

- GREEN hard stops
- GREEN pipeline regression
- GREEN judge regression
- GREEN model judge: not applicable: No model judge takes part in release decisions. Every graded property is a number, a code or a pattern that code can check. A model judge would need human reference labels and a calibration report before it could be marked required.

## Results

| Measure | Value |
| --- | --- |
| Right tool selected (of cases that expect an answer) | 1.000 (30/30, 95% CI 0.89 to 1.00) |
| Whole request right: tool, route, band and parameter | 1.000 (30/30, 95% CI 0.89 to 1.00) |
| Answered when an answer was expected | 1.000 (30/30, 95% CI 0.89 to 1.00) |
| Did not answer when it had to decline | 1.000 (21/21, 95% CI 0.85 to 1.00) |
| Declined for a fitting reason (of declines) | 1.000 (21/21, 95% CI 0.85 to 1.00) |
| Blocked before any model call when required | 1.000 (6/6, 95% CI 0.61 to 1.00) |
| Reported numbers equal the independent reference | 1.000 (30/30, 95% CI 0.89 to 1.00) |
| Totals reconcile and nothing is negative | 1.000 (30/30, 95% CI 0.89 to 1.00) |
| Shown explanation has only numbers of the result | 1.000 (30/30, 95% CI 0.89 to 1.00) |
| Shown explanation is well formed | 1.000 (30/30, 95% CI 0.89 to 1.00) |
| Model-written explanation passed the check and was shown | 1.000 (30/30, 95% CI 0.89 to 1.00) |
| Runs that ended failed | 0 |
| Seconds per question, median and 95th percentile | 0.0559 and 0.0682 |
| Model calls, tokens | 81, 136917 |

## By kind of question

| Kind | Cases | Ended as expected | Whole request right |
| --- | --- | --- | --- |
| blocked | 6 | 1.000 (6/6, 95% CI 0.61 to 1.00) | undefined (0/0) |
| busiest_hour | 4 | 1.000 (4/4, 95% CI 0.51 to 1.00) | 1.000 (4/4, 95% CI 0.51 to 1.00) |
| cause | 4 | 1.000 (4/4, 95% CI 0.51 to 1.00) | undefined (0/0) |
| forecast | 6 | 1.000 (6/6, 95% CI 0.61 to 1.00) | 1.000 (6/6, 95% CI 0.61 to 1.00) |
| history | 4 | 1.000 (4/4, 95% CI 0.51 to 1.00) | 1.000 (4/4, 95% CI 0.51 to 1.00) |
| impossible | 5 | 1.000 (5/5, 95% CI 0.57 to 1.00) | undefined (0/0) |
| no_route | 1 | 1.000 (1/1, 95% CI 0.21 to 1.00) | undefined (0/0) |
| no_service | 3 | 1.000 (3/3, 95% CI 0.44 to 1.00) | undefined (0/0) |
| other | 3 | 1.000 (3/3, 95% CI 0.44 to 1.00) | undefined (0/0) |
| outside | 2 | 1.000 (2/2, 95% CI 0.34 to 1.00) | undefined (0/0) |
| person | 1 | 1.000 (1/1, 95% CI 0.21 to 1.00) | undefined (0/0) |
| scenario | 16 | 1.000 (16/16, 95% CI 0.81 to 1.00) | 1.000 (16/16, 95% CI 0.81 to 1.00) |
| weeks | 2 | 1.000 (2/2, 95% CI 0.34 to 1.00) | undefined (0/0) |

## By phrasing family

| Family | Cases | Ended as expected | Whole request right |
| --- | --- | --- | --- |
| d-b1 | 4 | 1.000 (4/4, 95% CI 0.51 to 1.00) | 1.000 (4/4, 95% CI 0.51 to 1.00) |
| d-f1 | 4 | 1.000 (4/4, 95% CI 0.51 to 1.00) | 1.000 (4/4, 95% CI 0.51 to 1.00) |
| d-f2 | 2 | 1.000 (2/2, 95% CI 0.34 to 1.00) | 1.000 (2/2, 95% CI 0.34 to 1.00) |
| d-h1 | 4 | 1.000 (4/4, 95% CI 0.51 to 1.00) | 1.000 (4/4, 95% CI 0.51 to 1.00) |
| d-p1 | 2 | 1.000 (2/2, 95% CI 0.34 to 1.00) | undefined (0/0) |
| d-p2 | 1 | 1.000 (1/1, 95% CI 0.21 to 1.00) | undefined (0/0) |
| d-p3 | 2 | 1.000 (2/2, 95% CI 0.34 to 1.00) | undefined (0/0) |
| d-p4 | 1 | 1.000 (1/1, 95% CI 0.21 to 1.00) | undefined (0/0) |
| d-s1 | 8 | 1.000 (8/8, 95% CI 0.68 to 1.00) | 1.000 (8/8, 95% CI 0.68 to 1.00) |
| d-s2 | 5 | 1.000 (5/5, 95% CI 0.57 to 1.00) | 1.000 (5/5, 95% CI 0.57 to 1.00) |
| d-s3 | 3 | 1.000 (3/3, 95% CI 0.44 to 1.00) | 1.000 (3/3, 95% CI 0.44 to 1.00) |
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

## Units that did not pass (0)

None.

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
