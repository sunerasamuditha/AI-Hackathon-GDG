"""Durable records (plan approvals, field reports): Firestore on Google Cloud, memory elsewhere.

Writes never block a request on failure: the in-memory copy is the source the app reads, and Firestore is
the durable log that survives restarts and redeploys.
"""

from __future__ import annotations

import logging
import threading
from typing import Any

from ellanga_api.config import Settings

log = logging.getLogger("ellanga.store")


class RecordStore:
    def __init__(self, settings: Settings) -> None:
        self.kind = "memory"
        self._db: Any = None
        if settings.store_backend == "firestore" and settings.google_cloud_project:
            try:
                from google.cloud import firestore

                self._db = firestore.Client(
                    project=settings.google_cloud_project, database=settings.firestore_db
                )
                self.kind = "firestore"
            except Exception as exc:  # pragma: no cover - depends on credentials
                log.warning("Firestore unavailable, keeping records in memory: %s", exc)

    def save(self, collection: str, record: dict[str, Any]) -> None:
        if self._db is None:
            return

        def _write() -> None:
            try:
                self._db.collection(collection).add(record)
            except Exception as exc:  # pragma: no cover - network
                log.warning("Firestore write to %s failed: %s", collection, exc)

        threading.Thread(target=_write, daemon=True).start()

    def recent(self, collection: str, limit: int = 100) -> list[dict[str, Any]]:
        """Most recent records (newest last), for reloading state after a restart."""
        if self._db is None:
            return []
        try:
            from google.cloud import firestore

            docs = (
                self._db.collection(collection)
                .order_by("at_utc", direction=firestore.Query.DESCENDING)
                .limit(limit)
                .stream()
            )
            return list(reversed([d.to_dict() for d in docs]))
        except Exception as exc:  # pragma: no cover - network
            log.warning("Firestore read of %s failed: %s", collection, exc)
            return []
