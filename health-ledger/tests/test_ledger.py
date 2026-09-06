from datetime import date, timedelta

from health_ledger import ledger


def test_overview_has_every_section(demo_conn):
    o = ledger.overview(demo_conn, 7)
    assert set(o) >= {"window", "baseline", "metrics", "weight_and_body", "latest_sleep", "recent_activities", "freshness", "notes"}
    assert o["window"]["days"] == 7
    for name in ledger.OVERVIEW_METRICS:
        m = o["metrics"][name]
        assert m["n_window"] >= 1 and m["n_baseline"] >= 20, name
        assert m["unit"]
    assert o["weight_and_body"]["trend_kg"] is not None
    assert o["freshness"]["sleep"]["days_ago"] == 0


def test_demo_weight_trend_is_downward(demo_conn):
    t = ledger.trends(demo_conn, "weight_kg", 56)
    assert t["summary"]["slope_per_week"] < 0
    assert t["window"]["n"] > 30
    bc = ledger.body_composition(demo_conn, (date.today() - timedelta(days=27)).isoformat())
    assert bc["trend"]["trend_change_over_range_kg"] < 0
    assert any("bio-impedance" in c for c in bc["caveats"])


def test_correlate_late_training_and_hrv(demo_conn):
    r = ledger.correlate(demo_conn, "training_load", "hrv", lag_days=1, window_days=90)
    assert r["n"] > 20
    assert r["pearson_r"] is not None and r["spearman_rho"] is not None
    assert r["lag_meaning"].endswith("D+1")


def test_daily_metrics_day_and_week(demo_conn):
    d = ledger.daily_metrics(demo_conn, metrics=["sleep_score", "hrv", "weight_kg"])
    assert d["row_count"] == 14 and d["units"]["hrv"] == "ms"
    w = ledger.daily_metrics(demo_conn, start=(date.today() - timedelta(days=41)).isoformat(), granularity="week")
    assert 5 <= w["row_count"] <= 7 and "week_start" in w["rows"][0]
    assert "error" in ledger.daily_metrics(demo_conn, metrics=["nope"])


def test_sleep_detail_and_activity_detail(demo_conn):
    last = demo_conn.execute("SELECT MAX(date) d FROM sleep").fetchone()["d"]
    s = ledger.sleep_detail(demo_conn, last)
    assert s["date"] == last and s["duration_min"] > 0
    assert set(s["previous_7_day_means"]) >= {"sleep_min", "hrv"}
    missing = ledger.sleep_detail(demo_conn, "1999-01-01")
    assert "error" in missing
    a = ledger.activities(demo_conn, limit=3)
    assert a["totals"]["count"] >= 3 and len(a["activities"]) == 3 and a["truncated"]
    det = ledger.activity_detail(demo_conn, a["activities"][0]["id"])
    assert det["id"] == a["activities"][0]["id"] and "sleep_that_night" in det
    assert "error" in ledger.activity_detail(demo_conn, "nope")


def test_trends_unknown_metric_lists_valid_names(demo_conn):
    t = ledger.trends(demo_conn, "banana")
    assert "error" in t and "hrv" in t["valid_metrics"]


def test_safe_query_guards(demo_conn):
    ok = ledger.safe_query(demo_conn, "select date, sleep_score from v_daily order by date desc limit 3")
    assert ok["row_count"] == 3 and ok["columns"] == ["date", "sleep_score"]
    assert "error" in ledger.safe_query(demo_conn, "delete from sleep")
    assert "error" in ledger.safe_query(demo_conn, "select 1; select 2")
    assert "error" in ledger.safe_query(demo_conn, "pragma table_info(sleep)")
    assert "error" in ledger.safe_query(demo_conn, "attach 'x' as y")
    assert "error" in ledger.safe_query(demo_conn, "")
    big = ledger.safe_query(demo_conn, "select * from v_daily", max_rows=10)
    assert big["row_count"] == 10 and big["truncated"]
    assert "error" in ledger.safe_query(demo_conn, "select * from no_such_table")
    # a column named created_at must not trip the 'create' guard
    assert "error" not in ledger.safe_query(demo_conn, "select created_at from annotation")


def test_sync_status_and_schema_doc(demo_conn):
    st = ledger.sync_status(demo_conn)
    assert st["sources"]["demo"]["last_success"]["ok"] == 1
    assert st["tables"]["sleep"]["rows"] == 90
    doc = ledger.schema_doc(demo_conn)
    assert "v_daily" in doc and "weight_kg" in doc
