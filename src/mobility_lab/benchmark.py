"""Forecast benchmark: time-ordered folds, error by slice, interval calibration, the decision.

Folds. Each fold has an origin week. The model is fitted on demand before the
origin and scored on the four weeks from the origin. Origins move forward in
time and no fold sees data from its own test weeks.

Error. MAE is in boardings per route-hour. WAPE is the sum of absolute errors
divided by the sum of actual boardings. When a slice has no scheduled service,
or its actual boardings sum to zero, WAPE is undefined and is reported as
undefined. It is never reported as zero.

Intervals. An 80 percent interval for a total S is S plus or minus q times
sqrt(S + 1). The factor q is the 80th percentile of |actual - forecast| /
sqrt(forecast + 1) on fold forecasts, taken separately for each level of
aggregation, because the errors of the hours of one day move together.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from .data import HOURS, Demand, Network
from .errors import InvalidRequest
from .features import MAX_HORIZON_WEEKS
from .forecast import fit_poisson, naive_artifact, predict

FOLDS = 4
MIN_TRAINING_WEEKS = 8  # the first fold needs this much history before its origin


def fold_origins(weeks: int) -> tuple[int, ...]:
    """Origin weeks of the folds: four test windows of four weeks that end where the data ends.

    With the 26 weeks of the fixture these are weeks 10, 14, 18 and 22.
    """
    first = weeks - FOLDS * MAX_HORIZON_WEEKS
    if first < MIN_TRAINING_WEEKS:
        raise InvalidRequest(code="NOT_ENOUGH_HISTORY")
    return tuple(first + k * MAX_HORIZON_WEEKS for k in range(FOLDS))


NOMINAL_COVERAGE = 0.8
LEVELS = ("hour", "band_week", "route_week")


def actual_block(
    values: np.ndarray, origin_week: int, weeks: int = MAX_HORIZON_WEEKS
) -> np.ndarray:
    """Actual boardings for ``weeks`` weeks from ``origin_week``: (routes, weeks, 7, hours)."""
    block = values[:, 7 * origin_week : 7 * (origin_week + weeks), :]
    return block.reshape(values.shape[0], weeks, 7, len(HOURS)).astype(float)


def slice_masks(network: Network, weeks: int = MAX_HORIZON_WEEKS) -> dict[str, np.ndarray]:
    """Named boolean masks over (routes, weeks, 7, hours). Only slots with service are counted."""
    service = np.repeat(network.in_service()[:, None, :, :], weeks, axis=1)
    masks: dict[str, np.ndarray] = {"overall": service.copy()}
    for name, band in network.bands.items():
        m = np.zeros_like(service)
        m[
            :, :, list(band.day_offsets()), band.first_hour - HOURS[0] : band.last_hour - HOURS[0]
        ] = True
        masks[f"band:{name}"] = m & service
    for r, route_id in enumerate(network.route_ids):
        m = np.zeros_like(service)
        m[r] = True
        masks[f"route:{route_id}"] = m & service
        for name in network.bands:
            masks[f"route_band:{route_id}:{name}"] = m & masks[f"band:{name}"]
    for k in range(weeks):
        m = np.zeros_like(service)
        m[:, k] = True
        masks[f"horizon_week:{k + 1}"] = m & service
    return masks


def error_sums(
    actual: np.ndarray, pred: np.ndarray, masks: dict[str, np.ndarray]
) -> dict[str, dict[str, float]]:
    """Per slice: slots counted, sum of absolute errors, sum of errors, sum of actual boardings."""
    out = {}
    for name, mask in masks.items():
        a, p = actual[mask], pred[mask]
        out[name] = {
            "n": int(a.size),
            "abs_error": float(np.abs(a - p).sum()),
            "error": float((p - a).sum()),
            "actual": float(a.sum()),
        }
    return out


def add_sums(total: dict[str, dict[str, float]], part: dict[str, dict[str, float]]) -> None:
    for name, sums in part.items():
        into = total.setdefault(name, {"n": 0, "abs_error": 0.0, "error": 0.0, "actual": 0.0})
        for key, value in sums.items():
            into[key] += value


def metrics(sums: dict[str, dict[str, float]]) -> dict[str, dict[str, Any]]:
    """MAE, WAPE and bias per slice. Undefined values are None with a reason."""
    out: dict[str, dict[str, Any]] = {}
    for name, s in sums.items():
        entry: dict[str, Any] = {"n": int(s["n"]), "actual_total": round(s["actual"], 3)}
        if s["n"] == 0:
            entry.update(mae=None, wape=None, bias=None, undefined="NO_SCHEDULED_SERVICE")
        else:
            entry["mae"] = round(s["abs_error"] / s["n"], 4)
            entry["bias"] = round(s["error"] / s["n"], 4)
            if s["actual"] == 0:
                entry.update(wape=None, undefined="ZERO_ACTUAL_DEMAND")
            else:
                entry["wape"] = round(s["abs_error"] / s["actual"], 5)
        out[name] = entry
    return out


# -- aggregation levels for intervals -----------------------------------------------------
def aggregate(block: np.ndarray, network: Network, level: str) -> np.ndarray:
    """Totals of a (routes, weeks, 7, hours) block at one level, service slots only."""
    service = network.in_service()
    if level == "hour":
        return block[np.repeat(service[:, None], block.shape[1], axis=1)]
    if level == "route_week":
        return (block * service[:, None]).sum(axis=(2, 3))[
            np.repeat(service.any(axis=(1, 2))[:, None], block.shape[1], axis=1)
        ]
    if level == "band_week":
        totals = []
        for r, route in enumerate(network.routes):
            for band in network.bands.values():
                if route.headways.get(band.name) is None:
                    continue
                part = block[r][:, list(band.day_offsets())][:, :, list(band.hour_slots())]
                totals.append(part.sum(axis=(1, 2)))
        return np.concatenate(totals)
    raise ValueError(level)


def normalised_residuals(actual: np.ndarray, pred: np.ndarray) -> np.ndarray:
    return np.abs(actual - pred) / np.sqrt(pred + 1.0)


def coverage(actual: np.ndarray, pred: np.ndarray, q: float) -> dict[str, Any]:
    inside = int((np.abs(actual - pred) <= q * np.sqrt(pred + 1.0)).sum())
    return {
        "inside": inside,
        "n": int(actual.size),
        "value": inside / actual.size if actual.size else None,
    }


Z80 = 1.2815515655446004  # the standard normal quantile for a two-sided 80 percent interval


def poisson_coverage(actual: np.ndarray, pred: np.ndarray) -> dict[str, Any]:
    """Coverage of the 80 percent interval a plain Poisson total would have.

    Uses the normal approximation: total plus or minus 1.28 times its square root.
    """
    inside = int((np.abs(actual - pred) <= Z80 * np.sqrt(np.maximum(pred, 0.0)) + 0.5).sum())
    return {
        "inside": inside,
        "n": int(actual.size),
        "value": inside / actual.size if actual.size else None,
    }


def half_width(total: float, q: float) -> float:
    return q * float(np.sqrt(total + 1.0))


# -- the benchmark --------------------------------------------------------------------------
def run_folds(
    demand: Demand,
    network: Network,
    candidates: tuple[str, ...] = ("full",),
    origins: tuple[int, ...] | None = None,
) -> dict[str, Any]:
    """Score the baseline and each candidate feature set on every fold.

    Returns error metrics per model (per fold and pooled) and, for each candidate,
    the interval factors with a check: factors from the earlier folds, coverage on
    the last fold.
    """
    origins = origins or fold_origins(demand.weeks)
    masks = slice_masks(network)
    models = ("baseline", *candidates)
    fold_sums: dict[str, list[dict[str, dict[str, float]]]] = {m: [] for m in models}
    blocks: dict[str, list[np.ndarray]] = {m: [] for m in models}
    actuals: list[np.ndarray] = []
    versions: dict[str, list[str]] = {m: [] for m in models}
    for origin in origins:
        actual = actual_block(demand.values, origin)
        actuals.append(actual)
        for name in models:
            artifact = (
                naive_artifact(demand, network, origin)
                if name == "baseline"
                else fit_poisson(demand, network, origin, name)
            )
            pred = predict(artifact, demand, network, origin)
            fold_sums[name].append(error_sums(actual, pred, masks))
            blocks[name].append(pred)
            versions[name].append(artifact["model_version"])
    report: dict[str, Any] = {
        "fold_origins": list(origins),
        "horizon_weeks": MAX_HORIZON_WEEKS,
        "fold_test_weeks": [[o, o + MAX_HORIZON_WEEKS - 1] for o in origins],
        "models": {},
    }
    for name in models:
        pooled: dict[str, dict[str, float]] = {}
        for sums in fold_sums[name]:
            add_sums(pooled, sums)
        entry: dict[str, Any] = {
            "fold_model_versions": versions[name],
            "pooled": metrics(pooled),
            "by_fold": [
                {"origin_week": o, **{k: metrics(s)["overall"][k] for k in ("mae", "wape", "bias")}}
                for o, s in zip(origins, fold_sums[name], strict=True)
            ],
        }
        entry["intervals"] = _interval_report(actuals, blocks[name], network)
        report["models"][name] = entry
    return report


def _interval_report(
    actuals: list[np.ndarray], preds: list[np.ndarray], network: Network
) -> dict[str, Any]:
    out: dict[str, Any] = {"nominal": NOMINAL_COVERAGE, "levels": {}}
    for level in LEVELS:
        a = [aggregate(x, network, level) for x in actuals]
        p = [aggregate(x, network, level) for x in preds]
        earlier = float(
            np.quantile(
                np.concatenate(
                    [normalised_residuals(x, y) for x, y in zip(a[:-1], p[:-1], strict=True)]
                ),
                NOMINAL_COVERAGE,
            )
        )
        every = float(
            np.quantile(
                np.concatenate([normalised_residuals(x, y) for x, y in zip(a, p, strict=True)]),
                NOMINAL_COVERAGE,
            )
        )
        out["levels"][level] = {
            "factor_from_earlier_folds": round(earlier, 4),
            "coverage_on_last_fold": coverage(a[-1], p[-1], earlier),
            "plain_poisson_coverage_on_last_fold": poisson_coverage(a[-1], p[-1]),
            "factor": round(every, 4),
            "samples": int(sum(x.size for x in a)),
        }
    return out


# Rules for the promotion decision. They were written down before the first benchmark run,
# with one change that docs/decisions.md records: the upper coverage bound.
PROMOTION_RULES: dict[str, Any] = {
    "version": "promotion-rules/2",
    # The candidate must lower the pooled WAPE of the folds by at least this share of the baseline's.
    "min_relative_wape_gain": 0.02,
    # In no guarded slice may its WAPE be worse than the baseline's by more than this share.
    "max_slice_relative_loss": 0.05,
    "guarded_slices": ["band:", "route:"],
    # An interval level is offered only if its 80 percent interval, sized on the earlier folds,
    # held between these shares of the actual totals of the last fold. Too narrow claims a
    # precision the model does not have, so the lower bound is close to 0.8. Too wide only
    # costs usefulness, so the upper bound is looser.
    "coverage_low": 0.70,
    "coverage_high": 0.95,
}


def decide(
    report: dict[str, Any], candidate: str, rules: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Promote the candidate or keep the baseline, and say which interval levels may be offered."""
    rules = rules or PROMOTION_RULES
    base = report["models"]["baseline"]["pooled"]
    cand = report["models"][candidate]["pooled"]
    reasons: list[str] = []
    b, c = base["overall"]["wape"], cand["overall"]["wape"]
    if candidate == "baseline":
        reasons.append("the request asks for the baseline itself; no candidate was fitted")
    elif b is None or c is None:
        reasons.append("overall WAPE is undefined")
    else:
        gain = (b - c) / b
        if gain < rules["min_relative_wape_gain"]:
            reasons.append(
                f"overall WAPE {c:.4f} against baseline {b:.4f}: relative gain {gain:.3f} "
                f"is below the required {rules['min_relative_wape_gain']:.3f}"
            )
    for name in sorted(base):
        if not name.startswith(tuple(rules["guarded_slices"])):
            continue
        bw, cw = base[name]["wape"], cand[name]["wape"]
        if bw is None or cw is None:
            continue  # shown as undefined in the report; it cannot be better or worse
        if (cw - bw) / bw > rules["max_slice_relative_loss"]:
            reasons.append(
                f"{name}: WAPE {cw:.4f} is worse than baseline {bw:.4f} beyond the tolerance"
            )
    winner = "baseline" if reasons else candidate
    levels = report["models"][winner]["intervals"]["levels"]
    offered = [
        level
        for level in LEVELS
        if levels[level]["coverage_on_last_fold"]["value"] is not None
        and rules["coverage_low"]
        <= levels[level]["coverage_on_last_fold"]["value"]
        <= rules["coverage_high"]
    ]
    return {
        "rules": rules["version"],
        "decision": "keep_baseline" if reasons else "promote_candidate",
        "candidate": candidate,
        "winner": winner,
        "reasons": reasons,
        "interval_levels_offered": offered,
        "interval_factors": {level: levels[level]["factor"] for level in offered},
    }


def final_scoring(
    history: Demand,
    future: Demand,
    network: Network,
    artifacts: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Score frozen artifacts on the weeks after the history. Run once for a release candidate."""
    origin = history.weeks
    masks = slice_masks(network)
    actual = actual_block(future.values, 0)
    out: dict[str, Any] = {
        "origin_week": origin,
        "test_weeks": [origin, origin + future.weeks - 1],
        "models": {},
    }
    for name, artifact in artifacts.items():
        pred = predict(artifact, history, network, origin)
        entry: dict[str, Any] = {
            "model_version": artifact["model_version"],
            "metrics": metrics(error_sums(actual, pred, masks)),
        }
        factors = (artifact.get("intervals") or {}).get("factors") or {}
        entry["interval_coverage"] = {
            level: coverage(aggregate(actual, network, level), aggregate(pred, network, level), q)
            for level, q in factors.items()
        }
        out["models"][name] = entry
    return out
