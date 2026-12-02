"""Qualitago-Tagesstand: im Hintergrund aus Zoho laden und in der Datenbank ablegen (Q2).

Entspricht „Tagesdaten neu laden“ in der .exe: der Ladecode ist derselbe
(``core.qm.headless_load.load_published_snapshot``), nur das „Hauptfenster“ ist hier
``ZohoSitzung`` mit der gespeicherten Zoho-Anmeldung der Person, die den Lauf startet.
Der Stand wird im Format der Tagesstand-Datei (gzip-JSON) in ``qualitago_tagesstand``
gespeichert; die .exe und ihr DRACOON-Raum bleiben unberührt.

DRACOON: bis die Web-App sich bei DRACOON anmelden kann (P0-09), läuft der Lauf ohne
DRACOON – die my.actago-Regeln stehen dann als „nicht geprüft“ im Stand.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from typing import Protocol

from core.ports import SystemUhr, TokenFehlt, TokenStore
from core.qm.headless_load import EmptyPortfolioError, load_published_snapshot
from core.qm.published_snapshot import PublishedSnapshot, compress_published_snapshot, decode_published_snapshot
from core.zoho.sitzung import ZohoSitzung

from . import datenbank, hintergrund
from .settings import Settings
from .tokenspeicher import KurzzeitTokens, ZohoTokenDb

LOGGER = logging.getLogger(__name__)

LAUF = "qualitago-tagesstand"
BEHALTEN = 10  # so viele Stände bleiben in der Datenbank

TEXT_ZOHO_FEHLT = (
    "Deine Zoho-Anmeldung fehlt oder ist abgelaufen. Bitte abmelden und wieder mit Zoho anmelden, "
    "dann den Tagesstand erneut laden."
)
TEXT_OHNE_DRACOON = "ohne DRACOON – my.actago-Regeln sind „nicht geprüft“"


@dataclass(frozen=True)
class TagesstandInfo:
    id: int
    stichtag: date
    erstellt: datetime
    erstellt_von: str
    verkaufsprojekte: int
    kunden: int
    mit_dracoon: bool
    groesse: int  # Bytes (gzip)


class Staende(Protocol):
    def speichern(self, info: TagesstandInfo, daten: bytes) -> int: ...

    def neuester(self) -> TagesstandInfo | None: ...

    def daten(self, stand_id: int) -> bytes | None: ...

    def aufraeumen(self, behalten: int = BEHALTEN) -> int: ...


_SPALTEN = "id, stichtag, erstellt, erstellt_von, verkaufsprojekte, kunden, mit_dracoon, octet_length(daten)"


def _info(zeile) -> TagesstandInfo | None:
    return TagesstandInfo(*zeile) if zeile else None


class PgStaende:
    def __init__(self, url: str):
        self._url = url

    def speichern(self, info: TagesstandInfo, daten: bytes) -> int:
        with datenbank.verbinden(self._url) as conn:
            return conn.execute(
                "INSERT INTO qualitago_tagesstand (stichtag, erstellt, erstellt_von, verkaufsprojekte, kunden,"
                " mit_dracoon, daten) VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id",
                (info.stichtag, info.erstellt, info.erstellt_von, info.verkaufsprojekte, info.kunden,
                 info.mit_dracoon, daten),
            ).fetchone()[0]

    def neuester(self) -> TagesstandInfo | None:
        with datenbank.verbinden(self._url) as conn:
            return _info(conn.execute(
                f"SELECT {_SPALTEN} FROM qualitago_tagesstand ORDER BY erstellt DESC, id DESC LIMIT 1"
            ).fetchone())

    def daten(self, stand_id: int) -> bytes | None:
        with datenbank.verbinden(self._url) as conn:
            zeile = conn.execute("SELECT daten FROM qualitago_tagesstand WHERE id = %s", (stand_id,)).fetchone()
            return bytes(zeile[0]) if zeile else None

    def aufraeumen(self, behalten: int = BEHALTEN) -> int:
        with datenbank.verbinden(self._url) as conn:
            return conn.execute(
                "DELETE FROM qualitago_tagesstand WHERE id NOT IN"
                " (SELECT id FROM qualitago_tagesstand ORDER BY erstellt DESC, id DESC LIMIT %s)",
                (behalten,),
            ).rowcount


class SpeicherStaende:
    """Im Arbeitsspeicher (Tests)."""

    def __init__(self):
        self.zeilen: list[tuple[TagesstandInfo, bytes]] = []
        self._lock = threading.Lock()

    def speichern(self, info, daten):
        with self._lock:
            neu = TagesstandInfo(**{**info.__dict__, "id": len(self.zeilen) + 1, "groesse": len(daten)})
            self.zeilen.append((neu, daten))
            return neu.id

    def _sortiert(self):
        return sorted(self.zeilen, key=lambda z: (z[0].erstellt, z[0].id), reverse=True)

    def neuester(self):
        return self._sortiert()[0][0] if self.zeilen else None

    def daten(self, stand_id):
        return next((d for i, d in self.zeilen if i.id == stand_id), None)

    def aufraeumen(self, behalten=BEHALTEN):
        bleiben = {i.id for i, _ in self._sortiert()[:behalten]}
        vorher = len(self.zeilen)
        self.zeilen = [z for z in self.zeilen if z[0].id in bleiben]
        return vorher - len(self.zeilen)


def staende_fuer(cfg: Settings) -> Staende:
    return PgStaende(cfg.datenbank_url)


def lauf() -> hintergrund.Laeufe:
    """Der eine Lade-Lauf für alle (wie in der .exe: ein Tagesstand für alle)."""
    return hintergrund.EinzelLauf(LAUF, timeout_s=3600)


def lesen(cfg: Settings, stand_id: int, *, staende: Staende | None = None) -> PublishedSnapshot | None:
    daten = (staende or staende_fuer(cfg)).daten(stand_id)
    return decode_published_snapshot(daten) if daten is not None else None


# ---------------------------------------------------------------- der Lauf selbst


def laden_und_speichern(
    email: str,
    cfg: Settings,
    rueckmeldung: hintergrund.Rueckmeldung,
    *,
    tokens: TokenStore | None = None,
    staende: Staende | None = None,
    laden: Callable[..., PublishedSnapshot] = load_published_snapshot,
    heute: date | None = None,
) -> str:
    """Lädt den Tagesstand mit der Zoho-Anmeldung von ``email`` und speichert ihn.

    Gibt den Ergebnistext zurück; erwartbare Fehler (Zoho-Anmeldung fehlt, leeres
    Portfolio, Abbruch) landen als Ergebnis in der Rückmeldung statt als Absturz.
    """
    uhr = SystemUhr()
    stichtag = heute or uhr.heute()
    sitzung = ZohoSitzung(KurzzeitTokens(tokens or ZohoTokenDb(email, cfg)))
    rueckmeldung.status("Verbindung zu Zoho wird geprüft …")
    try:
        sitzung.get_zoho_grant()
        published = laden(
            sitzung,
            dracoon_client=None,  # P0-09: DRACOON-Anmeldung der Web-App folgt
            business_date=stichtag,
            progress_cb=rueckmeldung.fortschritt,
            status_cb=rueckmeldung.status,
            cancel_flag=rueckmeldung.abgebrochen,
            created_by=email,
            now=uhr.jetzt,
        )
    except TokenFehlt:
        return rueckmeldung.ergebnis(hintergrund.FEHLER, TEXT_ZOHO_FEHLT)
    except EmptyPortfolioError as exc:
        return rueckmeldung.ergebnis(hintergrund.FEHLER, str(exc))
    except RuntimeError:
        if rueckmeldung.abgebrochen():
            return rueckmeldung.ergebnis(hintergrund.ABGEBROCHEN, "Laden abgebrochen – der bisherige Stand bleibt.")
        raise

    if rueckmeldung.abgebrochen():
        return rueckmeldung.ergebnis(hintergrund.ABGEBROCHEN, "Laden abgebrochen – der bisherige Stand bleibt.")

    rueckmeldung.status("Tagesstand wird gespeichert …")
    snapshot = published.snapshot
    daten = compress_published_snapshot(published)
    speicher = staende or staende_fuer(cfg)
    speicher.speichern(TagesstandInfo(
        id=0, stichtag=published.business_date, erstellt=published.created_at, erstellt_von=email,
        verkaufsprojekte=snapshot.source_deal_count, kunden=snapshot.loaded_account_count,
        mit_dracoon=False, groesse=len(daten),
    ), daten)
    speicher.aufraeumen()
    text = (f"Tagesstand vom {published.business_date:%d.%m.%Y} geladen: "
            f"{snapshot.source_deal_count} Verkaufsprojekte, {snapshot.loaded_account_count} Kunden "
            f"({TEXT_OHNE_DRACOON}).")
    LOGGER.info("Qualitago-Tagesstand gespeichert von %s: %s", email, text)
    return rueckmeldung.ergebnis(hintergrund.OK, text)
