"""Tests für die gespeicherten Anmeldungen: Verschlüsselung, Token-Erneuerung, Datenbank."""

from __future__ import annotations

import threading
import time
from datetime import UTC, datetime, timedelta

import pytest
from cryptography.fernet import Fernet
from pydantic import SecretStr

from core import ports
from core.zoho.auth import ZohoTokenRefreshError
from web.app import datenbank, tokenspeicher
from web.app.settings import Settings, pruefen, settings
from web.app.verschluesselung import (
    DEV_SCHLUESSEL,
    EntschluesselnFehlgeschlagen,
    SchluesselFehler,
    TokenKrypto,
)

EMAIL = "max.muster@actago.de"


class Uhr:
    def __init__(self):
        self.jetzt = datetime(2026, 12, 2, 10, 0, tzinfo=UTC)

    def __call__(self):
        return self.jetzt


class Erneuerer:
    def __init__(self, verzoegerung=0.0):
        self.aufrufe = []
        self.verzoegerung = verzoegerung

    def __call__(self, refresh_token, **kwargs):
        time.sleep(self.verzoegerung)
        self.aufrufe.append((refresh_token, kwargs))
        return {"access_token": f"access-{len(self.aufrufe)}", "expires_in": 3600}


@pytest.fixture()
def cfg():
    return Settings(zoho_client_id="1000.TEST", zoho_client_secret=SecretStr("geheim"))


@pytest.fixture()
def uhr():
    return Uhr()


def angemeldet(cfg, tabelle, uhr, *, refresh="rt-1", access="at-0"):
    ergebnis = tokenspeicher.anmeldung_speichern(
        cfg, EMAIL, {"access_token": access, "refresh_token": refresh, "expires_in": 3600}, tabelle=tabelle, jetzt=uhr)
    assert ergebnis == tokenspeicher.GESPEICHERT


# ---------------------------------------------------------------- Verschlüsselung


def test_dev_schluessel_ist_gueltig_und_passt_zu_den_einstellungen():
    from web.app.settings import DEV_TOKEN_SCHLUESSEL

    assert DEV_TOKEN_SCHLUESSEL == DEV_SCHLUESSEL
    TokenKrypto(DEV_SCHLUESSEL)


def test_verschluesseln_und_zuruecklesen():
    k = TokenKrypto(Fernet.generate_key().decode())
    daten = k.verschluesseln("geheim-123", email=EMAIL, dienst="zoho")
    assert b"geheim-123" not in daten
    assert k.entschluesseln(daten, email=EMAIL.upper(), dienst="zoho") == "geheim-123"


def test_wert_ist_an_person_und_dienst_gebunden():
    k = TokenKrypto(Fernet.generate_key().decode())
    daten = k.verschluesseln("geheim", email=EMAIL, dienst="zoho")
    with pytest.raises(EntschluesselnFehlgeschlagen):
        k.entschluesseln(daten, email="jemand@actago.de", dienst="zoho")
    with pytest.raises(EntschluesselnFehlgeschlagen):
        k.entschluesseln(daten, email=EMAIL, dienst="dracoon")


def test_schluesselwechsel_alter_schluessel_kann_noch_lesen():
    alt, neu = Fernet.generate_key().decode(), Fernet.generate_key().decode()
    daten = TokenKrypto(alt).verschluesseln("x", email=EMAIL, dienst="zoho")
    assert TokenKrypto(f"{neu},{alt}").entschluesseln(daten, email=EMAIL, dienst="zoho") == "x"
    with pytest.raises(EntschluesselnFehlgeschlagen):
        TokenKrypto(neu).entschluesseln(daten, email=EMAIL, dienst="zoho")


@pytest.mark.parametrize("schluessel", ["", "zu-kurz", "a" * 44])
def test_ungueltiger_schluessel(schluessel):
    with pytest.raises(SchluesselFehler):
        TokenKrypto(schluessel)


def test_test_und_live_starten_nicht_mit_dev_schluessel():
    cfg = Settings(env="staging", session_secret="s" * 32, db_passwort=SecretStr("pw"), zoho_client_id="1000.X",
                   zoho_client_secret=SecretStr("y"), zoho_redirect_uri="https://docutago-test.actago.info/auth/zoho/callback",
                   admin_panel_api_key=SecretStr("k"))
    with pytest.raises(RuntimeError, match="DOCUTAGO_TOKEN_SCHLUESSEL"):
        pruefen(cfg)
    cfg.token_schluessel = SecretStr(Fernet.generate_key().decode())
    pruefen(cfg)


# ---------------------------------------------------------------- Anmeldung speichern


def test_login_mit_refresh_token_wird_verschluesselt_gespeichert(cfg, uhr):
    tabelle = tokenspeicher.SpeicherTabelle()
    angemeldet(cfg, tabelle, uhr)
    eintrag = tabelle.lesen(EMAIL, "zoho")
    assert b"rt-1" not in eintrag.refresh_token and b"at-0" not in eintrag.access_token
    assert eintrag.scopes == settings.zoho_scopes
    assert eintrag.access_bis == uhr.jetzt + timedelta(hours=1)
    assert tokenspeicher.verbunden(cfg, EMAIL, tabelle=tabelle)


def test_login_ohne_refresh_token_braucht_einmal_zustimmung(cfg, uhr):
    tabelle = tokenspeicher.SpeicherTabelle()
    ohne = {"access_token": "at", "expires_in": 3600}
    assert tokenspeicher.anmeldung_speichern(cfg, EMAIL, ohne, tabelle=tabelle) == tokenspeicher.ZUSTIMMUNG_NOETIG
    angemeldet(cfg, tabelle, uhr)
    # Später ohne Refresh-Token: der gespeicherte bleibt, nur das Access-Token wird ersetzt
    assert tokenspeicher.anmeldung_speichern(cfg, EMAIL, ohne, tabelle=tabelle) == tokenspeicher.GESPEICHERT
    k = tokenspeicher.krypto_fuer(cfg)
    assert k.entschluesseln(tabelle.lesen(EMAIL, "zoho").refresh_token, email=EMAIL, dienst="zoho") == "rt-1"


def test_geaenderte_berechtigungen_brauchen_neue_zustimmung(cfg, uhr):
    tabelle = tokenspeicher.SpeicherTabelle()
    angemeldet(cfg, tabelle, uhr)
    cfg.zoho_scopes = cfg.zoho_scopes + ",ZohoCRM.modules.ALL"
    assert not tokenspeicher.verbunden(cfg, EMAIL, tabelle=tabelle)
    ohne = {"access_token": "at", "expires_in": 3600}
    assert tokenspeicher.anmeldung_speichern(cfg, EMAIL, ohne, tabelle=tabelle) == tokenspeicher.ZUSTIMMUNG_NOETIG


def test_neuer_refresh_token_gibt_den_alten_an_zoho_zurueck(cfg, uhr):
    tabelle = tokenspeicher.SpeicherTabelle()
    angemeldet(cfg, tabelle, uhr, refresh="rt-alt")
    zurueck = []
    tokenspeicher.anmeldung_speichern(cfg, EMAIL, {"access_token": "a", "refresh_token": "rt-neu"},
                                      widerrufen=zurueck.append, tabelle=tabelle)
    assert zurueck == ["rt-alt"]


def test_trennen_loescht_und_widerruft(cfg, uhr):
    tabelle = tokenspeicher.SpeicherTabelle()
    angemeldet(cfg, tabelle, uhr)
    zurueck = []
    assert tokenspeicher.trennen(cfg, EMAIL, widerrufen=zurueck.append, tabelle=tabelle)
    assert zurueck == ["rt-1"] and tabelle.lesen(EMAIL, "zoho") is None
    assert not tokenspeicher.trennen(cfg, EMAIL, tabelle=tabelle)


# ---------------------------------------------------------------- ZohoTokenDb (TokenStore)


def test_tokenstore_nutzt_gueltiges_access_token_ohne_zoho(cfg, uhr):
    tabelle, erneuerer = tokenspeicher.SpeicherTabelle(), Erneuerer()
    angemeldet(cfg, tabelle, uhr)
    store = tokenspeicher.ZohoTokenDb(EMAIL, cfg, tabelle=tabelle, refresher=erneuerer, jetzt=uhr)
    assert isinstance(store, ports.TokenStore)
    assert store.access_token("zoho") == "at-0"
    assert erneuerer.aufrufe == []


def test_tokenstore_erneuert_kurz_vor_ablauf_mit_dem_web_client(cfg, uhr):
    tabelle, erneuerer = tokenspeicher.SpeicherTabelle(), Erneuerer()
    angemeldet(cfg, tabelle, uhr)
    store = tokenspeicher.ZohoTokenDb(EMAIL, cfg, tabelle=tabelle, refresher=erneuerer, jetzt=uhr)
    uhr.jetzt += timedelta(minutes=56)  # weniger als 5 Minuten Rest
    assert store.access_token("zoho") == "access-1"
    token, kwargs = erneuerer.aufrufe[0]
    assert token == "rt-1" and kwargs["client_id"] == "1000.TEST" and kwargs["client_secret"] == "geheim"
    assert store.access_token("zoho") == "access-1"  # jetzt aus der Tabelle
    assert len(erneuerer.aufrufe) == 1


def test_erneuern_nach_401_holt_immer_ein_neues(cfg, uhr):
    tabelle, erneuerer = tokenspeicher.SpeicherTabelle(), Erneuerer()
    angemeldet(cfg, tabelle, uhr)
    store = tokenspeicher.ZohoTokenDb(EMAIL, cfg, tabelle=tabelle, refresher=erneuerer, jetzt=uhr)
    assert store.erneuern("zoho") == "access-1"


def test_ohne_anmeldung_oder_fuer_dracoon_token_fehlt(cfg, uhr):
    store = tokenspeicher.ZohoTokenDb(EMAIL, cfg, tabelle=tokenspeicher.SpeicherTabelle(), jetzt=uhr)
    with pytest.raises(ports.TokenFehlt):
        store.access_token("zoho")
    with pytest.raises(ports.TokenFehlt):
        store.access_token("dracoon")


def test_abgelehnter_refresh_token_wird_geloescht(cfg, uhr):
    tabelle = tokenspeicher.SpeicherTabelle()
    angemeldet(cfg, tabelle, uhr)

    def abgelehnt(*_a, **_k):
        raise ZohoTokenRefreshError("invalid_code")

    store = tokenspeicher.ZohoTokenDb(EMAIL, cfg, tabelle=tabelle, refresher=abgelehnt, jetzt=uhr)
    with pytest.raises(ports.TokenFehlt):
        store.erneuern("zoho")
    assert tabelle.lesen(EMAIL, "zoho") is None


def test_anderer_schluessel_heisst_neu_anmelden(cfg, uhr):
    tabelle = tokenspeicher.SpeicherTabelle()
    angemeldet(cfg, tabelle, uhr)
    store = tokenspeicher.ZohoTokenDb(EMAIL, cfg, tabelle=tabelle, krypto=TokenKrypto(Fernet.generate_key().decode()),
                                      jetzt=uhr)
    with pytest.raises(ports.TokenFehlt):
        store.access_token("zoho")


def test_zoho_client_aus_dem_kern_arbeitet_mit_dem_tokenstore(cfg, uhr):
    from unittest import mock

    from core.zoho.client import ZohoCRM
    from core.zoho.sitzung import ZohoSitzung

    tabelle = tokenspeicher.SpeicherTabelle()
    angemeldet(cfg, tabelle, uhr)
    sitzung = ZohoSitzung(tokenspeicher.ZohoTokenDb(EMAIL, cfg, tabelle=tabelle, refresher=Erneuerer(), jetzt=uhr))
    antwort = mock.Mock(status_code=200)
    antwort.json.return_value = {"data": [{"id": "1"}]}
    with mock.patch("core.zoho.client.requests.post", return_value=antwort) as post:
        assert ZohoCRM(sitzung.get_zoho_grant).crm_coql(sitzung, "select id from Accounts limit 1") == [{"id": "1"}]
    assert post.call_args.kwargs["headers"]["Authorization"] == "Zoho-oauthtoken at-0"


# ---------------------------------------------------------------- echte PostgreSQL


def test_migrationen_laufen_genau_einmal(pg_url):
    assert datenbank.migrieren(pg_url) == ["0001_oauth_tokens.sql", "0002_qualitago_tagesstand.sql"]
    assert datenbank.migrieren(pg_url) == []


def test_migrationsnamen_werden_geprueft(tmp_path):
    (tmp_path / "1_falsch.sql").write_text("select 1", encoding="utf-8")
    with pytest.raises(RuntimeError, match="ungültigem Namen"):
        datenbank.migrationen_auflisten(tmp_path)


def test_postgres_speichern_lesen_trennen(pg_url, cfg, uhr):
    datenbank.migrieren(pg_url)
    tabelle = tokenspeicher.PgTabelle(pg_url)
    angemeldet(cfg, tabelle, uhr)
    eintrag = tabelle.lesen(EMAIL, "zoho")
    assert eintrag.access_bis == uhr.jetzt + timedelta(hours=1)
    store = tokenspeicher.ZohoTokenDb(EMAIL, cfg, tabelle=tabelle, refresher=Erneuerer(), jetzt=uhr)
    assert store.access_token("zoho") == "at-0"
    uhr.jetzt += timedelta(hours=2)
    assert store.access_token("zoho") == "access-1"
    assert tokenspeicher.trennen(cfg, EMAIL, tabelle=tabelle)
    assert tabelle.lesen(EMAIL, "zoho") is None


def test_postgres_nur_ein_prozess_erneuert(pg_url, cfg, uhr):
    datenbank.migrieren(pg_url)
    tabelle = tokenspeicher.PgTabelle(pg_url)
    angemeldet(cfg, tabelle, uhr)
    uhr.jetzt += timedelta(hours=2)  # Access-Token abgelaufen
    erneuerer = Erneuerer(verzoegerung=0.3)
    ergebnisse = []

    def holen():
        store = tokenspeicher.ZohoTokenDb(EMAIL, cfg, tabelle=tokenspeicher.PgTabelle(pg_url),
                                          refresher=erneuerer, jetzt=uhr)
        ergebnisse.append(store.access_token("zoho"))

    threads = [threading.Thread(target=holen) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(erneuerer.aufrufe) == 1  # die Zeilensperre lässt nur einen Zoho fragen
    assert ergebnisse == ["access-1"] * 4


def test_postgres_nur_gueltige_dienste(pg_url):
    import psycopg

    datenbank.migrieren(pg_url)
    with psycopg.connect(pg_url) as conn, pytest.raises(psycopg.errors.CheckViolation):
        conn.execute("INSERT INTO oauth_tokens (email, dienst, refresh_token) VALUES ('a', 'x', 'y')")


def test_web_app_legt_beim_start_die_tabelle_an(pg_url, monkeypatch):
    import psycopg
    from fastapi.testclient import TestClient

    from web.app.main import app

    monkeypatch.setattr(settings, "database_url", pg_url)
    with TestClient(app):  # startet den Lebenszyklus der App (Migrationen)
        pass
    with psycopg.connect(pg_url) as conn:
        assert conn.execute("SELECT count(*) FROM schema_migrationen").fetchone()[0] == len(
            datenbank.migrationen_auflisten())
        conn.execute("SELECT 1 FROM oauth_tokens LIMIT 1")
        conn.execute("SELECT 1 FROM qualitago_tagesstand LIMIT 1")


def test_lokal_startet_die_app_auch_ohne_datenbank(monkeypatch):
    import psycopg
    from fastapi.testclient import TestClient

    from web.app.main import app

    monkeypatch.setattr(settings, "database_url", "postgresql://x:y@127.0.0.1:1/z")
    with TestClient(app) as client:  # env=dev: nur eine Warnung
        assert client.get("/login").status_code == 200
    monkeypatch.setattr(settings, "env", "staging")
    with pytest.raises(psycopg.OperationalError), TestClient(app):  # Test/Live: Start bricht ab
        pass
