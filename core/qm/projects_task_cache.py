"""Persistenter Tagescache fuer Zoho-Projects-Aufgaben.

Der Cache verhindert, dass dasselbe Projects-Projekt innerhalb eines
Kalendertages mehrfach ueber die API gelesen wird. Erfolgreich geladene
Aufgaben werden lokal in SQLite gespeichert. Fehler und abgebrochene
Ladevorgaenge werden bewusst nicht gespeichert.
"""

from __future__ import annotations

import json
import os
import sqlite3
import zlib
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any, Iterable, Mapping


CACHE_SCHEMA_VERSION = 1


@dataclass(frozen=True)
class ProjectTaskCacheRecord:
    business_date: date
    project_id: str
    include_subtasks: bool
    created_at: datetime
    tasks: tuple[dict[str, Any], ...]


class ProjectsTaskCache:
    """SQLite-Cache fuer vollstaendig geladene Projects-Aufgaben."""

    def __init__(self, database_path: str | os.PathLike[str]) -> None:
        self.database_path = Path(database_path)
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    @classmethod
    def default(cls) -> "ProjectsTaskCache | MemoryProjectsTaskCache":
        try:
            return cls(default_projects_cache_directory() / "projects_tasks_cache.db")
        except (OSError, sqlite3.Error):
            # Eingeschränkte Laufzeitumgebungen ohne AppData-Schreibrecht
            # bleiben funktionsfähig; dort gilt der Cache nur pro Prozess.
            return MemoryProjectsTaskCache()

    def load(
        self,
        business_date: date,
        project_id: str,
        *,
        include_subtasks: bool,
    ) -> ProjectTaskCacheRecord | None:
        normalized_project_id = _normalize_project_id(project_id)
        connection = self._connect()
        try:
            row = connection.execute(
                """
                SELECT created_at, payload
                FROM project_task_snapshots
                WHERE schema_version = ?
                  AND business_date = ?
                  AND project_id = ?
                  AND include_subtasks = ?
                LIMIT 1
                """,
                (
                    CACHE_SCHEMA_VERSION,
                    business_date.isoformat(),
                    normalized_project_id,
                    1 if include_subtasks else 0,
                ),
            ).fetchone()
        finally:
            connection.close()
        if row is None:
            return None
        return ProjectTaskCacheRecord(
            business_date=business_date,
            project_id=normalized_project_id,
            include_subtasks=include_subtasks,
            created_at=datetime.fromisoformat(str(row[0])),
            tasks=_decode_tasks(row[1]),
        )

    def save(
        self,
        business_date: date,
        project_id: str,
        tasks: Iterable[Mapping[str, Any]],
        *,
        include_subtasks: bool,
        keep_days: int = 14,
    ) -> ProjectTaskCacheRecord:
        normalized_project_id = _normalize_project_id(project_id)
        normalized_tasks = tuple(dict(task) for task in tasks)
        created_at = datetime.now().astimezone()
        payload = _encode_tasks(normalized_tasks)

        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute(
                """
                INSERT INTO project_task_snapshots (
                    schema_version, business_date, project_id,
                    include_subtasks, created_at, payload
                ) VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(
                    schema_version, business_date, project_id, include_subtasks
                ) DO UPDATE SET
                    created_at = excluded.created_at,
                    payload = excluded.payload
                """,
                (
                    CACHE_SCHEMA_VERSION,
                    business_date.isoformat(),
                    normalized_project_id,
                    1 if include_subtasks else 0,
                    created_at.isoformat(),
                    payload,
                ),
            )
            if keep_days > 0:
                connection.execute(
                    """
                    DELETE FROM project_task_snapshots
                    WHERE rowid NOT IN (
                        SELECT rowid
                        FROM project_task_snapshots
                        ORDER BY business_date DESC, created_at DESC
                        LIMIT ?
                    )
                    """,
                    (max(1, keep_days) * 5000,),
                )
            connection.commit()
        finally:
            connection.close()

        return ProjectTaskCacheRecord(
            business_date=business_date,
            project_id=normalized_project_id,
            include_subtasks=include_subtasks,
            created_at=created_at,
            tasks=normalized_tasks,
        )

    def _initialize(self) -> None:
        connection = self._connect()
        try:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS project_task_snapshots (
                    schema_version INTEGER NOT NULL,
                    business_date TEXT NOT NULL,
                    project_id TEXT NOT NULL,
                    include_subtasks INTEGER NOT NULL,
                    created_at TEXT NOT NULL,
                    payload BLOB NOT NULL,
                    PRIMARY KEY (
                        schema_version, business_date,
                        project_id, include_subtasks
                    )
                )
                """
            )
            connection.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_project_task_snapshots_date
                ON project_task_snapshots (business_date)
                """
            )
            connection.commit()
        finally:
            connection.close()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.database_path, timeout=30)
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("PRAGMA synchronous=FULL")
        return connection


class MemoryProjectsTaskCache:
    """Nicht persistenter Fallback für Projects-Aufgaben."""

    def __init__(self) -> None:
        self._records: dict[tuple[date, str, bool], ProjectTaskCacheRecord] = {}

    def load(
        self,
        business_date: date,
        project_id: str,
        *,
        include_subtasks: bool,
    ) -> ProjectTaskCacheRecord | None:
        return self._records.get(
            (business_date, _normalize_project_id(project_id), include_subtasks)
        )

    def save(
        self,
        business_date: date,
        project_id: str,
        tasks: Iterable[Mapping[str, Any]],
        *,
        include_subtasks: bool,
        keep_days: int = 14,
    ) -> ProjectTaskCacheRecord:
        normalized_project_id = _normalize_project_id(project_id)
        record = ProjectTaskCacheRecord(
            business_date=business_date,
            project_id=normalized_project_id,
            include_subtasks=include_subtasks,
            created_at=datetime.now().astimezone(),
            tasks=tuple(dict(task) for task in tasks),
        )
        self._records[(business_date, normalized_project_id, include_subtasks)] = record
        return record


def default_projects_cache_directory() -> Path:
    configured = os.getenv("QUALITAGO_PROJECTS_CACHE_DIR", "").strip()
    if configured:
        return Path(configured).expanduser().resolve()

    shared_cache = os.getenv("QUALITAGO_CACHE_DIR", "").strip()
    if shared_cache:
        return Path(shared_cache).expanduser().resolve()

    local_app_data = os.getenv("LOCALAPPDATA", "").strip()
    if local_app_data:
        return Path(local_app_data) / "actago" / "Qualitago"

    return Path.home() / ".local" / "share" / "actago" / "Qualitago"


def _normalize_project_id(project_id: str) -> str:
    normalized = str(project_id or "").strip()
    if not normalized.isdigit():
        raise ValueError("Die Zoho-Projects-Projekt-ID muss rein numerisch sein.")
    return normalized


def _encode_tasks(tasks: tuple[dict[str, Any], ...]) -> bytes:
    raw = json.dumps(tasks, ensure_ascii=False, separators=(",", ":"), default=str)
    return zlib.compress(raw.encode("utf-8"), level=6)


def _decode_tasks(payload: bytes) -> tuple[dict[str, Any], ...]:
    raw = zlib.decompress(payload).decode("utf-8")
    data = json.loads(raw)
    if not isinstance(data, list):
        raise ValueError("Ungueltiger Projects-Aufgaben-Cache.")
    return tuple(dict(item) for item in data if isinstance(item, dict))
