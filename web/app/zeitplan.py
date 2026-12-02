"""Zeitplan im Worker: Qualitago-Tagesstand jeden Tag automatisch laden.

Läuft als Faden im Worker-Container (``python -m web.app.worker``) und prüft alle 30 s:

* Ist ``DOCUTAGO_QUALITAGO_AUTOLAUF`` gesetzt (E-Mail) und die Uhrzeit
  ``DOCUTAGO_QUALITAGO_AUTOLAUF_ZEIT`` (Standard 07:00, Europe/Berlin) erreicht?
* Gibt es für heute schon einen Tagesstand (z. B. von Hand geladen)? Dann nichts tun.
* Sonst genau einmal am Tag denselben Lauf starten wie der Knopf „Tagesstand jetzt laden“ –
  mit der gespeicherten Zoho-Anmeldung dieser Person. „Genau einmal“ sichert eine Markierung
  in redis je Tag (``SET NX``), auch wenn mehrere Worker laufen.

War der Worker um 07:00 nicht da (Neustart, Update), wird der Lauf nachgeholt, sobald er
wieder läuft – solange es für heute noch keinen Stand gibt.
"""

from __future__ import annotations

import logging
import threading
from dataclasses import dataclass
from datetime import time as uhrzeit

from core.ports import Clock, SystemUhr

from . import hintergrund, jobs, tagesstand
from .settings import Settings

LOGGER = logging.getLogger(__name__)

PRUEFEN_ALLE_S = 30
MARKE_HALTEN_S = 3 * 24 * 3600

# Ergebnisse von ``pruefen`` (für Log und Tests)
AUS = "aus"
NOCH_NICHT = "noch nicht"
ERLEDIGT = "heute erledigt"
SCHON_DA = "Stand von heute schon vorhanden"
GESTARTET = "gestartet"
LIEF_SCHON = "lief schon"


def _marke(tag) -> str:
    return f"docutago:zeitplan:{tagesstand.LAUF}:{tag.isoformat()}"


def startzeit(cfg: Settings) -> uhrzeit:
    stunde, minute = cfg.qualitago_autolauf_zeit.strip().split(":")
    return uhrzeit(int(stunde), int(minute))


@dataclass(frozen=True)
class Plan:
    email: str
    zeit: uhrzeit

    @property
    def text(self) -> str:
        return f"täglich um {self.zeit:%H:%M} Uhr mit der Zoho-Anmeldung von {self.email}"


def plan(cfg: Settings) -> Plan | None:
    """Der eingestellte Plan, oder None, wenn das automatische Laden aus ist."""
    email = cfg.qualitago_autolauf.strip().lower()
    return Plan(email=email, zeit=startzeit(cfg)) if email else None


def pruefen(cfg: Settings, redis_conn, *, uhr: Clock | None = None, lauf: hintergrund.Laeufe | None = None,
            staende: tagesstand.Staende | None = None) -> str:
    """Einmal nachsehen und ggf. starten. Gibt zurück, was passiert ist."""
    p = plan(cfg)
    if p is None:
        return AUS
    jetzt = (uhr or SystemUhr()).jetzt()
    if jetzt.time() < p.zeit:
        return NOCH_NICHT
    marke = _marke(jetzt.date())
    if redis_conn.exists(marke):
        return ERLEDIGT
    neuester = (staende or tagesstand.staende_fuer(cfg)).neuester()
    if neuester is not None and neuester.stichtag == jetzt.date():
        redis_conn.set(marke, SCHON_DA, ex=MARKE_HALTEN_S)
        return SCHON_DA
    if not redis_conn.set(marke, GESTARTET, nx=True, ex=MARKE_HALTEN_S):
        return ERLEDIGT  # ein anderer Worker war schneller
    _stand, neu = (lauf or tagesstand.lauf()).starten(
        jobs.qualitago_tagesstand_laden, p.email, email=p.email, automatisch=True)
    LOGGER.info("Zeitplan: Qualitago-Tagesstand %s (%s)", "gestartet" if neu else "lief schon", p.text)
    return GESTARTET if neu else LIEF_SCHON


def im_hintergrund_starten(cfg: Settings, redis_conn, *, halt: threading.Event | None = None) -> threading.Thread | None:
    """Startet den Faden, der alle 30 s ``pruefen`` aufruft. None, wenn der Plan aus ist."""
    p = plan(cfg)
    if p is None:
        LOGGER.info("Zeitplan: Qualitago-Tagesstand wird nicht automatisch geladen (DOCUTAGO_QUALITAGO_AUTOLAUF leer)")
        return None
    halt = halt or threading.Event()

    def schleife() -> None:
        LOGGER.info("Zeitplan: Qualitago-Tagesstand %s", p.text)
        while not halt.is_set():
            try:
                pruefen(cfg, redis_conn)
            except Exception:  # noqa: BLE001 - der Zeitplan darf nie stehen bleiben
                LOGGER.exception("Zeitplan: Prüfung fehlgeschlagen, nächster Versuch in %s s", PRUEFEN_ALLE_S)
            halt.wait(PRUEFEN_ALLE_S)

    faden = threading.Thread(target=schleife, name="zeitplan", daemon=True)
    faden.start()
    return faden
