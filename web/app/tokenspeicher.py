"""Gespeicherte Anmeldungen (Zoho, später DRACOON) – dauerhaft und verschlüsselt (Plan 4.3).

Bei der Zoho-Anmeldung bekommt die Web-App einen Refresh-Token. Er wird verschlüsselt
in der Tabelle ``oauth_tokens`` abgelegt (eine Zeile je Person und Dienst). Damit
kann die Web-App – auch im Worker, ohne offene Browser-Sitzung – im Namen der Person
Zoho lesen, so wie die .exe mit der Anmeldung im Windows-Keyring.

* ``ZohoTokenDb``     – der ``TokenStore`` (Port aus core/ports.py) für eine Person:
                        liefert ein gültiges Access-Token, erneuert es rechtzeitig.
                        Mehrere Prozesse erneuern nie gleichzeitig (Zeilensperre).
* ``anmeldung_speichern`` / ``verbunden`` / ``trennen`` – für Login, Startseite, /system.

Die Tabelle steckt hinter ``tabelle_fuer(cfg)``: ``PgTabelle`` (PostgreSQL) im Betrieb,
``SpeicherTabelle`` (Arbeitsspeicher) in Tests.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from typing import Protocol

from core.ports import DIENST_ZOHO, TokenFehlt
from core.zoho.auth import ZohoTokenRefreshError, request_refreshed_tokens

from . import datenbank
from .settings import Settings
from .verschluesselung import EntschluesselnFehlgeschlagen, TokenKrypto

LOGGER = logging.getLogger("docutago.tokens")

# Access-Token so lange vor Ablauf erneuern (Zoho: 3600 s Gültigkeit)
RESERVE = timedelta(minutes=5)


def _jetzt() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True)
class GespeicherteAnmeldung:
    email: str
    dienst: str
    refresh_token: bytes
    access_token: bytes | None = None
    access_bis: datetime | None = None
    scopes: str = ""


class Sperre(Protocol):
    eintrag: GespeicherteAnmeldung | None

    def schreiben(self, eintrag: GespeicherteAnmeldung) -> None: ...

    def loeschen(self) -> None: ...


class Tabelle(Protocol):
    def lesen(self, email: str, dienst: str) -> GespeicherteAnmeldung | None: ...

    def schreiben(self, eintrag: GespeicherteAnmeldung) -> None: ...

    def loeschen(self, email: str, dienst: str) -> None: ...

    def gesperrt(self, email: str, dienst: str) -> Iterator[Sperre]: ...


# ---------------------------------------------------------------- PostgreSQL

_SPALTEN = "email, dienst, refresh_token, access_token, access_bis, scopes"
_SCHREIBEN = f"""
    INSERT INTO oauth_tokens ({_SPALTEN}) VALUES (%s, %s, %s, %s, %s, %s)
    ON CONFLICT (email, dienst) DO UPDATE SET
        refresh_token = excluded.refresh_token, access_token = excluded.access_token,
        access_bis = excluded.access_bis, scopes = excluded.scopes, aktualisiert = now()
"""


def _zeile(z) -> GespeicherteAnmeldung | None:
    if z is None:
        return None
    return GespeicherteAnmeldung(z[0], z[1], bytes(z[2]), bytes(z[3]) if z[3] is not None else None, z[4], z[5])


def _werte(e: GespeicherteAnmeldung) -> tuple:
    return (e.email, e.dienst, e.refresh_token, e.access_token, e.access_bis, e.scopes)


class _PgSperre:
    def __init__(self, conn, email: str, dienst: str):
        self._conn, self._email, self._dienst = conn, email, dienst
        self.eintrag = _zeile(conn.execute(
            f"SELECT {_SPALTEN} FROM oauth_tokens WHERE email = %s AND dienst = %s FOR UPDATE", (email, dienst)
        ).fetchone())

    def schreiben(self, eintrag: GespeicherteAnmeldung) -> None:
        self._conn.execute(_SCHREIBEN, _werte(eintrag))
        self.eintrag = eintrag

    def loeschen(self) -> None:
        self._conn.execute("DELETE FROM oauth_tokens WHERE email = %s AND dienst = %s", (self._email, self._dienst))
        self.eintrag = None


class PgTabelle:
    def __init__(self, url: str):
        self._url = url

    def lesen(self, email: str, dienst: str) -> GespeicherteAnmeldung | None:
        with datenbank.verbinden(self._url) as conn:
            return _zeile(conn.execute(
                f"SELECT {_SPALTEN} FROM oauth_tokens WHERE email = %s AND dienst = %s", (email, dienst)
            ).fetchone())

    def schreiben(self, eintrag: GespeicherteAnmeldung) -> None:
        with datenbank.verbinden(self._url) as conn:
            conn.execute(_SCHREIBEN, _werte(eintrag))

    def loeschen(self, email: str, dienst: str) -> None:
        with datenbank.verbinden(self._url) as conn:
            conn.execute("DELETE FROM oauth_tokens WHERE email = %s AND dienst = %s", (email, dienst))

    @contextmanager
    def gesperrt(self, email: str, dienst: str) -> Iterator[_PgSperre]:
        # psycopg: der with-Block der Verbindung ist eine Transaktion (Commit am Ende, Rollback bei Fehler)
        with datenbank.verbinden(self._url) as conn:
            yield _PgSperre(conn, email, dienst)


# ---------------------------------------------------------------- Arbeitsspeicher (Tests)


class SpeicherTabelle:
    def __init__(self):
        self.zeilen: dict[tuple[str, str], GespeicherteAnmeldung] = {}
        self._lock = threading.RLock()

    def lesen(self, email, dienst):
        return self.zeilen.get((email, dienst))

    def schreiben(self, eintrag):
        self.zeilen[(eintrag.email, eintrag.dienst)] = eintrag

    def loeschen(self, email, dienst):
        self.zeilen.pop((email, dienst), None)

    @contextmanager
    def gesperrt(self, email, dienst):
        tabelle = self

        class _Sperre:
            eintrag = tabelle.lesen(email, dienst)

            def schreiben(self, eintrag):
                tabelle.schreiben(eintrag)
                self.eintrag = eintrag

            def loeschen(self):
                tabelle.loeschen(email, dienst)
                self.eintrag = None

        with self._lock:
            yield _Sperre()


def tabelle_fuer(cfg: Settings) -> Tabelle:
    return PgTabelle(cfg.datenbank_url)


def krypto_fuer(cfg: Settings) -> TokenKrypto:
    return TokenKrypto(cfg.token_schluessel.get_secret_value())


# ---------------------------------------------------------------- TokenStore für Zoho


class ZohoTokenDb:
    """``TokenStore`` (core/ports.py) für eine Person, Zoho-Tokens aus der Datenbank."""

    def __init__(
        self,
        email: str,
        cfg: Settings,
        *,
        tabelle: Tabelle | None = None,
        krypto: TokenKrypto | None = None,
        refresher: Callable[..., dict] = request_refreshed_tokens,
        jetzt: Callable[[], datetime] = _jetzt,
    ):
        self.email = email.strip().lower()
        self._cfg = cfg
        self._tabelle = tabelle or tabelle_fuer(cfg)
        self._krypto = krypto or krypto_fuer(cfg)
        self._refresher = refresher
        self._jetzt = jetzt

    def _frisch(self, e: GespeicherteAnmeldung) -> bool:
        return bool(e.access_token) and e.access_bis is not None and e.access_bis > self._jetzt() + RESERVE

    def _klar(self, daten: bytes) -> str:
        try:
            return self._krypto.entschluesseln(daten, email=self.email, dienst=DIENST_ZOHO)
        except EntschluesselnFehlgeschlagen as exc:
            LOGGER.error("Zoho-Anmeldung von %s nicht lesbar (Schlüssel geändert?)", self.email)
            raise TokenFehlt(DIENST_ZOHO) from exc

    def access_token(self, dienst: str) -> str:
        if dienst != DIENST_ZOHO:
            raise TokenFehlt(dienst)
        eintrag = self._tabelle.lesen(self.email, DIENST_ZOHO)
        if eintrag is None:
            raise TokenFehlt(DIENST_ZOHO)
        if self._frisch(eintrag):
            return self._klar(eintrag.access_token)
        return self._erneuern(nur_wenn_noetig=True)

    def erneuern(self, dienst: str) -> str:
        if dienst != DIENST_ZOHO:
            raise TokenFehlt(dienst)
        return self._erneuern(nur_wenn_noetig=False)

    def _erneuern(self, *, nur_wenn_noetig: bool) -> str:
        with self._tabelle.gesperrt(self.email, DIENST_ZOHO) as sperre:
            eintrag = sperre.eintrag
            if eintrag is None:
                raise TokenFehlt(DIENST_ZOHO)
            if nur_wenn_noetig and self._frisch(eintrag):
                return self._klar(eintrag.access_token)  # ein anderer Prozess war schneller
            refresh = self._klar(eintrag.refresh_token)
            try:
                antwort = self._refresher(
                    refresh,
                    client_id=self._cfg.zoho_client_id,
                    client_secret=self._cfg.zoho_client_secret.get_secret_value(),
                    accounts_url=self._cfg.zoho_accounts_url,
                )
            except ZohoTokenRefreshError as exc:
                # Zoho lehnt den Refresh-Token ab (widerrufen, abgelaufen): weg damit,
                # beim nächsten Login wird neu zugestimmt.
                LOGGER.warning("Zoho-Anmeldung von %s ungültig, wird gelöscht: %s", self.email, exc)
                sperre.loeschen()
                raise TokenFehlt(DIENST_ZOHO) from exc
            access = str(antwort["access_token"])
            sperre.schreiben(replace(
                eintrag,
                access_token=self._krypto.verschluesseln(access, email=self.email, dienst=DIENST_ZOHO),
                access_bis=self._jetzt() + timedelta(seconds=int(antwort.get("expires_in") or 3600)),
            ))
            LOGGER.info("Zoho-Access-Token für %s erneuert", self.email)
            return access


class KurzzeitTokens:
    """Hält das Access-Token eine Minute im Arbeitsspeicher (für lange Läufe im Worker).

    Der Zoho-Ladecode fragt bei jeder Anfrage nach dem Token – aus mehreren Threads und
    tausendfach je Lauf. Ohne Zwischenspeicher wäre das jedes Mal eine Datenbankabfrage.
    Ein Token aus ``ZohoTokenDb`` gilt noch mindestens ``RESERVE`` (5 min), eine Minute
    Halten ist also sicher. ``erneuern`` (nach 401) geht immer durch.
    """

    HALTEN_S = 60.0

    def __init__(self, tokens, *, uhr: Callable[[], float] | None = None):
        self._tokens = tokens
        self._uhr = uhr or time.monotonic
        self._lock = threading.Lock()
        self._werte: dict[str, tuple[str, float]] = {}

    def access_token(self, dienst: str) -> str:
        with self._lock:
            wert = self._werte.get(dienst)
            if wert is not None and self._uhr() - wert[1] < self.HALTEN_S:
                return wert[0]
            token = self._tokens.access_token(dienst)
            self._werte[dienst] = (token, self._uhr())
            return token

    def erneuern(self, dienst: str) -> str:
        with self._lock:
            token = self._tokens.erneuern(dienst)
            self._werte[dienst] = (token, self._uhr())
            return token


# ---------------------------------------------------------------- Login, Startseite, /system

GESPEICHERT = "gespeichert"
ZUSTIMMUNG_NOETIG = "zustimmung_noetig"


def anmeldung_speichern(cfg: Settings, email: str, tokens: dict, *, widerrufen=None,
                        tabelle: Tabelle | None = None, jetzt: Callable[[], datetime] = _jetzt) -> str:
    """Nach dem Zoho-Login: Tokens ablegen. Gibt GESPEICHERT oder ZUSTIMMUNG_NOETIG zurück.

    Zoho liefert einen Refresh-Token nur, wenn die Person (erneut) zustimmt. Fehlt er
    und liegt auch keiner mit den aktuellen Berechtigungen vor, muss der Login einmal
    mit Zustimmung wiederholt werden.
    """
    email = email.strip().lower()
    tabelle = tabelle or tabelle_fuer(cfg)
    krypto = krypto_fuer(cfg)
    alt = tabelle.lesen(email, DIENST_ZOHO)
    access = krypto.verschluesseln(str(tokens["access_token"]), email=email, dienst=DIENST_ZOHO)
    access_bis = jetzt() + timedelta(seconds=int(tokens.get("expires_in") or 3600))

    if tokens.get("refresh_token"):
        tabelle.schreiben(GespeicherteAnmeldung(
            email, DIENST_ZOHO,
            refresh_token=krypto.verschluesseln(str(tokens["refresh_token"]), email=email, dienst=DIENST_ZOHO),
            access_token=access, access_bis=access_bis, scopes=cfg.zoho_scopes,
        ))
        if alt is not None and widerrufen is not None:
            # Zoho erlaubt nur wenige Refresh-Tokens je Person und Client: den alten zurückgeben
            try:
                widerrufen(krypto.entschluesseln(alt.refresh_token, email=email, dienst=DIENST_ZOHO))
            except Exception as exc:  # noqa: BLE001 - Aufräumen darf den Login nicht stören
                LOGGER.info("Alter Zoho-Refresh-Token von %s nicht widerrufen: %s", email, exc)
        return GESPEICHERT

    if alt is not None and alt.scopes == cfg.zoho_scopes:
        tabelle.schreiben(replace(alt, access_token=access, access_bis=access_bis))
        return GESPEICHERT
    return ZUSTIMMUNG_NOETIG


def verbunden(cfg: Settings, email: str, *, tabelle: Tabelle | None = None) -> bool:
    eintrag = (tabelle or tabelle_fuer(cfg)).lesen(email.strip().lower(), DIENST_ZOHO)
    return eintrag is not None and eintrag.scopes == cfg.zoho_scopes


def trennen(cfg: Settings, email: str, *, widerrufen=None, tabelle: Tabelle | None = None) -> bool:
    """Löscht die gespeicherte Zoho-Anmeldung und gibt den Refresh-Token an Zoho zurück."""
    email = email.strip().lower()
    tabelle = tabelle or tabelle_fuer(cfg)
    eintrag = tabelle.lesen(email, DIENST_ZOHO)
    if eintrag is None:
        return False
    tabelle.loeschen(email, DIENST_ZOHO)
    if widerrufen is not None:
        try:
            widerrufen(krypto_fuer(cfg).entschluesseln(eintrag.refresh_token, email=email, dienst=DIENST_ZOHO))
        except Exception as exc:  # noqa: BLE001
            LOGGER.info("Zoho-Refresh-Token von %s nicht widerrufen: %s", email, exc)
    return True
