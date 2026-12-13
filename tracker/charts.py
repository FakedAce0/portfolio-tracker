"""Server-side SVG line charts.

The page draws charts as plain SVG built here in Python, so the site needs no
JavaScript and no third-party CDN. That keeps the Content-Security-Policy strict
(no scripts at all) and makes the geometry easy to unit test.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

MAX_SERIES = 8   # one per categorical color slot; more would need an "Other" group


@dataclass
class Point:
    x: float
    y: float
    label: str        # tooltip text, e.g. "2026-12-11: $12,345.67"


@dataclass
class Line:
    name: str
    slot: int         # categorical color slot 1..8 (CSS class s1..s8)
    path: str         # SVG path "M x y L x y ..."
    points: list[Point]
    end_label: str    # value shown at the right end of the line


@dataclass
class Chart:
    width: int
    height: int
    left: int
    right: int
    top: int
    bottom: int
    lines: list[Line] = field(default_factory=list)
    y_ticks: list[tuple[float, str]] = field(default_factory=list)
    x_ticks: list[tuple[float, str]] = field(default_factory=list)


def nice_step(raw: float) -> float:
    """Round a raw tick step up to 1, 2, 2.5 or 5 x a power of ten."""
    if raw <= 0:
        return 1.0
    exp = 10 ** math.floor(math.log10(raw))
    for m in (1, 2, 2.5, 5, 10):
        if raw <= m * exp:
            return m * exp
    return 10 * exp


def y_range(values: list[float], ticks: int = 4) -> tuple[float, float, float]:
    """Axis min, max and step that cover the values with round tick marks."""
    lo, hi = min(values), max(values)
    if lo == hi:
        pad = abs(lo) * 0.05 or 1.0
        lo, hi = lo - pad, hi + pad
    step = nice_step((hi - lo) / ticks)
    return math.floor(lo / step) * step, math.ceil(hi / step) * step, step


def line_chart(
    series: dict[str, list[tuple[str, float]]],
    fmt=lambda v: f"{v:,.0f}",
    width: int = 760,
    height: int = 280,
    slots: dict[str, int] | None = None,
) -> Chart | None:
    """Lay out one or more date/value series on a shared date axis.

    series: {name: [(iso_date, value), ...]}. slots pins each name to a color slot
    so a holding keeps its color across charts. Returns None if there is nothing to plot.
    """
    series = {k: v for k, v in series.items() if len(v) >= 2}
    if not series:
        return None
    if len(series) > MAX_SERIES:
        raise ValueError(f"At most {MAX_SERIES} series per chart")

    chart = Chart(width=width, height=height, left=64, right=width - 88, top=16, bottom=height - 32)
    dates = sorted({d for pts in series.values() for d, _ in pts})
    x_of = {d: i for i, d in enumerate(dates)}
    span = max(len(dates) - 1, 1)
    lo, hi, step = y_range([v for pts in series.values() for _, v in pts])

    def sx(d: str) -> float:
        return round(chart.left + (chart.right - chart.left) * x_of[d] / span, 1)

    def sy(v: float) -> float:
        return round(chart.bottom - (chart.bottom - chart.top) * (v - lo) / (hi - lo), 1)

    n = 0
    tick = lo
    while tick <= hi + step / 2 and n < 20:
        chart.y_ticks.append((sy(tick), fmt(tick)))
        tick += step
        n += 1

    for i in sorted({0, len(dates) // 2, len(dates) - 1}):
        chart.x_ticks.append((sx(dates[i]), dates[i]))

    for i, (name, pts) in enumerate(series.items()):
        pts = sorted(pts)
        points = [Point(sx(d), sy(v), f"{name} {d}: {fmt(v)}") for d, v in pts]
        path = "M" + " L".join(f"{p.x} {p.y}" for p in points)
        slot = (slots or {}).get(name, i + 1)
        chart.lines.append(Line(name, slot, path, points, fmt(pts[-1][1])))
    return chart


def indexed(points: list[tuple[str, float]], base: float = 100.0) -> list[tuple[str, float]]:
    """Rescale a series so its first value is `base` (lets different prices share one axis)."""
    if not points or points[0][1] == 0:
        return []
    first = points[0][1]
    return [(d, v / first * base) for d, v in points]
