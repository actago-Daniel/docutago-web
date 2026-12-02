"""Schnittstellen (Ports) zwischen Fachlogik und Umgebung (Plan 5.2).

Die Fachlogik in ``core`` ruft nie Qt, Windows, Keyring oder die Web-Schicht direkt
auf, sondern nur diese Schnittstellen. Die Web-App liefert die passenden Adapter:

============  ==========================================  ===========================================
Port          Aufgabe                                     Adapter in der Web-App
============  ==========================================  ===========================================
TokenStore    Zoho-/DRACOON-Token des Nutzers holen       PostgreSQL, verschlüsselt (kommt in P3)
Progress      Schritt, Prozent, Meldung melden            Job-Meta in redis → Job-Seite
Cancel        „abgebrochen?“ abfragen                     Job-Flag in redis
FileStore     Eingaben lesen, Ergebnisse ablegen          Auftragsordner je Job + Download
UserSettings  Wochenfokus, Spalten, gesehene Version      Tabelle user_settings (kommt in P3)
OfficeOps     Inhaltsverzeichnis, Diagramme               Word-Felder/matplotlib (kommt mit P5/P6)
Clock         „heute“ und „jetzt“                         Systemzeit in Europe/Berlin
============  ==========================================  ===========================================

Für Tests und einfache Fälle gibt es hier schlichte Umsetzungen
(``KeinFortschritt``, ``NieAbbrechen``, ``SystemUhr``, ``FesteUhr``,
``SpeicherEinstellungen``).
"""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path
from typing import Any, Protocol, runtime_checkable
from zoneinfo import ZoneInfo

ZEITZONE = ZoneInfo("Europe/Berlin")

# Dienste, für die ein Token gespeichert wird
DIENST_ZOHO = "zoho"
DIENST_DRACOON = "dracoon"


class Abgebrochen(Exception):
    """Der Auftrag wurde vom Nutzer abgebrochen (``Cancel.pruefen``)."""


class TokenFehlt(Exception):
    """Für den Dienst liegt kein gültiges Token vor; der Nutzer muss sich (neu) verbinden."""

    def __init__(self, dienst: str):
        super().__init__(f"Keine gültige Verbindung zu {dienst} – bitte in Docutago neu verbinden.")
        self.dienst = dienst


# ---------------------------------------------------------------- Ports


@runtime_checkable
class TokenStore(Protocol):
    def access_token(self, dienst: str) -> str:
        """Gültiges Access-Token des Nutzers; erneuert es bei Bedarf. Sonst ``TokenFehlt``."""
        ...

    def erneuern(self, dienst: str) -> str:
        """Token sofort erneuern (z. B. nach 401) und das neue Access-Token zurückgeben."""
        ...


@runtime_checkable
class Progress(Protocol):
    def melden(self, prozent: int, text: str = "") -> None:
        """Fortschritt 0–100 und eine kurze Meldung (ohne Dokumentinhalte)."""
        ...


@runtime_checkable
class Cancel(Protocol):
    def abgebrochen(self) -> bool:
        ...

    def pruefen(self) -> None:
        """Wirft ``Abgebrochen``, wenn der Nutzer abgebrochen hat."""
        ...


@runtime_checkable
class FileStore(Protocol):
    @property
    def ordner(self) -> Path:
        """Auftragsordner dieses Jobs (eigener Ordner je Job, nie feste Namen)."""
        ...

    def eingabe(self, name: str) -> Path:
        """Pfad einer hochgeladenen Eingabedatei."""
        ...

    def ergebnis(self, name: str) -> Path:
        """Pfad, unter dem ein Ergebnis abgelegt wird (der Ordner existiert)."""
        ...


@runtime_checkable
class UserSettings(Protocol):
    def lesen(self, schluessel: str, standard: Any = None) -> Any:
        ...

    def schreiben(self, schluessel: str, wert: Any) -> None:
        ...


@runtime_checkable
class OfficeOps(Protocol):
    def inhaltsverzeichnis_aktualisieren(self, docx: Path) -> None:
        """Ersatz für Word/COM „Felder aktualisieren“ (Plan E7, Weg A)."""
        ...


@runtime_checkable
class Clock(Protocol):
    def jetzt(self) -> datetime:
        """Aktuelle Zeit mit Zeitzone Europe/Berlin."""
        ...

    def heute(self) -> date:
        ...


# ---------------------------------------------------------------- einfache Umsetzungen


class KeinFortschritt:
    """Progress, der nichts meldet."""

    def melden(self, prozent: int, text: str = "") -> None:
        return None


class NieAbbrechen:
    """Cancel, der nie abbricht."""

    def abgebrochen(self) -> bool:
        return False

    def pruefen(self) -> None:
        return None


class SystemUhr:
    """Clock mit der Systemzeit, immer in Europe/Berlin (ein Container läuft sonst in UTC)."""

    def jetzt(self) -> datetime:
        return datetime.now(ZEITZONE)

    def heute(self) -> date:
        return self.jetzt().date()


class FesteUhr:
    """Clock für Tests: steht auf einem festen Zeitpunkt."""

    def __init__(self, zeitpunkt: datetime):
        if zeitpunkt.tzinfo is None:
            zeitpunkt = zeitpunkt.replace(tzinfo=ZEITZONE)
        self._zeitpunkt = zeitpunkt.astimezone(ZEITZONE)

    def jetzt(self) -> datetime:
        return self._zeitpunkt

    def heute(self) -> date:
        return self._zeitpunkt.date()


class SpeicherEinstellungen:
    """UserSettings im Arbeitsspeicher (Tests, bis die Tabelle user_settings da ist)."""

    def __init__(self, werte: dict[str, Any] | None = None):
        self._werte: dict[str, Any] = dict(werte or {})

    def lesen(self, schluessel: str, standard: Any = None) -> Any:
        return self._werte.get(schluessel, standard)

    def schreiben(self, schluessel: str, wert: Any) -> None:
        self._werte[schluessel] = wert
