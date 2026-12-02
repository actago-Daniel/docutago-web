"""Gemeinsame Teile aller Seiten: Vorlagen, Anmeldung und Rechteprüfung.

Liegen hier statt in main.py, damit jedes Modul (Qualitago, Dokumente, …) einen eigenen
Router in einer eigenen Datei haben kann, ohne main.py zu importieren.
"""

from __future__ import annotations

from pathlib import Path

from fastapi import HTTPException, Request
from fastapi.templating import Jinja2Templates

from . import rechte
from .settings import settings

templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))
# Für den Balken „TESTUMGEBUNG“ (DOCUTAGO_ENV=staging), als Funktion, damit Tests umschalten können
templates.env.globals["umgebung"] = lambda: settings.env

VIEW_NAMEN = {v.key: v.label for v in rechte.VIEWS}


class KeinZugriff(Exception):
    """Wird zur Seite „Kein Zugriff“ (403) bzw. „Rechteprüfung nicht möglich“ (503)."""

    def __init__(self, status: int, titel: str, text: str):
        super().__init__(text)
        self.status, self.titel, self.text = status, titel, text


def current_user(request: Request) -> dict | None:
    return request.session.get("user")


def require_user(request: Request) -> dict:
    user = current_user(request)
    if not user:
        raise HTTPException(status_code=401, detail="Nicht angemeldet")
    return user


def rechte_holen(email: str) -> dict[str, str]:
    """Rechte aus dem Panel; Fehler werden zu KeinZugriff (geschlossen ausfallen)."""
    try:
        return rechte.rechte_von(email, settings)
    except rechte.PersonUnbekannt as exc:
        raise KeinZugriff(403, "Kein Zugriff", str(exc)) from exc
    except rechte.PanelNichtErreichbar as exc:
        raise KeinZugriff(503, "Rechteprüfung nicht möglich",
                          f"{exc} Ohne Rechteprüfung gibt es keinen Zugriff – bitte später erneut versuchen.") from exc


def recht_fehlt_text(view: str, stufe: str) -> str:
    return (f"Dir fehlt im Admin-Panel das Recht „{VIEW_NAMEN.get(view, view)}“ "
            f"(mindestens „{stufe}“). Bitte bei der Verwaltung anfragen.")


def pruefe_recht(request: Request, view: str, stufe: str = "lesen") -> tuple[dict, dict[str, str]]:
    """Angemeldet und Recht vorhanden? Gibt (Benutzer, Rechte) zurück."""
    user = require_user(request)
    vorhanden = rechte_holen(user["email"])
    if not rechte.darf(vorhanden, view, stufe):
        raise KeinZugriff(403, "Kein Zugriff", recht_fehlt_text(view, stufe))
    return user, vorhanden


# ---------------------------------------------------------------- Navigationsleiste


def nav_daten(vorhanden: dict[str, str], aktiv: str) -> dict:
    """Einträge der Navigationsleiste (templates/_navigation.html) für eine Person.

    ``aktiv``: „start“, „system“, ein Modul-Key („qualitago“) oder Modul/Unterseite
    („qualitago/katalog“). Module ohne Recht fehlen; Module, die noch nicht im Web sind,
    stehen ausgegraut da („in der .exe“). Unterseiten erscheinen nur beim aktiven Modul.
    """
    from . import module  # hier, damit module.py frei von Web-Abhängigkeiten bleibt

    modul_aktiv, _, unter_aktiv = aktiv.partition("/")
    eintraege = []
    for m in module.MODULE:
        if not rechte.darf(vorhanden, m.recht, m.stufe):
            continue
        offen = m.key == modul_aktiv
        eintraege.append({
            "key": m.key, "titel": m.nav_titel, "pfad": m.pfad, "aktiv": offen and not unter_aktiv,
            "offen": offen,
            "unterseiten": [{"key": u.key, "titel": u.titel, "pfad": u.pfad, "schritt": u.schritt,
                             "aktiv": u.key == unter_aktiv} for u in m.unterseiten] if offen else [],
        })
    return {"aktiv": aktiv, "module": eintraege}


def seite(request: Request, vorlage: str, *, user: dict, vorhanden: dict[str, str], aktiv: str,
          status_code: int = 200, **werte):
    """Seite mit Navigationsleiste ausgeben."""
    return templates.TemplateResponse(request, vorlage, {
        "user": user, "nav": nav_daten(vorhanden, aktiv), **werte,
    }, status_code=status_code)
