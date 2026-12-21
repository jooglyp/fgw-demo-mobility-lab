"""The network and the demand table, loaded from files and checked before anything uses them.

Demand is held as one integer array of shape (routes, days, hours). Day 0 is a
Monday and the number of days is a whole number of weeks, so week ``w`` is days
``7 * w`` to ``7 * w + 6`` and "everything before week w" is a plain slice.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import numpy as np

from .errors import InvalidRequest

HOURS = tuple(range(6, 23))
FIXTURES = Path("fixtures")
FINAL_SCORING = "final-scoring"


@dataclass(frozen=True)
class Route:
    route_id: str
    name: str
    kind: str
    seats: int
    stops: tuple[str, ...]
    headways: dict[str, int | None]
    layover_minutes: int
    group: str


@dataclass(frozen=True)
class Band:
    name: str
    day_type: str
    first_hour: int
    last_hour: int

    @property
    def hours(self) -> int:
        return self.last_hour - self.first_hour

    @property
    def days_per_week(self) -> int:
        return 5 if self.day_type == "weekday" else 2

    def day_offsets(self) -> tuple[int, ...]:
        return (0, 1, 2, 3, 4) if self.day_type == "weekday" else (5, 6)

    def hour_slots(self) -> tuple[int, ...]:
        return tuple(range(self.first_hour - HOURS[0], self.last_hour - HOURS[0]))


@dataclass(frozen=True)
class Network:
    operator: str
    version: str
    seed: int | None  # the generator seed written into the file, if any
    routes: tuple[Route, ...]
    bands: dict[str, Band]
    stop_names: dict[str, str]
    link_minutes: dict[tuple[str, str, str], int]  # (route, from stop, to stop) -> minutes
    break_week_starts: frozenset[date]  # Mondays of the published school-break weeks
    sha256: str

    @property
    def route_ids(self) -> tuple[str, ...]:
        return tuple(r.route_id for r in self.routes)

    def route(self, route_id: str) -> Route:
        for r in self.routes:
            if r.route_id == route_id:
                return r
        raise InvalidRequest(code="UNKNOWN_ROUTE")

    def band(self, name: str) -> Band:
        if name not in self.bands:
            raise InvalidRequest(code="UNKNOWN_BAND")
        return self.bands[name]

    def headway(self, route_id: str, band: str) -> int | None:
        return self.route(route_id).headways.get(self.band(band).name)

    def cycle_minutes(self, route_id: str) -> int:
        """Minutes for one round trip: out, back and a layover at each end.

        Every link of the route must be present. A missing link is an error, not a zero.
        """
        route = self.route(route_id)
        one_way = 0
        for a, b in zip(route.stops, route.stops[1:], strict=False):
            minutes = self.link_minutes.get((route_id, a, b))
            if minutes is None:
                raise InvalidRequest(code="MISSING_LINK")
            one_way += minutes
        return 2 * one_way + 2 * route.layover_minutes

    def in_service(self) -> np.ndarray:
        """Boolean array (routes, 7 weekdays, hours): is a departure scheduled in that slot?"""
        out = np.zeros((len(self.routes), 7, len(HOURS)), dtype=bool)
        for r, route in enumerate(self.routes):
            for band in self.bands.values():
                if route.headways.get(band.name) is None:
                    continue
                for d in band.day_offsets():
                    out[r, d, list(band.hour_slots())] = True
        return out


def parse_network(text: str) -> Network:
    raw = json.loads(text)
    routes = tuple(
        Route(
            route_id=r["route_id"],
            name=r["name"],
            kind=r["kind"],
            seats=int(r["seats"]),
            stops=tuple(r["stops"]),
            headways=dict(r["headways"]),
            layover_minutes=int(r["layover_minutes"]),
            group=r["group"],
        )
        for r in raw["routes"]
    )
    bands = {
        name: Band(name, b["day_type"], int(b["first_hour"]), int(b["last_hour"]))
        for name, b in raw["bands"].items()
    }
    return Network(
        operator=raw["operator"],
        version=raw["version"],
        seed=raw.get("seed"),
        routes=routes,
        bands=bands,
        stop_names={s["stop_id"]: s["name"] for s in raw["stops"]},
        link_minutes={
            (link["route_id"], link["from_stop"], link["to_stop"]): int(link["minutes"])
            for link in raw["links"]
        },
        break_week_starts=frozenset(
            date.fromisoformat(d) for d in raw.get("calendar", {}).get("break_week_starts", [])
        ),
        sha256=hashlib.sha256(text.encode()).hexdigest(),
    )


def load_network(root: Path = Path(".")) -> Network:
    return parse_network((root / FIXTURES / "network.json").read_text(encoding="utf-8"))


@dataclass(frozen=True)
class Demand:
    routes: tuple[str, ...]
    start: date
    values: np.ndarray  # (routes, days, hours), whole boardings
    sha256: str

    @property
    def days(self) -> int:
        return int(self.values.shape[1])

    @property
    def weeks(self) -> int:
        return self.days // 7

    def day(self, index: int) -> date:
        return self.start + timedelta(days=index)

    def week_start(self, week: int) -> date:
        return self.day(7 * week)

    def before(self, week: int) -> np.ndarray:
        """A copy of everything before ``week``. Nothing from that week or later is in it."""
        if not 0 <= week <= self.weeks:
            raise InvalidRequest(code="ORIGIN_OUTSIDE_DATA")
        return self.values[:, : 7 * week, :].copy()


def parse_demand(text: str, route_ids: tuple[str, ...]) -> Demand:
    """Read a demand table. Every problem is an ``InvalidRequest`` with a reason code.

    The table must hold one row for every route, day and service hour, start on a
    Monday and cover whole weeks. Boardings are whole numbers of zero or more.
    """
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames != ["date", "route_id", "hour", "boardings"]:
        raise InvalidRequest(code="UNEXPECTED_COLUMNS")
    seen: dict[tuple[str, str, int], int] = {}
    index = {r: i for i, r in enumerate(route_ids)}
    for row in reader:
        route_id = row["route_id"]
        if route_id not in index:
            raise InvalidRequest(code="UNKNOWN_ROUTE")
        try:
            day = date.fromisoformat(row["date"])
            hour = int(row["hour"])
            boardings = int(row["boardings"])
        except (TypeError, ValueError):
            raise InvalidRequest(code="VALUE_NOT_PARSEABLE") from None
        if hour not in HOURS:
            raise InvalidRequest(code="HOUR_OUTSIDE_SERVICE_DAY")
        if boardings < 0:
            raise InvalidRequest(code="NEGATIVE_BOARDINGS")
        key = (day.isoformat(), route_id, hour)
        if key in seen:
            raise InvalidRequest(code="DUPLICATE_ROW")
        seen[key] = boardings
    if not seen:
        raise InvalidRequest(code="EMPTY_TABLE")
    days = sorted({k[0] for k in seen})
    start, end = date.fromisoformat(days[0]), date.fromisoformat(days[-1])
    if start.weekday() != 0:
        raise InvalidRequest(code="START_NOT_MONDAY")
    span = (end - start).days + 1
    if span != len(days):
        raise InvalidRequest(code="DATE_GAP")
    if span % 7:
        raise InvalidRequest(code="NOT_WHOLE_WEEKS")
    if len(seen) != span * len(route_ids) * len(HOURS):
        raise InvalidRequest(code="MISSING_ROWS")
    values = np.zeros((len(route_ids), span, len(HOURS)), dtype=np.int64)
    for (day_text, route_id, hour), boardings in seen.items():
        values[index[route_id], (date.fromisoformat(day_text) - start).days, hour - HOURS[0]] = (
            boardings
        )
    return Demand(route_ids, start, values, hashlib.sha256(text.encode()).hexdigest())


def load_history(network: Network, root: Path = Path(".")) -> Demand:
    text = (root / FIXTURES / "demand_history.csv").read_text(encoding="utf-8")
    return parse_demand(text, network.route_ids)


def load_future_window(network: Network, *, purpose: str, root: Path = Path(".")) -> Demand:
    """The four weeks after the history. Only the final scoring step may read them.

    The caller has to say so. A training or fold-evaluation code path that calls this
    by accident fails here instead of quietly using the test set.
    """
    if purpose != FINAL_SCORING:
        raise InvalidRequest(code="FUTURE_WINDOW_IS_SEALED")
    text = (root / FIXTURES / "future_window.csv").read_text(encoding="utf-8")
    return parse_demand(text, network.route_ids)


def manifest(root: Path = Path(".")) -> dict[str, Any]:
    return json.loads((root / FIXTURES / "MANIFEST.json").read_text(encoding="utf-8"))
