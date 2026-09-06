"""Renpho Health adapter, built on danvaneijck/renpho-api.

Renpho has no long-lived tokens, so the sync must log in with email + password
every time. That is why the CLI stores the Renpho password locally (0600 file)
and why nothing in the MCP server ever sees it.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from .. import db


def _num(v: Any) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if f != 0 else None  # Renpho uses 0 for "not measured"


def _ts_to_utc(ts: Any) -> datetime | None:
    try:
        t = int(ts)
    except (TypeError, ValueError):
        return None
    if t > 1e12:
        t //= 1000
    try:
        return datetime.fromtimestamp(t, tz=timezone.utc)
    except (OverflowError, OSError, ValueError):
        return None


def normalize_measurement(m: dict[str, Any], synced_at: str) -> dict[str, Any] | None:
    ts = _ts_to_utc(m.get("timeStamp") or m.get("time_stamp") or m.get("timestamp"))
    weight = _num(m.get("weight"))
    if ts is None or weight is None:
        return None
    local = m.get("localCreatedAt")
    if isinstance(local, str) and len(local) >= 10 and local[4] == "-" and local[7] == "-":
        day = local[:10]
    else:
        day = ts.astimezone().date().isoformat()  # system local timezone
    muscle_pct = _num(m.get("muscle"))
    bone_pct = _num(m.get("bone"))
    return {
        "ts_utc": ts.isoformat(timespec="seconds"),
        "source": "renpho",
        "date": day,
        "weight_kg": round(weight, 2),
        "bmi": _num(m.get("bmi")),
        "fat_pct": _num(m.get("bodyfat")),
        "water_pct": _num(m.get("water")),
        "muscle_pct": muscle_pct,
        "muscle_kg": round(weight * muscle_pct / 100, 2) if muscle_pct is not None else None,
        "bone_pct": bone_pct,
        "bone_kg": round(weight * bone_pct / 100, 2) if bone_pct is not None else None,
        "visceral_fat": _num(m.get("visfat")),
        "subq_fat_pct": _num(m.get("subfat")),
        "protein_pct": _num(m.get("protein")),
        "bmr_kcal": _num(m.get("bmr")),
        "metabolic_age": _num(m.get("bodyage")),
        "lean_mass_kg": _num(m.get("sinew")),
        "fat_free_mass_kg": _num(m.get("fatFreeWeight")),
        "heart_rate": int(_num(m.get("heartRate")) or 0) or None,
        "scale_user": str(m.get("bUserId") or m.get("userId") or "") or None,
        "external_id": str(m.get("id")) if m.get("id") is not None else None,
        "synced_at": synced_at,
    }


class RenphoSource:
    name = "renpho"

    def __init__(self, client: Any, raw_dir: Path | None = None):
        self.client = client
        self.raw_dir = raw_dir

    @classmethod
    def from_credentials(cls, email: str, password: str, **kw: Any) -> "RenphoSource":
        from renpho import RenphoClient

        return cls(RenphoClient(email, password), **kw)

    @staticmethod
    def verify_login(email: str, password: str) -> dict[str, Any]:
        from renpho import RenphoClient

        c = RenphoClient(email, password)
        info = c.login()
        return {"user_id": c.user_id, "email": email, "raw": info}

    def sync(self, conn: sqlite3.Connection, start: date, end: date) -> int:
        synced_at = db.now_iso()
        records = self.client.get_all_measurements()  # Renpho always returns full history; it is small
        if self.raw_dir:
            p = self.raw_dir / "renpho"
            p.mkdir(parents=True, exist_ok=True)
            (p / f"measurements_{end.isoformat()}.json").write_text(json.dumps(records, indent=1, default=str))
        rows = 0
        for m in records or []:
            row = normalize_measurement(m, synced_at)
            if not row or row["date"] < start.isoformat():
                continue
            db.upsert(conn, "body_composition", row, ["ts_utc", "source"])
            rows += 1
        conn.commit()
        return rows
