"""Independent reference calculation for the scored cases. Synthetic data only.

This file is a second implementation of every number the tools report. It
imports nothing from the rest of the package and uses no array library: it
reads the two fixture files with the standard library and works in plain loops
over days and hours. The constants of the scenario rule are typed here again
on purpose. If this file and the tools disagree on a number, one of them is
wrong, and the evaluation reports the case.

What is shared with the code under test: the fixture files, the model artifact
(its coefficients and interval factors) and the written definition of each
quantity. Nothing else.
"""

from __future__ import annotations

import csv
import json
import math
from datetime import date, timedelta
from pathlib import Path
from typing import Any

FIRST_HOUR, LAST_HOUR = 6, 23  # service day: the hours that start at 06:00 up to 22:00
ELASTICITY, ELASTICITY_WEAK, ELASTICITY_STRONG = 0.4, 0.2, 0.6
HEADWAY_MIN, HEADWAY_MAX = 2.0, 120.0
FACTOR_MIN, FACTOR_MAX = 0.25, 4.0


class Reference:
    def __init__(self, fixtures: Path, artifact: dict[str, Any]) -> None:
        network = json.loads((fixtures / "network.json").read_text(encoding="utf-8"))
        self.routes = {r["route_id"]: r for r in network["routes"]}
        self.route_order = [r["route_id"] for r in network["routes"]]
        self.bands = network["bands"]
        self.break_starts = {
            date.fromisoformat(d) for d in network["calendar"]["break_week_starts"]
        }
        self.links = {
            (link["route_id"], link["from_stop"], link["to_stop"]): link["minutes"]
            for link in network["links"]
        }
        self.count: dict[tuple[str, date, int], int] = {}
        with (fixtures / "demand_history.csv").open(encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                self.count[(row["route_id"], date.fromisoformat(row["date"]), int(row["hour"]))] = (
                    int(row["boardings"])
                )
        days = sorted({day for _, day, _ in self.count})
        self.first_day, self.last_day = days[0], days[-1]
        self.weeks = len(days) // 7
        self.origin = self.first_day + timedelta(days=7 * self.weeks)  # Monday of forecast week 1
        self.artifact = artifact
        self.coef = (
            dict(zip(artifact["columns"], artifact["coef"], strict=True))
            if "columns" in artifact
            else {}
        )

    # -- schedule ----------------------------------------------------------------------
    def band_of(self, weekday: int, hour: int) -> str:
        for name, band in self.bands.items():
            weekend = band["day_type"] == "weekend"
            if weekend == (weekday >= 5) and band["first_hour"] <= hour < band["last_hour"]:
                return name
        raise ValueError("hour outside the service day")

    def band_days(self, band: str) -> list[int]:
        return [5, 6] if self.bands[band]["day_type"] == "weekend" else [0, 1, 2, 3, 4]

    def bands_of_request(self, route_id: str, band: str) -> list[str]:
        route = self.routes[route_id]
        if band == "all":
            return [name for name in self.bands if route["headways"][name] is not None]
        return [band] if route["headways"][band] is not None else []

    def cycle_minutes(self, route_id: str) -> int:
        route = self.routes[route_id]
        stops = route["stops"]
        one_way = sum(self.links[(route_id, stops[i], stops[i + 1])] for i in range(len(stops) - 1))
        return 2 * one_way + 2 * route["layover_minutes"]

    # -- forecast ----------------------------------------------------------------------
    def _regular_weeks(self) -> list[int]:
        """The last four weeks of history that are not school-break weeks."""
        regular = [
            w
            for w in range(self.weeks)
            if self.first_day + timedelta(days=7 * w) not in self.break_starts
        ]
        return regular[-4:]

    def hourly_forecast(self, route_id: str, week: int, weekday: int, hour: int) -> float:
        """Expected boardings in one hour of forecast week ``week`` (1 is the first week)."""
        if self.routes[route_id]["headways"][self.band_of(weekday, hour)] is None:
            return 0.0  # no departure is scheduled, so nobody can board
        if self.artifact["kind"] == "seasonal-naive":
            last_week_day = self.first_day + timedelta(days=7 * (self.weeks - 1) + weekday)
            return float(self.count[(route_id, last_week_day, hour)])
        level = (
            sum(
                self.count[(route_id, self.first_day + timedelta(days=7 * w + weekday), hour)]
                for w in self._regular_weeks()
            )
            / 4.0
        )
        eta = self.artifact["intercept"]
        eta += self.coef.get(f"route_{route_id}", 0.0)
        eta += self.coef.get(f"{'weekend' if weekday >= 5 else 'weekday'}_h{hour:02d}", 0.0)
        eta += self.coef.get(f"dow_{weekday}", 0.0)
        eta += self.coef["log1p_lag_mean4"] * math.log(1.0 + level)
        target_monday = self.origin + timedelta(days=7 * (week - 1))
        if target_monday in self.break_starts:
            eta += self.coef["break_week"]
        return math.exp(eta)

    def band_forecast(self, route_id: str, band: str, week: int) -> float:
        total = 0.0
        for weekday in self.band_days(band):
            for hour in range(self.bands[band]["first_hour"], self.bands[band]["last_hour"]):
                total += self.hourly_forecast(route_id, week, weekday, hour)
        return total

    def interval(self, total: float, level: str) -> tuple[int | None, int | None]:
        factor = (self.artifact.get("intervals") or {}).get("factors", {}).get(level)
        if factor is None:
            return None, None
        width = factor * math.sqrt(total + 1.0)
        return max(0, round(total - width)), round(total + width)

    # -- the four tools ----------------------------------------------------------------
    def forecast_summary(self, route_id: str, band: str, week: int = 1) -> dict[str, float | None]:
        names = self.bands_of_request(route_id, band)
        if not names:
            raise LookupError("NO_SERVICE_IN_BAND")
        total = sum(self.band_forecast(route_id, name, week) for name in names)
        low, high = self.interval(total, "route_week" if band == "all" else "band_week")
        return {"forecast_boardings": round(total), "forecast_low": low, "forecast_high": high}

    def scenario(
        self,
        route_id: str,
        band: str,
        *,
        headway_minutes: float | None = None,
        headway_factor: float | None = None,
        week: int = 1,
    ) -> dict[str, float | None]:
        names = self.bands_of_request(route_id, band)
        if not names:
            raise LookupError("NO_SERVICE_IN_BAND")
        route = self.routes[route_id]
        forecast = scenario = weak = strong = trips_before = trips_after = 0.0
        pairs: list[tuple[float, float]] = []
        for name in names:
            current = float(route["headways"][name])
            after = (
                float(headway_minutes)
                if headway_minutes is not None
                else current * float(headway_factor or 0)
            )
            if after <= 0:
                raise LookupError("IMPOSSIBLE_CHANGE")
            # The rule is stated for moderate changes only: between a quarter and four times
            # the current headway, and never outside 2 to 120 minutes.
            if not FACTOR_MIN <= after / current <= FACTOR_MAX:
                raise LookupError("CHANGE_OUT_OF_RANGE")
            if not HEADWAY_MIN <= after <= HEADWAY_MAX:
                raise LookupError("HEADWAY_OUT_OF_RANGE")
            pairs.append((current, after))
            part = self.band_forecast(route_id, name, week)
            hours = (self.bands[name]["last_hour"] - self.bands[name]["first_hour"]) * len(
                self.band_days(name)
            )
            ratio = after / current
            forecast += part
            scenario += part * ratio ** (-ELASTICITY)
            weak += part * ratio ** (-ELASTICITY_WEAK)
            strong += part * ratio ** (-ELASTICITY_STRONG)
            trips_before += 60.0 / current * hours
            trips_after += 60.0 / after * hours
        low, high = self.interval(forecast, "route_week" if band == "all" else "band_week")
        baseline, scenario_whole = round(forecast), round(scenario)
        # Network totals: whole numbers per route, summed, over the bands the change covers.
        network_before = network_after = 0
        for other in self.route_order:
            own = [n for n in names if self.routes[other]["headways"][n] is not None]
            if not own:
                continue
            if other == route_id:
                network_before += baseline
                network_after += scenario_whole
            else:
                whole = round(sum(self.band_forecast(other, n, week) for n in own))
                network_before += whole
                network_after += whole
        cycle_hours = self.cycle_minutes(route_id) / 60.0
        single = pairs[0] if len(pairs) == 1 else None
        return {
            "headway_before": single[0] if single else None,
            "headway_after": round(single[1], 1) if single else None,
            "wait_before": round(single[0] / 2, 1) if single else None,
            "wait_after": round(single[1] / 2, 1) if single else None,
            "trips_before": round(trips_before, 1),
            "trips_after": round(trips_after, 1),
            "baseline_boardings": baseline,
            "baseline_low": low,
            "baseline_high": high,
            "scenario_boardings": scenario_whole,
            "scenario_weak_response": round(weak),
            "scenario_strong_response": round(strong),
            "boardings_change": scenario_whole - baseline,
            "boardings_change_percent": None
            if baseline == 0
            else round(100.0 * (scenario / forecast - 1.0), 1),
            "vehicle_hours_before": round(trips_before * cycle_hours, 1),
            "vehicle_hours_after": round(trips_after * cycle_hours, 1),
            "boardings_per_trip_before": round(baseline / trips_before, 1),
            "boardings_per_trip_after": round(scenario_whole / trips_after, 1),
            "seats": int(route["seats"]),
            "network_before": network_before,
            "network_after": network_after,
        }

    def _window(self, weeks: int) -> list[date]:
        return [self.last_day - timedelta(days=offset) for offset in range(7 * weeks)]

    def history_total(self, route_id: str, band: str, weeks: int) -> dict[str, float | None]:
        names = self.bands_of_request(route_id, band)
        if not names:
            raise LookupError("NO_SERVICE_IN_BAND")
        total = 0
        for day in self._window(weeks):
            for hour in range(FIRST_HOUR, LAST_HOUR):
                if self.band_of(day.weekday(), hour) in names:
                    total += self.count[(route_id, day, hour)]
        return {"total_boardings": total, "weeks": weeks}

    def busiest_hour(self, route_id: str, band: str, weeks: int) -> dict[str, float | None]:
        """The start hour with the highest mean boardings.

        Within one band the mean is over the days of that band. With every band, weekday
        and weekend hours are kept apart and the higher of the two means stands for the hour.
        The earliest hour wins a tie.
        """
        names = self.bands_of_request(route_id, band)
        if not names:
            raise LookupError("NO_SERVICE_IN_BAND")
        best: dict[int, float] = {}
        for name in names:
            for hour in range(self.bands[name]["first_hour"], self.bands[name]["last_hour"]):
                counts = [
                    self.count[(route_id, day, hour)]
                    for day in self._window(weeks)
                    if day.weekday() in self.band_days(name)
                ]
                mean = sum(counts) / len(counts)
                best[hour] = max(best.get(hour, 0.0), mean)
        hour = sorted(best, key=lambda h: (-best[h], h))[0]
        return {"busiest_hour": hour, "mean_boardings": round(best[hour], 1), "weeks": weeks}
