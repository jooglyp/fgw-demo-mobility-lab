"""Seeded generator for the imaginary network, its schedule and its hourly demand.

Everything here is invented. The town, the operator, the routes and the stops do
not exist. The demand process below was written for this demo: its shapes and
constants were typed in by hand and were not fitted to any data set.

The generator writes four files:

    fixtures/network.json         routes, stops, links and headways
    fixtures/demand_history.csv   26 weeks of hourly boardings per route
    fixtures/future_window.csv    the 4 weeks after the history, kept apart
    fixtures/MANIFEST.json        seed, version and a hash of each file

The future window is the final test set of the forecast benchmark. Training and
fold evaluation never read it; see ``data.load_future_window``.
"""

from __future__ import annotations

import csv
import hashlib
import io
import itertools
import json
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import numpy as np

SYNTH_VERSION = "synth/1"
DEFAULT_SEED = 20310303
OPERATOR = "Orrowmere Transit"
HISTORY_START = date(2030, 9, 2)  # a Monday
HISTORY_WEEKS = 26
FUTURE_WEEKS = 4
HOURS = tuple(range(6, 23))  # the hour that starts at 06:00 up to the hour that starts at 22:00

# Time bands. A band is a day type and a range of start hours [first, last).
BANDS: dict[str, tuple[str, int, int]] = {
    "am_peak": ("weekday", 6, 9),
    "midday": ("weekday", 9, 15),
    "pm_peak": ("weekday", 15, 19),
    "evening": ("weekday", 19, 23),
    "weekend": ("weekend", 6, 23),
}

FIXTURES = Path("fixtures")
FILES = ("network.json", "demand_history.csv", "future_window.csv")


@dataclass(frozen=True)
class RouteSpec:
    route_id: str
    name: str
    kind: str
    seats: int
    base: float  # boardings in the busiest weekday hour, before noise
    headways: dict[str, int | None]  # minutes between departures; None means no service
    trend: float  # relative change per week
    stops: int
    group: str  # which split the question cases about this route belong to


ROUTES: tuple[RouteSpec, ...] = (
    RouteSpec(
        "R1",
        "Velmar Trunk",
        "trunk",
        70,
        420,
        {"am_peak": 8, "midday": 12, "pm_peak": 8, "evening": 20, "weekend": 15},
        0.004,
        9,
        "dev",
    ),
    RouteSpec(
        "R2",
        "Ostrel Crosstown",
        "crosstown",
        55,
        260,
        {"am_peak": 10, "midday": 15, "pm_peak": 10, "evening": 20, "weekend": 20},
        0.001,
        8,
        "dev",
    ),
    RouteSpec(
        "R3",
        "Pellow Schools",
        "school",
        40,
        150,
        {"am_peak": 15, "midday": None, "pm_peak": 15, "evening": None, "weekend": None},
        0.0,
        6,
        "dev",
    ),
    RouteSpec(
        "R4",
        "Quarrin Loop",
        "loop",
        40,
        120,
        {"am_peak": 20, "midday": 30, "pm_peak": 20, "evening": 30, "weekend": 30},
        -0.003,
        7,
        "dev",
    ),
    RouteSpec(
        "R5",
        "Harbrin Link",
        "trunk",
        70,
        360,
        {"am_peak": 10, "midday": 12, "pm_peak": 10, "evening": 20, "weekend": 15},
        0.002,
        8,
        "holdout",
    ),
    RouteSpec(
        "R6",
        "Millet Shuttle",
        "shuttle",
        30,
        60,
        {"am_peak": 30, "midday": 30, "pm_peak": 30, "evening": 60, "weekend": None},
        0.0,
        6,
        "holdout",
    ),
    RouteSpec(
        "R7",
        "Tansel Ridge",
        "feeder",
        40,
        140,
        {"am_peak": 15, "midday": 20, "pm_peak": 15, "evening": 30, "weekend": 30},
        0.002,
        7,
        "fewshot",
    ),
)

# Relative demand by start hour 06..22 on a weekday, by route kind. Typed in by hand.
_WEEKDAY_PROFILE: dict[str, tuple[float, ...]] = {
    "trunk": (
        0.45,
        0.9,
        1.0,
        0.7,
        0.5,
        0.5,
        0.55,
        0.55,
        0.55,
        0.7,
        0.9,
        1.0,
        0.85,
        0.6,
        0.4,
        0.3,
        0.2,
    ),
    "crosstown": (
        0.35,
        0.7,
        0.85,
        0.7,
        0.65,
        0.7,
        0.8,
        0.75,
        0.7,
        0.8,
        0.95,
        1.0,
        0.8,
        0.6,
        0.45,
        0.3,
        0.2,
    ),
    "school": (0.2, 0.9, 1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.8, 0.3, 0.1, 0.0, 0.0, 0.0, 0.0),
    "loop": (
        0.3,
        0.6,
        0.8,
        0.7,
        0.7,
        0.75,
        0.8,
        0.75,
        0.7,
        0.75,
        0.9,
        1.0,
        0.8,
        0.55,
        0.4,
        0.3,
        0.2,
    ),
    "shuttle": (
        0.3,
        0.8,
        1.0,
        0.6,
        0.5,
        0.5,
        0.6,
        0.5,
        0.5,
        0.6,
        0.9,
        1.0,
        0.7,
        0.4,
        0.3,
        0.2,
        0.1,
    ),
    "feeder": (
        0.4,
        0.85,
        1.0,
        0.6,
        0.45,
        0.45,
        0.5,
        0.5,
        0.5,
        0.65,
        0.9,
        1.0,
        0.8,
        0.5,
        0.35,
        0.25,
        0.15,
    ),
}
_WEEKEND_PROFILE = (
    0.1,
    0.2,
    0.3,
    0.45,
    0.55,
    0.6,
    0.62,
    0.6,
    0.58,
    0.55,
    0.5,
    0.45,
    0.4,
    0.3,
    0.25,
    0.2,
    0.12,
)
_DOW_FACTOR = (0.96, 1.0, 1.02, 1.0, 1.05, 1.0, 0.8)  # Monday first
# School breaks: week index -> demand factor. The dates are published in advance, so the
# calendar is in network.json and a forecast may use it. Week 28 is in the future window.
_BREAK_WEEKS = {7: 0.75, 16: 0.7, 17: 0.72, 28: 0.75}
# (day offset from the start, route, first hour, last hour, factor): one-off busy evenings.
_EVENTS = (
    (33, "R1", 17, 22, 1.7),
    (89, "R2", 17, 22, 1.6),
    (152, "R5", 17, 22, 1.7),
    (194, "R1", 17, 22, 1.7),
)
_ROUTE_DAY_SIGMA = 0.12  # a route has good and bad days; the factor is shared by all its hours
_NETWORK_DAY_SIGMA = 0.06  # so does the whole network (weather)

_ONSETS = (
    "b",
    "br",
    "c",
    "d",
    "f",
    "g",
    "h",
    "k",
    "l",
    "m",
    "n",
    "p",
    "qu",
    "r",
    "s",
    "t",
    "v",
    "w",
)
_VOWELS = ("a", "e", "i", "o", "u", "ae", "ou")
_CODAS = ("l", "m", "n", "r", "s", "th", "x", "nd", "rn", "sk")
_PLACES = ("Gate", "Cross", "Row", "Yard", "Steps", "Green", "Halt", "Corner")


def _stop_name(rng: np.random.Generator) -> str:
    word = "".join(
        str(rng.choice(part)) for part in (_ONSETS, _VOWELS, _CODAS, _VOWELS, _CODAS)
    ).capitalize()
    return f"{word} {rng.choice(_PLACES)}"


def band_of(day: date, hour: int) -> str:
    if day.weekday() >= 5:
        return "weekend"
    for name, (day_type, first, last) in BANDS.items():
        if day_type == "weekday" and first <= hour < last:
            return name
    raise ValueError(f"hour {hour} is outside the service day")


def build_network(seed: int = DEFAULT_SEED) -> dict[str, Any]:
    rng = np.random.default_rng([seed, 1])
    stops: list[dict[str, str]] = []
    links: list[dict[str, Any]] = []
    routes: list[dict[str, Any]] = []
    names: set[str] = set()
    hub = None
    for spec in ROUTES:
        ids: list[str] = []
        for position in range(spec.stops):
            # Every route calls at one shared interchange, its third stop.
            if position == 2 and hub is not None:
                ids.append(hub)
                continue
            name = _stop_name(rng)
            while name in names:
                name = _stop_name(rng)
            names.add(name)
            stop_id = f"S{len(stops) + 1:03d}"
            stops.append({"stop_id": stop_id, "name": name})
            ids.append(stop_id)
            if position == 2:
                hub = stop_id
        for a, b in itertools.pairwise(ids):
            minutes = int(rng.integers(2, 7))
            links.append(
                {
                    "route_id": spec.route_id,
                    "from_stop": a,
                    "to_stop": b,
                    "minutes": minutes,
                    "km": round(minutes * float(rng.uniform(0.35, 0.5)), 2),
                }
            )
        routes.append(
            {
                "route_id": spec.route_id,
                "name": spec.name,
                "kind": spec.kind,
                "seats": spec.seats,
                "stops": ids,
                "headways": spec.headways,
                "layover_minutes": 5,
                "group": spec.group,
            }
        )
    return {
        "version": SYNTH_VERSION,
        "seed": seed,
        "operator": OPERATOR,
        "note": "Synthetic. The operator, routes and stops are invented.",
        "bands": {
            k: {"day_type": v[0], "first_hour": v[1], "last_hour": v[2]} for k, v in BANDS.items()
        },
        "calendar": {
            "break_week_starts": [
                (HISTORY_START + timedelta(days=7 * week)).isoformat()
                for week in sorted(_BREAK_WEEKS)
            ]
        },
        "routes": routes,
        "stops": stops,
        "links": links,
    }


def _expected(spec: RouteSpec, day_index: int, day: date, hour: int) -> float:
    band = band_of(day, hour)
    if spec.headways[band] is None:
        return 0.0
    slot = hour - HOURS[0]
    weekend = day.weekday() >= 5
    shape = _WEEKEND_PROFILE[slot] if weekend else _WEEKDAY_PROFILE[spec.kind][slot]
    week = day_index // 7
    level = spec.base * shape * _DOW_FACTOR[day.weekday()]
    level *= 1 + spec.trend * week
    level *= _BREAK_WEEKS.get(week, 1.0)
    for offset, route_id, first, last, factor in _EVENTS:
        if offset == day_index and route_id == spec.route_id and first <= hour < last:
            level *= factor
    return level


def build_demand(
    seed: int = DEFAULT_SEED,
) -> tuple[list[tuple[str, str, int, int]], list[tuple[str, str, int, int]]]:
    """Return (history rows, future-window rows). A row is (date, route_id, hour, boardings)."""
    rng = np.random.default_rng([seed, 2])
    days = (HISTORY_WEEKS + FUTURE_WEEKS) * 7
    network_day = rng.lognormal(0.0, _NETWORK_DAY_SIGMA, size=days)
    route_day = rng.lognormal(0.0, _ROUTE_DAY_SIGMA, size=(len(ROUTES), days))
    history: list[tuple[str, str, int, int]] = []
    future: list[tuple[str, str, int, int]] = []
    for day_index in range(days):
        day = HISTORY_START + timedelta(days=day_index)
        target = history if day_index < HISTORY_WEEKS * 7 else future
        for r, spec in enumerate(ROUTES):
            for hour in HOURS:
                mean = _expected(spec, day_index, day, hour)
                mean *= network_day[day_index] * route_day[r, day_index]
                boardings = int(rng.poisson(mean)) if mean > 0 else 0
                target.append((day.isoformat(), spec.route_id, hour, boardings))
    return history, future


def _csv(rows: list[tuple[str, str, int, int]]) -> str:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(["date", "route_id", "hour", "boardings"])
    writer.writerows(rows)
    return out.getvalue()


def render(seed: int = DEFAULT_SEED) -> dict[str, str]:
    """Every generated fixture file as text, keyed by file name."""
    history, future = build_demand(seed)
    files = {
        "network.json": json.dumps(build_network(seed), indent=2) + "\n",
        "demand_history.csv": _csv(history),
        "future_window.csv": _csv(future),
    }
    manifest = {
        "version": SYNTH_VERSION,
        "seed": seed,
        "history_start": HISTORY_START.isoformat(),
        "history_weeks": HISTORY_WEEKS,
        "future_weeks": FUTURE_WEEKS,
        "sha256": {name: hashlib.sha256(text.encode()).hexdigest() for name, text in files.items()},
    }
    files["MANIFEST.json"] = json.dumps(manifest, indent=2) + "\n"
    return files


def write_fixtures(root: Path = Path("."), seed: int = DEFAULT_SEED) -> list[str]:
    target = root / FIXTURES
    target.mkdir(parents=True, exist_ok=True)
    written = []
    for name, text in render(seed).items():
        (target / name).write_text(text, encoding="utf-8", newline="\n")
        written.append(str(FIXTURES / name))
    return written


def out_of_sync(root: Path = Path("."), seed: int = DEFAULT_SEED) -> list[str]:
    """Fixture files that differ from what the generator produces."""
    stale = []
    for name, text in render(seed).items():
        path = root / FIXTURES / name
        if not path.exists() or path.read_text(encoding="utf-8") != text:
            stale.append(str(FIXTURES / name))
    return stale
