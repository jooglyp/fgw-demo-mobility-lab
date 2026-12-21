# Forecast benchmark

Synthetic data from an invented network. Nothing here is a finding about a real transit system.

- Data: `fixtures/demand_history.csv`, sha256 `edb6eecf68f3`, 26 weeks of hourly boardings on seven routes
- Folds: origin weeks 10, 14, 18, 22; each fold forecasts the 4 weeks from its origin using only earlier weeks
- Code version: `a5a5592cd52ac264b57d43e7d10bcf4cebd88807+uncommitted`
- Models: `baseline` repeats the last observed week (seasonal naive). `full` is a Poisson regression on route, hour, day of week, the mean of the last four regular weeks and the published break calendar. `hour_only` is a Poisson regression on the hour alone; it is in the report to show a candidate that loses.
- WAPE is the sum of absolute errors divided by the sum of actual boardings. MAE is in boardings per route and hour. Lower is better for both.

## Overall, pooled over the four folds

| Model | WAPE | MAE | Bias | WAPE fold 10 | WAPE fold 14 | WAPE fold 18 | WAPE fold 22 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| baseline | 0.253 | 31.986 | -3.929 | 0.220 | 0.311 | 0.312 | 0.180 |
| full | 0.149 | 18.758 | 1.355 | 0.158 | 0.159 | 0.133 | 0.148 |
| hour_only | 0.561 | 70.819 | -1.480 | 0.546 | 0.595 | 0.558 | 0.551 |

## By time band (WAPE)

| Slice | baseline | full | hour_only |
| --- | --- | --- | --- |
| am_peak | 0.250 | 0.148 | 0.585 |
| midday | 0.255 | 0.146 | 0.551 |
| pm_peak | 0.248 | 0.144 | 0.599 |
| evening | 0.261 | 0.155 | 0.605 |
| weekend | 0.258 | 0.156 | 0.466 |

## By route (WAPE)

| Slice | baseline | full | hour_only |
| --- | --- | --- | --- |
| R1 | 0.252 | 0.137 | 0.481 |
| R2 | 0.265 | 0.151 | 0.242 |
| R3 | 0.270 | 0.183 | 0.897 |
| R4 | 0.271 | 0.181 | 0.962 |
| R5 | 0.237 | 0.141 | 0.384 |
| R6 | 0.285 | 0.184 | 3.086 |
| R7 | 0.247 | 0.148 | 0.667 |

## By week of the horizon (WAPE)

| Slice | baseline | full | hour_only |
| --- | --- | --- | --- |
| 1 | 0.224 | 0.144 | 0.559 |
| 2 | 0.235 | 0.149 | 0.553 |
| 3 | 0.282 | 0.146 | 0.572 |
| 4 | 0.278 | 0.156 | 0.561 |

## Slices with no defined WAPE

A slice with no scheduled service has no boardings and no forecast, so its WAPE has a zero denominator. It is reported as undefined. It is not counted as zero error and not as a pass.

- `route_band:R3:evening`: NO_SCHEDULED_SERVICE
- `route_band:R3:midday`: NO_SCHEDULED_SERVICE
- `route_band:R3:weekend`: NO_SCHEDULED_SERVICE
- `route_band:R6:weekend`: NO_SCHEDULED_SERVICE

## Intervals

An interval around a forecast total S is S plus or minus q times the square root of S + 1. The factor q is the 80th percentile of the scaled absolute errors of earlier forecasts at the same level. The check below takes q from folds 1 to 3 and counts how often the interval holds the actual total in fold 4. The last column is the same count for an interval of plain Poisson width, which assumes no day-to-day variation.

| Model | Level | q from folds 1 to 3 | Coverage in fold 4 | Plain Poisson coverage in fold 4 | q used in service |
| --- | --- | --- | --- | --- | --- |
| baseline | hour | 4.797 | 0.921 (2633/2860) | 0.429 | 4.4189 |
| baseline | band_week | 18.1968 | 1.000 (124/124) | 0.218 | 15.2738 |
| baseline | route_week | 36.8429 | 1.000 (28/28) | 0.036 | 30.4993 |
| full | hour | 2.5142 | 0.785 (2245/2860) | 0.508 | 2.5363 |
| full | band_week | 6.2825 | 0.911 (113/124) | 0.306 | 5.8018 |
| full | route_week | 10.1098 | 0.929 (26/28) | 0.179 | 9.583 |
| hour_only | hour | 8.9291 | 0.770 (2202/2860) | 0.088 | 9.0587 |
| hour_only | band_week | 42.2933 | 0.758 (94/124) | 0.008 | 42.7612 |
| hour_only | route_week | 82.7243 | 0.786 (22/28) | 0.000 | 82.9017 |

## Decision for each candidate

Rules `promotion-rules/2`: the candidate must lower the pooled WAPE by at least 2% of the baseline's, must not be worse than the baseline by more than 5% in any band or route, and an interval level is offered only when its fold 4 coverage is between 0.70 and 0.95.

- `full`: **promote_candidate**. Intervals offered at: hour, band_week, route_week.
- `hour_only`: **keep_baseline**.
  - overall WAPE 0.5611 against baseline 0.2534: relative gain -1.214 is below the required 0.020
  - band:am_peak: WAPE 0.5849 is worse than baseline 0.2498 beyond the tolerance
  - band:evening: WAPE 0.6049 is worse than baseline 0.2610 beyond the tolerance
  - band:midday: WAPE 0.5510 is worse than baseline 0.2553 beyond the tolerance
  - and 8 more slices

## What this does not show

- The data comes from a generator with a weekly pattern, a trend, break weeks and noise that were typed in. A model that fits it well has learned the generator.
- The folds are four windows of one 26-week series. They overlap in their training data and are not independent samples.
- The four weeks after the history are kept sealed. `evals/reports/final-scoring.md` holds the one scoring run on them, if it has been done.
