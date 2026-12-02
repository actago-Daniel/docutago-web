"""Tests für den Zeitplan: Qualitago-Tagesstand jeden Morgen automatisch laden (web/app/zeitplan.py)."""

from __future__ import annotations

import threading
from datetime import date, datetime
from unittest import mock

import pytest
import requests
from fastapi.testclient import TestClient
from pydantic import SecretStr

from core.ports import FesteUhr
from web.app import jobs, rechte, tagesstand, tokenspeicher, zeitplan
from web.app.settings import Settings, pruefen, settings

EMAIL = "daniel.steinkirchner@actago.de"


class Redis:
    """Das Nötigste von redis: set (nx, ex) und exists."""

    def __init__(self):
        self.werte: dict[str, str] = {}

    def set(self, schluessel, wert, nx=False, ex=None):
        if nx and schluessel in self.werte:
            return None
        self.werte[schluessel] = wert
        return True

    def exists(self, schluessel):
        return int(schluessel in self.werte)


def cfg(email=EMAIL, zeit="07:00") -> Settings:
    return Settings(qualitago_autolauf=email, qualitago_autolauf_zeit=zeit)


def um(stunde, minute=0, tag=2) -> FesteUhr:
    return FesteUhr(datetime(2026, 12, tag, stunde, minute))


def info(stichtag) -> tagesstand.TagesstandInfo:
    return tagesstand.TagesstandInfo(id=0, stichtag=stichtag, erstellt=datetime(2026, 12, 1, 7, 5).astimezone(),
                                     erstellt_von=EMAIL, verkaufsprojekte=1, kunden=1, mit_dracoon=False, groesse=0)


def test_ohne_email_aus(lauf_im_speicher):
    assert zeitplan.plan(cfg(email="")) is None
    assert zeitplan.pruefen(cfg(email=""), Redis(), uhr=um(8)) == zeitplan.AUS
    assert lauf_im_speicher.gestartet == []


def test_startet_um_7_genau_einmal_mit_der_eingestellten_anmeldung(lauf_im_speicher):
    r = Redis()
    assert zeitplan.pruefen(cfg(), r, uhr=um(6, 59)) == zeitplan.NOCH_NICHT
    assert zeitplan.pruefen(cfg(), r, uhr=um(7, 0)) == zeitplan.GESTARTET
    assert lauf_im_speicher.gestartet == [(jobs.qualitago_tagesstand_laden, (EMAIL,), EMAIL, "automatisch")]
    assert lauf_im_speicher.aktuell.automatisch
    lauf_im_speicher.aktuell = None  # Lauf ist fertig
    assert zeitplan.pruefen(cfg(), r, uhr=um(7, 30)) == zeitplan.ERLEDIGT
    assert zeitplan.pruefen(cfg(), r, uhr=um(7, 0, tag=3)) == zeitplan.GESTARTET  # nächster Tag
    assert len(lauf_im_speicher.gestartet) == 2


def test_nicht_wenn_es_heute_schon_einen_stand_gibt(lauf_im_speicher, staende_im_speicher):
    staende_im_speicher.speichern(info(date(2026, 12, 2)), b"x")
    assert zeitplan.pruefen(cfg(), Redis(), uhr=um(7)) == zeitplan.SCHON_DA
    assert lauf_im_speicher.gestartet == []
    # ein Stand von gestern zählt nicht
    staende_im_speicher.zeilen.clear()
    staende_im_speicher.speichern(info(date(2026, 12, 1)), b"x")
    assert zeitplan.pruefen(cfg(), Redis(), uhr=um(7)) == zeitplan.GESTARTET


def test_wird_nachgeholt_wenn_der_worker_um_7_nicht_lief(lauf_im_speicher):
    assert zeitplan.pruefen(cfg(), Redis(), uhr=um(14, 20)) == zeitplan.GESTARTET


def test_laeuft_schon_ein_lauf_wird_kein_zweiter_gestartet(lauf_im_speicher):
    lauf_im_speicher.starten(jobs.qualitago_tagesstand_laden, "jemand@actago.de", email="jemand@actago.de")
    assert zeitplan.pruefen(cfg(), Redis(), uhr=um(7)) == zeitplan.LIEF_SCHON
    assert len(lauf_im_speicher.gestartet) == 1


def test_zwei_worker_starten_nur_einmal(lauf_im_speicher):
    r = Redis()
    assert zeitplan.pruefen(cfg(), r, uhr=um(7)) == zeitplan.GESTARTET
    lauf_im_speicher.aktuell = None
    assert zeitplan.pruefen(cfg(), r, uhr=um(7)) == zeitplan.ERLEDIGT
    assert len(lauf_im_speicher.gestartet) == 1


def test_andere_uhrzeit(lauf_im_speicher):
    assert zeitplan.pruefen(cfg(zeit="6:30"), Redis(), uhr=um(6, 29)) == zeitplan.NOCH_NICHT
    assert zeitplan.pruefen(cfg(zeit="6:30"), Redis(), uhr=um(6, 30)) == zeitplan.GESTARTET


@pytest.mark.parametrize(("email", "zeit", "meldung"), [
    ("jemand@gmail.com", "07:00", "DOCUTAGO_QUALITAGO_AUTOLAUF "),
    (EMAIL, "7 Uhr", "DOCUTAGO_QUALITAGO_AUTOLAUF_ZEIT"),
    (EMAIL, "24:00", "DOCUTAGO_QUALITAGO_AUTOLAUF_ZEIT"),
])
def test_falsche_werte_werden_beim_start_gemeldet(email, zeit, meldung):
    with pytest.raises(RuntimeError, match=meldung):
        pruefen(Settings(env="production", qualitago_autolauf=email, qualitago_autolauf_zeit=zeit))


def test_faden_laeuft_und_haelt_an(monkeypatch):
    aufrufe = []
    monkeypatch.setattr(zeitplan, "pruefen", lambda *a, **k: aufrufe.append(1) or zeitplan.NOCH_NICHT)
    halt = threading.Event()
    faden = zeitplan.im_hintergrund_starten(cfg(), Redis(), halt=halt)
    for _ in range(50):
        if aufrufe:
            break
        threading.Event().wait(0.02)
    halt.set()
    faden.join(timeout=2)
    assert aufrufe and not faden.is_alive()
    assert zeitplan.im_hintergrund_starten(cfg(email=""), Redis()) is None


def test_fehler_halten_den_zeitplan_nicht_an(monkeypatch, caplog):
    aufrufe = []

    def kaputt(*_a, **_k):
        aufrufe.append(1)
        raise ConnectionError("redis weg")

    monkeypatch.setattr(zeitplan, "pruefen", kaputt)
    monkeypatch.setattr(zeitplan, "PRUEFEN_ALLE_S", 0.01)
    halt = threading.Event()
    faden = zeitplan.im_hintergrund_starten(cfg(), Redis(), halt=halt)
    for _ in range(100):
        if len(aufrufe) >= 2:
            break
        threading.Event().wait(0.02)
    halt.set()
    faden.join(timeout=2)
    assert len(aufrufe) >= 2 and "Prüfung fehlgeschlagen" in caplog.text


# ---------------------------------------------------------------- Anzeige auf der Seite


class Antwort:
    status_code = 200

    def json(self):
        return [{"viewKey": "docutago", "level": "lesen"}, {"viewKey": "qualitago", "level": "bearbeiten"}]


def test_seite_zeigt_den_zeitplan_und_automatische_laeufe(monkeypatch, lauf_im_speicher):
    from web.app.main import app

    rechte.cache_leeren()
    monkeypatch.setattr(settings, "admin_panel_api_key", SecretStr("ap-test"))
    monkeypatch.setattr(requests, "get", mock.Mock(return_value=Antwort()))
    tokenspeicher.anmeldung_speichern(settings, EMAIL, {"access_token": "a", "refresh_token": "r", "expires_in": 3600})
    client = TestClient(app)
    client.post("/login", data={"email": EMAIL})
    assert "Automatisch:" not in client.get("/qualitago/tagesstand").text
    monkeypatch.setattr(settings, "qualitago_autolauf", EMAIL)
    seite = client.get("/qualitago/tagesstand").text
    assert f"täglich um 07:00 Uhr mit der Zoho-Anmeldung von {EMAIL}" in seite
    lauf_im_speicher.starten(jobs.qualitago_tagesstand_laden, EMAIL, email=EMAIL, automatisch=True)
    assert "Automatisch gestartet" in client.get("/qualitago/tagesstand").text
    rechte.cache_leeren()
