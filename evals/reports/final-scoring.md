# Final scoring on the sealed future window

Synthetic data. This file is written once. The four weeks it scores were generated together with the history and were not read by any fitting, benchmark or evaluation code before this run.

- Candidate: `pr-8cb3107ef02b` (Poisson regression, fitted on the 26 weeks of history)
- Baseline: `sn-82c8cfb62117` (seasonal naive)
- Test weeks: 26 to 29, counted from the start of the history; the third of them is a published break week
- Code version: `a41a5294908e9fac1fdef2700e74a6eddca348f7`

| Slice | Baseline WAPE | Candidate WAPE |
| --- | --- | --- |
| overall | 0.215 | 0.132 |
| band:am_peak | 0.207 | 0.123 |
| band:midday | 0.218 | 0.124 |
| band:pm_peak | 0.212 | 0.123 |
| band:evening | 0.249 | 0.151 |
| band:weekend | 0.205 | 0.156 |
| route:R1 | 0.202 | 0.121 |
| route:R2 | 0.231 | 0.130 |
| route:R3 | 0.209 | 0.154 |
| route:R4 | 0.251 | 0.142 |
| route:R5 | 0.182 | 0.134 |
| route:R6 | 0.314 | 0.188 |
| route:R7 | 0.262 | 0.140 |
| horizon_week:1 | 0.189 | 0.149 |
| horizon_week:2 | 0.175 | 0.117 |
| horizon_week:3 | 0.359 | 0.143 |
| horizon_week:4 | 0.177 | 0.122 |

## Interval coverage of the candidate

The intervals are sized to hold the actual total about 8 times in 10.

| Level | Coverage |
| --- | --- |
| band_week | 0.871 (108/124) |
| hour | 0.837 (2395/2860) |
| route_week | 0.821 (23/28) |
