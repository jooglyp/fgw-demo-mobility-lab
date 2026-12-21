"""Features for the forecast models, built as of an origin week.

The origin week ``w`` is the first week being forecast. A feature for any target
in week ``w`` or later may use demand from weeks before ``w`` and nothing else.
``build_lags`` receives a copy of exactly that slice, so it cannot reach further.

Three things are known in advance and are not leakage: the calendar (day of
week, hour), the published schedule (whether a slot has service) and the
published school-break weeks.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .data import HOURS, Demand, Network
from .errors import InvalidRequest

FEATURES_VERSION = "features/3"
LAG_WEEKS = 4
MAX_HORIZON_WEEKS = 4
# Feature sets. "full" is the candidate model. "hour_only" is a deliberately poor model that
# ignores the route and the recent level; it exists to show the fallback decision.
FEATURE_SETS = ("full", "hour_only")


@dataclass(frozen=True)
class Lags:
    origin_week: int
    mean4: np.ndarray  # (routes, 7, hours): mean of the slot over the last four regular weeks
    last: np.ndarray  # (routes, 7, hours): the slot in the last week, break or not
    source_days: int  # how many days of history the lags were computed from


def is_break(demand: Demand, network: Network, week: int) -> bool:
    return demand.week_start(week) in network.break_week_starts


def assert_no_future(source_days: int, origin_week: int) -> None:
    """Fail if a feature source reaches into the origin week or beyond."""
    if source_days > 7 * origin_week:
        raise InvalidRequest(code="FUTURE_LEAKAGE")


def build_lags(demand: Demand, network: Network, origin_week: int) -> Lags:
    past = demand.before(origin_week)  # a copy that ends the day before the origin week
    assert_no_future(past.shape[1], origin_week)
    regular = [w for w in range(origin_week) if not is_break(demand, network, w)]
    if len(regular) < LAG_WEEKS:
        raise InvalidRequest(code="NOT_ENOUGH_HISTORY")
    weeks = past.reshape(past.shape[0], origin_week, 7, len(HOURS))
    return Lags(
        origin_week=origin_week,
        mean4=weeks[:, regular[-LAG_WEEKS:]].mean(axis=1),
        last=weeks[:, -1].astype(float),
        source_days=int(past.shape[1]),
    )


def columns(network: Network, feature_set: str) -> list[str]:
    """Column names, chosen so that no column is a linear combination of the others.

    The hour indicators leave out the first weekday hour, which the intercept stands for.
    The weekend hour indicators add up to "is a weekend day", so the day-of-week group has
    Tuesday to Saturday only: Monday is the weekday reference and Sunday the weekend one.
    A test checks the rank of the training matrix.
    """
    hours = [f"{kind}_h{h:02d}" for kind in ("weekday", "weekend") for h in HOURS][1:]
    if feature_set == "hour_only":
        return hours
    if feature_set == "full":
        return [
            *(f"route_{r}" for r in network.route_ids[1:]),
            *hours,
            *(f"dow_{d}" for d in range(1, 6)),
            "log1p_lag_mean4",
            "break_week",
        ]
    raise InvalidRequest(code="UNKNOWN_FEATURE_SET")


def design(
    network: Network, lags: Lags, feature_set: str, target_is_break: bool
) -> tuple[np.ndarray, np.ndarray]:
    """Design matrix for one target week and the mask of slots that have service.

    Returns (X, in_service). X has one row per (route, weekday, hour) slot in that order.
    """
    names = columns(network, feature_set)
    n_routes, n_hours = len(network.route_ids), len(HOURS)
    r, d, h = np.meshgrid(np.arange(n_routes), np.arange(7), np.arange(n_hours), indexing="ij")
    r, d, h = r.ravel(), d.ravel(), h.ravel()
    x = np.zeros((r.size, len(names)))

    def one_hot(level: np.ndarray, first_column: int) -> None:
        keep = level > 0  # level 0 is the reference level and has no column
        x[np.flatnonzero(keep), first_column + level[keep] - 1] = 1.0

    one_hot(np.where(d >= 5, n_hours, 0) + h, names.index("weekday_h07"))
    if feature_set == "full":
        one_hot(r, 0)
        one_hot(np.where(d == 6, 0, d), names.index("dow_1"))  # Sunday has no column
        x[:, names.index("log1p_lag_mean4")] = np.log1p(lags.mean4.ravel())
        x[:, names.index("break_week")] = 1.0 if target_is_break else 0.0
    return x, network.in_service().ravel()


def training_rows(
    demand: Demand, network: Network, origin_week: int, feature_set: str
) -> tuple[np.ndarray, np.ndarray]:
    """Rows to fit a model that will forecast from ``origin_week``.

    Each earlier week ``w`` plays the origin in turn: features as of ``w``, targets
    from weeks ``w`` to ``w + 3``, as long as the target week is before the real
    origin. Slots without service are left out; their forecast is zero by rule.
    """
    past = demand.before(origin_week)
    weeks = past.reshape(past.shape[0], origin_week, 7, len(HOURS))
    xs, ys = [], []
    for pseudo_origin in range(LAG_WEEKS, origin_week):
        try:
            lags = build_lags(demand, network, pseudo_origin)
        except InvalidRequest:
            continue  # too few regular weeks before this pseudo-origin
        for ahead in range(MAX_HORIZON_WEEKS):
            target_week = pseudo_origin + ahead
            if target_week >= origin_week:
                break
            x, in_service = design(
                network, lags, feature_set, is_break(demand, network, target_week)
            )
            xs.append(x[in_service])
            ys.append(weeks[:, target_week].ravel()[in_service])
    if not xs:
        raise InvalidRequest(code="NOT_ENOUGH_HISTORY")
    return np.vstack(xs), np.concatenate(ys).astype(float)
