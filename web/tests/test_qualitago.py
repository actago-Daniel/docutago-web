"""Tests für Qualitago im Web (web/app/qualitago.py) – Schritt Q1: Bereich und Prüfkatalog."""

from __future__ import annotations

from unittest import mock

import pytest
import requests
from fastapi.testclient import TestClient
from pydantic import SecretStr

from core.qm.reference_data import QUALITY_REQUIREMENTS
from web.app import qualitago, rechte
from web.app.main import app
from web.app.settings import settings


class Antwort:
    def __init__(self, status_code, daten):
        self.status_code = status_code
        self._daten = daten

    def json(self):
        return self._daten


@pytest.fixture(autouse=True)
def leerer_cache():
    rechte.cache_leeren()
    yield
    rechte.cache_leeren()


def angemeldet(rechte_zeilen=None, monkeypatch=None) -> TestClient:
    """Test-Anmeldung; ohne rechte_zeilen lokal alle Rechte (dev ohne Panel-Schlüssel)."""
    if rechte_zeilen is not None:
        monkeypatch.setattr(settings, "admin_panel_api_key", SecretStr("ap-test"))
        monkeypatch.setattr(requests, "get", mock.Mock(return_value=Antwort(200, rechte_zeilen)))
    else:
        monkeypatch.setattr(settings, "admin_panel_api_key", SecretStr(""))
    client = TestClient(app)
    assert client.post("/login", data={"email": "max.muster@actago.de"}, follow_redirects=False).status_code == 303
    return client


# ---------------------------------------------------------------- Katalog (ohne Seite)


def test_katalog_hat_alle_29_kriterien_aus_dem_kern():
    assert len(qualitago.KATALOG) == len(QUALITY_REQUIREMENTS) == 29
    assert qualitago.KATALOG[0].id == "1" and qualitago.KATALOG[0].kennzahl == "Ersttelefonat"


def test_filter_reihenfolge_wie_in_der_exe():
    assert qualitago.PROZESSE == ["Projektstart", "Flatrate", "Beraterwechsel", "Kunden-Offboarding", "Allgemein"]
    assert set(qualitago.QUELLEN) == {"CRM", "Projects", "my.actago"}


def test_filtern_nach_prozess_quelle_und_suche():
    nur_projects = qualitago.katalog_filtern(quelle="Projects")
    assert nur_projects and all(k.quelle == "Projects" for k in nur_projects)
    # sucht auch im Sollzustand: Kriterium 2 bezieht sich auf das Ersttelefonat
    assert [k.id for k in qualitago.katalog_filtern(suche="ersttelefonat")] == ["1", "2"]
    assert [k.id for k in qualitago.katalog_filtern(suche="ersttelefonat dauer")] == ["1"]
    assert qualitago.katalog_filtern(prozess="Projektstart", suche="gibt-es-nicht") == []
    assert len(qualitago.katalog_filtern()) == 29


# ---------------------------------------------------------------- Seiten


def test_einstieg_fuehrt_zum_katalog(monkeypatch):
    resp = angemeldet(monkeypatch=monkeypatch).get("/qualitago", follow_redirects=False)
    assert resp.status_code == 303 and resp.headers["location"] == "/qualitago/katalog"


def test_katalog_seite_zeigt_alle_kriterien_und_navigation(monkeypatch):
    seite = angemeldet(monkeypatch=monkeypatch).get("/qualitago/katalog")
    assert seite.status_code == 200
    assert "29 von 29 Kriterien" in seite.text
    assert "Ersttelefonat" in seite.text
    for titel in ("Dashboard", "Berater", "CRM-Portfolio", "Prüfkatalog"):
        assert titel in seite.text
    assert 'href="/qualitago/katalog"' in seite.text
    assert 'href="/qualitago/portfolio"' not in seite.text  # kommt erst in Q3
    assert 'href="/"' in seite.text  # Zurück zu Docutago


def test_filter_per_htmx_liefert_nur_die_tabelle(monkeypatch):
    client = angemeldet(monkeypatch=monkeypatch)
    resp = client.get("/qualitago/katalog", params={"suche": "Ersttelefonat"}, headers={"HX-Request": "true"})
    assert resp.status_code == 200
    assert "2 von 29 Kriterien" in resp.text
    assert "<html" not in resp.text and "Arbeitsbereiche" not in resp.text


def test_filter_auch_ohne_javascript_ueber_die_adresse(monkeypatch):
    seite = angemeldet(monkeypatch=monkeypatch).get("/qualitago/katalog?quelle=my.actago").text
    anzahl = len([z for z in QUALITY_REQUIREMENTS if z[5] == "my.actago"])
    assert f"{anzahl} von 29 Kriterien" in seite
    assert '<option value="my.actago" selected>' in seite


def test_ohne_anmeldung_zur_login_seite():
    resp = TestClient(app).get("/qualitago/katalog", follow_redirects=False)
    assert resp.status_code == 303 and resp.headers["location"] == "/login"


def test_ohne_recht_qualitago_kein_zugriff(monkeypatch):
    client = angemeldet([{"viewKey": "docutago", "level": "lesen"}], monkeypatch)
    resp = client.get("/qualitago/katalog")
    assert resp.status_code == 403
    assert "Qualitago" in resp.text and "mindestens" in resp.text
    assert client.get("/qualitago", follow_redirects=False).status_code == 403


def test_mit_recht_qualitago_lesen(monkeypatch):
    client = angemeldet([{"viewKey": "docutago", "level": "lesen"}, {"viewKey": "qualitago", "level": "lesen"}],
                        monkeypatch)
    assert client.get("/qualitago/katalog").status_code == 200
    start = client.get("/").text
    assert '<a class="kachel" href="/qualitago">' in start
