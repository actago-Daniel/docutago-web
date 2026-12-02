"""Gemeinsame Test-Hilfen.

* Gespeicherte Anmeldungen liegen in Tests im Arbeitsspeicher (``SpeicherTabelle``),
  damit kein Test aus Versehen eine echte Datenbank beschreibt.
* Qualitago-Tagesstände und der Lade-Lauf liegen ebenfalls im Arbeitsspeicher
  (``staende_im_speicher``, ``lauf_im_speicher``) – kein Test braucht redis oder startet Jobs.
* ``pg_url``: eine echte PostgreSQL für die Datenbank-Tests, in einem eigenen Schema,
  das am Ende gelöscht wird. Adresse aus ``DOCUTAGO_TEST_DATENBANK_URL``, sonst die
  lokale Entwicklungs-Datenbank (deploy/compose.dev.yaml). Ist keine erreichbar,
  werden diese Tests übersprungen.
* ``redis_url``: ein echtes redis für die Tests der Hintergrundläufe (``DOCUTAGO_TEST_REDIS_URL``,
  sonst das lokale redis aus deploy/compose.dev.yaml, Datenbank 15); sonst übersprungen.
"""

from __future__ import annotations

import os
import secrets
from dataclasses import replace
from datetime import UTC, datetime

import psycopg
import pytest
from psycopg.conninfo import make_conninfo

from web.app import hintergrund, tagesstand, tokenspeicher

DEV_DB = "postgresql://docutago:docutago-dev@127.0.0.1:5432/docutago"
DEV_REDIS = "redis://127.0.0.1:6379/15"

# Was einmal nicht erreichbar war, wird im selben Testlauf nicht erneut versucht
# (jeder Versuch wartet bis zu 2 s – unter Windows endet er als Zeitüberschreitung).
_NICHT_ERREICHBAR: set[str] = set()


@pytest.fixture(autouse=True)
def tokens_im_speicher(monkeypatch):
    tabelle = tokenspeicher.SpeicherTabelle()
    monkeypatch.setattr(tokenspeicher, "tabelle_fuer", lambda cfg: tabelle)
    return tabelle


@pytest.fixture()
def pg_url():
    basis = os.environ.get("DOCUTAGO_TEST_DATENBANK_URL", DEV_DB)
    meldung = "keine PostgreSQL für Datenbank-Tests erreichbar (DOCUTAGO_TEST_DATENBANK_URL)"
    if basis in _NICHT_ERREICHBAR:
        pytest.skip(meldung)
    try:
        conn = psycopg.connect(basis, connect_timeout=2, autocommit=True)
    except (psycopg.OperationalError, OSError):
        _NICHT_ERREICHBAR.add(basis)
        pytest.skip(meldung)
    schema = f"test_{secrets.token_hex(4)}"
    conn.execute(f"CREATE SCHEMA {schema}")
    try:
        yield make_conninfo(basis, options=f"-c search_path={schema}")
    finally:
        conn.execute(f"DROP SCHEMA {schema} CASCADE")
        conn.close()


class SpeicherLauf:
    """Wie ``hintergrund.EinzelLauf``, nur im Arbeitsspeicher: merkt sich, was gestartet wurde."""

    def __init__(self):
        self.aktuell: hintergrund.LaufStand | None = None
        self.gestartet: list[tuple] = []

    def stand(self):
        return self.aktuell

    def starten(self, funktion, *args, email, automatisch=False):
        if self.aktuell is not None and self.aktuell.laeuft:
            return self.aktuell, False
        self.gestartet.append((funktion, args, email) + (("automatisch",) if automatisch else ()))
        self.aktuell = hintergrund.LaufStand(
            job_id=f"job-{len(self.gestartet)}", laeuft=True, prozent=0, text="wartet auf den Worker …",
            gestartet_von=email, gestartet=datetime.now(UTC), automatisch=automatisch)
        return self.aktuell, True

    def abbrechen(self):
        if self.aktuell is None or not self.aktuell.laeuft:
            return False
        self.aktuell = replace(self.aktuell, abbruch_angefordert=True)
        return True


@pytest.fixture(autouse=True)
def staende_im_speicher(monkeypatch):
    staende = tagesstand.SpeicherStaende()
    monkeypatch.setattr(tagesstand, "staende_fuer", lambda cfg: staende)
    return staende


@pytest.fixture(autouse=True)
def lauf_im_speicher(monkeypatch):
    lauf = SpeicherLauf()
    monkeypatch.setattr(tagesstand, "lauf", lambda: lauf)
    return lauf


@pytest.fixture()
def redis_url():
    import redis

    url = os.environ.get("DOCUTAGO_TEST_REDIS_URL", DEV_REDIS)
    meldung = "kein redis für die Tests der Hintergrundläufe erreichbar (DOCUTAGO_TEST_REDIS_URL)"
    if url in _NICHT_ERREICHBAR:
        pytest.skip(meldung)
    try:
        redis.Redis.from_url(url, socket_connect_timeout=2, socket_timeout=2).ping()
    except (redis.exceptions.RedisError, OSError):  # Windows: TimeoutError statt ConnectionError
        _NICHT_ERREICHBAR.add(url)
        pytest.skip(meldung)
    return url
