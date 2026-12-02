"""Lokaler SQLite-Speicher fuer taegliche Qualitago-Portfolio-Snapshots.

Der Speicher ersetzt einen vorhandenen Snapshot erst, nachdem der komplette
CRM-Lauf erfolgreich im Arbeitsspeicher aufgebaut wurde. Scheitert der
Download, bleibt der letzte erfolgreiche Datenstand unveraendert erhalten.
"""

from __future__ import annotations

import json
import os
import sqlite3
import zlib
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any, Iterator

from core.qm.criteria import ContactCheckResult, RelevantSalesProject, TrafficLight
from core.qm.zoho_reader import (
    ActivePortfolioProject,
    ActivePortfolioSnapshot,
    ProjectContactEvaluation,
)


# Neue Prüfkriterien verändern die gespeicherten Auswertungsergebnisse.
# Eine neue Version erzwingt deshalb einen frischen Tageslauf statt einen
# Snapshot zu verwenden, der noch ohne diese Kriterien erstellt wurde.
SCHEMA_VERSION = 75


@dataclass(frozen=True)
class SnapshotRecord:
    business_date: date
    source: str
    created_at: datetime
    snapshot: ActivePortfolioSnapshot


class SnapshotRepository:
    """Speichert erfolgreiche Tagesstaende und Sync-Fehler in SQLite."""

    def __init__(
        self,
        database_path: str | os.PathLike[str],
        *,
        read_only: bool = False,
    ) -> None:
        self.database_path = Path(database_path)
        self.read_only = read_only
        self.shared_cache = bool(os.getenv("QUALITAGO_CACHE_DIR", "").strip())
        if not self.read_only:
            self.database_path.parent.mkdir(parents=True, exist_ok=True)
            self._initialize()

    @classmethod
    def default(cls) -> "SnapshotRepository":
        read_only = os.getenv("QUALITAGO_CACHE_READ_ONLY", "").strip().casefold()
        return cls(
            default_cache_directory() / "qualitago_cache.db",
            read_only=read_only in {"1", "true", "yes", "on"},
        )

    def has_successful_snapshot(self, business_date: date) -> bool:
        return self.load_for_date(business_date) is not None

    def load_for_date(self, business_date: date) -> SnapshotRecord | None:
        return self._load_one(
            """
            SELECT business_date, source, finished_at, payload
            FROM sync_runs
            WHERE schema_version = ? AND status = 'SUCCESS' AND business_date = ? AND payload IS NOT NULL
            ORDER BY id DESC
            LIMIT 1
            """,
            (SCHEMA_VERSION, business_date.isoformat()),
        )

    def load_latest(self) -> SnapshotRecord | None:
        return self._load_one(
            """
            SELECT business_date, source, finished_at, payload
            FROM sync_runs
            WHERE schema_version = ? AND status = 'SUCCESS' AND payload IS NOT NULL
            ORDER BY business_date DESC, id DESC
            LIMIT 1
            """,
            (SCHEMA_VERSION,),
        )

    def save_success(
        self,
        business_date: date,
        snapshot: ActivePortfolioSnapshot,
        *,
        source: str = "LIVE",
        keep_days: int = 14,
    ) -> SnapshotRecord:
        self._require_write_access()
        now = datetime.now().astimezone()
        payload = encode_snapshot(snapshot)
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute(
                """
                INSERT INTO sync_runs (
                    schema_version, business_date, started_at, finished_at,
                    status, source, project_count, result_count,
                    account_count, error_message, payload
                ) VALUES (?, ?, ?, ?, 'SUCCESS', ?, ?, ?, ?, NULL, ?)
                """,
                (
                    SCHEMA_VERSION,
                    business_date.isoformat(),
                    now.isoformat(),
                    now.isoformat(),
                    source,
                    len(snapshot.projects),
                    len(snapshot.results),
                    snapshot.loaded_account_count,
                    payload,
                ),
            )
            if keep_days > 0:
                connection.execute(
                    """
                    DELETE FROM sync_runs
                    WHERE status = 'SUCCESS'
                      AND id NOT IN (
                          SELECT id FROM sync_runs
                          WHERE status = 'SUCCESS'
                          ORDER BY business_date DESC, id DESC
                          LIMIT ?
                      )
                    """,
                    (keep_days,),
                )
            connection.commit()
        return SnapshotRecord(
            business_date=business_date,
            source=source,
            created_at=now,
            snapshot=snapshot,
        )

    def record_failure(
        self,
        business_date: date,
        error_message: str,
        *,
        source: str = "LIVE",
    ) -> None:
        self._require_write_access()
        now = datetime.now().astimezone()
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO sync_runs (
                    schema_version, business_date, started_at, finished_at,
                    status, source, project_count, result_count,
                    account_count, error_message, payload
                ) VALUES (?, ?, ?, ?, 'FAILED', ?, 0, 0, 0, ?, NULL)
                """,
                (
                    SCHEMA_VERSION,
                    business_date.isoformat(),
                    now.isoformat(),
                    now.isoformat(),
                    source,
                    str(error_message or "Unbekannter Fehler")[:4000],
                ),
            )
            connection.commit()

    def _load_one(self, query: str, parameters: tuple[Any, ...]) -> SnapshotRecord | None:
        with self._connect() as connection:
            row = connection.execute(query, parameters).fetchone()
        if row is None:
            return None
        return SnapshotRecord(
            business_date=date.fromisoformat(row[0]),
            source=str(row[1] or "CACHE"),
            created_at=datetime.fromisoformat(row[2]),
            snapshot=decode_snapshot(row[3]),
        )

    def _initialize(self) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS sync_runs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    schema_version INTEGER NOT NULL,
                    business_date TEXT NOT NULL,
                    started_at TEXT NOT NULL,
                    finished_at TEXT NOT NULL,
                    status TEXT NOT NULL,
                    source TEXT NOT NULL,
                    project_count INTEGER NOT NULL DEFAULT 0,
                    result_count INTEGER NOT NULL DEFAULT 0,
                    account_count INTEGER NOT NULL DEFAULT 0,
                    error_message TEXT,
                    payload BLOB
                )
                """
            )
            connection.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_sync_runs_date_status
                ON sync_runs (business_date, status)
                """
            )
            connection.commit()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        """Oeffnet eine SQLite-Verbindung und schliesst sie garantiert wieder.

        Der normale sqlite3-Connection-Kontextmanager fuehrt nur Commit bzw.
        Rollback aus. Er schliesst die Verbindung nicht. Unter Windows blieb
        die temporaere cache.db deshalb gesperrt und konnte von den Tests
        nicht geloescht werden.
        """
        if self.read_only:
            database_uri = f"{self.database_path.resolve().as_uri()}?mode=ro"
            connection = sqlite3.connect(database_uri, uri=True, timeout=30)
        else:
            connection = sqlite3.connect(self.database_path, timeout=30)
        try:
            if not self.read_only:
                # Netzwerkfreigaben arbeiten mit dem klassischen SQLite-Journal
                # zuverlässiger als mit WAL-Neben-Dateien.
                connection.execute(
                    "PRAGMA journal_mode=DELETE" if self.shared_cache else "PRAGMA journal_mode=WAL"
                )
                connection.execute("PRAGMA synchronous=FULL")
            yield connection
        finally:
            connection.close()

    def _require_write_access(self) -> None:
        if self.read_only:
            raise PermissionError("Der gemeinsame Qualitago-Speicher ist nur lesbar.")


def default_cache_directory() -> Path:
    configured = os.getenv("QUALITAGO_CACHE_DIR", "").strip()
    if configured:
        return Path(configured).expanduser().resolve()

    local_app_data = os.getenv("LOCALAPPDATA", "").strip()
    if local_app_data:
        return Path(local_app_data) / "actago" / "Qualitago"

    return Path.home() / ".local" / "share" / "actago" / "Qualitago"


def encode_snapshot(snapshot: ActivePortfolioSnapshot) -> bytes:
    raw = json.dumps(snapshot_to_dict(snapshot), ensure_ascii=False, separators=(",", ":"))
    return zlib.compress(raw.encode("utf-8"), level=6)


def decode_snapshot(payload: bytes) -> ActivePortfolioSnapshot:
    raw = zlib.decompress(payload).decode("utf-8")
    return snapshot_from_dict(json.loads(raw))


def snapshot_to_dict(snapshot: ActivePortfolioSnapshot) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "source_deal_count": snapshot.source_deal_count,
        "loaded_account_count": snapshot.loaded_account_count,
        "skipped_deal_count": snapshot.skipped_deal_count,
        "cancelled": snapshot.cancelled,
        "loaded_at": snapshot.loaded_at.isoformat(),
        "advisor_assignments": [
            [name, int(ds_count), int(is_count)]
            for name, ds_count, is_count in snapshot.advisor_assignments
        ],
        "advisor_assignments_source": snapshot.advisor_assignments_source,
        "area_lead_assignments": [
            [name, int(ds_count), int(is_count)]
            for name, ds_count, is_count in snapshot.area_lead_assignments
        ],
        "area_leads_by_account": [
            [str(account_id), str(name)]
            for account_id, name in snapshot.area_leads_by_account
        ],
        "area_lead_field": snapshot.area_lead_field,
        "projects": [_portfolio_project_to_dict(item) for item in snapshot.projects],
        "results": [_evaluation_to_dict(item) for item in snapshot.results],
    }


def snapshot_from_dict(data: dict[str, Any]) -> ActivePortfolioSnapshot:
    version = int(data.get("schema_version", 0))
    if version != SCHEMA_VERSION:
        raise ValueError(f"Nicht unterstuetzte Snapshot-Version: {version}")
    return ActivePortfolioSnapshot(
        projects=tuple(_portfolio_project_from_dict(item) for item in data.get("projects", ())),
        results=tuple(_evaluation_from_dict(item) for item in data.get("results", ())),
        source_deal_count=int(data.get("source_deal_count", 0)),
        loaded_account_count=int(data.get("loaded_account_count", 0)),
        skipped_deal_count=int(data.get("skipped_deal_count", 0)),
        cancelled=bool(data.get("cancelled", False)),
        loaded_at=datetime.fromisoformat(data["loaded_at"]),
        advisor_assignments=tuple(
            (str(item[0]), int(item[1]), int(item[2]))
            for item in data.get("advisor_assignments", ())
            if isinstance(item, (list, tuple)) and len(item) == 3
        ),
        advisor_assignments_source=str(data.get("advisor_assignments_source") or ""),
        area_lead_assignments=tuple(
            (str(item[0]), int(item[1]), int(item[2]))
            for item in data.get("area_lead_assignments", ())
            if isinstance(item, (list, tuple)) and len(item) == 3
        ),
        area_leads_by_account=tuple(
            (str(item[0]), str(item[1]))
            for item in data.get("area_leads_by_account", ())
            if isinstance(item, (list, tuple)) and len(item) == 2
        ),
        area_lead_field=str(data.get("area_lead_field") or ""),
    )


def _portfolio_project_to_dict(item: ActivePortfolioProject) -> dict[str, Any]:
    return {
        "account_id": item.account_id,
        "account_name": item.account_name,
        "advisor_name": item.advisor_name,
        "project": _project_to_dict(item.project),
        "evaluations": [_evaluation_to_dict(value) for value in item.evaluations],
        "overall_traffic_light": (
            item.overall_traffic_light.value if item.overall_traffic_light is not None else None
        ),
    }


def _portfolio_project_from_dict(data: dict[str, Any]) -> ActivePortfolioProject:
    light = data.get("overall_traffic_light")
    return ActivePortfolioProject(
        account_id=str(data.get("account_id", "")),
        account_name=str(data.get("account_name", "")),
        advisor_name=_optional_text(data.get("advisor_name")),
        project=_project_from_dict(data["project"]),
        evaluations=tuple(_evaluation_from_dict(item) for item in data.get("evaluations", ())),
        overall_traffic_light=TrafficLight(light) if light else None,
    )


def _evaluation_to_dict(item: ProjectContactEvaluation) -> dict[str, Any]:
    return {
        "account_id": item.account_id,
        "account_name": item.account_name,
        "advisor_name": item.advisor_name,
        "project": _project_to_dict(item.project),
        "check": _check_to_dict(item.check),
        "notes": list(item.notes),
        "criterion_id": item.criterion_id,
        "criterion_name": item.criterion_name,
    }


def _evaluation_from_dict(data: dict[str, Any]) -> ProjectContactEvaluation:
    return ProjectContactEvaluation(
        account_id=str(data.get("account_id", "")),
        account_name=str(data.get("account_name", "")),
        advisor_name=_optional_text(data.get("advisor_name")),
        project=_project_from_dict(data["project"]),
        check=_check_from_dict(data["check"]),
        notes=tuple(str(value) for value in data.get("notes", ())),
        criterion_id=str(data.get("criterion_id", "")),
        criterion_name=str(data.get("criterion_name", "")),
    )


def _project_to_dict(item: RelevantSalesProject) -> dict[str, Any]:
    return {
        "id": item.id,
        "name": item.name,
        "product": item.product,
        "stage": item.stage,
        "closing_date": _date_to_text(item.closing_date),
        "notes": list(item.notes),
        "cancelled_at": _date_to_text(item.cancelled_at),
        "contract_end": _date_to_text(item.contract_end),
        "effective_end_date": _date_to_text(item.effective_end_date),
        "warning_status": item.warning_status,
        "projects_project_id": item.projects_project_id,
    }


def _project_from_dict(data: dict[str, Any]) -> RelevantSalesProject:
    return RelevantSalesProject(
        id=str(data.get("id", "")),
        name=str(data.get("name", "")),
        product=str(data.get("product", "")),
        stage=str(data.get("stage", "")),
        closing_date=_date_from_text(data.get("closing_date")),
        notes=tuple(str(value) for value in data.get("notes", ())),
        cancelled_at=_date_from_text(data.get("cancelled_at")),
        contract_end=_date_from_text(data.get("contract_end")),
        effective_end_date=_date_from_text(data.get("effective_end_date")),
        warning_status=_optional_text(data.get("warning_status")),
        projects_project_id=_optional_text(data.get("projects_project_id")),
    )


def _check_to_dict(item: ContactCheckResult) -> dict[str, Any]:
    return {
        "last_meeting_date": _date_to_text(item.last_meeting_date),
        "reference_date": _date_to_text(item.reference_date),
        "reference_source": item.reference_source,
        "workdays_since_contact": item.workdays_since_contact,
        "traffic_light": item.traffic_light.value if item.traffic_light is not None else None,
        "notes": list(item.notes),
        "measured_value": item.measured_value,
        "measured_unit": item.measured_unit,
    }


def _check_from_dict(data: dict[str, Any]) -> ContactCheckResult:
    light = data.get("traffic_light")
    workdays = data.get("workdays_since_contact")
    return ContactCheckResult(
        last_meeting_date=_date_from_text(data.get("last_meeting_date")),
        reference_date=_date_from_text(data.get("reference_date")),
        reference_source=_optional_text(data.get("reference_source")),
        workdays_since_contact=int(workdays) if workdays is not None else None,
        traffic_light=TrafficLight(light) if light else None,
        notes=tuple(str(value) for value in data.get("notes", ())),
        measured_value=(
            int(data["measured_value"]) if data.get("measured_value") is not None else None
        ),
        measured_unit=_optional_text(data.get("measured_unit")),
    )


def _date_to_text(value: date | None) -> str | None:
    return value.isoformat() if value is not None else None


def _date_from_text(value: Any) -> date | None:
    text = str(value or "").strip()
    return date.fromisoformat(text) if text else None


def _optional_text(value: Any) -> str | None:
    text = str(value or "").strip()
    return text or None
