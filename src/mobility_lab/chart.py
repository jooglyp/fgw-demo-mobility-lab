"""One static chart for a scenario result, written as SVG text. No plotting library.

Form: two rows on one shared axis. Each row is a dot (the reported number) on a
pale bar (its range). The two ranges mean different things and each row says
which: the forecast interval for the unchanged schedule, and the span between a
weak and a strong rider response for the scenario. One hue in two shades,
because the rows are the same measure before and after a change.
"""

from __future__ import annotations

import math
from xml.sax.saxutils import escape

from .domain import ToolResult

SURFACE = "#ffffff"
INK = "#191919"
INK_SECONDARY = "#666666"
GRID = "#e7e7e7"
AXIS = "#c2c2c2"
SHADE_BEFORE = "#84b9f3"
SHADE_AFTER = "#257de0"
FONT = 'system-ui, -apple-system, "Segoe UI", sans-serif'

WIDTH, HEIGHT = 760, 292
PLOT_LEFT, PLOT_RIGHT = 290, 720
ROWS_Y = (112, 176)
AXIS_Y = 214


def nice_ticks(low: float, high: float, target: int = 5) -> list[float]:
    """Round tick positions that cover [low, high]."""
    if high <= low:
        high = low + 1.0
    raw = (high - low) / max(1, target - 1)
    power = 10 ** math.floor(math.log10(raw))
    step = next(m * power for m in (1, 2, 2.5, 5, 10) if m * power >= raw)
    start = math.floor(low / step) * step
    ticks = [start]
    while ticks[-1] < high - 1e-9:
        ticks.append(ticks[-1] + step)
    return ticks


def _tick_label(value: float) -> str:
    return f"{value:,.0f}" if float(value).is_integer() else f"{value:,.1f}"


def _count(value: float | int | None) -> str:
    return "" if value is None else f"{value:,.0f}"


def _text(
    x: float, y: float, text: str, *, size: int, fill: str, weight: int = 400, anchor: str = "start"
) -> str:
    return (
        f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" font-weight="{weight}" fill="{fill}" '
        f'text-anchor="{anchor}">{escape(text)}</text>'
    )


def scenario_svg(result: ToolResult, route_name: str) -> str:
    if result.tool != "run_scenario":
        raise ValueError("the chart is drawn for scenario results only")
    get = result.value
    spec = result.spec
    baseline, scenario = get("baseline_boardings"), get("scenario_boardings")
    low, high = get("baseline_low"), get("baseline_high")
    weak, strong = get("scenario_weak_response"), get("scenario_strong_response")
    numbers = [
        v.value for v in (baseline, scenario, low, high, weak, strong) if v.value is not None
    ]
    span = max(numbers) - min(numbers)
    pad = max(1.0, 0.12 * span)
    ticks = nice_ticks(max(0.0, min(numbers) - pad), max(numbers) + pad)
    lo, hi = ticks[0], ticks[-1]

    def x(value: float) -> float:
        return PLOT_LEFT + (value - lo) / (hi - lo) * (PLOT_RIGHT - PLOT_LEFT)

    band = "every band in service" if spec["band"] == "all" else spec["band"].replace("_", " ")
    before, after = get("headway_before"), get("headway_after")
    if before.value is not None:
        change = f"headway {before.display} to {after.display} minutes"
    else:
        change = "new headways in every band"
    has_interval = low.value is not None and high.value is not None
    rows = [
        (
            ROWS_Y[0],
            SHADE_BEFORE,
            "Forecast, schedule unchanged",
            "Bar: forecast interval (about 8 in 10)"
            if has_interval
            else "No forecast interval is offered",
            baseline,
            (low.value, high.value) if has_interval else None,
            f"{_count(low.value)} to {_count(high.value)}" if has_interval else "",
        ),
        (
            ROWS_Y[1],
            SHADE_AFTER,
            f"Scenario, {change}",
            "Bar: weak to strong rider response",
            scenario,
            tuple(sorted((weak.value, strong.value))),  # type: ignore[arg-type]
            " to ".join(_count(n) for n in sorted((weak.value or 0, strong.value or 0))),
        ),
    ]

    out: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {HEIGHT}" width="{WIDTH}" '
        f'height="{HEIGHT}" font-family=\'{FONT}\' role="img" aria-labelledby="t d">',
        f'<title id="t">{escape(route_name)}: boardings per week with and without the schedule change</title>',
        f'<desc id="d">Synthetic data. Forecast {_count(baseline.value)}, scenario {_count(scenario.value)} '
        f"boardings per week. {escape(change)}.</desc>",
        f'<rect width="{WIDTH}" height="{HEIGHT}" rx="8" fill="{SURFACE}"/>',
        _text(
            24,
            34,
            f"{route_name} ({spec['route_id']}), {band}, forecast week {spec['week']}",
            size=15,
            fill=INK,
            weight=600,
        ),
        _text(
            24,
            54,
            "Boardings per week. Synthetic data from an invented network.",
            size=12,
            fill=INK_SECONDARY,
        ),
    ]
    for tick in ticks:
        tx = x(tick)
        out.append(
            f'<line x1="{tx:.1f}" y1="80" x2="{tx:.1f}" y2="{AXIS_Y}" stroke="{GRID}" stroke-width="1"/>'
        )
        out.append(
            _text(tx, AXIS_Y + 18, _tick_label(tick), size=11, fill=INK_SECONDARY, anchor="middle")
        )
    out.append(
        f'<line x1="{PLOT_LEFT}" y1="{AXIS_Y}" x2="{PLOT_RIGHT}" y2="{AXIS_Y}" stroke="{AXIS}" stroke-width="1"/>'
    )
    for y, shade, title, sub, value, bar, bar_text in rows:
        out.append(_text(24, y - 2, title, size=13, fill=INK, weight=600))
        out.append(_text(24, y + 15, sub, size=11, fill=INK_SECONDARY))
        if bar is not None:
            x0, x1 = x(bar[0]), x(bar[1])
            out.append(
                f'<rect x="{x0:.1f}" y="{y - 5}" width="{max(2.0, x1 - x0):.1f}" height="10" rx="5" '
                f'fill="{shade}" fill-opacity="0.3"><title>{escape(sub)}: {escape(bar_text)}</title></rect>'
            )
        cx = x(float(value.value or 0))
        out.append(
            f'<circle cx="{cx:.1f}" cy="{y}" r="6" fill="{shade}" stroke="{SURFACE}" stroke-width="2">'
            f"<title>{escape(title)}: {_count(value.value)} boardings per week</title></circle>"
        )
        out.append(
            _text(cx, y - 14, _count(value.value), size=13, fill=INK, weight=600, anchor="middle")
        )
    footer = f"Result {result.result_id}. Model {result.model_version}. Rule {result.rule_version}."
    out.append(
        _text(
            24,
            HEIGHT - 32,
            "A scenario is a calculation from stated assumptions. It is not an observed effect.",
            size=11,
            fill=INK_SECONDARY,
        )
    )
    out.append(_text(24, HEIGHT - 15, footer, size=11, fill=INK_SECONDARY))
    out.append("</svg>")
    return "\n".join(out) + "\n"
