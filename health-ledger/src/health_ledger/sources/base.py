"""The contract every source adapter follows."""

from __future__ import annotations

import sqlite3
from datetime import date
from typing import Protocol


class RateLimited(RuntimeError):
    """The vendor asked us to back off. Stop now, try again later."""


class Source(Protocol):
    name: str

    def sync(self, conn: sqlite3.Connection, start: date, end: date) -> int:
        """Pull data for [start, end] inclusive, upsert it, return rows written."""
        ...
