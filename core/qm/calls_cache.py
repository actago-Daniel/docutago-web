"""Persistenter Tagescache fuer CRM-Calls je Account."""

from __future__ import annotations

import json
import sqlite3
import zlib
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any, Iterable, Iterator, Mapping

from core.qm.projects_task_cache import default_projects_cache_directory


CACHE_SCHEMA_VERSION = 1


@dataclass(frozen=True)
class CallsCacheRecord:
    business_date: date
    account_id: str
    created_at: datetime
    calls: tuple[dict[str, Any], ...]


class CallsCache:
    """SQLite-Tagescache fuer vollstaendig geladene CRM-Calls."""

    def __init__(self, database_path: str | Path) -> None:
        self.database_path = Path(database_path)
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    @classmethod
    def default(cls) -> "CallsCache | MemoryCallsCache":
        try:
            return cls(default_projects_cache_directory() / "crm_calls_cache.db")
        except (OSError, sqlite3.Error):
            # Eingeschränkte Laufzeitumgebungen ohne AppData-Schreibrecht
            # bleiben funktionsfähig; dort gilt der Cache nur pro Prozess.
            return MemoryCallsCache()

    def load(self, business_date: date, account_id: str) -> CallsCacheRecord | None:
        account_id = _account_id(account_id)
        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT created_at, payload FROM crm_call_snapshots
                WHERE schema_version = ? AND business_date = ? AND account_id = ?
                """,
                (CACHE_SCHEMA_VERSION, business_date.isoformat(), account_id),
            ).fetchone()
        if row is None:
            return None
        return CallsCacheRecord(
            business_date=business_date,
            account_id=account_id,
            created_at=datetime.fromisoformat(str(row[0])),
            calls=_decode_calls(row[1]),
        )

    def save(
        self,
        business_date: date,
        account_id: str,
        calls: Iterable[Mapping[str, Any]],
    ) -> CallsCacheRecord:
        account_id = _account_id(account_id)
        normalized_calls = tuple(dict(call) for call in calls)
        created_at = datetime.now().astimezone()
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO crm_call_snapshots (
                    schema_version, business_date, account_id, created_at, payload
                ) VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(schema_version, business_date, account_id) DO UPDATE SET
                    created_at = excluded.created_at, payload = excluded.payload
                """,
                (
                    CACHE_SCHEMA_VERSION, business_date.isoformat(), account_id,
                    created_at.isoformat(), _encode_calls(normalized_calls),
                ),
            )
        return CallsCacheRecord(business_date, account_id, created_at, normalized_calls)

    def _initialize(self) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS crm_call_snapshots (
                    schema_version INTEGER NOT NULL,
                    business_date TEXT NOT NULL,
                    account_id TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    payload BLOB NOT NULL,
                    PRIMARY KEY (schema_version, business_date, account_id)
                )
                """
            )

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        """Docutago Web: Verbindung wird garantiert geschlossen (wie in snapshot_repository).

        In der .exe gibt ``_connect`` die Verbindung direkt zurück; der sqlite3-
        Kontextmanager macht nur Commit/Rollback und schließt nicht. Im dauerhaft
        laufenden Worker blieben die Verbindungen sonst offen.
        """
        connection = sqlite3.connect(self.database_path, timeout=30)
        try:
            with connection:
                yield connection
        finally:
            connection.close()


class MemoryCallsCache:
    """Nicht persistenter Fallback, wenn kein lokaler Cache angelegt werden kann."""

    def __init__(self) -> None:
        self._records: dict[tuple[date, str], CallsCacheRecord] = {}

    def load(self, business_date: date, account_id: str) -> CallsCacheRecord | None:
        return self._records.get((business_date, _account_id(account_id)))

    def save(
        self,
        business_date: date,
        account_id: str,
        calls: Iterable[Mapping[str, Any]],
    ) -> CallsCacheRecord:
        account_id = _account_id(account_id)
        record = CallsCacheRecord(
            business_date, account_id, datetime.now().astimezone(),
            tuple(dict(call) for call in calls),
        )
        self._records[(business_date, account_id)] = record
        return record


def _account_id(value: str) -> str:
    normalized = str(value or "").strip()
    if not normalized.isdigit():
        raise ValueError("Die CRM-Account-ID muss rein numerisch sein.")
    return normalized


def _encode_calls(calls: tuple[dict[str, Any], ...]) -> bytes:
    raw = json.dumps(calls, ensure_ascii=False, separators=(",", ":"), default=str)
    return zlib.compress(raw.encode("utf-8"), level=6)


def _decode_calls(payload: bytes) -> tuple[dict[str, Any], ...]:
    data = json.loads(zlib.decompress(payload).decode("utf-8"))
    if not isinstance(data, list):
        raise ValueError("Ungültiger CRM-Calls-Cache.")
    return tuple(dict(item) for item in data if isinstance(item, dict))
