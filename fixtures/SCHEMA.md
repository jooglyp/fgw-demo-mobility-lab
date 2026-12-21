# Fixture schema

Everything in this folder is synthetic. It is written by the seeded generator in `src/mobility_lab/synth/generator.py` and checked by `make generate` followed by `mobility-lab generate --check` in CI. The operator, the town, the routes and the stops do not exist. The demand process was written for this demo: its shapes and constants were typed in by hand and were not fitted to any data set.

| File | Content |
| --- | --- |
| `network.json` | Operator name, generator version and seed, five time bands, the school-break calendar, seven routes with their headways, 45 stops and 44 links |
| `demand_history.csv` | 26 weeks of hourly boardings per route, from Monday 2030-09-02 |
| `future_window.csv` | The four weeks after the history. Sealed: see below |
| `MANIFEST.json` | Seed, generator version, dates and a sha256 of each file |
| `identities.json` | Four demo users and their roles |

## network.json

| Field | Meaning |
| --- | --- |
| `bands` | `am_peak` (weekdays 06 to 09), `midday` (09 to 15), `pm_peak` (15 to 19), `evening` (19 to 23), `weekend` (Saturday and Sunday 06 to 23). Hours are start hours; the last hour is exclusive |
| `calendar.break_week_starts` | Mondays of the published school-break weeks. Known in advance, so a forecast may use them |
| `routes[].route_id`, `name`, `kind` | `R1` to `R7` with invented names |
| `routes[].headways` | Minutes between departures per band. `null` means the route does not run in that band |
| `routes[].seats` | Seats per vehicle |
| `routes[].stops`, `layover_minutes` | Stop sequence and the layover at each end. Used with the links for the round-trip time |
| `routes[].group` | `dev`, `holdout` or `fewshot`. Questions in the development split name only `dev` routes. `R5` and `R6` appear only in held-out questions. `R7` appears only in the examples inside the prompts |
| `stops[]` | `stop_id`, invented `name` |
| `links[]` | `route_id`, `from_stop`, `to_stop`, `minutes`, `km` |

## demand_history.csv and future_window.csv

One row per date, route and hour of the service day, for every route. An hour in which a route does not run has zero boardings.

| Column | Meaning |
| --- | --- |
| `date` | ISO date |
| `route_id` | `R1` to `R7` |
| `hour` | Start hour, 6 to 22 |
| `boardings` | Whole number of boardings in that hour on that route. A total, with no rider, card or trip records behind it |

The generator builds a mean for each route, day and hour from a route level, an hour-of-day shape for the route's kind, a day-of-week factor, a slow linear trend, a factor for break weeks and a few one-off events. It multiplies that by two lognormal day effects, one shared by the whole network and one per route, and draws the count from a Poisson distribution. The day effects make the counts more variable than a plain Poisson model expects, which is why the forecast intervals are sized from past errors.

## The sealed future window

`future_window.csv` is the final test set of the forecast benchmark. `data.load_future_window` refuses to read it unless it is called with `purpose="final-scoring"`. The batch pipeline, the fold benchmark, the tools and the evaluation never call it. The one scoring run is `python -m mobility_lab.evalkit final-scoring --i-have-frozen-the-candidate`, which refuses to run a second time. The file is left out of the container image.

## identities.json

| User | Roles |
| --- | --- |
| `analyst-ines` | analyst |
| `operator-omar` | analyst, operator |
| `approver-ada` | analyst, approver |
| `lead-lars` | analyst, operator, approver. Holds both roles and still cannot approve a run he started |
