"""Small, dependency-free statistics over (date, value) series.

Everything here is pure: no database, no I/O. Dates are ISO strings or date objects.
"""

from __future__ import annotations

import math
import statistics
from datetime import date, timedelta
from typing import Iterable, Sequence

Point = tuple[str, float]


def to_date(d: str | date) -> date:
    return d if isinstance(d, date) else date.fromisoformat(str(d)[:10])


def mean(xs: Iterable[float | None]) -> float | None:
    vals = [float(x) for x in xs if x is not None]
    return sum(vals) / len(vals) if vals else None


def stdev(xs: Iterable[float | None]) -> float | None:
    vals = [float(x) for x in xs if x is not None]
    return statistics.stdev(vals) if len(vals) >= 2 else None


def zscore(value: float | None, baseline: Sequence[float | None]) -> float | None:
    m, s = mean(baseline), stdev(baseline)
    if value is None or m is None or not s:
        return None
    return (float(value) - m) / s


def slope_per_day(points: Sequence[Point]) -> float | None:
    """Least-squares slope in value units per day. None if fewer than 3 points."""
    pts = [(to_date(d).toordinal(), float(v)) for d, v in points if v is not None]
    if len(pts) < 3:
        return None
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
    sxx = sum((x - mx) ** 2 for x in xs)
    if sxx == 0:
        return None
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    return sxy / sxx


def ewma(values: Sequence[float], alpha: float = 0.1) -> list[float]:
    """Exponentially weighted moving average, seeded with the first value."""
    out: list[float] = []
    prev: float | None = None
    for v in values:
        prev = v if prev is None else prev + alpha * (v - prev)
        out.append(prev)
    return out


def rolling_mean(points: Sequence[Point], window_days: int) -> list[Point]:
    """Mean over the calendar-day window [d - window_days + 1, d] for each point."""
    pts = [(to_date(d), float(v)) for d, v in points if v is not None]
    pts.sort()
    out: list[Point] = []
    j = 0
    for i, (d, _) in enumerate(pts):
        lo = d - timedelta(days=window_days - 1)
        while pts[j][0] < lo:
            j += 1
        window = [v for _, v in pts[j : i + 1]]
        out.append((d.isoformat(), sum(window) / len(window)))
    return out


def ranks(xs: Sequence[float]) -> list[float]:
    order = sorted(range(len(xs)), key=lambda i: xs[i])
    r = [0.0] * len(xs)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and xs[order[j + 1]] == xs[order[i]]:
            j += 1
        avg = (i + j) / 2 + 1
        for k in range(i, j + 1):
            r[order[k]] = avg
        i = j + 1
    return r


def pearson(xs: Sequence[float], ys: Sequence[float]) -> float | None:
    if len(xs) < 3 or len(xs) != len(ys):
        return None
    try:
        return statistics.correlation(list(xs), list(ys))
    except statistics.StatisticsError:
        return None


def spearman(xs: Sequence[float], ys: Sequence[float]) -> float | None:
    if len(xs) < 3 or len(xs) != len(ys):
        return None
    return pearson(ranks(xs), ranks(ys))


def align(a: dict[str, float], b: dict[str, float], lag_days: int = 0) -> list[tuple[str, float, float]]:
    """Pair a[d] with b[d + lag_days]. Positive lag asks 'does A today relate to B later?'"""
    out = []
    for d, va in a.items():
        d2 = (to_date(d) + timedelta(days=lag_days)).isoformat()
        if d2 in b and va is not None and b[d2] is not None:
            out.append((d, float(va), float(b[d2])))
    out.sort()
    return out


def clamp(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))


def round_or_none(x: float | None, nd: int = 1) -> float | None:
    if x is None or (isinstance(x, float) and (math.isnan(x) or math.isinf(x))):
        return None
    return round(float(x), nd)
