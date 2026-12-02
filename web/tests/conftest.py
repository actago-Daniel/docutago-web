"""Gemeinsame Test-Hilfen.

* Gespeicherte Anmeldungen liegen in Tests im Arbeitsspeicher (``SpeicherTabelle``),
  damit kein Test aus Versehen eine echte Datenbank beschreibt.
* ``pg_url``: eine echte PostgreSQL für die Datenbank-Tests, in einem eigenen Schema,
  das am Ende gelöscht wird. Adresse aus ``DOCUTAGO_TEST_DATENBANK_URL``, sonst die
  lokale Entwicklungs-Datenbank (deploy/compose.dev.yaml). Ist keine erreichbar,
  werden diese Tests übersprungen.
"""

from __future__ import annotations

import os
import secrets

import psycopg
import pytest
from psycopg.conninfo import make_conninfo

from web.app import tokenspeicher

DEV_DB = "postgresql://docutago:docutago-dev@127.0.0.1:5432/docutago"


@pytest.fixture(autouse=True)
def tokens_im_speicher(monkeypatch):
    tabelle = tokenspeicher.SpeicherTabelle()
    monkeypatch.setattr(tokenspeicher, "tabelle_fuer", lambda cfg: tabelle)
    return tabelle


@pytest.fixture()
def pg_url():
    basis = os.environ.get("DOCUTAGO_TEST_DATENBANK_URL", DEV_DB)
    try:
        conn = psycopg.connect(basis, connect_timeout=2, autocommit=True)
    except psycopg.OperationalError:
        pytest.skip("keine PostgreSQL für Datenbank-Tests erreichbar (DOCUTAGO_TEST_DATENBANK_URL)")
    schema = f"test_{secrets.token_hex(4)}"
    conn.execute(f"CREATE SCHEMA {schema}")
    try:
        yield make_conninfo(basis, options=f"-c search_path={schema}")
    finally:
        conn.execute(f"DROP SCHEMA {schema} CASCADE")
        conn.close()
