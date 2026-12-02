"""Steuert LIVE-, CACHE- und FIXTURE-Betrieb fuer das Qualitago-Portfolio."""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import date
from enum import Enum
from typing import Callable

from core.qm.fixture_reader import FixturePortfolioReader
from core.qm.snapshot_repository import SnapshotRepository, default_cache_directory
from core.qm.sync_lock import FileSyncLock, SyncAlreadyRunning
from core.qm.zoho_reader import ActivePortfolioSnapshot


class DataMode(str, Enum):
    LIVE = "live"
    CACHE = "cache"
    FIXTURE = "fixture"

    @classmethod
    def from_environment(cls) -> "DataMode":
        value = os.getenv("QUALITAGO_DATA_MODE", cls.LIVE.value).strip().casefold()
        try:
            return cls(value)
        except ValueError as exc:
            raise ValueError(
                "QUALITAGO_DATA_MODE muss 'live', 'cache' oder 'fixture' sein."
            ) from exc


@dataclass(frozen=True)
class DailyPortfolioLoadResult:
    snapshot: ActivePortfolioSnapshot
    business_date: date
    source: str
    from_cache: bool
    stale: bool
    message: str


LiveLoader = Callable[..., ActivePortfolioSnapshot]


class DailySnapshotService:
    def __init__(
        self,
        repository: SnapshotRepository,
        live_loader: LiveLoader,
        *,
        fixture_reader: FixturePortfolioReader | None = None,
        mode: DataMode | None = None,
    ) -> None:
        self.repository = repository
        self.live_loader = live_loader
        self.fixture_reader = fixture_reader or FixturePortfolioReader.default()
        self.mode = (
            DataMode.CACHE
            if repository.read_only
            else mode or DataMode.from_environment()
        )

    @staticmethod
    def _is_usable_snapshot(snapshot: ActivePortfolioSnapshot) -> bool:
        """Leere Portfolio-Abfragen nicht als Tagesstand festschreiben."""
        return snapshot.source_deal_count > 0

    def get_daily_portfolio(
        self,
        *,
        business_date: date,
        force_refresh: bool = False,
        progress_cb=None,
        status_cb=None,
        cancel_flag=None,
    ) -> DailyPortfolioLoadResult:
        progress = progress_cb or (lambda _value: None)
        status = status_cb or (lambda _text: None)
        cancelled = cancel_flag or (lambda: False)

        if self.mode is DataMode.FIXTURE:
            status("Qualitago-Testdaten werden geladen ...")
            snapshot = self.fixture_reader.load()
            progress(100)
            return DailyPortfolioLoadResult(
                snapshot=snapshot,
                business_date=business_date,
                source="FIXTURE",
                from_cache=True,
                stale=False,
                message=(
                    f"Ausgelieferter Tagesstand vom {snapshot.loaded_at:%d.%m.%Y, %H:%M} geladen"
                    " · kein CRM-Zugriff · 'Tagesdaten neu laden' liest aus dem CRM"
                ),
            )

        if self.mode is DataMode.CACHE:
            record = self.repository.load_for_date(business_date) or self.repository.load_latest()
            if record is not None and not self._is_usable_snapshot(record.snapshot):
                record = None
            if record is None:
                raise RuntimeError(
                    "Kein lokaler Qualitago-Snapshot vorhanden. "
                    "Einmal im LIVE-Modus laden oder FIXTURE verwenden."
                )
            progress(100)
            stale = record.business_date != business_date
            return DailyPortfolioLoadResult(
                snapshot=record.snapshot,
                business_date=record.business_date,
                source="CACHE",
                from_cache=True,
                stale=stale,
                message=(
                    "Heutiger lokaler Tagesstand geladen"
                    if not stale
                    else f"Letzter lokaler Tagesstand vom {record.business_date:%d.%m.%Y} geladen"
                ),
            )

        if not force_refresh:
            todays_record = self.repository.load_for_date(business_date)
            if todays_record is not None and self._is_usable_snapshot(todays_record.snapshot):
                status("Heutiger Tagesstand ist bereits vorhanden ...")
                progress(100)
                return DailyPortfolioLoadResult(
                    snapshot=todays_record.snapshot,
                    business_date=todays_record.business_date,
                    source="CACHE",
                    from_cache=True,
                    stale=False,
                    message="Heutiger Tagesstand aus lokalem Cache geladen · kein CRM-Aufruf",
                )

        lock_path = default_cache_directory() / "portfolio_sync.lock"
        try:
            with FileSyncLock(lock_path):
                if not force_refresh:
                    todays_record = self.repository.load_for_date(business_date)
                    if todays_record is not None and self._is_usable_snapshot(todays_record.snapshot):
                        progress(100)
                        return DailyPortfolioLoadResult(
                            snapshot=todays_record.snapshot,
                            business_date=todays_record.business_date,
                            source="CACHE",
                            from_cache=True,
                            stale=False,
                            message="Heutiger Tagesstand wurde bereits von einem anderen Prozess geladen",
                        )

                status("CRM-Tagesdaten werden einmalig fuer heute geladen ...")
                try:
                    snapshot = self.live_loader(
                        today=business_date,
                        progress_cb=progress,
                        status_cb=status,
                        cancel_flag=cancelled,
                    )
                except Exception as exc:
                    self.repository.record_failure(business_date, str(exc), source="LIVE")
                    fallback = self.repository.load_latest()
                    if fallback is None:
                        raise
                    return DailyPortfolioLoadResult(
                        snapshot=fallback.snapshot,
                        business_date=fallback.business_date,
                        source="STALE_CACHE",
                        from_cache=True,
                        stale=True,
                        message=(
                            "CRM-Aktualisierung fehlgeschlagen · letzter erfolgreicher "
                            f"Tagesstand vom {fallback.business_date:%d.%m.%Y} wird verwendet"
                        ),
                    )

                if snapshot.cancelled or cancelled():
                    fallback = self.repository.load_latest()
                    if fallback is not None:
                        return DailyPortfolioLoadResult(
                            snapshot=fallback.snapshot,
                            business_date=fallback.business_date,
                            source="STALE_CACHE",
                            from_cache=True,
                            stale=fallback.business_date != business_date,
                            message="Aktualisierung abgebrochen · letzter erfolgreicher Tagesstand wird verwendet",
                        )
                    return DailyPortfolioLoadResult(
                        snapshot=snapshot,
                        business_date=business_date,
                        source="LIVE_CANCELLED",
                        from_cache=False,
                        stale=False,
                        message="CRM-Aktualisierung wurde abgebrochen und nicht gespeichert",
                    )

                if not self._is_usable_snapshot(snapshot):
                    raise RuntimeError(
                        "Keine DSB-/ISB-Verkaufsprojekte aus Zoho CRM erhalten. "
                        "Der Tagesstand wurde nicht gespeichert. Bitte CRM-Datenfreigabe "
                        "des Kontos prüfen, das den gemeinsamen Tagesstand aktualisiert."
                    )

                self.repository.save_success(business_date, snapshot, source="LIVE")
                progress(100)
                return DailyPortfolioLoadResult(
                    snapshot=snapshot,
                    business_date=business_date,
                    source="LIVE",
                    from_cache=False,
                    stale=False,
                    message="CRM-Tagesdaten erfolgreich geladen und lokal gespeichert",
                )
        except SyncAlreadyRunning:
            fallback = self.repository.load_for_date(business_date) or self.repository.load_latest()
            if fallback is None:
                raise
            return DailyPortfolioLoadResult(
                snapshot=fallback.snapshot,
                business_date=fallback.business_date,
                source="CACHE",
                from_cache=True,
                stale=fallback.business_date != business_date,
                message="Ein anderer Prozess aktualisiert bereits · vorhandener Snapshot wird angezeigt",
            )
