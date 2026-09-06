import math

from health_ledger import metrics as M


def test_mean_and_stdev_ignore_none():
    assert M.mean([1, None, 3]) == 2
    assert M.mean([]) is None
    assert M.stdev([1]) is None
    assert round(M.stdev([1, 2, 3, 4]), 4) == 1.291


def test_slope_per_day():
    pts = [("2026-01-01", 10.0), ("2026-01-02", 11.0), ("2026-01-04", 13.0)]
    assert round(M.slope_per_day(pts), 6) == 1.0
    assert M.slope_per_day(pts[:2]) is None


def test_ewma_smooths():
    out = M.ewma([10, 20, 20, 20], alpha=0.5)
    assert out == [10, 15, 17.5, 18.75]


def test_rolling_mean_uses_calendar_days_not_rows():
    pts = [("2026-01-01", 1.0), ("2026-01-02", 3.0), ("2026-01-10", 10.0)]
    out = M.rolling_mean(pts, 7)
    assert out[1] == ("2026-01-02", 2.0)
    assert out[2] == ("2026-01-10", 10.0)  # the gap means only itself is in the window


def test_correlations():
    xs = [1, 2, 3, 4, 5]
    ys = [2, 4, 6, 8, 10]
    assert round(M.pearson(xs, ys), 6) == 1.0
    assert round(M.spearman(xs, [1, 3, 2, 5, 4]), 3) == 0.8
    assert M.pearson([1, 1, 1], [1, 2, 3]) is None  # constant input


def test_ranks_average_ties():
    assert M.ranks([10, 20, 20, 30]) == [1.0, 2.5, 2.5, 4.0]


def test_align_with_lag():
    a = {"2026-01-01": 1.0, "2026-01-02": 2.0}
    b = {"2026-01-02": 5.0, "2026-01-03": 6.0}
    assert M.align(a, b, 1) == [("2026-01-01", 1.0, 5.0), ("2026-01-02", 2.0, 6.0)]
    assert M.align(a, b, 0) == [("2026-01-02", 2.0, 5.0)]


def test_zscore():
    assert M.zscore(12, [10, 10, 10]) is None  # sd 0
    assert round(M.zscore(12, [8, 10, 12, 14, 16]), 3) == 0.0
    assert M.round_or_none(float("nan")) is None
    assert math.isclose(M.round_or_none(1.26, 1), 1.3)
