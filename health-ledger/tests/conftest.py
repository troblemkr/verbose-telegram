import pytest

from health_ledger import db
from health_ledger.sources import demo


@pytest.fixture(autouse=True)
def isolated_home(tmp_path, monkeypatch):
    monkeypatch.setenv("HEALTH_LEDGER_HOME", str(tmp_path / "home"))
    yield tmp_path / "home"


@pytest.fixture
def conn():
    c = db.connect()
    yield c
    c.close()


@pytest.fixture
def demo_conn(conn):
    demo.load(conn, days=90, seed=7)
    return conn
