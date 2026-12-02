"""Tests für die Basis: Testbalken je Umgebung, /health ohne Datenbank."""

from __future__ import annotations

from fastapi.testclient import TestClient

from web.app.main import app
from web.app.settings import settings


def test_testbalken_nur_in_der_testumgebung(monkeypatch):
    client = TestClient(app)
    monkeypatch.setattr(settings, "env", "staging")
    seite = client.get("/login").text
    assert "TESTUMGEBUNG" in seite
    assert "<title>[TEST] Anmelden – Docutago</title>" in seite
    assert "data-test" in seite  # Balken fest oben, Leiste rutscht darunter

    monkeypatch.setattr(settings, "env", "production")
    seite = client.get("/login").text
    assert "TESTUMGEBUNG" not in seite
    assert "<title>Anmelden – Docutago</title>" in seite
    assert "data-test" not in seite


def test_logo_und_tab_symbol(monkeypatch):
    seite = TestClient(app).get("/login").text
    assert 'src="/static/bilder/docutago-logo.png"' in seite
    assert 'href="/static/bilder/favicon.ico"' in seite
    for datei in ("bilder/docutago-logo.png", "bilder/docutago-symbol.png", "bilder/favicon.ico",
                  "bilder/favicon-32.png", "bilder/apple-touch-icon.png", "docutago.css", "navleiste.css", "navleiste.js"):
        assert TestClient(app).get(f"/static/{datei}").status_code == 200, datei


def test_health_meldet_503_ohne_dienste(monkeypatch):
    # Ohne erreichbare Datenbank und redis darf /health nie 200 liefern (Uptime Kuma, Docker-Healthcheck)
    monkeypatch.setattr(settings, "database_url", "postgresql://x:y@127.0.0.1:1/z")
    resp = TestClient(app).get("/health")
    assert resp.status_code == 503
    assert resp.json()["datenbank"] is False


def test_datenbank_adresse_aus_teilen(monkeypatch):
    from pydantic import SecretStr

    from web.app.settings import Settings

    monkeypatch.setenv("POSTGRES_PASSWORD", "ge:heim/1")
    monkeypatch.setenv("DOCUTAGO_DB_HOST", "db")
    cfg = Settings()
    assert cfg.db_passwort == SecretStr("ge:heim/1")
    assert cfg.datenbank_url == "postgresql://docutago:ge%3Aheim%2F1@db:5432/docutago"


def test_server_startet_nicht_mit_entwicklungswerten():
    import pytest
    from pydantic import SecretStr

    from web.app.settings import Settings, pruefen

    cfg = Settings(env="production")
    with pytest.raises(RuntimeError) as fehler:
        pruefen(cfg)
    for name in ("DOCUTAGO_SESSION_SECRET", "POSTGRES_PASSWORD", "DOCUTAGO_ZOHO_CLIENT_ID", "AP_ACCESS_KEY",
                 "DOCUTAGO_TOKEN_SCHLUESSEL"):
        assert name in str(fehler.value)

    ok = Settings(env="production", session_secret="x" * 64, db_passwort=SecretStr("p" * 32),
                  zoho_client_id="1000.X", zoho_client_secret=SecretStr("s"),
                  zoho_redirect_uri="https://docutago.actago.info/auth/zoho/callback",
                  admin_panel_api_key=SecretStr("ap"),
                  token_schluessel=SecretStr("q2Wn3W4o7mJwG7yXxYyB0p6s1tV9eK8cH5dL2fA3gZ0="))
    pruefen(ok)  # wirft nicht
