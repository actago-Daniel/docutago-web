"""Veröffentlichter Qualitago-Tagesstand als JSON-Datei.

Der nächtliche Lauf erzeugt den Tagesstand einmal und legt ihn als Datei ab
(später im DRACOON-Raum). Docutago liest ihn dann, statt selbst zu laden.
Die Datei enthält den Tagesstand im bekannten Snapshot-Format plus Datum,
Herkunft und das Beraterverzeichnis.
"""

from __future__ import annotations

import gzip
import json
import os
from dataclasses import dataclass, field
from datetime import date, datetime

from core.qm.snapshot_repository import snapshot_from_dict, snapshot_to_dict
from core.qm.zoho_reader import ActivePortfolioSnapshot

FILE_NAME = "qualitago_tagesstand.json.gz"
GZIP_MAGIC = b"\x1f\x8b"
FORMAT = "docutago.qualitago.tagesstand"
FORMAT_VERSION = 1

# Node-ID der Ablage für den nächtlichen Tagesstand in my.actago
# (https://my.actago.de/node/1589744). Getrennt von der Abhak-Datei.
SNAPSHOT_ROOM_ID: int | None = 1589744


def snapshot_room_id() -> int | None:
    """Raum für den Tagesstand; QUALITAGO_SNAPSHOT_ROOM_ID überschreibt (z. B. Testraum)."""
    configured = os.getenv("QUALITAGO_SNAPSHOT_ROOM_ID", "").strip()
    if configured.isdigit():
        return int(configured)
    return SNAPSHOT_ROOM_ID


@dataclass(frozen=True)
class PublishedSnapshot:
    snapshot: ActivePortfolioSnapshot
    business_date: date
    created_at: datetime
    created_by: str = ""
    advisor_names: dict[str, str] = field(default_factory=dict)
    advisor_roles: dict[str, str] = field(default_factory=dict)


def build_published_snapshot(published: PublishedSnapshot) -> dict:
    return {
        "format": FORMAT,
        "format_version": FORMAT_VERSION,
        "business_date": published.business_date.isoformat(),
        "created_at": published.created_at.isoformat(timespec="seconds"),
        "created_by": published.created_by,
        "advisor_names": dict(published.advisor_names),
        "advisor_roles": dict(published.advisor_roles),
        "snapshot": snapshot_to_dict(published.snapshot),
    }


def encode_published_snapshot(published: PublishedSnapshot) -> bytes:
    """Kompaktes UTF-8-JSON (die Datei wird übertragen, nicht von Hand gelesen)."""
    payload = build_published_snapshot(published)
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def compress_published_snapshot(published: PublishedSnapshot) -> bytes:
    """gzip-komprimiert für den Raum (34 MB JSON werden so zu wenigen MB)."""
    # mtime=0: gleicher Inhalt ergibt dieselben Bytes.
    return gzip.compress(encode_published_snapshot(published), compresslevel=6, mtime=0)


def decode_published_snapshot(data: bytes) -> PublishedSnapshot:
    """Liest und prüft die Datei (gzip oder reines JSON).

    Wirft ValueError bei fremdem oder kaputtem Inhalt.
    """
    raw = bytes(data)
    if raw[:2] == GZIP_MAGIC:
        try:
            raw = gzip.decompress(raw)
        except (OSError, EOFError) as exc:
            raise ValueError(f"Tagesstand-Datei ist beschädigt: {exc}") from exc
    try:
        payload = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"Tagesstand-Datei ist kein gültiges JSON: {exc}") from exc
    if not isinstance(payload, dict) or payload.get("format") != FORMAT:
        raise ValueError("Datei ist kein Qualitago-Tagesstand")
    version = int(payload.get("format_version") or 0)
    if version != FORMAT_VERSION:
        raise ValueError(f"Nicht unterstützte Tagesstand-Version: {version}")
    try:
        return PublishedSnapshot(
            snapshot=snapshot_from_dict(payload["snapshot"]),
            business_date=date.fromisoformat(payload["business_date"]),
            created_at=datetime.fromisoformat(payload["created_at"]),
            created_by=str(payload.get("created_by") or ""),
            advisor_names={str(k): str(v) for k, v in (payload.get("advisor_names") or {}).items()},
            advisor_roles={str(k): str(v) for k, v in (payload.get("advisor_roles") or {}).items()},
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(f"Tagesstand-Datei ist unvollständig: {exc}") from exc
