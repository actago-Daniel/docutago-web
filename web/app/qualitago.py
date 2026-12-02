"""Qualitago im Web (Phase 4) – Seiten des QM-Bereichs.

Funktionen wie in der .exe (README QM-01 bis QM-12), Oberfläche eigenständig: Die
Arbeitsbereiche (Dashboard, Beratervergleich, CRM-Portfolio, Prüfkatalog) stehen als
Unterseiten unter „Qualitago“ in der Navigationsleiste (module.QUALITAGO_BEREICHE). Die
Fachlogik kommt unverändert aus ``core/qm`` (aus der .exe übernommen).

Schritte (jeweils einzeln ausgerollt):
  Q1  Bereich, Navigation, Prüfkatalog (QM-01, QM-10)
  Q2  Tagesstand laden im Hintergrund (QM-02)                   ← dieser Stand
  Q3  CRM-Portfolio (QM-06)
  Q4  Kriterienliste und Prüfdetails (QM-07, QM-09)
  Q5  Abhaken – dieselbe Datei im DRACOON-Raum wie die .exe (QM-08)
  Q6  Dashboard, Wochenfokus, Beratervergleich (QM-03 bis QM-05)
  Q7  Excel-Export (QM-11)

Zugang: Recht „Qualitago“ (View ``qualitago``) im Admin-Panel, mindestens „lesen“;
den Tagesstand neu laden oder abbrechen: „bearbeiten“.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from core.ports import ZEITZONE
from core.qm.reference_data import QUALITY_REQUIREMENTS

from . import hintergrund, jobs, rechte, tagesstand, tokenspeicher, zeitplan
from .gemeinsam import current_user, pruefe_recht, seite, templates
from .module import QUALITAGO_BEREICHE as BEREICHE
from .settings import settings

router = APIRouter(prefix="/qualitago")

RECHT = "qualitago"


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


def _seite(request: Request, vorlage: str, bereich: str, **werte):
    user, vorhanden = pruefe_recht(request, RECHT, "lesen")
    return seite(request, vorlage, user=user, vorhanden=vorhanden, aktiv=f"qualitago/{bereich}",
                 anzahl_kriterien=len(KATALOG), **werte)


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


# ---------------------------------------------------------------- Tagesstand (QM-02)


def _zeit(wert: datetime | None) -> str:
    if wert is None:
        return ""
    if wert.tzinfo is None:  # RQ speichert UTC ohne Zeitzone
        wert = wert.replace(tzinfo=UTC)
    return f"{wert.astimezone(ZEITZONE):%d.%m.%Y, %H:%M} Uhr"


def _groesse(bytes_: int) -> str:
    if bytes_ >= 1_000_000:
        return f"{bytes_ / 1_000_000:.1f} MB".replace(".", ",")
    return f"{max(1, round(bytes_ / 1000))} KB"


def _tagesstand_werte(user: dict, vorhanden: dict[str, str], *, meldung: str = "") -> dict:
    info = tagesstand.staende_fuer(settings).neuester()
    lauf = tagesstand.lauf().stand()
    return {
        "info": info,
        "info_erstellt": _zeit(info.erstellt) if info else "",
        "info_groesse": _groesse(info.groesse) if info else "",
        "lauf": lauf,
        "lauf_gestartet": _zeit(lauf.gestartet) if lauf else "",
        "darf_laden": rechte.darf(vorhanden, RECHT, "bearbeiten"),
        "zoho_verbunden": tokenspeicher.verbunden(settings, user["email"]),
        "ohne_dracoon": tagesstand.TEXT_OHNE_DRACOON,
        "autolauf": zeitplan.plan(settings),
        "meldung": meldung,
        "OK": hintergrund.OK, "FEHLER": hintergrund.FEHLER, "ABGEBROCHEN": hintergrund.ABGEBROCHEN,
    }


def _tagesstand_block(request: Request, user: dict, vorhanden: dict[str, str], *, meldung: str = ""):
    return templates.TemplateResponse(request, "qualitago/_tagesstand.html",
                                      {"user": user, **_tagesstand_werte(user, vorhanden, meldung=meldung)})


@router.get("/tagesstand", response_class=HTMLResponse)
def tagesstand_seite(request: Request):
    if not current_user(request):
        return RedirectResponse("/login", status_code=303)
    user, vorhanden = pruefe_recht(request, RECHT, "lesen")
    if request.headers.get("HX-Request"):  # Abfrage alle paar Sekunden, solange geladen wird
        return _tagesstand_block(request, user, vorhanden)
    return _seite(request, "qualitago/tagesstand.html", "tagesstand", **_tagesstand_werte(user, vorhanden))


@router.post("/tagesstand/laden", response_class=HTMLResponse)
def tagesstand_laden(request: Request):
    user, vorhanden = pruefe_recht(request, RECHT, "bearbeiten")
    if not tokenspeicher.verbunden(settings, user["email"]):
        return _tagesstand_block(request, user, vorhanden, meldung=tagesstand.TEXT_ZOHO_FEHLT)
    _stand, neu = tagesstand.lauf().starten(jobs.qualitago_tagesstand_laden, user["email"], email=user["email"])
    meldung = "" if neu else "Es läuft bereits ein Ladevorgang – hier siehst du seinen Fortschritt."
    return _tagesstand_block(request, user, vorhanden, meldung=meldung)


@router.post("/tagesstand/abbrechen", response_class=HTMLResponse)
def tagesstand_abbrechen(request: Request):
    user, vorhanden = pruefe_recht(request, RECHT, "bearbeiten")
    tagesstand.lauf().abbrechen()
    return _tagesstand_block(request, user, vorhanden)
