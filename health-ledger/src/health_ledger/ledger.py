"""The query layer: everything Claude can ask, expressed as plain functions over the ledger.

Design rules (these are what make the assistant good, not the plumbing):
  * aggregates first, drill-down second, one SQL escape hatch
  * every answer carries units, the date range covered, row counts and freshness
  * small default windows, hard row caps, no raw dumps
  * read-only: nothing here writes
"""

from __future__ import annotations

import re
import sqlite3
import time
from datetime import date, timedelta
from typing import Any, NamedTuple

from . import config, db
from . import metrics as M


class Metric(NamedTuple):
    column: str
    unit: str
    description: str
    better: str | None  # "higher", "lower" or None


METRICS: dict[str, Metric] = {
    "steps": Metric("steps", "steps", "Daily step count", "higher"),
    "rhr": Metric("rhr", "bpm", "Resting heart rate", "lower"),
    "stress_avg": Metric("stress_avg", "0-100", "Garmin all-day average stress", "lower"),
    "body_battery_high": Metric("body_battery_high", "0-100", "Body Battery daily high (overnight recharge)", "higher"),
    "body_battery_low": Metric("body_battery_low", "0-100", "Body Battery daily low", "higher"),
    "training_readiness": Metric("training_readiness", "0-100", "Garmin Training Readiness", "higher"),
    "vo2max": Metric("vo2max", "ml/kg/min", "VO2max estimate", "higher"),
    "acwr": Metric("acwr", "ratio", "Acute:chronic workload ratio", None),
    "intensity_min_moderate": Metric("intensity_min_moderate", "min", "Moderate intensity minutes", "higher"),
    "intensity_min_vigorous": Metric("intensity_min_vigorous", "min", "Vigorous intensity minutes", "higher"),
    "sleep_min": Metric("sleep_min", "min", "Total sleep duration", "higher"),
    "sleep_score": Metric("sleep_score", "0-100", "Garmin sleep score", "higher"),
    "deep_min": Metric("deep_min", "min", "Deep sleep", "higher"),
    "rem_min": Metric("rem_min", "min", "REM sleep", "higher"),
    "light_min": Metric("light_min", "min", "Light sleep", None),
    "awake_min": Metric("awake_min", "min", "Awake time during sleep window", "lower"),
    "hrv": Metric("hrv", "ms", "Nightly average HRV (RMSSD)", "higher"),
    "resp_avg": Metric("resp_avg", "breaths/min", "Average overnight respiration rate", "lower"),
    "spo2_avg": Metric("spo2_avg", "%", "Average overnight blood oxygen", "higher"),
    "weight_kg": Metric("weight_kg", "kg", "Body weight (daily average of weigh-ins)", None),
    "fat_pct": Metric("fat_pct", "%", "Body fat percentage (bio-impedance estimate)", "lower"),
    "muscle_kg": Metric("muscle_kg", "kg", "Muscle mass (bio-impedance estimate)", "higher"),
    "water_pct": Metric("water_pct", "%", "Body water percentage (bio-impedance estimate)", None),
    "visceral_fat": Metric("visceral_fat", "level", "Visceral fat level (bio-impedance estimate)", "lower"),
    "bmr_kcal": Metric("bmr_kcal", "kcal/day", "Basal metabolic rate estimate", None),
    "activity_count": Metric("activity_count", "count", "Number of recorded activities", None),
    "activity_min": Metric("activity_min", "min", "Total activity duration", None),
    "training_load": Metric("training_load", "au", "Sum of per-activity training load", None),
}

OVERVIEW_METRICS = [
    "sleep_min", "sleep_score", "hrv", "rhr", "stress_avg", "body_battery_high",
    "training_readiness", "steps", "activity_min", "training_load",
]

NO_DB_MESSAGE = "No ledger database yet. Run `hl demo` for sample data or `hl login` + `hl sync` for real data."


# ---------- helpers ----------

def _today() -> date:
    return date.today()


def _iso(d: date) -> str:
    return d.isoformat()


def _parse_date(s: str | None, default: date) -> date:
    if not s:
        return default
    return date.fromisoformat(str(s)[:10])


def _range(start: str | None, end: str | None, default_days: int) -> tuple[date, date]:
    e = _parse_date(end, _today())
    s = _parse_date(start, e - timedelta(days=default_days - 1))
    if s > e:
        s, e = e, s
    return s, e


def _r(x: Any, nd: int = 1) -> float | None:
    return M.round_or_none(x, nd) if x is not None else None


def _metric(name: str) -> Metric:
    if name not in METRICS:
        raise KeyError(name)
    return METRICS[name]


def _unknown_metric(name: str) -> dict[str, Any]:
    return {"error": f"Unknown metric {name!r}", "valid_metrics": sorted(METRICS)}


def series(conn: sqlite3.Connection, metric: str, start: date, end: date) -> list[M.Point]:
    col = _metric(metric).column
    rows = conn.execute(
        f"SELECT date, {col} AS v FROM v_daily WHERE date BETWEEN ? AND ? AND {col} IS NOT NULL ORDER BY date",
        (_iso(start), _iso(end)),
    ).fetchall()
    return [(r["date"], float(r["v"])) for r in rows]


def _freshness(conn: sqlite3.Connection) -> dict[str, Any]:
    today = _today()
    out: dict[str, Any] = {}
    for label, col in [("garmin_daily", "steps"), ("sleep", "sleep_min"), ("weigh_in", "weight_kg"), ("activity", "activity_count")]:
        r = conn.execute(f"SELECT MAX(date) AS d FROM v_daily WHERE {col} IS NOT NULL").fetchone()
        d = r["d"] if r else None
        out[label] = {"last_date": d, "days_ago": (today - date.fromisoformat(d)).days if d else None}
    return out


def _annotations(conn: sqlite3.Connection, start: date, end: date) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT date, kind, note FROM annotation WHERE date BETWEEN ? AND ? ORDER BY date",
        (_iso(start), _iso(end)),
    ).fetchall()
    return [dict(r) for r in rows]


# ---------- the tools ----------

def overview(conn: sqlite3.Connection, days: int = 7) -> dict[str, Any]:
    days = int(M.clamp(days, 1, 90))
    end = _today()
    start = end - timedelta(days=days - 1)
    base_end = start - timedelta(days=1)
    base_start = base_end - timedelta(days=27)

    metrics_out: dict[str, Any] = {}
    notes: list[str] = []
    for name in OVERVIEW_METRICS:
        m = METRICS[name]
        w = series(conn, name, start, end)
        b = series(conn, name, base_start, base_end)
        wm, bm = M.mean(v for _, v in w), M.mean(v for _, v in b)
        delta = (wm - bm) if (wm is not None and bm is not None) else None
        pct = (delta / bm * 100) if (delta is not None and bm) else None
        metrics_out[name] = {
            "unit": m.unit,
            "window_mean": _r(wm),
            "baseline_28d_mean": _r(bm),
            "delta": _r(delta),
            "delta_pct": _r(pct),
            "n_window": len(w),
            "n_baseline": len(b),
        }
        if pct is not None and abs(pct) >= 10 and len(w) >= 3 and len(b) >= 10:
            direction = "above" if pct > 0 else "below"
            notes.append(f"{name} is {abs(pct):.0f}% {direction} the 28-day baseline ({m.unit}).")

    # weight and body composition trend
    w90 = series(conn, "weight_kg", end - timedelta(days=89), end)
    weight_out: dict[str, Any] = {"n_weigh_in_days_90d": len(w90)}
    if w90:
        trend = M.ewma([v for _, v in w90], alpha=0.1)
        weight_out.update({
            "latest_date": w90[-1][0],
            "latest_kg": _r(w90[-1][1], 2),
            "trend_kg": _r(trend[-1], 2),
            "trend_change_7d_kg": _r(trend[-1] - trend[-8], 2) if len(trend) > 8 else None,
            "trend_change_28d_kg": _r(trend[-1] - trend[-29], 2) if len(trend) > 29 else None,
            "slope_kg_per_week": _r((M.slope_per_day(w90[-28:]) or 0) * 7, 2) if len(w90) >= 5 else None,
        })
    for name in ("fat_pct", "muscle_kg"):
        w = series(conn, name, start, end)
        b = series(conn, name, base_start, base_end)
        weight_out[name] = {"window_mean": _r(M.mean(v for _, v in w)), "baseline_28d_mean": _r(M.mean(v for _, v in b)), "unit": METRICS[name].unit}

    latest_sleep = conn.execute(
        "SELECT date, duration_min, score, hrv_nightly_avg AS hrv, hrv_status, rhr FROM sleep ORDER BY date DESC LIMIT 1"
    ).fetchone()
    latest_day = conn.execute(
        "SELECT date, steps, stress_avg, body_battery_high, body_battery_low, training_readiness, training_status FROM daily_summary ORDER BY date DESC LIMIT 1"
    ).fetchone()
    recent_acts = conn.execute(
        "SELECT date, type, name, duration_min, avg_hr, training_load FROM activity WHERE date BETWEEN ? AND ? ORDER BY start_local DESC LIMIT 5",
        (_iso(start), _iso(end)),
    ).fetchall()

    sleep_days = len(series(conn, "sleep_min", start, end))
    if sleep_days < days:
        notes.append(f"{days - sleep_days} of the last {days} days have no sleep record.")

    return {
        "window": {"start": _iso(start), "end": _iso(end), "days": days},
        "baseline": {"start": _iso(base_start), "end": _iso(base_end), "days": 28},
        "metrics": metrics_out,
        "weight_and_body": weight_out,
        "latest_sleep": dict(latest_sleep) if latest_sleep else None,
        "latest_day": dict(latest_day) if latest_day else None,
        "recent_activities": [dict(r) for r in recent_acts],
        "annotations": _annotations(conn, start, end),
        "freshness": _freshness(conn),
        "notes": notes,
        "how_to_read": "Compare window_mean to baseline_28d_mean. Single-day values are noisy; the glossary resource explains each metric.",
    }


def daily_metrics(
    conn: sqlite3.Connection,
    start: str | None = None,
    end: str | None = None,
    metrics: list[str] | None = None,
    granularity: str = "day",
    max_rows: int = 120,
) -> dict[str, Any]:
    names = metrics or ["sleep_min", "sleep_score", "hrv", "rhr", "steps", "weight_kg"]
    bad = [n for n in names if n not in METRICS]
    if bad:
        return _unknown_metric(bad[0])
    s, e = _range(start, end, 14)
    cols = ", ".join(f"{METRICS[n].column} AS {n}" for n in names)
    if granularity == "week":
        aggs = ", ".join(f"AVG({METRICS[n].column}) AS {n}" for n in names)
        rows = conn.execute(
            f"SELECT strftime('%Y-W%W', date) AS period, MIN(date) AS week_start, COUNT(*) AS days, {aggs} "
            f"FROM v_daily WHERE date BETWEEN ? AND ? GROUP BY period ORDER BY period LIMIT ?",
            (_iso(s), _iso(e), max_rows + 1),
        ).fetchall()
    else:
        rows = conn.execute(
            f"SELECT date, {cols} FROM v_daily WHERE date BETWEEN ? AND ? ORDER BY date LIMIT ?",
            (_iso(s), _iso(e), max_rows + 1),
        ).fetchall()
    truncated = len(rows) > max_rows
    rows = rows[:max_rows]
    out_rows = []
    for r in rows:
        d = dict(r)
        for k, v in d.items():
            if isinstance(v, float):
                d[k] = round(v, 2)
        out_rows.append(d)
    return {
        "range": {"start": _iso(s), "end": _iso(e)},
        "granularity": granularity,
        "units": {n: METRICS[n].unit for n in names},
        "rows": out_rows,
        "row_count": len(out_rows),
        "truncated": truncated,
    }


def sleep_detail(conn: sqlite3.Connection, day: str | None = None) -> dict[str, Any]:
    d = _parse_date(day, _today())
    row = conn.execute("SELECT * FROM sleep WHERE date=?", (_iso(d),)).fetchone()
    if row is None:
        prev = conn.execute("SELECT date FROM sleep WHERE date<=? ORDER BY date DESC LIMIT 1", (_iso(d),)).fetchone()
        return {"date": _iso(d), "error": "No sleep record for this date.", "nearest_earlier_date": prev["date"] if prev else None}
    out = dict(row)
    out.pop("synced_at", None)
    ctx_end = d - timedelta(days=1)
    ctx_start = ctx_end - timedelta(days=6)
    ctx = {}
    for name in ("sleep_min", "sleep_score", "hrv", "rhr", "deep_min", "rem_min"):
        ctx[name] = _r(M.mean(v for _, v in series(conn, name, ctx_start, ctx_end)))
    day_row = conn.execute(
        "SELECT training_readiness, training_readiness_level, body_battery_high FROM daily_summary WHERE date=?", (_iso(d),)
    ).fetchone()
    prev_acts = conn.execute(
        "SELECT type, start_local, duration_min, training_load FROM activity WHERE date=? ORDER BY start_local",
        (_iso(d - timedelta(days=1)),),
    ).fetchall()
    out["previous_7_day_means"] = ctx
    out["morning_after"] = dict(day_row) if day_row else None
    out["activities_day_before"] = [dict(r) for r in prev_acts]
    out["units"] = {"duration_min/deep_min/light_min/rem_min/awake_min": "min", "hrv_nightly_avg": "ms", "rhr": "bpm", "resp_avg": "breaths/min", "spo2_avg": "%"}
    return out


def activities(
    conn: sqlite3.Connection,
    start: str | None = None,
    end: str | None = None,
    activity_type: str | None = None,
    limit: int = 20,
) -> dict[str, Any]:
    s, e = _range(start, end, 28)
    limit = int(M.clamp(limit, 1, 100))
    q = "SELECT id, date, start_local, type, name, duration_min, distance_m, avg_hr, max_hr, calories, training_load, aerobic_te, anaerobic_te FROM activity WHERE date BETWEEN ? AND ?"
    args: list[Any] = [_iso(s), _iso(e)]
    if activity_type:
        q += " AND type LIKE ?"
        args.append(f"%{activity_type}%")
    q += " ORDER BY start_local DESC LIMIT ?"
    args.append(limit + 1)
    rows = conn.execute(q, args).fetchall()
    truncated = len(rows) > limit
    rows = rows[:limit]
    totals = conn.execute(
        "SELECT COUNT(*) AS n, SUM(duration_min) AS minutes, SUM(distance_m) AS meters, SUM(training_load) AS load FROM activity WHERE date BETWEEN ? AND ?" + (" AND type LIKE ?" if activity_type else ""),
        args[:3] if activity_type else args[:2],
    ).fetchone()
    return {
        "range": {"start": _iso(s), "end": _iso(e)},
        "totals": {"count": totals["n"], "minutes": _r(totals["minutes"]), "km": _r((totals["meters"] or 0) / 1000, 2), "training_load": _r(totals["load"])},
        "activities": [{k: (round(v, 2) if isinstance(v, float) else v) for k, v in dict(r).items()} for r in rows],
        "truncated": truncated,
        "units": {"duration_min": "min", "distance_m": "m", "avg_hr/max_hr": "bpm", "calories": "kcal", "training_load": "au", "aerobic_te/anaerobic_te": "0-5"},
    }


def activity_detail(conn: sqlite3.Connection, activity_id: str) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM activity WHERE id=?", (str(activity_id),)).fetchone()
    if row is None:
        return {"error": f"No activity with id {activity_id!r}"}
    out = dict(row)
    out.pop("synced_at", None)
    nxt = conn.execute("SELECT date, duration_min, score, hrv_nightly_avg AS hrv, rhr FROM sleep WHERE date=?", ((date.fromisoformat(out["date"]) + timedelta(days=1)).isoformat(),)).fetchone() if out.get("date") else None
    out["sleep_that_night"] = dict(nxt) if nxt else None
    out["note"] = "Per-second streams are not stored in the ledger; only summaries."
    return out


def body_composition(conn: sqlite3.Connection, start: str | None = None, end: str | None = None, max_rows: int = 120) -> dict[str, Any]:
    s, e = _range(start, end, 28)
    rows = conn.execute(
        "SELECT date, ts_utc, source, weight_kg, bmi, fat_pct, water_pct, muscle_kg, bone_kg, visceral_fat, subq_fat_pct, protein_pct, bmr_kcal, metabolic_age FROM body_composition WHERE date BETWEEN ? AND ? ORDER BY ts_utc LIMIT ?",
        (_iso(s), _iso(e), max_rows + 1),
    ).fetchall()
    truncated = len(rows) > max_rows
    rows = rows[:max_rows]
    # trend over a longer horizon so the EWMA has something to smooth
    w = series(conn, "weight_kg", e - timedelta(days=119), e)
    trend: dict[str, Any] = {"n_days": len(w)}
    caveats: list[str] = []
    if w:
        tw = M.ewma([v for _, v in w], alpha=0.1)
        in_range = [(d, v) for d, v in w if s <= date.fromisoformat(d) <= e]
        trend.update({
            "trend_weight_kg_now": _r(tw[-1], 2),
            "trend_change_over_range_kg": _r(tw[-1] - tw[max(0, len(tw) - len(in_range))], 2) if in_range else None,
            "slope_kg_per_week": _r((M.slope_per_day(in_range) or 0) * 7, 2) if len(in_range) >= 5 else None,
            "raw_min_kg": _r(min(v for _, v in in_range), 2) if in_range else None,
            "raw_max_kg": _r(max(v for _, v in in_range), 2) if in_range else None,
        })
        diffs = [abs(w[i][1] - w[i - 1][1]) for i in range(1, len(w))]
        if diffs and max(diffs) > 1.5:
            caveats.append("Some consecutive weigh-ins differ by more than 1.5 kg; that is water/gut content, not fat. Use trend weight.")
    for name in ("fat_pct", "muscle_kg", "water_pct", "visceral_fat"):
        ser = series(conn, name, s, e)
        base = series(conn, name, s - timedelta(days=28), s - timedelta(days=1))
        trend[name] = {"range_mean": _r(M.mean(v for _, v in ser)), "prior_28d_mean": _r(M.mean(v for _, v in base)), "unit": METRICS[name].unit}
    caveats.append("Body fat, muscle, water, bone and visceral fat are bio-impedance estimates. Track multi-week trends, not single readings.")
    return {
        "range": {"start": _iso(s), "end": _iso(e)},
        "weigh_ins": [{k: (round(v, 2) if isinstance(v, float) else v) for k, v in dict(r).items()} for r in rows],
        "row_count": len(rows),
        "truncated": truncated,
        "trend": trend,
        "caveats": caveats,
        "units": {"weight_kg/muscle_kg/bone_kg": "kg", "fat_pct/water_pct/subq_fat_pct/protein_pct": "%", "visceral_fat": "level", "bmr_kcal": "kcal/day", "metabolic_age": "years"},
    }


def trends(conn: sqlite3.Connection, metric: str, window_days: int = 28) -> dict[str, Any]:
    if metric not in METRICS:
        return _unknown_metric(metric)
    m = METRICS[metric]
    window_days = int(M.clamp(window_days, 7, 365))
    end = _today()
    start = end - timedelta(days=window_days - 1)
    pts = series(conn, metric, start, end)
    if not pts:
        return {"metric": metric, "unit": m.unit, "error": "No data in window.", "window": {"start": _iso(start), "end": _iso(end)}}
    vals = [v for _, v in pts]
    latest_d, latest_v = pts[-1]
    prior = vals[:-1]
    z = M.zscore(latest_v, prior) if len(prior) >= 5 else None
    r7 = M.rolling_mean(pts, 7)
    slope = M.slope_per_day(pts)
    anomalies = []
    mu, sd = M.mean(vals), M.stdev(vals)
    if sd:
        for d, v in pts:
            zz = (v - mu) / sd
            if abs(zz) >= 2:
                anomalies.append({"date": d, "value": _r(v, 2), "z": _r(zz, 2)})
    return {
        "metric": metric,
        "unit": m.unit,
        "description": m.description,
        "better": m.better,
        "window": {"start": _iso(start), "end": _iso(end), "days": window_days, "n": len(pts)},
        "summary": {
            "mean": _r(mu, 2), "sd": _r(sd, 2), "min": _r(min(vals), 2), "max": _r(max(vals), 2),
            "latest_date": latest_d, "latest": _r(latest_v, 2),
            "latest_z_vs_window": _r(z, 2),
            "last_7d_mean": _r(r7[-1][1], 2) if r7 else None,
            "slope_per_week": _r((slope or 0) * 7, 3) if slope is not None else None,
        },
        "rolling_7d": [(d, round(v, 2)) for d, v in r7[-window_days:]],
        "anomalies": anomalies[:10],
        "series": [(d, round(v, 2)) for d, v in pts] if len(pts) <= 120 else None,
        "note": "slope_per_week is a straight-line fit over the window. |z| >= 2 is unusual for you.",
    }


def correlate(conn: sqlite3.Connection, metric_a: str, metric_b: str, lag_days: int = 0, window_days: int = 90) -> dict[str, Any]:
    for n in (metric_a, metric_b):
        if n not in METRICS:
            return _unknown_metric(n)
    window_days = int(M.clamp(window_days, 14, 730))
    lag_days = int(M.clamp(lag_days, -14, 14))
    end = _today()
    start = end - timedelta(days=window_days - 1)
    a = dict(series(conn, metric_a, start - timedelta(days=abs(lag_days)), end))
    b = dict(series(conn, metric_b, start - timedelta(days=abs(lag_days)), end + timedelta(days=abs(lag_days))))
    pairs = M.align(a, b, lag_days)
    xs = [x for _, x, _ in pairs]
    ys = [y for _, _, y in pairs]
    n = len(pairs)
    caveats = ["Correlation is not causation."]
    if n < 20:
        caveats.append(f"Only {n} aligned days; treat any result as weak evidence.")
    return {
        "metric_a": {"name": metric_a, "unit": METRICS[metric_a].unit},
        "metric_b": {"name": metric_b, "unit": METRICS[metric_b].unit},
        "lag_days": lag_days,
        "lag_meaning": f"{metric_a} on day D paired with {metric_b} on day D{lag_days:+d}",
        "window": {"start": _iso(start), "end": _iso(end)},
        "n": n,
        "pearson_r": _r(M.pearson(xs, ys), 3),
        "spearman_rho": _r(M.spearman(xs, ys), 3),
        "mean_a": _r(M.mean(xs), 2),
        "mean_b": _r(M.mean(ys), 2),
        "caveats": caveats,
    }


def sync_status(conn: sqlite3.Connection) -> dict[str, Any]:
    out: dict[str, Any] = {"tables": db.table_stats(conn), "sources": {}, "freshness": _freshness(conn)}
    for src in ("garmin", "renpho", "demo"):
        last_ok = db.last_sync(conn, src, ok_only=True)
        last_any = db.last_sync(conn, src, ok_only=False)
        out["sources"][src] = {
            "last_success": dict(last_ok) if last_ok else None,
            "last_attempt": dict(last_any) if last_any else None,
        }
    return out


_FORBIDDEN = re.compile(
    r"\b(attach|detach|pragma|insert|update|delete|drop|alter|create|replace|vacuum|reindex|analyze|begin|commit|rollback|savepoint|release|load_extension)\b",
    re.IGNORECASE,
)


def safe_query(conn: sqlite3.Connection, sql: str, max_rows: int = 200, timeout_ms: int = 5000) -> dict[str, Any]:
    """Run one read-only SELECT with a row cap and a time limit."""
    s = (sql or "").strip().rstrip(";").strip()
    if not s:
        return {"error": "Empty query."}
    if ";" in s:
        return {"error": "Only a single statement is allowed."}
    if not re.match(r"^(select|with)\b", s, re.IGNORECASE):
        return {"error": "Only SELECT queries are allowed (start with SELECT or WITH)."}
    if _FORBIDDEN.search(s):
        return {"error": "Query contains a forbidden keyword. This tool is read-only."}
    deadline = time.monotonic() + timeout_ms / 1000

    def _tick() -> int:
        return 1 if time.monotonic() > deadline else 0

    conn.set_progress_handler(_tick, 10_000)
    try:
        cur = conn.execute(s)
        rows = cur.fetchmany(max_rows + 1)
        cols = [c[0] for c in cur.description] if cur.description else []
    except sqlite3.Error as exc:
        return {"error": f"SQLite error: {exc}"}
    finally:
        conn.set_progress_handler(None, 0)
    truncated = len(rows) > max_rows
    rows = rows[:max_rows]
    return {"columns": cols, "rows": [list(r) for r in rows], "row_count": len(rows), "truncated": truncated}


def schema_doc(conn: sqlite3.Connection) -> str:
    lines = ["# Ledger schema", "", "Query with the `query_sql` tool (SELECT only). Dates are ISO local dates; timestamps are ISO UTC.", ""]
    objs = conn.execute("SELECT type, name, sql FROM sqlite_master WHERE type IN ('table','view') AND name NOT LIKE 'sqlite_%' ORDER BY type DESC, name").fetchall()
    for o in objs:
        cols = conn.execute(f"PRAGMA table_info({o['name']})").fetchall()
        lines.append(f"## {o['type']} {o['name']}")
        lines.append(", ".join(f"{c['name']} ({c['type'] or 'any'})" for c in cols))
        lines.append("")
    lines.append("## Metric names accepted by daily_metrics / trends / correlate")
    for k, m in METRICS.items():
        lines.append(f"- {k} [{m.unit}]: {m.description}")
    lines.append("")
    lines.append("Tip: `v_daily` has one row per date with everything joined; start there.")
    return "\n".join(lines)


def open_readonly() -> sqlite3.Connection:
    return db.connect(config.db_path(), readonly=True)
