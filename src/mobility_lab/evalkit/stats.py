"""Small statistics helpers. Rates always carry their numerator and denominator."""

from __future__ import annotations

import math
from typing import Any


def wilson(successes: int, n: int, z: float = 1.959963984540054) -> tuple[float, float] | None:
    """Wilson score interval for a binomial proportion (95% by default). None when n is 0."""
    if n == 0:
        return None
    p = successes / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return max(0.0, centre - half), min(1.0, centre + half)


def rate(successes: int, n: int) -> dict[str, Any]:
    """A rate with its counts. ``value`` is None when the denominator is zero: undefined, not zero."""
    interval = wilson(successes, n)
    return {
        "value": (successes / n) if n else None,
        "numerator": successes,
        "denominator": n,
        "wilson95": [round(interval[0], 4), round(interval[1], 4)] if interval else None,
    }


def fmt_rate(r: dict[str, Any]) -> str:
    if r["value"] is None:
        return f"undefined ({r['numerator']}/{r['denominator']})"
    lo, hi = r["wilson95"]
    return f"{r['value']:.3f} ({r['numerator']}/{r['denominator']}, 95% CI {lo:.2f} to {hi:.2f})"
