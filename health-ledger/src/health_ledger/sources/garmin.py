"""Garmin Connect adapter, built on cyberjunky/python-garminconnect.

Rules of the road (learned the hard way by the whole ecosystem):
  * log in once, keep the token file, never re-login per run
  * sync once a day, small random pauses between calls, stop immediately on 429
  * keep every raw payload on disk so field mappings can be fixed without re-fetching
"""

from __future__ import annotations

import json
import logging
import random
import sqlite3
import time
from collections.abc import Callable
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .. import db
from .base import RateLimited

DATE_FMT = "%Y-%m-%d"
log = logging.getLogger(__name__)


# ---------- pure normalisers (unit-tested against sample payloads) ----------

def _ms_to_iso(ms: Any) -> str | None:
    try:
        return datetime.fromtimestamp(int(ms) / 1000, tz=timezone.utc).isoformat(timespec="seconds")
    except (TypeError, ValueError, OSError):
        return None


def _gmt_str_to_iso(s: Any) -> str | None:
    """Garmin activity times look like '2026-09-01 06:12:33' (GMT) or ISO with millis."""
    if not s:
        return None
    try:
        return datetime.strptime(str(s)[:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc).isoformat(timespec="seconds")
    except ValueError:
        try:
            return datetime.fromisoformat(str(s)).astimezone(timezone.utc).isoformat(timespec="seconds")
        except ValueError:
            return None


def _sec_to_min(v: Any) -> float | None:
    return round(float(v) / 60, 1) if v is not None else None


def _num(v: Any) -> float | None:
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def _int(v: Any) -> int | None:
    n = _num(v)
    return int(round(n)) if n is not None else None


def normalize_user_summary(d: dict[str, Any], day: str, synced_at: str) -> dict[str, Any]:
    return {
        "date": d.get("calendarDate") or day,
        "steps": _int(d.get("totalSteps")),
        "distance_m": _num(d.get("totalDistanceMeters")),
        "active_kcal": _num(d.get("activeKilocalories")),
        "total_kcal": _num(d.get("totalKilocalories")),
        "rhr": _int(d.get("restingHeartRate")),
        "min_hr": _int(d.get("minHeartRate")),
        "max_hr": _int(d.get("maxHeartRate")),
        "stress_avg": _int(d.get("averageStressLevel")),
        "stress_max": _int(d.get("maxStressLevel")),
        "body_battery_high": _int(d.get("bodyBatteryHighestValue")),
        "body_battery_low": _int(d.get("bodyBatteryLowestValue")),
        "intensity_min_moderate": _int(d.get("moderateIntensityMinutes")),
        "intensity_min_vigorous": _int(d.get("vigorousIntensityMinutes")),
        "floors": _int(d.get("floorsAscended")),
        "spo2_avg": _num(d.get("averageSpo2")),
        "resp_avg": _num(d.get("avgWakingRespirationValue")),
        "source": "garmin",
        "synced_at": synced_at,
    }


def normalize_sleep(d: dict[str, Any], day: str, synced_at: str) -> dict[str, Any] | None:
    dto = d.get("dailySleepDTO") or {}
    total = dto.get("sleepTimeSeconds")
    if not total:
        return None
    scores = dto.get("sleepScores") or {}
    overall = scores.get("overall") or {}
    return {
        "date": dto.get("calendarDate") or day,
        "start_utc": _ms_to_iso(dto.get("sleepStartTimestampGMT")),
        "end_utc": _ms_to_iso(dto.get("sleepEndTimestampGMT")),
        "duration_min": _sec_to_min(total),
        "deep_min": _sec_to_min(dto.get("deepSleepSeconds")),
        "light_min": _sec_to_min(dto.get("lightSleepSeconds")),
        "rem_min": _sec_to_min(dto.get("remSleepSeconds")),
        "awake_min": _sec_to_min(dto.get("awakeSleepSeconds")),
        "score": _int(overall.get("value")),
        "quality": overall.get("qualifierKey"),
        "hrv_nightly_avg": _num(dto.get("avgOvernightHrv")),
        "resp_avg": _num(dto.get("averageRespirationValue")),
        "spo2_avg": _num(dto.get("averageSpO2Value")),
        "rhr": _int(d.get("restingHeartRate") or dto.get("restingHeartRate")),
        "source": "garmin",
        "synced_at": synced_at,
    }


def normalize_hrv(d: dict[str, Any] | None, day: str, synced_at: str) -> dict[str, Any] | None:
    if not d:
        return None
    s = d.get("hrvSummary") or {}
    if s.get("lastNightAvg") is None:
        return None
    base = s.get("baseline") or {}
    return {
        "date": s.get("calendarDate") or day,
        "hrv_nightly_avg": _num(s.get("lastNightAvg")),
        "hrv_weekly_avg": _num(s.get("weeklyAvg")),
        "hrv_status": s.get("status"),
        "hrv_baseline_low": _num(base.get("balancedLow")),
        "hrv_baseline_high": _num(base.get("balancedUpper")),
        "source": "garmin",
        "synced_at": synced_at,
    }


def normalize_training_readiness(d: Any, day: str, synced_at: str) -> dict[str, Any] | None:
    items = d if isinstance(d, list) else ([d] if isinstance(d, dict) else [])
    items = [i for i in items if isinstance(i, dict) and i.get("score") is not None]
    if not items:
        return None
    best = items[0]
    return {
        "date": best.get("calendarDate") or day,
        "training_readiness": _int(best.get("score")),
        "training_readiness_level": best.get("level"),
        "source": "garmin",
        "synced_at": synced_at,
    }


def normalize_training_status(d: dict[str, Any] | None, day: str, synced_at: str) -> dict[str, Any] | None:
    if not d:
        return None
    out: dict[str, Any] = {"date": day, "source": "garmin", "synced_at": synced_at}
    vo2 = ((d.get("mostRecentVO2Max") or {}).get("generic") or {}).get("vo2MaxPreciseValue")
    if vo2 is not None:
        out["vo2max"] = _num(vo2)
    latest = (d.get("mostRecentTrainingStatus") or {}).get("latestTrainingStatusData") or {}
    for _device, payload in latest.items():
        if isinstance(payload, dict):
            phrase = payload.get("trainingStatusFeedbackPhrase") or payload.get("trainingStatus")
            if phrase:
                out["training_status"] = str(phrase)
            acute = payload.get("acuteTrainingLoadDTO") or {}
            if acute.get("acwrPercent") is not None:
                out["acwr"] = round(_num(acute["acwrPercent"]) / 100, 2)
            if acute.get("dailyTrainingLoadAcute") is not None:
                out["acute_load"] = _num(acute["dailyTrainingLoadAcute"])
            break
    return out if len(out) > 3 else None


def normalize_max_metrics(d: Any, day: str, synced_at: str) -> dict[str, Any] | None:
    items = d if isinstance(d, list) else ([d] if isinstance(d, dict) else [])
    for it in items:
        vo2 = ((it or {}).get("generic") or {}).get("vo2MaxPreciseValue")
        if vo2 is not None:
            return {"date": day, "vo2max": _num(vo2), "source": "garmin", "synced_at": synced_at}
    return None


def normalize_activity(a: dict[str, Any], synced_at: str) -> dict[str, Any] | None:
    aid = a.get("activityId")
    if aid is None:
        return None
    start_local = a.get("startTimeLocal")
    return {
        "id": str(aid),
        "start_utc": _gmt_str_to_iso(a.get("startTimeGMT")),
        "start_local": str(start_local)[:19].replace("T", " ") if start_local else None,
        "date": str(start_local)[:10] if start_local else (str(a.get("startTimeGMT"))[:10] if a.get("startTimeGMT") else None),
        "type": ((a.get("activityType") or {}).get("typeKey")) or a.get("activityTypeKey"),
        "name": a.get("activityName"),
        "duration_min": _sec_to_min(a.get("duration")),
        "distance_m": _num(a.get("distance")),
        "avg_hr": _int(a.get("averageHR")),
        "max_hr": _int(a.get("maxHR")),
        "calories": _num(a.get("calories")),
        "elevation_gain_m": _num(a.get("elevationGain")),
        "avg_speed_mps": _num(a.get("averageSpeed")),
        "training_load": _num(a.get("activityTrainingLoad")),
        "aerobic_te": _num(a.get("aerobicTrainingEffect")),
        "anaerobic_te": _num(a.get("anaerobicTrainingEffect")),
        "source": "garmin",
        "synced_at": synced_at,
    }


def normalize_body_composition(d: dict[str, Any] | None, synced_at: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for w in (d or {}).get("dateWeightList") or []:
        grams = w.get("weight")
        if grams is None:
            continue
        ts = _ms_to_iso(w.get("timestampGMT")) or _ms_to_iso(w.get("date"))
        day = w.get("calendarDate") or (ts[:10] if ts else None)
        if not day:
            continue
        rows.append({
            "ts_utc": ts or f"{day}T00:00:00+00:00",
            "source": "garmin",
            "date": day,
            "weight_kg": round(float(grams) / 1000, 2),
            "bmi": _num(w.get("bmi")),
            "fat_pct": _num(w.get("bodyFat")),
            "water_pct": _num(w.get("bodyWater")),
            "bone_kg": round(float(w["boneMass"]) / 1000, 2) if w.get("boneMass") is not None else None,
            "muscle_kg": round(float(w["muscleMass"]) / 1000, 2) if w.get("muscleMass") is not None else None,
            "visceral_fat": _num(w.get("visceralFat")),
            "metabolic_age": _num(w.get("metabolicAge")),
            "external_id": str(w.get("samplePk")) if w.get("samplePk") is not None else None,
            "synced_at": synced_at,
        })
    return rows


# ---------- the adapter ----------

class GarminSource:
    name = "garmin"

    def __init__(self, client: Any, raw_dir: Path | None = None, pause: tuple[float, float] = (0.6, 1.4), sleep_fn: Callable[[float], None] = time.sleep):
        self.client = client
        self.raw_dir = raw_dir
        self.pause = pause
        self._sleep = sleep_fn

    # -- construction helpers --
    @classmethod
    def from_tokens(cls, tokens_dir: Path, **kw: Any) -> "GarminSource":
        from garminconnect import Garmin

        g = Garmin()
        g.login(tokenstore=str(tokens_dir))
        return cls(g, **kw)

    @staticmethod
    def login_and_save(email: str, password: str, tokens_dir: Path, prompt_mfa: Callable[[], str] | None = None) -> str | None:
        """First-time login. Saves refreshable tokens so the password is never stored."""
        from garminconnect import Garmin

        tokens_dir.mkdir(parents=True, exist_ok=True)
        try:
            tokens_dir.chmod(0o700)
        except OSError:
            pass
        g = Garmin(email=email, password=password, prompt_mfa=prompt_mfa)
        g.login(tokenstore=str(tokens_dir))
        try:
            return g.get_full_name()
        except Exception:  # noqa: BLE001 - name is cosmetic
            return None

    # -- internals --
    def _save_raw(self, day: str, endpoint: str, payload: Any) -> None:
        if not self.raw_dir:
            return
        p = self.raw_dir / "garmin" / day
        p.mkdir(parents=True, exist_ok=True)
        (p / f"{endpoint}.json").write_text(json.dumps(payload, indent=1, default=str))

    def _call(self, day: str, endpoint: str, fn: Callable[..., Any], *args: Any) -> Any:
        try:
            from garminconnect import GarminConnectAuthenticationError, GarminConnectTooManyRequestsError
        except ImportError:  # pragma: no cover
            GarminConnectTooManyRequestsError = GarminConnectAuthenticationError = ()  # type: ignore[assignment]
        try:
            payload = fn(*args)
        except GarminConnectTooManyRequestsError as exc:  # type: ignore[misc]
            raise RateLimited(f"Garmin rate-limited us on {endpoint} for {day}: {exc}") from exc
        except GarminConnectAuthenticationError as exc:  # type: ignore[misc]
            raise RuntimeError(f"Garmin session is no longer valid ({exc}). Run `hl login garmin` again.") from exc
        except Exception as exc:  # noqa: BLE001 - one endpoint failing must not kill the day
            log.warning("[garmin] %s %s failed: %r", day, endpoint, exc)
            self._save_raw(day, f"{endpoint}.error", {"error": repr(exc)})
            return None
        self._save_raw(day, endpoint, payload)
        self._sleep(random.uniform(*self.pause))
        return payload

    # -- the sync --
    def sync(self, conn: sqlite3.Connection, start: date, end: date) -> int:
        synced_at = db.now_iso()
        rows = 0
        c = self.client

        # range endpoints first: activities and weight in one call each
        acts = self._call(end.isoformat(), "activities", c.get_activities_by_date, start.strftime(DATE_FMT), end.strftime(DATE_FMT))
        for a in acts or []:
            row = normalize_activity(a, synced_at)
            if row:
                db.upsert(conn, "activity", row, ["id"])
                rows += 1
        bc = self._call(end.isoformat(), "body_composition", c.get_body_composition, start.strftime(DATE_FMT), end.strftime(DATE_FMT))
        for row in normalize_body_composition(bc, synced_at):
            db.upsert(conn, "body_composition", row, ["ts_utc", "source"])
            rows += 1
        conn.commit()

        d = start
        total = (end - start).days + 1
        while d <= end:
            day = d.strftime(DATE_FMT)
            log.info("[garmin] %s (%d/%d)", day, (d - start).days + 1, total)
            summary = self._call(day, "user_summary", c.get_user_summary, day)
            if summary:
                db.upsert(conn, "daily_summary", normalize_user_summary(summary, day, synced_at), ["date"])
                rows += 1
            sleep = self._call(day, "sleep", c.get_sleep_data, day)
            srow = normalize_sleep(sleep, day, synced_at) if sleep else None
            if srow:
                db.upsert(conn, "sleep", srow, ["date"])
                rows += 1
            hrv = self._call(day, "hrv", c.get_hrv_data, day)
            hrow = normalize_hrv(hrv, day, synced_at)
            if hrow:
                if srow is None:
                    hrow.setdefault("duration_min", None)
                db.upsert(conn, "sleep", hrow, ["date"])
            tr = self._call(day, "training_readiness", c.get_training_readiness, day)
            trow = normalize_training_readiness(tr, day, synced_at)
            if trow:
                db.upsert(conn, "daily_summary", trow, ["date"])
            ts = self._call(day, "training_status", c.get_training_status, day)
            tsrow = normalize_training_status(ts, day, synced_at)
            if tsrow:
                db.upsert(conn, "daily_summary", tsrow, ["date"])
            conn.commit()
            d += timedelta(days=1)
        return rows
