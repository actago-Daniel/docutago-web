"""Tests für die Übersicht (Startseite mit Modul-Kacheln) und die Seite /system."""

from __future__ import annotations

from unittest import mock

import pytest
import requests
from fastapi.testclient import TestClient
from pydantic import SecretStr

from web.app import module, rechte
from web.app.main import app
from web.app.settings import settings


class Antwort:
    def __init__(self, status_code, daten):
        self.status_code = status_code
        self._daten = daten

    def json(self):
        return self._daten


def zeile(key, level):
    return {"viewKey": key, "level": level}


@pytest.fixture(autouse=True)
def leerer_cache():
    rechte.cache_leeren()
    yield
    rechte.cache_leeren()


@pytest.fixture()
def panel(monkeypatch):
    monkeypatch.setattr(settings, "admin_panel_api_key", SecretStr("ap-test"))
    attrappe = mock.Mock(return_value=Antwort(200, [zeile("docutago", "lesen")]))
    monkeypatch.setattr(requests, "get", attrappe)
    return attrappe


def angemeldet(email="max.muster@actago.de") -> TestClient:
    client = TestClient(app)
    assert client.post("/login", data={"email": email}, follow_redirects=False).status_code == 303
    return client


# ---------------------------------------------------------------- Kacheln (ohne Seite)


def test_module_wie_in_der_exe_in_fester_reihenfolge():
    assert [m.titel for m in module.MODULE] == [
        "Basisinfo u. DL-Verzeichnis erstellen",
        "Basisinfo Einrichtungen importieren",
        "Tätigkeitsbericht erstellen",
        "Ordnerstruktur erstellen",
        "Dokumentenerstellung",
        "Qualitago QM-Bereich",
        "Dokumentenabgleich",
    ]
    assert len({m.key for m in module.MODULE}) == len(module.MODULE)


def test_jedes_modul_haengt_an_einem_bekannten_recht():
    for m in module.MODULE:
        assert m.recht in rechte.VIEW_KEYS, m.key
        assert m.stufe in rechte.STUFEN, m.key


def test_im_web_bisher_nur_qualitago():
    # Ändert sich mit jedem Modul, das ins Web umzieht
    aktiv = [k.modul.key for k in module.kacheln({v: "verwalten" for v in rechte.VIEW_KEYS}) if k.aktiv]
    assert aktiv == ["qualitago"]


def test_kacheln_nur_mit_recht():
    nur_docutago = [k.modul.key for k in module.kacheln({"docutago": "lesen"})]
    assert nur_docutago == ["basisinfo", "basisinfo_import", "taetigkeitsbericht", "dokumente"]
    mit_qm = [k.modul.key for k in module.kacheln({"docutago": "lesen", "qualitago": "lesen"})]
    assert "qualitago" in mit_qm and "abgleich" not in mit_qm and "ordnerstruktur" not in mit_qm


def test_aktive_kachel_mit_pfad(monkeypatch):
    qm = next(m for m in module.MODULE if m.key == "qualitago")
    ersatz = tuple(m if m.key != "qualitago" else module.Modul(**{**qm.__dict__, "pfad": "/qualitago"})
                   for m in module.MODULE)
    monkeypatch.setattr(module, "MODULE", ersatz)
    kachel = next(k for k in module.kacheln({"docutago": "lesen", "qualitago": "lesen"}) if k.modul.key == "qualitago")
    assert kachel.aktiv and kachel.hinweis == "Im Web verfügbar"


# ---------------------------------------------------------------- Seiten


def test_startseite_zeigt_alle_kacheln_lokal_ohne_panel(monkeypatch):
    monkeypatch.setattr(settings, "admin_panel_api_key", SecretStr(""))  # dev: alle Rechte
    seite = angemeldet().get("/")
    assert seite.status_code == 200
    for m in module.MODULE:
        assert m.titel in seite.text
    assert seite.text.count("Noch in der Docutago-.exe") == len(module.MODULE) - 1  # Qualitago ist im Web
    assert '<a class="kachel" href="/qualitago">' in seite.text
    assert "Test-Job starten" not in seite.text  # liegt jetzt auf /system
    assert 'href="/system"' in seite.text


def test_startseite_blendet_module_ohne_recht_aus(panel):
    panel.return_value = Antwort(200, [zeile("docutago", "lesen"), zeile("qualitago", "lesen")])
    seite = angemeldet().get("/").text
    assert "Qualitago QM-Bereich" in seite
    assert "Dokumentenabgleich" not in seite
    assert "Ordnerstruktur erstellen" not in seite


def test_aktive_kachel_ist_ein_link(monkeypatch):
    monkeypatch.setattr(settings, "admin_panel_api_key", SecretStr(""))
    ersatz = tuple(m if m.key != "qualitago" else module.Modul(**{**m.__dict__, "pfad": "/qualitago"})
                   for m in module.MODULE)
    monkeypatch.setattr(module, "MODULE", ersatz)
    seite = angemeldet().get("/").text
    assert '<a class="kachel" href="/qualitago">' in seite
    assert seite.count("Noch in der Docutago-.exe") == len(module.MODULE) - 1


def test_systemseite_braucht_anmeldung():
    resp = TestClient(app).get("/system", follow_redirects=False)
    assert resp.status_code == 303 and resp.headers["location"] == "/login"


def test_systemseite_zeigt_rechte(panel):
    seite = angemeldet().get("/system")
    assert seite.status_code == 200
    assert "Deine Rechte" in seite.text and "lesen" in seite.text
    assert 'aria-current="page"' in seite.text and 'href="/system"' in seite.text


# ---------------------------------------------------------------- Navigationsleiste


def test_leiste_zeigt_module_nach_recht_und_stand(panel):
    panel.return_value = Antwort(200, [zeile("docutago", "lesen"), zeile("qualitago", "lesen")])
    seite = angemeldet().get("/").text
    assert 'class="navleiste"' in seite
    assert '<a class="nl-eintrag" href="/qualitago"' in seite  # im Web: Link
    assert "Tätigkeitsbericht" in seite and '<span class="nl-chip">exe</span>' in seite  # noch in der .exe
    assert "Dokumentenabgleich" not in seite  # kein Recht → fehlt auch in der Leiste
    assert "Prüfkatalog" not in seite  # Unterseiten nur beim aktiven Modul


def test_leiste_zeigt_unterseiten_des_aktiven_moduls(monkeypatch):
    monkeypatch.setattr(settings, "admin_panel_api_key", SecretStr(""))
    seite = angemeldet().get("/qualitago/katalog").text
    assert '<a class="nl-eintrag offen" href="/qualitago"' in seite
    assert '<a class="nl-eintrag aktiv" href="/qualitago/katalog"' in seite
    assert "Beratervergleich" in seite and "folgt" in seite


def test_nav_daten_ohne_seite():
    from web.app.gemeinsam import nav_daten

    nav = nav_daten({"docutago": "lesen", "qualitago": "lesen"}, "qualitago/katalog")
    keys = [m["key"] for m in nav["module"]]
    assert keys == ["basisinfo", "basisinfo_import", "taetigkeitsbericht", "dokumente", "qualitago"]
    qm = nav["module"][-1]
    assert qm["offen"] and not qm["aktiv"]
    assert [u["key"] for u in qm["unterseiten"] if u["aktiv"]] == ["katalog"]
