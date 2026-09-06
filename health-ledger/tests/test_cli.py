from datetime import date, timedelta

from health_ledger import cli, config, db


def test_init_demo_status_and_clear(capsys):
    assert cli.main(["init"]) == 0
    assert config.profile_path().exists()
    assert cli.main(["demo", "--days", "20"]) == 0
    assert cli.main(["status"]) == 0
    out = capsys.readouterr().out
    assert "sleep" in out and "20 rows" in out
    assert cli.main(["note", "2026-01-05", "travel", "conference"]) == 0
    assert cli.main(["demo", "--clear"]) == 0
    conn = db.connect(readonly=True)
    assert conn.execute("SELECT COUNT(*) FROM sleep").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM annotation").fetchone()[0] == 1  # user notes survive
    conn.close()


def test_demo_refuses_to_mix_with_real_data(capsys):
    conn = db.connect()
    db.upsert(conn, "daily_summary", {"date": "2026-01-01", "steps": 1, "source": "garmin", "synced_at": "x"}, ["date"])
    conn.commit()
    conn.close()
    assert cli.main(["demo"]) == 2
    assert "real data" in capsys.readouterr().err


def test_sync_windows():
    conn = db.connect()
    ns = cli.argparse.Namespace(days=None, since=None)
    s, e = cli._sync_window(conn, "renpho", ns)
    assert s == date(2000, 1, 1) and e == date.today()
    s, e = cli._sync_window(conn, "garmin", ns)
    assert (e - s).days == 29
    rid = db.start_sync_run(conn, "garmin", "2026-08-01", "2026-08-20")
    db.finish_sync_run(conn, rid, True, 5)
    s, _ = cli._sync_window(conn, "garmin", ns)
    assert s == date(2026, 8, 18)  # two-day overlap
    s, _ = cli._sync_window(conn, "garmin", cli.argparse.Namespace(days=7, since=None))
    assert s == date.today() - timedelta(days=6)
    conn.close()


def test_mcp_config_prints_python_and_home(capsys):
    assert cli.main(["mcp-config"]) == 0
    out = capsys.readouterr().out
    assert "health_ledger.mcp_server" in out and "claude mcp add" in out and config.ENV_HOME in out
