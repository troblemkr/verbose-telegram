from datetime import date

from health_ledger import db
from health_ledger.sources import garmin as G
from health_ledger.sources.base import RateLimited

SUMMARY = {
    "calendarDate": "2026-09-01", "totalSteps": 8421, "totalDistanceMeters": 6300.5, "activeKilocalories": 512,
    "totalKilocalories": 2410, "restingHeartRate": 51, "minHeartRate": 47, "maxHeartRate": 156,
    "averageStressLevel": 28, "maxStressLevel": 82, "bodyBatteryHighestValue": 88, "bodyBatteryLowestValue": 21,
    "moderateIntensityMinutes": 35, "vigorousIntensityMinutes": 12, "floorsAscended": 9.0, "averageSpo2": 96.0,
}
SLEEP = {
    "dailySleepDTO": {
        "calendarDate": "2026-09-01", "sleepTimeSeconds": 26400, "deepSleepSeconds": 5400, "lightSleepSeconds": 15000,
        "remSleepSeconds": 6000, "awakeSleepSeconds": 1200, "sleepStartTimestampGMT": 1788209400000,
        "sleepEndTimestampGMT": 1788237000000, "sleepScores": {"overall": {"value": 82, "qualifierKey": "GOOD"}},
        "averageRespirationValue": 14.2, "averageSpO2Value": 96.3, "avgOvernightHrv": 47.0,
    },
    "restingHeartRate": 50,
}
HRV = {"hrvSummary": {"calendarDate": "2026-09-01", "lastNightAvg": 47, "weeklyAvg": 49, "status": "BALANCED",
                       "baseline": {"lowUpper": 38, "balancedLow": 42, "balancedUpper": 56}}}
READINESS = [{"calendarDate": "2026-09-01", "score": 71, "level": "MODERATE"}]
STATUS = {"mostRecentVO2Max": {"generic": {"vo2MaxPreciseValue": 48.3}},
          "mostRecentTrainingStatus": {"latestTrainingStatusData": {"123": {"trainingStatusFeedbackPhrase": "PRODUCTIVE",
                                                                             "acuteTrainingLoadDTO": {"acwrPercent": 110, "dailyTrainingLoadAcute": 312}}}}}
ACTIVITIES = [{"activityId": 987, "activityName": "Morning Run", "activityType": {"typeKey": "running"},
               "startTimeGMT": "2026-09-01 05:31:00", "startTimeLocal": "2026-09-01 07:31:00", "duration": 2712.4,
               "distance": 8050.0, "averageHR": 149, "maxHR": 171, "calories": 610, "elevationGain": 44.0,
               "averageSpeed": 2.97, "activityTrainingLoad": 118.5, "aerobicTrainingEffect": 3.4, "anaerobicTrainingEffect": 0.8}]
BODY = {"dateWeightList": [{"samplePk": 1, "calendarDate": "2026-09-01", "timestampGMT": 1788246000000, "weight": 83250.0,
                            "bmi": 25.7, "bodyFat": 21.4, "bodyWater": 55.1, "boneMass": 3300.0, "muscleMass": 34900.0, "metabolicAge": 33}]}


class FakeClient:
    def __init__(self, rate_limit_on=None):
        self.calls = []
        self.rate_limit_on = rate_limit_on

    def _rec(self, name, *a):
        self.calls.append((name, a))
        if name == self.rate_limit_on:
            from garminconnect import GarminConnectTooManyRequestsError

            raise GarminConnectTooManyRequestsError("429")

    def get_activities_by_date(self, s, e):
        self._rec("activities", s, e)
        return ACTIVITIES

    def get_body_composition(self, s, e):
        self._rec("body", s, e)
        return BODY

    def get_user_summary(self, d):
        self._rec("summary", d)
        return dict(SUMMARY, calendarDate=d)

    def get_sleep_data(self, d):
        self._rec("sleep", d)
        s = {"dailySleepDTO": dict(SLEEP["dailySleepDTO"], calendarDate=d), "restingHeartRate": 50}
        return s

    def get_hrv_data(self, d):
        self._rec("hrv", d)
        return {"hrvSummary": dict(HRV["hrvSummary"], calendarDate=d)}

    def get_training_readiness(self, d):
        self._rec("readiness", d)
        return [dict(READINESS[0], calendarDate=d)]

    def get_training_status(self, d):
        self._rec("status", d)
        raise RuntimeError("endpoint flaked")  # one endpoint failing must not kill the day


def test_normalizers():
    s = G.normalize_user_summary(SUMMARY, "2026-09-01", "t")
    assert s["steps"] == 8421 and s["rhr"] == 51 and s["body_battery_high"] == 88 and s["floors"] == 9
    sl = G.normalize_sleep(SLEEP, "2026-09-01", "t")
    assert sl["duration_min"] == 440.0 and sl["deep_min"] == 90.0 and sl["score"] == 82 and sl["quality"] == "GOOD"
    assert sl["start_utc"] == "2026-08-31T20:50:00+00:00" and sl["end_utc"] == "2026-09-01T04:30:00+00:00"
    assert sl["hrv_nightly_avg"] == 47.0 and sl["rhr"] == 50
    assert G.normalize_sleep({"dailySleepDTO": {"sleepTimeSeconds": 0}}, "x", "t") is None
    h = G.normalize_hrv(HRV, "2026-09-01", "t")
    assert h["hrv_status"] == "BALANCED" and h["hrv_baseline_high"] == 56
    assert G.normalize_hrv({"hrvSummary": {}}, "x", "t") is None
    r = G.normalize_training_readiness(READINESS, "2026-09-01", "t")
    assert r["training_readiness"] == 71
    st = G.normalize_training_status(STATUS, "2026-09-01", "t")
    assert st["vo2max"] == 48.3 and st["training_status"] == "PRODUCTIVE" and st["acwr"] == 1.1 and st["acute_load"] == 312
    a = G.normalize_activity(ACTIVITIES[0], "t")
    assert a["id"] == "987" and a["date"] == "2026-09-01" and a["duration_min"] == 45.2 and a["type"] == "running"
    assert a["start_utc"] == "2026-09-01T05:31:00+00:00"
    b = G.normalize_body_composition(BODY, "t")
    assert b[0]["weight_kg"] == 83.25 and b[0]["muscle_kg"] == 34.9 and b[0]["fat_pct"] == 21.4


def test_sync_is_idempotent_and_survives_endpoint_errors(conn, tmp_path):
    client = FakeClient()
    src = G.GarminSource(client, raw_dir=tmp_path / "raw", sleep_fn=lambda s: None)
    n1 = src.sync(conn, date(2026, 9, 1), date(2026, 9, 3))
    n2 = src.sync(conn, date(2026, 9, 1), date(2026, 9, 3))
    assert n1 == n2 > 0
    assert conn.execute("SELECT COUNT(*) FROM daily_summary").fetchone()[0] == 3
    assert conn.execute("SELECT COUNT(*) FROM sleep").fetchone()[0] == 3
    assert conn.execute("SELECT COUNT(*) FROM activity").fetchone()[0] == 1
    assert conn.execute("SELECT COUNT(*) FROM body_composition").fetchone()[0] == 1
    row = conn.execute("SELECT training_readiness, steps FROM daily_summary WHERE date='2026-09-02'").fetchone()
    assert row["training_readiness"] == 71 and row["steps"] == 8421
    sl = conn.execute("SELECT hrv_status, score FROM sleep WHERE date='2026-09-02'").fetchone()
    assert sl["hrv_status"] == "BALANCED" and sl["score"] == 82
    # raw payloads and the error marker were kept
    assert (tmp_path / "raw" / "garmin" / "2026-09-02" / "sleep.json").exists()
    assert (tmp_path / "raw" / "garmin" / "2026-09-02" / "training_status.error.json").exists()
    v = conn.execute("SELECT hrv, sleep_score, steps, weight_kg FROM v_daily WHERE date='2026-09-01'").fetchone()
    assert v["hrv"] == 47.0 and v["sleep_score"] == 82 and v["steps"] == 8421 and v["weight_kg"] == 83.25


def test_rate_limit_stops_the_sync(conn):
    import pytest

    client = FakeClient(rate_limit_on="sleep")
    src = G.GarminSource(client, sleep_fn=lambda s: None)
    with pytest.raises(RateLimited):
        src.sync(conn, date(2026, 9, 1), date(2026, 9, 2))
    # the summary for day 1 was written before the 429, nothing corrupt
    assert conn.execute("SELECT COUNT(*) FROM daily_summary").fetchone()[0] == 1


def test_expired_session_fails_loudly(conn):
    import pytest

    class Expired(FakeClient):
        def get_activities_by_date(self, s, e):
            from garminconnect import GarminConnectAuthenticationError

            raise GarminConnectAuthenticationError("expired")

    src = G.GarminSource(Expired(), sleep_fn=lambda s: None)
    with pytest.raises(RuntimeError, match="hl login garmin"):
        src.sync(conn, date(2026, 9, 1), date(2026, 9, 1))
