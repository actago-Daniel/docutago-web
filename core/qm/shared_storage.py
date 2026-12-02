"""Gemeinsame Ablage für Qualitago in my.actago (DRACOON), #36346 Punkt 2.

Solange keine Raum-ID eingetragen ist, arbeitet Qualitago wie bisher mit der
lokalen Abhak-Datei. Für Tests kann die Umgebungsvariable ``QUALITAGO_ROOM_ID``
auf einen Test-Raum zeigen.
"""

from __future__ import annotations

import os

DRACOON_BASE_URL = "https://my.actago.de"

# Node-ID der Ablage für die gemeinsame Abhak-Datei in my.actago
# (https://my.actago.de/node/1589753), angelegt von der Systemintegration.
QUALITAGO_ROOM_ID: int | None = 1589753


def shared_room_id() -> int | None:
    """Raum-ID für die gemeinsame Abhak-Datei; None = lokale Datei verwenden."""
    configured = os.getenv("QUALITAGO_ROOM_ID", "").strip()
    if configured.isdigit():
        return int(configured)
    return QUALITAGO_ROOM_ID
