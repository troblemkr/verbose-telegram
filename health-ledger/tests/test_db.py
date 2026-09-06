from health_ledger import db


def test_upsert_merges_partial_rows(conn):
    db.upsert(conn, "daily_summary", {"date": "2026-01-01", "steps": 1000, "source": "t", "synced_at": "x"}, ["date"])
    db.upsert(conn, "daily_summary", {"date": "2026-01-01", "rhr": 50, "source": "t", "synced_at": "y"}, ["date"])
    row = conn.execute("SELECT steps, rhr, synced_at FROM daily_summary WHERE date='2026-01-01'").fetchone()
    assert (row["steps"], row["rhr"], row["synced_at"]) == (1000, 50, "y")
    assert conn.execute("SELECT COUNT(*) FROM daily_summary").fetchone()[0] == 1


def test_upsert_requires_key(conn):
    import pytest

    with pytest.raises(ValueError):
        db.upsert(conn, "daily_summary", {"steps": 1}, ["date"])


def test_sync_run_bookkeeping(conn):
    rid = db.start_sync_run(conn, "garmin", "2026-01-01", "2026-01-02")
    assert db.last_sync(conn, "garmin") is None  # not finished / not ok yet
    db.finish_sync_run(conn, rid, True, 12)
    last = db.last_sync(conn, "garmin")
    assert last["rows"] == 12 and last["range_end"] == "2026-01-02"
    rid2 = db.start_sync_run(conn, "garmin", "2026-01-02", "2026-01-03")
    db.finish_sync_run(conn, rid2, False, 0, "boom")
    assert db.last_sync(conn, "garmin")["id"] == rid
    assert db.last_sync(conn, "garmin", ok_only=False)["error"] == "boom"


def test_readonly_connection_cannot_write(conn, isolated_home):
    import sqlite3

    import pytest

    conn.commit()
    ro = db.connect(readonly=True)
    with pytest.raises(sqlite3.OperationalError):
        ro.execute("INSERT INTO meta (key, value) VALUES ('a','b')")
    ro.close()


def test_v_daily_prefers_scale_over_garmin_weight(conn):
    db.upsert(conn, "body_composition", {"ts_utc": "2026-02-01T07:00:00+00:00", "source": "renpho", "date": "2026-02-01", "weight_kg": 80.0, "synced_at": "x"}, ["ts_utc", "source"])
    db.upsert(conn, "body_composition", {"ts_utc": "2026-02-01T07:00:05+00:00", "source": "garmin", "date": "2026-02-01", "weight_kg": 90.0, "synced_at": "x"}, ["ts_utc", "source"])
    row = conn.execute("SELECT weight_kg, weigh_ins FROM v_daily WHERE date='2026-02-01'").fetchone()
    assert row["weight_kg"] == 80.0 and row["weigh_ins"] == 1
