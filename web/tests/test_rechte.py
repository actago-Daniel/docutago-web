"""Tests für die Rechte aus dem Admin-Panel (web/app/rechte.py). Das Panel wird nie wirklich aufgerufen."""

from __future__ import annotations

from unittest import mock

import pytest
import requests
from fastapi.testclient import TestClient
from pydantic import SecretStr

from web.app import rechte
from web.app.main import app
from web.app.settings import settings

PROJEKT = "7bd1e225-75d0-46dd-a07d-f92cbf152d9c"


class Antwort:
    def __init__(self, status_code, daten):
        self.status_code = status_code
        self._daten = daten

    def json(self):
        return self._daten


def zeile(key, level):
    return {"userId": "u", "viewId": "v", "projectId": PROJEKT, "viewKey": key, "level": level}


@pytest.fixture(autouse=True)
def leerer_cache():
    rechte.cache_leeren()
    yield
    rechte.cache_leeren()


@pytest.fixture()
def panel(monkeypatch):
    """Panel-Schlüssel gesetzt; requests.get wird durch eine Attrappe ersetzt."""
    monkeypatch.setattr(settings, "admin_panel_api_key", SecretStr("ap-test"))
    attrappe = mock.Mock(return_value=Antwort(200, [zeile("docutago", "bearbeiten")]))
    monkeypatch.setattr(requests, "get", attrappe)
    return attrappe


def anmelden(client, email="max.muster@actago.de"):
    return client.post("/login", data={"email": email}, follow_redirects=False)


# ---------------------------------------------------------------- Abfrage

def test_anfrage_wie_in_der_anleitung(panel):
    assert rechte.rechte_von("Max.Muster@actago.de", settings) == {"docutago": "bearbeiten"}
    aufruf = panel.call_args
    assert aufruf.args[0] == "https://intern-admin-panel.actago.de/api/permissions/effective"
    assert aufruf.kwargs["params"] == {"email": "max.muster@actago.de", "projectId": PROJEKT}
    assert aufruf.kwargs["headers"] == {"X-Api-Key": "ap-test"}


def test_unbekannte_stufe_zaehlt_als_lesen_und_hoechste_gilt(panel):
    panel.return_value = Antwort(200, [zeile("qualitago", "chef"), zeile("docutago", "lesen"),
                                       zeile("docutago", "verwalten"), {"kaputt": True}])
    assert rechte.rechte_von("a@actago.de", settings) == {"qualitago": "lesen", "docutago": "verwalten"}


def test_zwischenspeicher_je_person(panel):
    rechte.rechte_von("a@actago.de", settings)
    rechte.rechte_von("a@actago.de", settings)
    rechte.rechte_von("b@actago.de", settings)
    assert panel.call_count == 2


def test_zwischenspeicher_laeuft_ab(panel, monkeypatch):
    monkeypatch.setattr(settings, "admin_panel_cache_s", 0)
    rechte.rechte_von("a@actago.de", settings)
    rechte.rechte_von("a@actago.de", settings)
    assert panel.call_count == 2


def test_person_unbekannt(panel):
    panel.return_value = Antwort(404, {"message": "not found"})
    with pytest.raises(rechte.PersonUnbekannt):
        rechte.rechte_von("neu@actago.de", settings)


@pytest.mark.parametrize("status", [400, 401, 403, 500])
def test_fehler_vom_panel_heisst_kein_zugriff(panel, status):
    panel.return_value = Antwort(status, {})
    with pytest.raises(rechte.PanelNichtErreichbar):
        rechte.rechte_von("a@actago.de", settings)


def test_panel_nicht_erreichbar(panel):
    panel.side_effect = requests.ConnectionError("weg")
    with pytest.raises(rechte.PanelNichtErreichbar):
        rechte.rechte_von("a@actago.de", settings)


def test_ohne_schluessel_lokal_alle_rechte_sonst_kein_zugriff(monkeypatch):
    monkeypatch.setattr(settings, "admin_panel_api_key", SecretStr(""))
    assert rechte.darf(rechte.rechte_von("a@actago.de", settings), "verwaltung", "verwalten")
    monkeypatch.setattr(settings, "env", "production")
    with pytest.raises(rechte.PanelNichtErreichbar):
        rechte.rechte_von("a@actago.de", settings)


def test_darf_prueft_die_stufe():
    r = {"qualitago": "lesen", "docutago": "verwalten"}
    assert rechte.darf(r, "qualitago", "lesen")
    assert not rechte.darf(r, "qualitago", "bearbeiten")
    assert rechte.darf(r, "docutago", "bearbeiten")
    assert not rechte.darf(r, "ordnerstruktur", "lesen")


def test_view_liste_fuers_panel():
    liste = rechte.views_fuer_panel()
    assert [v["key"] for v in liste] == ["docutago", "qualitago", "dokumentenabgleich", "ordnerstruktur", "verwaltung"]
    assert all(set(v) == {"key", "label", "beschreibung"} for v in liste)


# ---------------------------------------------------------------- Seiten

def test_anmeldung_nur_mit_recht_docutago(panel):
    client = TestClient(app)
    panel.return_value = Antwort(200, [zeile("test", "verwalten")])
    resp = anmelden(client)
    assert resp.status_code == 403
    assert "Docutago" in resp.text and "mindestens" in resp.text


def test_anmeldung_person_im_panel_unbekannt(panel):
    panel.return_value = Antwort(404, {})
    resp = anmelden(TestClient(app))
    assert resp.status_code == 403
    assert "nicht als Benutzer angelegt" in resp.text


def test_systemseite_zeigt_rechte_und_job_knopf(panel):
    client = TestClient(app)
    assert anmelden(client).status_code == 303
    seite = client.get("/system")
    assert seite.status_code == 200
    assert "Deine Rechte" in seite.text and "bearbeiten" in seite.text
    assert "Test-Job starten" in seite.text


def test_entzug_wirkt_sofort_nach_ablauf_des_zwischenspeichers(panel, monkeypatch):
    client = TestClient(app)
    anmelden(client)
    monkeypatch.setattr(settings, "admin_panel_cache_s", 0)
    panel.return_value = Antwort(200, [])
    seite = client.get("/")
    assert seite.status_code == 403
    assert "Kein Zugriff" in seite.text


def test_nur_lesen_darf_keinen_job_starten(panel):
    client = TestClient(app)
    panel.return_value = Antwort(200, [zeile("docutago", "lesen")])
    anmelden(client)
    assert "Test-Job starten" not in client.get("/system").text
    resp = client.post("/jobs/demo", headers={"HX-Request": "true"})
    assert resp.status_code == 403
    assert "bearbeiten" in resp.text


def test_panel_weg_heisst_503(panel, monkeypatch):
    client = TestClient(app)
    anmelden(client)
    monkeypatch.setattr(settings, "admin_panel_cache_s", 0)
    panel.side_effect = requests.ConnectionError("weg")
    seite = client.get("/")
    assert seite.status_code == 503
    assert "Rechteprüfung nicht möglich" in seite.text
