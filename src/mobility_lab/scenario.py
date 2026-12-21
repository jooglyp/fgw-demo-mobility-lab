"""The scenario rule: what the calculation says would change if a route ran more or less often.

The rule is invented for this demo and is deliberately simple. Its assumptions
are returned with every result. A scenario result is arithmetic on a forecast
under those assumptions. It is not an observed effect of any service change,
and nothing in this repository estimates such an effect.
"""

from __future__ import annotations

import math

import numpy as np

from .benchmark import half_width
from .data import Band, Network
from .domain import ForecastSpec, ScenarioSpec, ToolResult, Value, result_id
from .errors import InvalidRequest

RULE_VERSION = "scenario-rule/1"
ELASTICITY = 0.4
ELASTICITY_RANGE = (0.2, 0.6)
FACTOR_RANGE = (0.25, 4.0)
HEADWAY_RANGE = (2.0, 120.0)

ASSUMPTIONS = (
    f"Boardings respond to frequency with a constant elasticity of {ELASTICITY} "
    f"(range shown: {ELASTICITY_RANGE[0]} to {ELASTICITY_RANGE[1]}). The value is an assumption "
    "of this demo. It was not estimated from the data.",
    "Riders arrive at random and departures are evenly spaced, so the average wait is half the headway.",
    f"The rule is used for moderate changes only: a new headway between {FACTOR_RANGE[0]} and "
    f"{FACTOR_RANGE[1]} times the current one, and between {HEADWAY_RANGE[0]} and "
    f"{HEADWAY_RANGE[1]} minutes.",
    "Only the changed route and band respond. Other routes, other bands and transfers stay as forecast.",
    "The baseline is a forecast and has its own error. The interval shown belongs to the baseline.",
    "This is a calculation under the assumptions above. It is not an observed effect of a service change.",
)


def fmt(number: float, decimals: int = 1) -> str:
    """How a number is written everywhere: no trailing zero, no negative zero."""
    rounded = round(float(number), decimals) + 0.0
    return str(int(rounded)) if rounded == int(rounded) else f"{rounded:.{decimals}f}"


def bands_in_service(network: Network, route_id: str, band: str) -> list[Band]:
    """The bands a request covers: the named one, or every band the route runs in."""
    route = network.route(route_id)
    if band == "all":
        chosen = [b for b in network.bands.values() if route.headways.get(b.name) is not None]
    else:
        chosen = [network.band(band)] if route.headways.get(network.band(band).name) else []
    if not chosen:
        raise InvalidRequest(code="NO_SERVICE_IN_BAND")
    return chosen


def band_total(block: np.ndarray, network: Network, route_id: str, band: Band, week: int) -> float:
    """Forecast boardings of one route in one band in one forecast week."""
    r = network.route_ids.index(route_id)
    part = block[r, week - 1][list(band.day_offsets())][:, list(band.hour_slots())]
    return float(part.sum())


def interval_level(band: str) -> str:
    return "route_week" if band == "all" else "band_week"


def new_headways(spec: ScenarioSpec, network: Network) -> dict[str, tuple[float, float]]:
    """Validate a scenario. Returns {band: (current headway, scenario headway)} in minutes."""
    if (spec.headway_factor is None) == (spec.headway_minutes is None):
        raise InvalidRequest(code="CHANGE_NOT_STATED")
    out: dict[str, tuple[float, float]] = {}
    for band in bands_in_service(network, spec.route_id, spec.band):
        current = float(network.headway(spec.route_id, band.name) or 0)
        if spec.headway_minutes is not None:
            after = float(spec.headway_minutes)
        else:
            factor = float(spec.headway_factor or 0)
            if not math.isfinite(factor) or factor <= 0:
                raise InvalidRequest(code="IMPOSSIBLE_CHANGE")
            after = current * factor
        if not math.isfinite(after) or after <= 0:
            raise InvalidRequest(code="IMPOSSIBLE_CHANGE")
        if not FACTOR_RANGE[0] <= after / current <= FACTOR_RANGE[1]:
            raise InvalidRequest(code="CHANGE_OUT_OF_RANGE")
        if not HEADWAY_RANGE[0] <= after <= HEADWAY_RANGE[1]:
            raise InvalidRequest(code="HEADWAY_OUT_OF_RANGE")
        out[band.name] = (current, after)
    network.cycle_minutes(spec.route_id)  # raises MISSING_LINK when the route cannot be timed
    return out


def _interval(total: float, factor: float | None) -> tuple[int | None, int | None]:
    if factor is None:
        return None, None
    width = half_width(total, factor)
    return max(0, round(total - width)), round(total + width)


def _value(
    vid: str, label: str, value: float | int | None, unit: str, kind: str, decimals: int = 1
) -> Value:
    display = "undefined" if value is None else fmt(value, decimals)
    return Value(id=vid, label=label, value=value, unit=unit, display=display, kind=kind)  # type: ignore[arg-type]


def run_scenario(
    spec: ScenarioSpec,
    network: Network,
    block: np.ndarray,
    interval_factors: dict[str, float],
    model_version: str,
    data_sha256: str,
) -> ToolResult:
    """Apply the rule to one route. ``block`` is the forecast (routes, weeks, 7, hours)."""
    headways = new_headways(spec, network)
    route = network.route(spec.route_id)
    cycle_hours = network.cycle_minutes(route.route_id) / 60.0
    forecast = scenario_exact = weak_exact = strong_exact = 0.0
    trips_before = trips_after = 0.0
    bands: dict[str, dict[str, float]] = {}
    for name, (current, after) in headways.items():
        band = network.band(name)
        hours = band.hours * band.days_per_week
        part = band_total(block, network, route.route_id, band, spec.week)
        ratio = after / current
        forecast += part
        scenario_exact += part * ratio ** (-ELASTICITY)
        weak_exact += part * ratio ** (-ELASTICITY_RANGE[0])
        strong_exact += part * ratio ** (-ELASTICITY_RANGE[1])
        trips_before += 60.0 / current * hours
        trips_after += 60.0 / after * hours
        bands[name] = {"headway_before": current, "headway_after": round(after, 1)}
    baseline, scenario = round(forecast), round(scenario_exact)
    low, high = _interval(forecast, interval_factors.get(interval_level(spec.band)))
    change = scenario - baseline
    percent = None if baseline == 0 else round(100.0 * (scenario_exact / forecast - 1.0), 1) + 0.0
    single = next(iter(headways.values())) if len(headways) == 1 else None

    # Totals are sums of the whole numbers reported for each route, so they reconcile exactly.
    covered = set(headways)
    parts: dict[str, dict[str, int]] = {}
    for other in network.routes:
        own = [
            b
            for b in network.bands.values()
            if b.name in covered and other.headways.get(b.name) is not None
        ]
        if not own:
            continue
        before = round(sum(band_total(block, network, other.route_id, b, spec.week) for b in own))
        parts[other.route_id] = {
            "before": baseline if other.route_id == route.route_id else before,
            "after": scenario if other.route_id == route.route_id else before,
        }
    total_before = sum(p["before"] for p in parts.values())
    total_after = sum(p["after"] for p in parts.values())

    v = _value
    values = [
        v(
            "headway_before",
            "current headway",
            single[0] if single else None,
            "minutes",
            "schedule",
        ),
        v(
            "headway_after",
            "scenario headway",
            round(single[1], 1) if single else None,
            "minutes",
            "input",
        ),
        v(
            "wait_before",
            "average wait now",
            round(single[0] / 2, 1) if single else None,
            "minutes",
            "computed",
        ),
        v(
            "wait_after",
            "average wait in the scenario",
            round(single[1] / 2, 1) if single else None,
            "minutes",
            "computed",
        ),
        v(
            "trips_before",
            "departures now",
            round(trips_before, 1),
            "departures per week",
            "computed",
        ),
        v(
            "trips_after",
            "departures in the scenario",
            round(trips_after, 1),
            "departures per week",
            "computed",
        ),
        v(
            "baseline_boardings",
            "forecast boardings, no change",
            baseline,
            "boardings per week",
            "forecast",
            0,
        ),
        v("baseline_low", "forecast interval, lower end", low, "boardings per week", "forecast", 0),
        v(
            "baseline_high",
            "forecast interval, upper end",
            high,
            "boardings per week",
            "forecast",
            0,
        ),
        v(
            "scenario_boardings",
            "boardings in the scenario",
            scenario,
            "boardings per week",
            "computed",
            0,
        ),
        v(
            "scenario_weak_response",
            "boardings if riders respond weakly",
            round(weak_exact),
            "boardings per week",
            "computed",
            0,
        ),
        v(
            "scenario_strong_response",
            "boardings if riders respond strongly",
            round(strong_exact),
            "boardings per week",
            "computed",
            0,
        ),
        v("boardings_change", "change in boardings", change, "boardings per week", "computed", 0),
        v("boardings_change_percent", "change in boardings", percent, "percent", "computed"),
        v(
            "vehicle_hours_before",
            "vehicle hours now",
            round(trips_before * cycle_hours, 1),
            "vehicle hours per week",
            "computed",
        ),
        v(
            "vehicle_hours_after",
            "vehicle hours in the scenario",
            round(trips_after * cycle_hours, 1),
            "vehicle hours per week",
            "computed",
        ),
        v(
            "boardings_per_trip_before",
            "boardings per departure now",
            round(baseline / trips_before, 1),
            "boardings per departure",
            "computed",
        ),
        v(
            "boardings_per_trip_after",
            "boardings per departure in the scenario",
            round(scenario / trips_after, 1),
            "boardings per departure",
            "computed",
        ),
        v("seats", "seats per vehicle", route.seats, "seats", "schedule", 0),
        v(
            "network_before",
            "all routes, same bands, no change",
            total_before,
            "boardings per week",
            "forecast",
            0,
        ),
        v(
            "network_after",
            "all routes, same bands, scenario",
            total_after,
            "boardings per week",
            "computed",
            0,
        ),
    ]
    signed = {"boardings_change", "boardings_change_percent"}
    if any(x.value is not None and x.value < 0 and x.id not in signed for x in values):
        raise InvalidRequest(code="NEGATIVE_OUTPUT")
    notes = []
    if single is None:
        notes.append(
            "The change covers every band the route runs in. Headways by band, in minutes: "
            + "; ".join(
                f"{name} {fmt(b['headway_before'])} to {fmt(b['headway_after'])}"
                for name, b in bands.items()
            )
            + "."
        )
    if low is None:
        notes.append(
            "No interval is offered: the promoted model has no interval factor for this level."
        )
    if percent is None:
        notes.append("The baseline forecast is zero, so a percentage change is undefined.")
    if scenario / trips_after > route.seats:
        notes.append(
            "Boardings per departure exceed the seats of one vehicle in the scenario. This is a "
            "crude indicator: it ignores where riders get on and off."
        )
    payload = spec.model_dump()
    return ToolResult(
        result_id=result_id("run_scenario", payload, model_version, data_sha256),
        tool="run_scenario",
        spec=payload,
        model_version=model_version,
        rule_version=RULE_VERSION,
        data_sha256=data_sha256,
        values=values,
        assumptions=list(ASSUMPTIONS),
        notes=notes,
        table=parts,
        bands=bands,
    )


def forecast_summary(
    spec: ForecastSpec,
    network: Network,
    block: np.ndarray,
    interval_factors: dict[str, float],
    model_version: str,
    data_sha256: str,
) -> ToolResult:
    bands = bands_in_service(network, spec.route_id, spec.band)
    forecast = sum(band_total(block, network, spec.route_id, b, spec.week) for b in bands)
    low, high = _interval(forecast, interval_factors.get(interval_level(spec.band)))
    payload = spec.model_dump()
    unit = "boardings per week"
    return ToolResult(
        result_id=result_id("forecast_summary", payload, model_version, data_sha256),
        tool="forecast_summary",
        spec=payload,
        model_version=model_version,
        rule_version=None,
        data_sha256=data_sha256,
        values=[
            _value(
                "forecast_boardings", "forecast boardings", round(forecast), unit, "forecast", 0
            ),
            _value("forecast_low", "forecast interval, lower end", low, unit, "forecast", 0),
            _value("forecast_high", "forecast interval, upper end", high, unit, "forecast", 0),
        ],
        assumptions=[
            "The forecast uses demand before the origin week, the published schedule and the published break weeks.",
            *(
                [
                    "The interval is sized to hold the actual total about 8 times in 10, judged on earlier forecasts of the same kind."
                ]
                if low is not None
                else []
            ),
        ],
        notes=[]
        if low is not None
        else ["No interval is offered: the promoted model has no interval factor for this level."],
    )
