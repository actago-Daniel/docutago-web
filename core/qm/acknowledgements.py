"""Abgehakte Prüfpunkte (Feedback A3).

Ein Prüfpunkt ist die Kombination aus Verkaufsprojekt und Kriterium. Wird er
abgehakt, gilt die Auffälligkeit als fachlich erledigt: Sie zählt nicht mehr in
Gesamtampel, Handlungsbedarf und Beraterzahlen, bleibt aber in den
Ergebnislisten sichtbar (als „Abgehakt“), damit der Haken wieder entfernt
werden kann.

Die Haken liegen in einer JSON-Datei, die mehrere Nutzer gemeinsam verwenden
können (z. B. auf einem Netzlaufwerk). Jede Änderung liest die Datei neu ein,
wendet die Änderung an und schreibt atomar zurück, damit sich zwei Nutzer nicht
gegenseitig überschreiben.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable, Mapping

from core.qm.criteria import TrafficLight

ACKNOWLEDGED_SIGNAL = "Abgehakt"
FILE_VERSION = 1
SHARED_FILE_NAME = "qualitago_abgehakt.json"

AckKey = tuple[str, str]


@dataclass(frozen=True)
class Acknowledgement:
    project_id: str
    criterion_id: str
    acknowledged_by: str
    acknowledged_at: str  # ISO-8601
    comment: str = ""
    account_name: str = ""
    criterion_name: str = ""

    @property
    def key(self) -> AckKey:
        return (self.project_id, self.criterion_id)

    def to_dict(self) -> dict[str, Any]:
        return {
            "project_id": self.project_id,
            "criterion_id": self.criterion_id,
            "acknowledged_by": self.acknowledged_by,
            "acknowledged_at": self.acknowledged_at,
            "comment": self.comment,
            "account_name": self.account_name,
            "criterion_name": self.criterion_name,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "Acknowledgement | None":
        project_id = str(data.get("project_id") or "").strip()
        criterion_id = str(data.get("criterion_id") or "").strip()
        if not project_id or not criterion_id:
            return None
        return cls(
            project_id=project_id,
            criterion_id=criterion_id,
            acknowledged_by=str(data.get("acknowledged_by") or "").strip(),
            acknowledged_at=str(data.get("acknowledged_at") or "").strip(),
            comment=str(data.get("comment") or "").strip(),
            account_name=str(data.get("account_name") or "").strip(),
            criterion_name=str(data.get("criterion_name") or "").strip(),
        )

    def display_text(self) -> str:
        """Kurztext für Tabellenzellen: „Abgehakt · Name · 08.10.2026“."""
        parts = [ACKNOWLEDGED_SIGNAL]
        if self.acknowledged_by:
            parts.append(self.acknowledged_by)
        when = _format_timestamp(self.acknowledged_at)
        if when:
            parts.append(when)
        return " · ".join(parts)


def result_key(result: Any) -> AckKey:
    """Schlüssel eines Prüfergebnisses: (Verkaufsprojekt-ID, Kriteriums-ID).

    Fehlt die Deal-ID, wird Account + Produkt verwendet, damit auch Projekte
    ohne ID stabil wiedererkannt werden.
    """
    project = getattr(result, "project", None)
    project_id = str(getattr(project, "id", "") or "").strip()
    if not project_id:
        account_id = str(getattr(result, "account_id", "") or "").strip()
        product = str(getattr(project, "product", "") or "").strip()
        project_id = f"{account_id}|{product}"
    return project_id, str(getattr(result, "criterion_id", "") or "").strip()


class AcknowledgementStore:
    """Liest und schreibt die Abhak-Datei auf einem Laufwerk (lokal oder Netzlaufwerk)."""

    def __init__(self, path: str | os.PathLike[str]) -> None:
        self.path = Path(path)
        self.last_error: str | None = None

    @property
    def location(self) -> str:
        return str(self.path)

    @property
    def is_shared(self) -> bool:
        return False

    def load(self) -> dict[AckKey, Acknowledgement]:
        self.last_error = None
        if not self.path.exists():
            return {}
        try:
            with self.path.open("r", encoding="utf-8") as handle:
                data = json.load(handle)
        except (OSError, ValueError) as exc:
            self.last_error = f"{type(exc).__name__}: {exc}"
            return {}
        return items_from_data(data)

    def acknowledge(
        self,
        results: Iterable[Any],
        *,
        acknowledged_by: str,
        comment: str = "",
        now: datetime | None = None,
    ) -> dict[AckKey, Acknowledgement]:
        """Hakt die übergebenen Prüfergebnisse ab und liefert den neuen Gesamtstand."""
        additions = build_acknowledgements(results, acknowledged_by=acknowledged_by, comment=comment, now=now)
        return self._update(lambda items: {**items, **additions})

    def revoke(self, results: Iterable[Any]) -> dict[AckKey, Acknowledgement]:
        """Entfernt die Haken der übergebenen Prüfergebnisse."""
        keys = {result_key(result) for result in results}
        return self._update(
            lambda items: {key: item for key, item in items.items() if key not in keys}
        )

    def _update(self, change) -> dict[AckKey, Acknowledgement]:
        items = change(self.load())
        self._write(items)
        return items

    def _write(self, items: Mapping[AckKey, Acknowledgement]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_name(f"{self.path.name}.{os.getpid()}.tmp")
        temporary.write_bytes(encode_items(items))
        os.replace(temporary, self.path)


class DracoonAcknowledgementStore:
    """Gemeinsame Abhak-Datei in einem DRACOON-Raum (my.actago), #36346 Punkt 2.

    Alle Nutzer lesen und schreiben dieselbe Datei über die DRACOON-API mit ihrer
    eigenen Anmeldung; die Rechte im Raum entscheiden, wer schreiben darf.

    Jede Änderung lädt den neuesten Stand, wendet die Änderung an und lädt die
    Datei wieder hoch. Danach wird nachgelesen: Hat in der Zwischenzeit jemand
    anderes gespeichert und den eigenen Haken überschrieben, wird die Änderung
    auf dessen Stand erneut angewendet. So geht bei gleichzeitigem Abhaken
    nichts verloren. Ohne Verbindung wird nichts lokal gespeichert, damit keine
    zweite, abweichende Datei entsteht.
    """

    WRITE_ATTEMPTS = 3

    def __init__(self, client_factory, room_id: int, file_name: str = SHARED_FILE_NAME) -> None:
        self.client_factory = client_factory
        self.room_id = int(room_id)
        self.file_name = file_name
        self.last_error: str | None = None
        self.last_loaded_at: datetime | None = None

    @property
    def location(self) -> str:
        return f"my.actago, Raum {self.room_id}, Datei {self.file_name}"

    @property
    def is_shared(self) -> bool:
        return True

    def load(self) -> dict[AckKey, Acknowledgement]:
        self.last_error = None
        try:
            items = self._download(self.client_factory())
        except Exception as exc:  # noqa: BLE001 - Anzeige statt Absturz
            self.last_error = _describe_error(exc)
            return {}
        self.last_loaded_at = datetime.now().astimezone()
        return items

    def acknowledge(
        self,
        results: Iterable[Any],
        *,
        acknowledged_by: str,
        comment: str = "",
        now: datetime | None = None,
    ) -> dict[AckKey, Acknowledgement]:
        """Hakt die übergebenen Prüfergebnisse ab und liefert den neuen Gesamtstand."""
        additions = build_acknowledgements(results, acknowledged_by=acknowledged_by, comment=comment, now=now)
        return self._update(lambda items: {**items, **additions})

    def revoke(self, results: Iterable[Any]) -> dict[AckKey, Acknowledgement]:
        """Entfernt die Haken der übergebenen Prüfergebnisse."""
        keys = {result_key(result) for result in results}
        return self._update(
            lambda items: {key: item for key, item in items.items() if key not in keys}
        )

    def import_items(self, local_items: Mapping[AckKey, Acknowledgement]) -> dict[AckKey, Acknowledgement]:
        """Übernimmt Haken (z. B. aus der bisherigen lokalen Datei), ohne vorhandene zu überschreiben."""
        local = dict(local_items)
        if not local:
            return self.load()
        return self._update(lambda items: {**local, **items})

    def _update(self, change) -> dict[AckKey, Acknowledgement]:
        """Ändern, hochladen und prüfen, ob die Änderung angekommen ist."""
        client = self.client_factory()
        for _attempt in range(self.WRITE_ATTEMPTS):
            items = change(self._download(client))
            client.upload_file(self.room_id, self.file_name, encode_items(items), overwrite=True)
            stored = self._download(client)
            # Die Änderungen sind wiederholbar (Haken setzen bzw. entfernen): Ändert
            # ein erneutes Anwenden nichts mehr, ist die eigene Änderung enthalten.
            if change(stored) == stored:
                self.last_error = None
                self.last_loaded_at = datetime.now().astimezone()
                return stored
        raise RuntimeError(
            "Die gemeinsame Abhak-Datei wurde gleichzeitig von jemand anderem geändert. "
            "Bitte erneut versuchen."
        )

    def _download(self, client) -> dict[AckKey, Acknowledgement]:
        node = client.find_child(self.room_id, self.file_name, "file")
        if node is None:
            return {}
        raw = client.download_file(int(node["id"]))
        if not raw:
            return {}
        return items_from_data(json.loads(raw.decode("utf-8")))


def build_acknowledgements(
    results: Iterable[Any],
    *,
    acknowledged_by: str,
    comment: str = "",
    now: datetime | None = None,
) -> dict[AckKey, Acknowledgement]:
    """Erzeugt die Haken für die übergebenen Prüfergebnisse."""
    timestamp = (now or datetime.now().astimezone()).isoformat(timespec="minutes")
    additions = {}
    for result in results:
        key = result_key(result)
        additions[key] = Acknowledgement(
            project_id=key[0],
            criterion_id=key[1],
            acknowledged_by=str(acknowledged_by or "").strip(),
            acknowledged_at=timestamp,
            comment=str(comment or "").strip(),
            account_name=str(getattr(result, "account_name", "") or ""),
            criterion_name=str(getattr(result, "criterion_name", "") or ""),
        )
    return additions


def items_from_data(data: Any) -> dict[AckKey, Acknowledgement]:
    """Liest die Haken aus dem JSON-Inhalt der Abhak-Datei."""
    items: dict[AckKey, Acknowledgement] = {}
    for raw in data.get("items", ()) if isinstance(data, dict) else ():
        if not isinstance(raw, Mapping):
            continue
        item = Acknowledgement.from_dict(raw)
        if item is not None:
            items[item.key] = item
    return items


def encode_items(items: Mapping[AckKey, Acknowledgement]) -> bytes:
    """JSON-Inhalt der Abhak-Datei (UTF-8)."""
    payload = {
        "version": FILE_VERSION,
        "updated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "items": [
            item.to_dict()
            for item in sorted(items.values(), key=lambda entry: (entry.account_name.casefold(), entry.criterion_id))
        ],
    }
    return json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")


def _describe_error(exc: Exception) -> str:
    status_code = getattr(getattr(exc, "response", None), "status_code", None)
    if status_code in (401, 403):
        return f"HTTP {status_code} (keine Berechtigung für den Qualitago-Raum)"
    if status_code == 404:
        return "HTTP 404 (Qualitago-Raum nicht gefunden)"
    text = str(exc).strip()
    return f"{type(exc).__name__}: {text}" if text else type(exc).__name__


def apply_acknowledgements(snapshot: Any, acknowledgements: Mapping[AckKey, Acknowledgement]) -> Any:
    """Markiert abgehakte Ergebnisse im Tagesstand und berechnet die Gesamtampeln neu.

    Liefert einen neuen Snapshot; der Original-Tagesstand bleibt unverändert,
    damit Änderungen an den Haken jederzeit erneut angewendet werden können.
    """
    if not acknowledgements:
        return snapshot

    def flagged(evaluation: Any) -> Any:
        item = acknowledgements.get(result_key(evaluation))
        if item is None:
            return evaluation
        return replace(
            evaluation,
            acknowledged=True,
            acknowledged_by=item.acknowledged_by,
            acknowledged_at=item.acknowledged_at,
            acknowledged_comment=item.comment,
        )

    projects = []
    for project in snapshot.projects:
        evaluations = tuple(flagged(evaluation) for evaluation in project.evaluations)
        projects.append(replace(
            project,
            evaluations=evaluations,
            overall_traffic_light=highest_traffic_light(
                evaluation for evaluation in evaluations if not evaluation.acknowledged
            ),
        ))
    results = tuple(flagged(result) for result in snapshot.results)
    return replace(snapshot, projects=tuple(projects), results=results)


def open_results(results: Iterable[Any]) -> tuple[Any, ...]:
    """Nur nicht abgehakte Ergebnisse (für Zählungen und Kennzahlen)."""
    return tuple(result for result in results if not getattr(result, "acknowledged", False))


def highest_traffic_light(evaluations: Iterable[Any]) -> TrafficLight | None:
    severity = {
        TrafficLight.GREEN: 1,
        TrafficLight.ORANGE: 2,
        TrafficLight.RED: 3,
        TrafficLight.ESCALATION: 4,
    }
    values = tuple(
        evaluation.check.traffic_light
        for evaluation in evaluations
        if evaluation.check.traffic_light is not None
    )
    if not values:
        return None
    return max(values, key=lambda value: severity[value])


def _format_timestamp(value: str) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    try:
        return datetime.fromisoformat(text).strftime("%d.%m.%Y %H:%M")
    except ValueError:
        return text
