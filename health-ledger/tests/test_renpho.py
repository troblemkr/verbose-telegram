from datetime import date

from health_ledger.sources import renpho as R

RECORD = {
    "id": 5551, "timeStamp": 1788246300, "localCreatedAt": "2026-09-01 07:05:00", "bUserId": 42,
    "weight": 83.15, "bmi": 25.7, "bodyfat": 21.2, "water": 55.3, "muscle": 41.8, "bone": 3.9, "bmr": 1745,
    "visfat": 8.0, "subfat": 18.1, "protein": 17.6, "bodyage": 33, "sinew": 65.5, "fatFreeWeight": 65.5,
    "heartRate": 61, "scaleName": "ES-CS20M",
}


class FakeClient:
    def __init__(self, records):
        self.records = records
        self.calls = 0

    def get_all_measurements(self):
        self.calls += 1
        return self.records


def test_normalize_measurement():
    r = R.normalize_measurement(RECORD, "t")
    assert r["date"] == "2026-09-01" and r["ts_utc"] == "2026-09-01T07:05:00+00:00"
    assert r["weight_kg"] == 83.15 and r["fat_pct"] == 21.2 and r["muscle_kg"] == 34.76 and r["bone_kg"] == 3.24
    assert r["visceral_fat"] == 8.0 and r["metabolic_age"] == 33 and r["heart_rate"] == 61 and r["scale_user"] == "42"
    ms = dict(RECORD, timeStamp=1788246300000, localCreatedAt=None)
    assert R.normalize_measurement(ms, "t")["ts_utc"] == "2026-09-01T07:05:00+00:00"
    assert R.normalize_measurement(dict(RECORD, weight=0), "t") is None
    assert R.normalize_measurement({"weight": 80}, "t") is None
    zero = R.normalize_measurement(dict(RECORD, bodyfat=0), "t")
    assert zero["fat_pct"] is None  # Renpho's 0 means not measured


def test_sync_filters_by_start_and_is_idempotent(conn, tmp_path):
    old = dict(RECORD, id=1, timeStamp=1704096300, localCreatedAt="2024-01-01 07:05:00")
    client = FakeClient([RECORD, old])
    src = R.RenphoSource(client, raw_dir=tmp_path / "raw")
    n = src.sync(conn, date(2026, 8, 1), date(2026, 9, 2))
    assert n == 1
    src.sync(conn, date(2026, 8, 1), date(2026, 9, 2))
    assert conn.execute("SELECT COUNT(*) FROM body_composition").fetchone()[0] == 1
    assert client.calls == 2
    assert any(p.name.startswith("measurements_") for p in (tmp_path / "raw" / "renpho").iterdir())
    n_all = src.sync(conn, date(2000, 1, 1), date(2026, 9, 2))
    assert n_all == 2
