"""Asking prices of listings seen across runs, and the median used price per model."""

import sqlite3
import statistics
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path

from src.core import config, constants


def db_path() -> Path:
    """One store for all sessions."""
    return config.get_cache_dir() / "olx_prices.db"


class PriceHistory:
    """SQLite store, one row per listing link. Raises sqlite3.Error / OSError if unusable."""

    def __init__(self, path: Path) -> None:
        self.path = path
        with self._connect() as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS listings (link TEXT PRIMARY KEY, model TEXT NOT NULL, "
                "storage_gb INTEGER, price INTEGER NOT NULL, seen_at TEXT NOT NULL)"
            )
            db.execute("CREATE INDEX IF NOT EXISTS by_model ON listings (model, seen_at)")

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self.path)
        try:
            with db:  # commit or roll back
                yield db
        finally:
            db.close()

    def record(
        self, entries: list[tuple[str, str, int | None, int, str]], excluded: list[str]
    ) -> None:
        """Upsert (link, model, storage_gb, price, seen_at); an older sighting never wins.

        `excluded` links (shop, new, brand mismatch) are removed so they stop counting.
        """
        with self._connect() as db:
            db.executemany("DELETE FROM listings WHERE link = ?", [(link,) for link in excluded])
            db.executemany(
                "INSERT INTO listings VALUES (?, ?, ?, ?, ?) ON CONFLICT(link) DO UPDATE SET "
                "model = excluded.model, storage_gb = excluded.storage_gb, "
                "price = excluded.price, seen_at = excluded.seen_at "
                "WHERE excluded.seen_at >= listings.seen_at",
                entries,
            )

    def median(self, model: str, storage_gb: int | None) -> tuple[int, int] | None:
        """(median price, sample size) over the window: storage variant first, else whole model."""
        since = (datetime.now() - timedelta(days=constants.MEDIAN_WINDOW_DAYS)).isoformat()
        with self._connect() as db:
            rows = db.execute(
                "SELECT storage_gb, price FROM listings WHERE model = ? AND seen_at >= ?",
                (model, since),
            ).fetchall()
        prices = [price for gb, price in rows if storage_gb is not None and gb == storage_gb]
        if len(prices) < constants.MEDIAN_MIN_SAMPLES:
            prices = [price for _, price in rows]
        if len(prices) < constants.MEDIAN_MIN_SAMPLES:
            return None
        return round(statistics.median(prices)), len(prices)
