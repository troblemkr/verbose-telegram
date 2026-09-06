"""Synthetic but plausible data so the whole pipeline can be tried without any credentials.

The generator bakes in a few real-world patterns so Claude has something to find:
late-evening workouts hurt the next night's sleep and HRV, a two-day illness,
a slow weight loss with noisy daily readings, and a travel block.
"""

from __future__ import annotations

import math
import random
import sqlite3
from datetime import date, datetime, timedelta

from .. import db


def load(conn: sqlite3.Connection, days: int = 90, seed: int = 42, end: date | None = None) -> dict[str, int]:
    rng = random.Random(seed)
    end = end or date.today()
    start = end - timedelta(days=days - 1)
    synced_at = db.now_iso()
    run_id = db.start_sync_run(conn, "demo", start.isoformat(), end.isoformat())
    counts = {"daily_summary": 0, "sleep": 0, "activity": 0, "body_composition": 0, "annotation": 0}

    hrv_base, rhr_base = 48.0, 52.0
    weight_trend, fat_trend, vo2 = 84.0, 22.0, 47.0
    ill_start = start + timedelta(days=int(days * 0.45))
    ill_days = {ill_start, ill_start + timedelta(days=1)}
    travel_start = start + timedelta(days=int(days * 0.72))
    travel_days = {travel_start + timedelta(days=k) for k in range(3)}
    late_yesterday = False
    clamp = lambda x, lo, hi: max(lo, min(hi, x))  # noqa: E731

    for i in range(days):
        d = start + timedelta(days=i)
        ill = d in ill_days
        travel = d in travel_days

        # --- the night ending on this date ---
        dur = rng.gauss(7.2, 0.6) * 60 - (45 if late_yesterday else 0) - (30 if ill else 0) - (25 if travel else 0)
        dur = clamp(dur, 300, 560)
        awake = max(5.0, rng.gauss(25, 10) + (15 if late_yesterday else 0))
        deep = dur * rng.uniform(0.15, 0.24)
        rem = dur * rng.uniform(0.18, 0.26)
        light = dur - deep - rem
        score = clamp(round(48 + (dur - 300) / 260 * 50 - awake / 4 + rng.gauss(0, 4) - (8 if late_yesterday else 0) - (12 if ill else 0)), 30, 96)
        hrv = max(15.0, rng.gauss(hrv_base + 3 * math.sin(i / 9), 5) - (6 if late_yesterday else 0) - (10 if ill else 0))
        rhr = round(rng.gauss(rhr_base, 1.8) + (2 if late_yesterday else 0) + (5 if ill else 0))
        status = "BALANCED" if abs(hrv - hrv_base) < 7 else ("LOW" if hrv < hrv_base else "HIGH")
        bed = datetime(d.year, d.month, d.day, 6, 45) - timedelta(minutes=dur + awake)
        db.upsert(conn, "sleep", {
            "date": d.isoformat(),
            "start_utc": bed.isoformat(timespec="seconds") + "+00:00",
            "end_utc": (bed + timedelta(minutes=dur + awake)).isoformat(timespec="seconds") + "+00:00",
            "duration_min": round(dur, 1), "deep_min": round(deep, 1), "light_min": round(light, 1),
            "rem_min": round(rem, 1), "awake_min": round(awake, 1),
            "score": int(score), "quality": "GOOD" if score >= 80 else ("FAIR" if score >= 60 else "POOR"),
            "hrv_nightly_avg": round(hrv, 1), "hrv_status": status, "hrv_weekly_avg": round(hrv_base, 1),
            "hrv_baseline_low": round(hrv_base - 6, 1), "hrv_baseline_high": round(hrv_base + 6, 1),
            "resp_avg": round(rng.gauss(14.5, 0.7), 1), "spo2_avg": round(rng.gauss(96.5, 0.8), 1),
            "rhr": rhr, "source": "demo", "synced_at": synced_at,
        }, ["date"])
        counts["sleep"] += 1

        # --- the day ---
        p_act = 0.15 if ill else (0.35 if travel else 0.58)
        did_activity = rng.random() < p_act
        late = False
        load_today = 0.0
        if did_activity:
            typ = rng.choices(["running", "cycling", "strength_training", "walking"], [0.4, 0.25, 0.25, 0.1])[0]
            dur_min = rng.uniform(30, 90) if typ != "walking" else rng.uniform(30, 60)
            hour = rng.choices([7, 12, 18, 20], [0.4, 0.1, 0.35, 0.15])[0]
            late = hour >= 20
            start_local = datetime(d.year, d.month, d.day, hour, rng.choice([0, 15, 30]))
            factor = {"running": 2.4, "cycling": 1.8, "strength_training": 1.3, "walking": 0.6}[typ]
            avg_hr = round(rng.gauss({"running": 152, "cycling": 140, "strength_training": 118, "walking": 105}[typ], 6))
            load_today = round(dur_min * factor * rng.uniform(0.85, 1.15), 1)
            dist = round(dur_min * {"running": 190, "cycling": 420, "strength_training": 0, "walking": 90}[typ] * rng.uniform(0.9, 1.1), 0)
            db.upsert(conn, "activity", {
                "id": f"demo-{i}",
                "start_utc": start_local.isoformat(timespec="seconds") + "+00:00",
                "start_local": start_local.strftime("%Y-%m-%d %H:%M:%S"),
                "date": d.isoformat(), "type": typ,
                "name": f"{typ.replace('_', ' ').title()}" + (" (evening)" if late else ""),
                "duration_min": round(dur_min, 1), "distance_m": dist or None,
                "avg_hr": avg_hr, "max_hr": avg_hr + round(rng.uniform(15, 30)),
                "calories": round(dur_min * factor * 4.2), "elevation_gain_m": round(rng.uniform(0, 120)) if typ in ("running", "cycling") else None,
                "avg_speed_mps": round(dist / (dur_min * 60), 2) if dist else None,
                "training_load": load_today,
                "aerobic_te": round(clamp(load_today / 60, 0.5, 5.0), 1),
                "anaerobic_te": round(rng.uniform(0, 2.5), 1) if typ == "running" else 0.0,
                "source": "demo", "synced_at": synced_at,
            }, ["id"])
            counts["activity"] += 1

        readiness = clamp(round(0.5 * score + 0.5 * (50 + (hrv - hrv_base) * 2) + rng.gauss(0, 6) - (20 if ill else 0)), 5, 100)
        steps = round(max(1500, rng.gauss(9500 if did_activity else 6500, 2200) - (3000 if ill else 0) + (2500 if travel else 0)))
        stress = clamp(round(rng.gauss(30, 7) + (8 if late_yesterday else 0) + (12 if ill else 0) + (6 if travel else 0)), 5, 90)
        bb_high = clamp(round(rng.gauss(85, 7) - (10 if late_yesterday else 0) - (25 if ill else 0)), 20, 100)
        bb_low = clamp(round(bb_high - rng.uniform(45, 70)), 5, 60)
        vo2 += 0.012
        tstatus = "RECOVERY" if ill else ("PRODUCTIVE" if load_today > 100 else "MAINTAINING")
        db.upsert(conn, "daily_summary", {
            "date": d.isoformat(), "steps": steps, "distance_m": round(steps * 0.75),
            "active_kcal": round(steps * 0.04 + load_today * 3), "total_kcal": round(1750 + steps * 0.04 + load_today * 3),
            "rhr": rhr, "min_hr": rhr - 3, "max_hr": 150 if did_activity else 120,
            "stress_avg": int(stress), "stress_max": int(min(99, stress + 40)),
            "body_battery_high": int(bb_high), "body_battery_low": int(bb_low),
            "intensity_min_moderate": round(rng.uniform(10, 40)) + (20 if did_activity else 0),
            "intensity_min_vigorous": round(load_today / 6) if did_activity else 0,
            "floors": round(rng.uniform(3, 18)), "vo2max": round(vo2, 1),
            "training_readiness": int(readiness),
            "training_readiness_level": "HIGH" if readiness >= 70 else ("MODERATE" if readiness >= 45 else "LOW"),
            "training_status": tstatus, "acute_load": round(load_today, 1), "acwr": round(rng.uniform(0.7, 1.4), 2),
            "spo2_avg": round(rng.gauss(96.5, 0.8), 1), "resp_avg": round(rng.gauss(15.5, 0.8), 1),
            "source": "demo", "synced_at": synced_at,
        }, ["date"])
        counts["daily_summary"] += 1

        # --- the morning weigh-in ---
        weight_trend -= 0.04
        fat_trend -= 0.017
        if rng.random() < (0.5 if travel else 0.88):
            w = round(weight_trend + rng.gauss(0, 0.5), 2)
            fat = round(fat_trend + rng.gauss(0, 0.7), 1)
            water = round(rng.gauss(55.5, 1.0), 1)
            muscle_pct = round(rng.gauss(41.5, 0.6), 1)
            bone_pct = 3.9
            ts = datetime(d.year, d.month, d.day, 7, 5 + rng.randint(0, 20))
            db.upsert(conn, "body_composition", {
                "ts_utc": ts.isoformat(timespec="seconds") + "+00:00", "source": "demo", "date": d.isoformat(),
                "weight_kg": w, "bmi": round(w / (1.80 ** 2), 1), "fat_pct": fat, "water_pct": water,
                "muscle_pct": muscle_pct, "muscle_kg": round(w * muscle_pct / 100, 2),
                "bone_pct": bone_pct, "bone_kg": round(w * bone_pct / 100, 2),
                "visceral_fat": round(9 - i / days * 1.2, 1), "subq_fat_pct": round(fat * 0.85, 1),
                "protein_pct": round(rng.gauss(17.5, 0.4), 1), "bmr_kcal": round(1700 + (w - 80) * 12),
                "metabolic_age": round(34 - i / days * 2), "lean_mass_kg": round(w * (1 - fat / 100), 2),
                "fat_free_mass_kg": round(w * (1 - fat / 100), 2), "heart_rate": rhr + rng.randint(4, 12),
                "scale_user": "demo", "external_id": f"demo-{i}", "synced_at": synced_at,
            }, ["ts_utc", "source"])
            counts["body_composition"] += 1

        late_yesterday = late

    db.add_annotation(conn, ill_start.isoformat(), "illness", "Head cold, two days")
    db.add_annotation(conn, travel_start.isoformat(), "travel", "Three-day work trip, different time zone")
    counts["annotation"] = 2
    conn.commit()
    db.finish_sync_run(conn, run_id, True, sum(counts.values()))
    return counts


def clear(conn: sqlite3.Connection) -> None:
    for t in ("daily_summary", "sleep", "activity", "body_composition"):
        conn.execute(f"DELETE FROM {t} WHERE source='demo'")
    conn.execute("DELETE FROM annotation WHERE note LIKE 'Head cold, two days' OR note LIKE 'Three-day work trip%'")
    conn.execute("DELETE FROM sync_run WHERE source='demo'")
    conn.commit()
