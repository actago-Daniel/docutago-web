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
    assert "<title>[TEST] Docutago</title>" in seite

    monkeypatch.setattr(settings, "env", "production")
    seite = client.get("/login").text
    assert "TESTUMGEBUNG" not in seite
    assert "<title>Docutago</title>" in seite


def test_health_meldet_503_ohne_dienste(monkeypatch):
    # Ohne erreichbare Datenbank und redis darf /health nie 200 liefern (Uptime Kuma, Docker-Healthcheck)
    monkeypatch.setattr(settings, "database_url", "postgresql://x:y@127.0.0.1:1/z")
    resp = TestClient(app).get("/health")
    assert resp.status_code == 503
    assert resp.json()["datenbank"] is False
