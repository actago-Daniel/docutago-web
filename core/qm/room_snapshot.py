"""Tagesstand aus dem Qualitago-Raum übernehmen (Nachtlauf Schritt 3).

Der Nachtlauf legt den fertigen Stand in my.actago ab. „Tagesdaten laden“
holt ihn von dort (wenige Sekunden), statt rund 20 Minuten selbst zu laden,
und speichert ihn als lokalen Tagesstand.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date
from typing import Callable

from core.qm.daily_snapshot_service import DailyPortfolioLoadResult
from core.qm.published_snapshot import FILE_NAME, PublishedSnapshot, decode_published_snapshot

LOGGER = logging.getLogger(__name__)

ROOM_SOURCE = "RAUM"


@dataclass(frozen=True)
class RoomLoadResult:
    load: DailyPortfolioLoadResult
    published: PublishedSnapshot


def fetch_published_snapshot(client, room_id: int, *, file_name: str = FILE_NAME) -> PublishedSnapshot | None:
    """Lädt die Tagesstand-Datei aus dem Raum; None, wenn es keine gibt."""
    node = client.find_child(room_id, file_name)
    if not node or not node.get("id"):
        return None
    return decode_published_snapshot(client.download_file(int(node["id"])))


def adopt_room_snapshot(
    repository,
    fetcher: Callable[[], PublishedSnapshot | None],
    *,
    business_date: date,
) -> RoomLoadResult | None:
    """Übernimmt den Stand aus dem Raum, wenn er nicht älter ist als der lokale.

    Fehler (keine Verbindung, kaputte Datei) führen zu None; Docutago lädt dann
    wie bisher. Ein Stand von gestern wird übernommen, aber als veraltet gemeldet.
    """
    try:
        published = fetcher()
    except Exception as exc:  # noqa: BLE001 - Raum ist nur ein schnellerer Weg
        LOGGER.warning("Tagesstand aus dem Qualitago-Raum nicht lesbar: %s", exc)
        return None
    if published is None:
        LOGGER.info("Im Qualitago-Raum liegt noch kein Tagesstand")
        return None
    if published.snapshot.source_deal_count <= 0:
        LOGGER.warning("Tagesstand im Qualitago-Raum ist leer und wird ignoriert")
        return None

    try:
        latest = repository.load_latest()
    except Exception:  # noqa: BLE001 - lokale Datenbank nicht lesbar: Raum trotzdem nutzen
        latest = None
    if latest is not None and latest.business_date > published.business_date:
        LOGGER.info(
            "Lokaler Tagesstand (%s) ist neuer als der im Raum (%s)",
            latest.business_date, published.business_date,
        )
        return None

    already_saved = (
        latest is not None
        and latest.business_date == published.business_date
        and latest.source == ROOM_SOURCE
    )
    if not already_saved and not getattr(repository, "read_only", False):
        try:
            repository.save_success(published.business_date, published.snapshot, source=ROOM_SOURCE)
        except Exception as exc:  # noqa: BLE001 - Anzeige geht auch ohne lokale Kopie
            LOGGER.warning("Tagesstand aus dem Raum konnte lokal nicht gespeichert werden: %s", exc)

    stale = published.business_date < business_date
    created = published.created_at.strftime("%d.%m.%Y, %H:%M")
    message = (
        f"Tagesstand aus dem nächtlichen Lauf geladen ({created}) · kein CRM-Abruf nötig"
        if not stale
        else f"Letzter Tagesstand aus dem Qualitago-Raum vom {published.business_date:%d.%m.%Y} geladen"
        " · der heutige Nachtlauf fehlt"
    )
    LOGGER.info("%s", message)
    return RoomLoadResult(
        load=DailyPortfolioLoadResult(
            snapshot=published.snapshot,
            business_date=published.business_date,
            source=ROOM_SOURCE,
            from_cache=True,
            stale=stale,
            message=message,
        ),
        published=published,
    )
