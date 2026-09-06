"""The MCP server Claude talks to. Read-only. Holds no credentials. Never calls a vendor.

Run with `hl mcp` or `health-ledger-mcp` (stdio). Nothing in this file prints to
stdout, because stdout is the protocol channel.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

from mcp.server.mcpserver import MCPServer

from . import config, ledger

INSTRUCTIONS = """You are reading a personal health ledger (Garmin wearable + Renpho scale) synced to a local database.
Start with `health_overview` for any general question; it compares the recent window to the user's own 28-day baseline.
Use `daily_metrics` for tables, `trends` for one metric over time, `correlate` to test a relationship, and `query_sql`
(SELECT only) for anything else; read the `health://schema` resource before writing SQL.
Always read `health://profile` for the user's goals and context, and `health://glossary` for what each metric means.
Units are metric. Single-day values are noisy; prefer 7-day means against the 28-day baseline. Say when data is stale
or missing (every tool reports freshness or row counts). Be a direct, honest coach, not a cheerleader."""

server = MCPServer(
    name="health-ledger",
    instructions=INSTRUCTIONS,
    version="0.1.0",
)


def _with_conn(fn: Any, *args: Any, **kw: Any) -> dict[str, Any]:
    try:
        conn = ledger.open_readonly()
    except FileNotFoundError:
        return {"error": ledger.NO_DB_MESSAGE, "db_path": str(config.db_path())}
    try:
        return fn(conn, *args, **kw)
    finally:
        conn.close()


@server.tool()
def health_overview(days: int = 7) -> dict[str, Any]:
    """One-call scorecard: sleep, HRV, resting HR, stress, Body Battery, readiness, steps, training load,
    weight trend and body composition for the last `days` days versus the user's own 28-day baseline.
    Also returns the latest night, latest day, recent activities, annotations, data freshness and notes.
    Use this first for any general 'how am I doing' question."""
    return _with_conn(ledger.overview, days)


@server.tool()
def daily_metrics(
    start: str | None = None,
    end: str | None = None,
    metrics: list[str] | None = None,
    granularity: str = "day",
) -> dict[str, Any]:
    """Table of chosen metrics per day (or per ISO week with granularity='week') between two ISO dates.
    Defaults: last 14 days; metrics sleep_min, sleep_score, hrv, rhr, steps, weight_kg.
    Valid metric names are listed in the health://schema resource. Capped at 120 rows."""
    return _with_conn(ledger.daily_metrics, start, end, metrics, granularity)


@server.tool()
def sleep_detail(date: str | None = None) -> dict[str, Any]:
    """Everything about one night (attributed to the wake-up date, default today): stages, score, nightly HRV and
    status, respiration, SpO2, resting HR, plus the previous 7-day means, the morning-after readiness,
    and any activities done the day before."""
    return _with_conn(ledger.sleep_detail, date)


@server.tool()
def activities(start: str | None = None, end: str | None = None, activity_type: str | None = None, limit: int = 20) -> dict[str, Any]:
    """List recorded activities (default last 28 days) with duration, distance, heart rate, training load and
    Training Effect, plus totals. Filter with activity_type (substring, e.g. 'running')."""
    return _with_conn(ledger.activities, start, end, activity_type, limit)


@server.tool()
def activity_detail(activity_id: str) -> dict[str, Any]:
    """Summary of one activity by id (from `activities`), plus the sleep recorded the following night."""
    return _with_conn(ledger.activity_detail, activity_id)


@server.tool()
def body_composition(start: str | None = None, end: str | None = None) -> dict[str, Any]:
    """Weigh-ins from the scale (default last 28 days): weight, body fat %, water %, muscle, bone, visceral fat,
    BMR, metabolic age; plus trend weight (EWMA), slope per week, and honest caveats about bio-impedance noise."""
    return _with_conn(ledger.body_composition, start, end)


@server.tool()
def trends(metric: str, window_days: int = 28) -> dict[str, Any]:
    """One metric over a window: mean, sd, min, max, latest value and its z-score versus the window,
    7-day rolling mean, straight-line slope per week, and anomalies (|z| >= 2)."""
    return _with_conn(ledger.trends, metric, window_days)


@server.tool()
def correlate(metric_a: str, metric_b: str, lag_days: int = 0, window_days: int = 90) -> dict[str, Any]:
    """Pearson and Spearman correlation between two daily metrics over a window, with an optional lag
    (metric_b shifted forward by lag_days; e.g. training_load vs hrv with lag 1 asks whether hard days lower
    next-night HRV). Reports n and caveats. Correlation is not causation."""
    return _with_conn(ledger.correlate, metric_a, metric_b, lag_days, window_days)


@server.tool()
def query_sql(sql: str) -> dict[str, Any]:
    """Run one read-only SELECT against the ledger (tables: daily_summary, sleep, activity, body_composition,
    annotation, sync_run; view: v_daily joins everything per date). 200-row cap, 5 s limit. Read the
    health://schema resource first."""
    return _with_conn(ledger.safe_query, sql)


@server.tool()
def sync_status() -> dict[str, Any]:
    """When each source (garmin, renpho, demo) last synced successfully, any last error, row counts per table
    and how many days old the newest data is. Use it when numbers look stale or missing."""
    return _with_conn(ledger.sync_status)


@server.resource("health://schema", name="Ledger schema", description="Tables, columns and valid metric names", mime_type="text/markdown")
def schema_resource() -> str:
    try:
        conn = ledger.open_readonly()
    except FileNotFoundError:
        return ledger.NO_DB_MESSAGE
    try:
        return ledger.schema_doc(conn)
    finally:
        conn.close()


@server.resource("health://glossary", name="Metric glossary", description="What every metric means and how to interpret it", mime_type="text/markdown")
def glossary_resource() -> str:
    return (Path(__file__).parent / "glossary.md").read_text()


@server.resource("health://profile", name="User profile", description="The user's goals, context and coaching preferences (user-edited)", mime_type="text/markdown")
def profile_resource() -> str:
    p = config.profile_path()
    if p.exists():
        return p.read_text()
    return "(No profile yet. Run `hl init` to create one at " + str(p) + " and fill it in.)"


@server.prompt(name="weekly_review", description="A structured weekly health review")
def weekly_review() -> str:
    return (
        "Give me my weekly health review. Steps: (1) call health_overview with days=7; (2) call body_composition for the "
        "last 28 days; (3) call activities for the last 7 days; (4) read health://profile. Then write: a 3-line headline, "
        "sleep and recovery vs my 28-day baseline, training load and how it landed, weight trend (trend weight, not raw), "
        "one thing that went well, one thing to change next week, and any data gaps. Use numbers with units. Be direct."
    )


@server.prompt(name="readiness_check", description="Should I train hard today?")
def readiness_check() -> str:
    return (
        "Should I train hard today? Call health_overview with days=3 and sleep_detail for today. Weigh last night's sleep, "
        "nightly HRV vs baseline, resting HR, Body Battery and yesterday's load against my goals in health://profile. "
        "Answer with a clear go / easy / rest recommendation and the two numbers that drove it."
    )


@server.prompt(name="weight_trend_review", description="Is my weight actually changing?")
def weight_trend_review() -> str:
    return (
        "Review my weight and body composition. Call body_composition for the last 56 days and trends for weight_kg with "
        "window_days=56. Report trend weight now, change over 4 weeks, slope per week, and whether body fat % and muscle are "
        "moving or just noisy. Say explicitly which numbers are estimates."
    )


def main() -> None:
    # stdio transport: stdout is the wire, so make sure nothing else writes to it
    sys.stdout.reconfigure(line_buffering=True)  # type: ignore[attr-defined]
    server.run("stdio")


if __name__ == "__main__":
    main()
