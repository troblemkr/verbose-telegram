"""SQLite ledger: schema, connections, idempotent upserts, sync-run bookkeeping.

One file, WAL mode, one writer (the sync CLI). The MCP server opens it read-only.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS daily_summary (
  date TEXT PRIMARY KEY,
  steps INTEGER, distance_m REAL, active_kcal REAL, total_kcal REAL,
  rhr INTEGER, min_hr INTEGER, max_hr INTEGER,
  stress_avg INTEGER, stress_max INTEGER,
  body_battery_high INTEGER, body_battery_low INTEGER,
  intensity_min_moderate INTEGER, intensity_min_vigorous INTEGER,
  floors INTEGER,
  vo2max REAL,
  training_readiness INTEGER, training_readiness_level TEXT,
  training_status TEXT, acute_load REAL, acwr REAL,
  spo2_avg REAL, resp_avg REAL,
  source TEXT NOT NULL,
  synced_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sleep (
  date TEXT PRIMARY KEY,
  start_utc TEXT, end_utc TEXT,
  duration_min REAL, deep_min REAL, light_min REAL, rem_min REAL, awake_min REAL,
  score INTEGER, quality TEXT,
  hrv_nightly_avg REAL, hrv_status TEXT, hrv_weekly_avg REAL,
  hrv_baseline_low REAL, hrv_baseline_high REAL,
  resp_avg REAL, spo2_avg REAL, rhr INTEGER,
  source TEXT NOT NULL,
  synced_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS activity (
  id TEXT PRIMARY KEY,
  start_utc TEXT, start_local TEXT, date TEXT,
  type TEXT, name TEXT,
  duration_min REAL, distance_m REAL, avg_hr INTEGER, max_hr INTEGER,
  calories REAL, elevation_gain_m REAL, avg_speed_mps REAL,
  training_load REAL, aerobic_te REAL, anaerobic_te REAL,
  source TEXT NOT NULL,
  synced_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_activity_date ON activity(date);

CREATE TABLE IF NOT EXISTS body_composition (
  ts_utc TEXT NOT NULL,
  source TEXT NOT NULL,
  date TEXT NOT NULL,
  weight_kg REAL, bmi REAL, fat_pct REAL, water_pct REAL,
  muscle_pct REAL, muscle_kg REAL, bone_pct REAL, bone_kg REAL,
  visceral_fat REAL, subq_fat_pct REAL, protein_pct REAL,
  bmr_kcal REAL, metabolic_age REAL, lean_mass_kg REAL, fat_free_mass_kg REAL,
  heart_rate INTEGER, scale_user TEXT, external_id TEXT,
  synced_at TEXT NOT NULL,
  PRIMARY KEY (ts_utc, source)
);
CREATE INDEX IF NOT EXISTS idx_bc_date ON body_composition(date);

CREATE TABLE IF NOT EXISTS annotation (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  date TEXT NOT NULL,
  kind TEXT NOT NULL,
  note TEXT,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sync_run (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  source TEXT NOT NULL,
  started_at TEXT NOT NULL,
  finished_at TEXT,
  ok INTEGER,
  rows INTEGER,
  error TEXT,
  range_start TEXT,
  range_end TEXT
);

CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
"""

# Views are dropped and recreated on every writer connect so they can evolve freely.
VIEWS = {
    "v_daily": """
CREATE VIEW v_daily AS
WITH dates AS (
  SELECT date FROM daily_summary
  UNION SELECT date FROM sleep
  UNION SELECT date FROM body_composition
  UNION SELECT date FROM activity
),
bc_src AS (
  -- if the same day has weigh-ins from several sources, prefer the scale itself
  SELECT date, MIN(CASE source WHEN 'renpho' THEN 0 WHEN 'demo' THEN 0 WHEN 'garmin' THEN 1 ELSE 2 END) AS rank
  FROM body_composition GROUP BY date
),
bc AS (
  SELECT b.date,
         AVG(b.weight_kg) AS weight_kg, AVG(b.fat_pct) AS fat_pct, AVG(b.muscle_kg) AS muscle_kg,
         AVG(b.water_pct) AS water_pct, AVG(b.visceral_fat) AS visceral_fat, AVG(b.bmr_kcal) AS bmr_kcal,
         AVG(b.bone_kg) AS bone_kg, AVG(b.protein_pct) AS protein_pct, AVG(b.metabolic_age) AS metabolic_age,
         COUNT(*) AS weigh_ins
  FROM body_composition b
  JOIN bc_src s ON s.date = b.date
   AND (CASE b.source WHEN 'renpho' THEN 0 WHEN 'demo' THEN 0 WHEN 'garmin' THEN 1 ELSE 2 END) = s.rank
  GROUP BY b.date
),
act AS (
  SELECT date, COUNT(*) AS activity_count, SUM(duration_min) AS activity_min,
         SUM(training_load) AS training_load, MAX(start_local) AS last_activity_start,
         GROUP_CONCAT(type, ',') AS activity_types
  FROM activity GROUP BY date
)
SELECT d.date,
       ds.steps, ds.distance_m, ds.active_kcal, ds.rhr, ds.stress_avg, ds.stress_max,
       ds.body_battery_high, ds.body_battery_low,
       ds.intensity_min_moderate, ds.intensity_min_vigorous, ds.floors,
       ds.training_readiness, ds.training_readiness_level, ds.training_status, ds.acute_load, ds.acwr,
       ds.vo2max, ds.spo2_avg AS spo2_day_avg, ds.resp_avg AS resp_day_avg,
       s.duration_min AS sleep_min, s.score AS sleep_score, s.quality AS sleep_quality,
       s.deep_min, s.light_min, s.rem_min, s.awake_min,
       s.hrv_nightly_avg AS hrv, s.hrv_status, s.hrv_weekly_avg, s.resp_avg, s.spo2_avg,
       s.start_utc AS sleep_start_utc, s.end_utc AS sleep_end_utc,
       bc.weight_kg, bc.fat_pct, bc.muscle_kg, bc.water_pct, bc.visceral_fat, bc.bmr_kcal,
       bc.bone_kg, bc.protein_pct, bc.metabolic_age, bc.weigh_ins,
       act.activity_count, act.activity_min, act.training_load, act.last_activity_start, act.activity_types
FROM dates d
LEFT JOIN daily_summary ds ON ds.date = d.date
LEFT JOIN sleep s ON s.date = d.date
LEFT JOIN bc ON bc.date = d.date
LEFT JOIN act ON act.date = d.date
""",
}

TABLES_WITH_DATE = ["daily_summary", "sleep", "activity", "body_composition", "annotation"]


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    for name, ddl in VIEWS.items():
        conn.execute(f"DROP VIEW IF EXISTS {name}")
        conn.execute(ddl)
    conn.commit()


def connect(path: Path | None = None, readonly: bool = False) -> sqlite3.Connection:
    """Writer connections create the schema. Read-only connections cannot change anything."""
    path = path or config.db_path()
    if readonly:
        if not path.exists():
            raise FileNotFoundError(str(path))
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA query_only = 1")
        return conn
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL")
    init_schema(conn)
    return conn


def upsert(conn: sqlite3.Connection, table: str, row: dict[str, Any], keys: Iterable[str]) -> None:
    """Insert or update only the columns present in `row`, so partial rows merge instead of clobbering."""
    keys = list(keys)
    cols = list(row.keys())
    for k in keys:
        if k not in cols:
            raise ValueError(f"upsert into {table}: key column {k!r} missing from row")
    placeholders = ",".join("?" for _ in cols)
    updates = ",".join(f"{c}=excluded.{c}" for c in cols if c not in keys)
    if updates:
        sql = (
            f"INSERT INTO {table} ({','.join(cols)}) VALUES ({placeholders}) "
            f"ON CONFLICT({','.join(keys)}) DO UPDATE SET {updates}"
        )
    else:
        sql = f"INSERT OR IGNORE INTO {table} ({','.join(cols)}) VALUES ({placeholders})"
    conn.execute(sql, [row[c] for c in cols])


def start_sync_run(conn: sqlite3.Connection, source: str, range_start: str | None, range_end: str | None) -> int:
    cur = conn.execute(
        "INSERT INTO sync_run (source, started_at, range_start, range_end) VALUES (?,?,?,?)",
        (source, now_iso(), range_start, range_end),
    )
    conn.commit()
    return int(cur.lastrowid)


def finish_sync_run(conn: sqlite3.Connection, run_id: int, ok: bool, rows: int, error: str | None = None) -> None:
    conn.execute(
        "UPDATE sync_run SET finished_at=?, ok=?, rows=?, error=? WHERE id=?",
        (now_iso(), 1 if ok else 0, rows, error, run_id),
    )
    conn.commit()


def last_sync(conn: sqlite3.Connection, source: str, ok_only: bool = True) -> sqlite3.Row | None:
    q = "SELECT * FROM sync_run WHERE source=?" + (" AND ok=1" if ok_only else "") + " ORDER BY id DESC LIMIT 1"
    return conn.execute(q, (source,)).fetchone()


def table_stats(conn: sqlite3.Connection) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for t in TABLES_WITH_DATE:
        r = conn.execute(f"SELECT COUNT(*) AS n, MIN(date) AS first, MAX(date) AS last FROM {t}").fetchone()
        out[t] = {"rows": r["n"], "first_date": r["first"], "last_date": r["last"]}
    return out


def add_annotation(conn: sqlite3.Connection, day: str, kind: str, note: str | None) -> int:
    cur = conn.execute(
        "INSERT INTO annotation (date, kind, note, created_at) VALUES (?,?,?,?)",
        (day, kind, note, now_iso()),
    )
    conn.commit()
    return int(cur.lastrowid)
