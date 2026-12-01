"""Rechte aus dem Admin-Panel (P0-02a, Anleitung „Projekt an das Admin Panel anschließen“).

Das Panel ist die einzige Stelle, an der Rechte gepflegt werden. Docutago fragt sie
bei der Anmeldung und bei jedem geschützten Zugriff ab:

    GET {ADMIN_PANEL_API_URL}/permissions/effective?email=…&projectId=…
    X-Api-Key: <Projekt-Schlüssel aus Infisical, AP_ACCESS_KEY>

Regeln aus der Anleitung:
  * Stufe prüfen, nicht nur den View-Key: lesen < bearbeiten < verwalten
  * geschlossen ausfallen: ist das Panel nicht erreichbar, gibt es keinen Zugriff
  * kurz zwischenspeichern (10 s), Projekt im Schlüssel des Zwischenspeichers
  * unbekannte oder fehlende Stufe zählt als „lesen“, nie als mehr

Die View-Keys stehen nur hier im Code (VIEWS). Die Liste fürs Panel erzeugt:
    python -m web.app.rechte
"""

from __future__ import annotations

import json
import logging
import threading
import time
from dataclasses import asdict, dataclass

import requests

from .settings import Settings

LOGGER = logging.getLogger("docutago.rechte")

STUFEN = ("lesen", "bearbeiten", "verwalten")


@dataclass(frozen=True)
class View:
    key: str
    label: str
    beschreibung: str


# Die Views von Docutago Web – Keys müssen im Admin-Panel genau so angelegt sein.
VIEWS: tuple[View, ...] = (
    View("docutago", "Docutago", "Docutago Web öffnen. Lesen = anmelden und ansehen, "
                                 "Bearbeiten = Aufträge (Jobs) starten."),
    View("qualitago", "Qualitago", "Lesen = Prüfergebnisse ansehen, Bearbeiten = abhaken."),
    View("dokumentenabgleich", "Dokumentenabgleich", "Lesen = Ergebnisse ansehen, Bearbeiten = Abgleich durchführen."),
    View("ordnerstruktur", "Ordnerstruktur und Rollout", "Lesen = Plan ansehen, Bearbeiten = anlegen/ausrollen, "
                                                          "Verwalten = auch löschen (nur im Testraum)."),
    View("verwaltung", "Verwaltung", "Verwalten = Aufträge aller Nutzer sehen, Wartung."),
)
VIEW_KEYS = frozenset(v.key for v in VIEWS)


class RechteFehler(Exception):
    """Basis für Fehler bei der Rechteabfrage. Der Text ist für den Nutzer gedacht."""


class PanelNichtErreichbar(RechteFehler):
    """Panel antwortet nicht oder mit Fehler → Zugriff verweigern (503)."""


class PersonUnbekannt(RechteFehler):
    """Panel kennt die Person nicht (404) → verständliche Meldung (403)."""


# ---------------------------------------------------------------- Zwischenspeicher

_cache: dict[tuple[str, str], tuple[float, dict[str, str]]] = {}
_cache_lock = threading.Lock()


def cache_leeren() -> None:
    with _cache_lock:
        _cache.clear()


# ---------------------------------------------------------------- Abfrage

def _stufe(wert) -> str:
    wert = str(wert or "").strip().lower()
    return wert if wert in STUFEN else "lesen"


def rechte_von(email: str, cfg: Settings, http=None) -> dict[str, str]:
    """Rechte einer Person im Projekt Docutago: {view_key: stufe}.

    Lokal ohne Panel-Schlüssel (env=dev) gelten alle Rechte, damit man
    entwickeln kann. Auf Test und Live ist der Schlüssel Pflicht (settings.pruefen).
    """
    email = (email or "").strip().lower()
    if not cfg.admin_panel_aktiv:
        if cfg.env == "dev":
            return {v.key: "verwalten" for v in VIEWS}
        raise PanelNichtErreichbar("Die Rechteprüfung ist nicht eingerichtet (Schlüssel fehlt).")

    schluessel = (cfg.admin_panel_project_id, email)
    jetzt = time.monotonic()
    with _cache_lock:
        treffer = _cache.get(schluessel)
        if treffer and jetzt - treffer[0] < cfg.admin_panel_cache_s:
            return dict(treffer[1])

    http = http or requests
    params = {"email": email}
    if cfg.admin_panel_project_id:
        params["projectId"] = cfg.admin_panel_project_id
    try:
        antwort = http.get(
            f"{cfg.admin_panel_api_url.rstrip('/')}/permissions/effective",
            params=params,
            headers={"X-Api-Key": cfg.admin_panel_api_key.get_secret_value()},
            timeout=cfg.admin_panel_timeout_s,
        )
    except requests.RequestException as exc:
        LOGGER.warning("Admin-Panel nicht erreichbar: %s", exc)
        raise PanelNichtErreichbar("Das Admin-Panel ist gerade nicht erreichbar.") from exc

    if antwort.status_code == 404:
        raise PersonUnbekannt(
            "Du bist im Admin-Panel nicht als Benutzer angelegt. Bitte bei der Verwaltung melden."
        )
    if antwort.status_code != 200:
        # 401 Schlüssel falsch/widerrufen, 403 projectId passt nicht, 400 Programmierfehler
        LOGGER.error("Admin-Panel antwortet %s für %s", antwort.status_code, email)
        raise PanelNichtErreichbar(f"Die Rechteprüfung ist fehlgeschlagen (Admin-Panel: HTTP {antwort.status_code}).")
    try:
        zeilen = antwort.json()
    except ValueError as exc:
        raise PanelNichtErreichbar("Das Admin-Panel hat eine unlesbare Antwort geschickt.") from exc

    rechte: dict[str, str] = {}
    for zeile in zeilen if isinstance(zeilen, list) else []:
        if not isinstance(zeile, dict) or not zeile.get("viewKey"):
            continue
        key, stufe = str(zeile["viewKey"]), _stufe(zeile.get("level"))
        # bei mehreren Vergaben gilt die höchste (das Panel rechnet das schon, doppelt hält besser)
        if key not in rechte or STUFEN.index(stufe) > STUFEN.index(rechte[key]):
            rechte[key] = stufe

    with _cache_lock:
        _cache[schluessel] = (jetzt, rechte)
    return dict(rechte)


def darf(rechte: dict[str, str], view_key: str, mindestens: str = "lesen") -> bool:
    hat = rechte.get(view_key)
    return hat is not None and STUFEN.index(hat) >= STUFEN.index(mindestens)


def views_fuer_panel() -> list[dict]:
    """JSON-Liste für das Panel (Skript projekt:anlegen): key, label, beschreibung."""
    return [asdict(v) for v in VIEWS]


if __name__ == "__main__":
    print(json.dumps(views_fuer_panel(), ensure_ascii=False, indent=2))
