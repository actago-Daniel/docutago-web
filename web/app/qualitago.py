"""Qualitago im Web (Phase 4) – Seiten des QM-Bereichs.

Aufbau wie in der .exe (README QM-01): eigener Bereich mit Seitenleiste „Arbeitsbereiche“
– Dashboard, Berater, CRM-Portfolio, Prüfkatalog. Die Fachlogik kommt unverändert aus
``core/qm`` (aus der .exe übernommen); hier liegt nur die Web-Oberfläche.

Schritte (jeweils einzeln ausgerollt):
  Q1  Bereich, Navigation, Prüfkatalog (QM-01, QM-10)            ← dieser Stand
  Q2  Tagesstand laden im Hintergrund (QM-02)
  Q3  CRM-Portfolio (QM-06)
  Q4  Kriterienliste und Prüfdetails (QM-07, QM-09)
  Q5  Abhaken – dieselbe Datei im DRACOON-Raum wie die .exe (QM-08)
  Q6  Dashboard, Wochenfokus, Beratervergleich (QM-03 bis QM-05)
  Q7  Excel-Export (QM-11)

Zugang: Recht „Qualitago“ (View ``qualitago``) im Admin-Panel, mindestens „lesen“.
"""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from core.qm.reference_data import QUALITY_REQUIREMENTS

from .gemeinsam import current_user, pruefe_recht, templates

router = APIRouter(prefix="/qualitago")

RECHT = "qualitago"


@dataclass(frozen=True)
class Bereich:
    key: str
    titel: str
    untertitel: str
    pfad: str | None  # None = kommt in einem späteren Schritt
    schritt: str


# Seitenleiste wie in der .exe („Arbeitsbereiche“)
BEREICHE: tuple[Bereich, ...] = (
    Bereich("dashboard", "Dashboard", "Meine Prioritäten", None, "Q6"),
    Bereich("berater", "Berater", "Beratervergleich", None, "Q6"),
    Bereich("portfolio", "CRM-Portfolio", "Vertragsbestand", None, "Q3"),
    Bereich("katalog", "Prüfkatalog", "Regeln & Kriterien", "/qualitago/katalog", "Q1"),
)


# ---------------------------------------------------------------- Prüfkatalog (QM-10)

SPALTEN = ("id", "prozess", "kennzahl", "beschreibung", "nachweis", "quelle",
           "soll", "orange", "rot", "eskalation", "hinweise")


@dataclass(frozen=True)
class Kriterium:
    id: str
    prozess: str
    kennzahl: str
    beschreibung: str
    nachweis: str
    quelle: str
    soll: str
    orange: str
    rot: str
    eskalation: str
    hinweise: str

    def passt(self, suche: str) -> bool:
        if not suche:
            return True
        text = " ".join((self.id, self.prozess, self.kennzahl, self.beschreibung, self.nachweis,
                         self.quelle, self.soll, self.hinweise)).casefold()
        return all(wort in text for wort in suche.casefold().split())


KATALOG: tuple[Kriterium, ...] = tuple(Kriterium(*zeile) for zeile in QUALITY_REQUIREMENTS)


def _reihenfolge(werte) -> list[str]:
    """Werte in der Reihenfolge ihres ersten Auftretens im Katalog (wie die Filter der .exe)."""
    return list(dict.fromkeys(werte))


PROZESSE = _reihenfolge(k.prozess for k in KATALOG)
QUELLEN = _reihenfolge(k.quelle for k in KATALOG)


def katalog_filtern(prozess: str = "", quelle: str = "", suche: str = "") -> list[Kriterium]:
    return [k for k in KATALOG
            if (not prozess or k.prozess == prozess)
            and (not quelle or k.quelle == quelle)
            and k.passt(suche.strip())]


# ---------------------------------------------------------------- Seiten


def _seite(request: Request, vorlage: str, aktiv: str, **werte):
    user, _ = pruefe_recht(request, RECHT, "lesen")
    return templates.TemplateResponse(request, vorlage, {
        "user": user, "bereiche": BEREICHE, "aktiv": aktiv, "anzahl_kriterien": len(KATALOG), **werte,
    })


@router.get("", response_class=HTMLResponse)
def start(request: Request):
    """Einstieg: der erste schon verfügbare Arbeitsbereich (später das Dashboard)."""
    if not current_user(request):
        return RedirectResponse("/login", status_code=303)
    pruefe_recht(request, RECHT, "lesen")
    ziel = next(b.pfad for b in BEREICHE if b.pfad)
    return RedirectResponse(ziel, status_code=303)


@router.get("/katalog", response_class=HTMLResponse)
def katalog(request: Request, prozess: str = "", quelle: str = "", suche: str = ""):
    if not current_user(request):
        return RedirectResponse("/login", status_code=303)
    treffer = katalog_filtern(prozess, quelle, suche)
    werte = {"kriterien": treffer, "prozesse": PROZESSE, "quellen": QUELLEN,
             "filter": {"prozess": prozess, "quelle": quelle, "suche": suche}}
    if request.headers.get("HX-Request"):  # nur die Tabelle neu (Filter geändert)
        user, _ = pruefe_recht(request, RECHT, "lesen")
        return templates.TemplateResponse(request, "qualitago/_katalog_tabelle.html", {"user": user, **werte})
    return _seite(request, "qualitago/katalog.html", "katalog", **werte)
