"""Two forecast models: a seasonal-naive baseline and a Poisson regression.

Both forecast hourly boardings per route for up to four weeks after an origin
week, using only demand from before the origin. A slot without scheduled
service is forecast as exactly zero by rule, for both models.

A fitted model is a plain JSON document (the artifact). Its version is a hash
of its content, so two artifacts with the same version are the same model.
"""

from __future__ import annotations

import hashlib
import json
from datetime import timedelta
from typing import Any

import numpy as np

from .data import HOURS, Demand, Network
from .errors import InvalidRequest
from .features import (
    FEATURES_VERSION,
    MAX_HORIZON_WEEKS,
    build_lags,
    columns,
    design,
    training_rows,
)

NAIVE_KIND = "seasonal-naive"
POISSON_KIND = "poisson-regression"
RIDGE_ALPHA = 1e-6  # a very small penalty; it only keeps the fit well defined
COEF_DECIMALS = 8
MAX_NEWTON_STEPS = 100


def fit_poisson_glm(
    x: np.ndarray, y: np.ndarray, alpha: float = RIDGE_ALPHA
) -> tuple[np.ndarray, float]:
    """Poisson regression with a log link, fitted by Newton's method.

    Minimises the mean negative log-likelihood plus ``alpha / 2`` times the squared
    coefficients (the intercept is not penalised). Returns (coefficients, intercept).
    The method is the textbook one; it is written out here so the fit is the same
    on every machine and needs no solver library.
    """
    n, p = x.shape
    design_matrix = np.hstack([x, np.ones((n, 1))])
    penalty = np.diag([alpha] * p + [0.0])
    beta = np.zeros(p + 1)
    beta[-1] = np.log(max(float(y.mean()), 1e-9))

    def loss(b: np.ndarray) -> float:
        eta = design_matrix @ b
        return float((np.exp(eta) - y * eta).mean() + 0.5 * b @ penalty @ b)

    current = loss(beta)
    for _ in range(MAX_NEWTON_STEPS):
        mu = np.exp(design_matrix @ beta)
        gradient = design_matrix.T @ (mu - y) / n + penalty @ beta
        hessian = (design_matrix * mu[:, None]).T @ design_matrix / n + penalty
        step = np.linalg.solve(hessian, gradient)
        scale = 1.0
        while scale > 1e-6 and loss(beta - scale * step) > current:
            scale /= 2  # a full step overshot; shorten it
        beta = beta - scale * step
        new = loss(beta)
        if abs(current - new) < 1e-12 * max(1.0, abs(new)):
            current = new
            break
        current = new
    else:
        raise InvalidRequest(code="FIT_DID_NOT_CONVERGE")
    return beta[:-1], float(beta[-1])


def canonical(doc: dict[str, Any]) -> str:
    return json.dumps(doc, sort_keys=True, separators=(",", ":"))


def version_of(artifact: dict[str, Any]) -> str:
    body = {k: v for k, v in artifact.items() if k != "model_version"}
    prefix = "sn" if artifact["kind"] == NAIVE_KIND else "pr"
    return f"{prefix}-{hashlib.sha256(canonical(body).encode()).hexdigest()[:12]}"


def _stamp(artifact: dict[str, Any]) -> dict[str, Any]:
    artifact["model_version"] = version_of(artifact)
    return artifact


def _provenance(demand: Demand, network: Network, origin_week: int) -> dict[str, Any]:
    return {
        "origin_week": origin_week,
        "origin_date": (demand.start + timedelta(days=7 * origin_week)).isoformat(),
        "data_sha256": demand.sha256,
        "network_sha256": network.sha256,
    }


def naive_artifact(demand: Demand, network: Network, origin_week: int) -> dict[str, Any]:
    """The baseline has no fitted numbers. Its artifact records what it would read."""
    return _stamp(
        {
            "kind": NAIVE_KIND,
            "rule": "the same route, weekday and hour in the last week before the origin",
            "features_version": FEATURES_VERSION,
            **_provenance(demand, network, origin_week),
        }
    )


def fit_poisson(
    demand: Demand, network: Network, origin_week: int, feature_set: str = "full"
) -> dict[str, Any]:
    x, y = training_rows(demand, network, origin_week, feature_set)
    fitted, fitted_intercept = fit_poisson_glm(x, y)
    coef = [round(float(c), COEF_DECIMALS) for c in fitted]
    intercept = round(fitted_intercept, COEF_DECIMALS)
    mu = np.exp(x @ np.array(coef) + intercept)
    # Pearson dispersion: 1 for a true Poisson, larger when days vary more than that.
    dispersion = float(np.mean((y - mu) ** 2 / np.maximum(mu, 1e-9)))
    return _stamp(
        {
            "kind": POISSON_KIND,
            "feature_set": feature_set,
            "features_version": FEATURES_VERSION,
            "columns": columns(network, feature_set),
            "coef": coef,
            "intercept": intercept,
            "ridge_alpha": RIDGE_ALPHA,
            "dispersion": round(dispersion, 4),
            "training_rows": int(y.size),
            **_provenance(demand, network, origin_week),
        }
    )


def predict(
    artifact: dict[str, Any],
    demand: Demand,
    network: Network,
    origin_week: int,
    horizon_weeks: int = MAX_HORIZON_WEEKS,
) -> np.ndarray:
    """Expected boardings, shape (routes, horizon weeks, 7, hours). Never negative."""
    if not 1 <= horizon_weeks <= MAX_HORIZON_WEEKS:
        raise InvalidRequest(code="HORIZON_OUT_OF_RANGE")
    lags = build_lags(demand, network, origin_week)
    shape = (len(network.route_ids), 7, len(HOURS))
    in_service = network.in_service()
    if artifact["kind"] == NAIVE_KIND:
        out = np.repeat((lags.last * in_service)[:, None, :, :], horizon_weeks, axis=1)
    elif artifact["kind"] == POISSON_KIND:
        if artifact["features_version"] != FEATURES_VERSION:
            raise InvalidRequest(code="FEATURES_VERSION_MISMATCH")
        if artifact["columns"] != columns(network, artifact["feature_set"]):
            raise InvalidRequest(code="FEATURE_COLUMNS_MISMATCH")
        weeks = []
        for ahead in range(horizon_weeks):
            target_start = demand.start + timedelta(days=7 * (origin_week + ahead))
            x, _ = design(
                network, lags, artifact["feature_set"], target_start in network.break_week_starts
            )
            mu = np.exp(x @ np.array(artifact["coef"]) + artifact["intercept"])
            weeks.append(mu.reshape(shape) * in_service)
        out = np.stack(weeks, axis=1)
    else:
        raise InvalidRequest(code="UNKNOWN_MODEL_KIND")
    if not np.all(np.isfinite(out)) or np.any(out < 0):
        raise InvalidRequest(code="FORECAST_NOT_FINITE")
    return out
