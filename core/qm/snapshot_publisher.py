"""Veröffentlichten Tagesstand in den Qualitago-Raum (DRACOON) legen.

Die Datei wird jede Nacht ersetzt. Nach dem Hochladen wird sie wieder
heruntergeladen und gelesen; erst dann gilt der Upload als erfolgreich.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from core.qm.published_snapshot import (
    FILE_NAME,
    PublishedSnapshot,
    compress_published_snapshot,
    decode_published_snapshot,
)

LOGGER = logging.getLogger(__name__)


class PublishVerificationError(RuntimeError):
    """Die Datei im Raum entspricht nicht dem hochgeladenen Stand."""


@dataclass(frozen=True)
class PublishResult:
    room_id: int
    node_id: int
    file_name: str
    size: int


def _same_snapshot(stored: PublishedSnapshot, expected: PublishedSnapshot) -> bool:
    return (
        stored.business_date == expected.business_date
        and stored.created_at.replace(microsecond=0) == expected.created_at.replace(microsecond=0)
        and len(stored.snapshot.results) == len(expected.snapshot.results)
        and len(stored.snapshot.projects) == len(expected.snapshot.projects)
    )


def publish_snapshot(
    client,
    room_id: int,
    published: PublishedSnapshot,
    *,
    file_name: str = FILE_NAME,
) -> PublishResult:
    """Lädt den Stand komprimiert hoch (ersetzt die alte Datei) und prüft ihn."""
    data = compress_published_snapshot(published)
    node = client.upload_file(room_id, file_name, data, overwrite=True) or {}
    node_id = node.get("id")
    if not node_id:
        node_id = (client.find_child(room_id, file_name) or {}).get("id")
    if not node_id:
        raise PublishVerificationError(f"{file_name} ist nach dem Hochladen nicht im Raum {room_id} zu finden")

    stored = decode_published_snapshot(client.download_file(int(node_id)))
    if not _same_snapshot(stored, published):
        raise PublishVerificationError(
            f"{file_name} im Raum enthält einen anderen Stand "
            f"({stored.business_date:%d.%m.%Y}, {len(stored.snapshot.results)} Ergebnisse)"
        )
    LOGGER.info("Tagesstand in Raum %s abgelegt: %s (Node %s, %.1f MB)",
                room_id, file_name, node_id, len(data) / 1024 / 1024)
    return PublishResult(room_id=int(room_id), node_id=int(node_id), file_name=file_name, size=len(data))
