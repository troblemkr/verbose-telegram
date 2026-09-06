"""Where things live on disk, and the one place credentials are handled.

Everything is under one folder (default ~/.health-ledger, override with
HEALTH_LEDGER_HOME). Nothing here is ever committed to git.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

ENV_HOME = "HEALTH_LEDGER_HOME"


def home() -> Path:
    return Path(os.environ.get(ENV_HOME) or (Path.home() / ".health-ledger")).expanduser()


def db_path() -> Path:
    return home() / "health.db"


def garmin_tokens_dir() -> Path:
    return home() / "garmin_tokens"


def secrets_path() -> Path:
    return home() / "secrets.json"


def profile_path() -> Path:
    return home() / "profile.md"


def raw_dir() -> Path:
    return home() / "raw"


def ensure_home() -> Path:
    h = home()
    h.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(h, 0o700)
    except OSError:
        pass
    return h


def load_secrets() -> dict:
    p = secrets_path()
    if not p.exists():
        return {}
    try:
        return json.loads(p.read_text())
    except json.JSONDecodeError:
        return {}


def save_secrets(data: dict) -> None:
    ensure_home()
    p = secrets_path()
    p.write_text(json.dumps(data, indent=2))
    os.chmod(p, 0o600)


def get_secret(section: str) -> dict:
    return dict(load_secrets().get(section, {}))


def set_secret(section: str, values: dict) -> None:
    s = load_secrets()
    s[section] = values
    save_secrets(s)


def delete_secret(section: str) -> None:
    s = load_secrets()
    s.pop(section, None)
    save_secrets(s)


def ensure_profile() -> Path:
    ensure_home()
    p = profile_path()
    if not p.exists():
        p.write_text((Path(__file__).parent / "profile_template.md").read_text())
    return p
