"""Tests für Qualitago Q2: Tagesstand im Hintergrund laden (web/app/tagesstand.py, Seite /qualitago/tagesstand)."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from unittest import mock

import pytest
import requests
from fastapi.testclient import TestClient
from pydantic import SecretStr

from core.ports import TokenFehlt
from core.qm.headless_load import EmptyPortfolioError
from core.qm.published_snapshot import PublishedSnapshot
from core.tests.qm.test_daily_snapshot import build_snapshot
from web.app import datenbank, hintergrund, jobs, rechte, tagesstand, tokenspeicher
from web.app.main import app
from web.app.settings import Settings, settings

EMAIL = "max.muster@actago.de"


class Rueckmeldung:
    """Wie ``hintergrund.JobRueckmeldung``, nur zum Mitschreiben."""

    def __init__(self, abbruch=False):
        self.prozente: list[int] = []
        self.texte: list[str] = []
        self.abbruch = abbruch
        self.art = self.text = None

    def fortschritt(self, prozent):
        self.prozente.append(prozent)

    def status(self, text):
        self.texte.append(text)

    def abgebrochen(self):
        return self.abbruch

    def ergebnis(self, art, text):
        self.art, self.text = art, text
        return text


class Tokens:
    def __init__(self, fehlt=False):
        self.fehlt = fehlt
        self.abrufe = 0

    def access_token(self, dienst):
        self.abrufe += 1
        if self.fehlt:
            raise TokenFehlt(dienst)
        return "at"

    def erneuern(self, dienst):
        return "at-neu"


def veroeffentlicht(**aenderungen) -> PublishedSnapshot:
    snapshot = replace(build_snapshot(), **aenderungen)
    return PublishedSnapshot(snapshot=snapshot, business_date=date(2026, 12, 2),
                             created_at=datetime(2026, 12, 2, 8, 15, tzinfo=UTC), created_by=EMAIL)


def laden_mit(ergebnis=None, fehler=None, aufrufe=None):
    def laden(sitzung, **kwargs):
        if aufrufe is not None:
            aufrufe.append((sitzung, kwargs))
        kwargs["progress_cb"](40)
        kwargs["status_cb"]("CRM-Verkaufsprojekte werden geladen …")
        if fehler is not None:
            raise fehler
        return ergebnis or veroeffentlicht(source_deal_count=812, loaded_account_count=640)
    return laden


@pytest.fixture()
def cfg():
    return Settings(zoho_client_id="1000.TEST", zoho_client_secret=SecretStr("geheim"))


# ---------------------------------------------------------------- der Lauf


def test_laden_speichert_den_stand_im_format_der_tagesstand_datei(cfg, staende_im_speicher):
    rm, aufrufe = Rueckmeldung(), []
    text = tagesstand.laden_und_speichern(EMAIL, cfg, rm, tokens=Tokens(), laden=laden_mit(aufrufe=aufrufe),
                                          heute=date(2026, 12, 2))
    assert rm.art == hintergrund.OK
    assert text.startswith("Tagesstand vom 02.12.2026 geladen: 812 Verkaufsprojekte, 640 Kunden")
    assert rm.prozente == [40] and "CRM-Verkaufsprojekte werden geladen …" in rm.texte
    info = staende_im_speicher.neuester()
    assert (info.stichtag, info.erstellt_von, info.verkaufsprojekte, info.kunden, info.mit_dracoon) == (
        date(2026, 12, 2), EMAIL, 812, 640, False)
    gelesen = tagesstand.lesen(cfg, info.id)
    assert gelesen.business_date == date(2026, 12, 2)
    assert gelesen.snapshot.projects[0].project.name == "DS | Test"
    # wie die .exe: der Ladecode bekommt Stichtag, Rückmeldungen und Ersteller; DRACOON noch nicht (P0-09)
    _sitzung, kwargs = aufrufe[0]
    assert kwargs["business_date"] == date(2026, 12, 2)
    assert kwargs["dracoon_client"] is None and kwargs["created_by"] == EMAIL
    assert kwargs["cancel_flag"] == rm.abgebrochen


def test_ohne_zoho_anmeldung_klare_meldung_statt_absturz(cfg, staende_im_speicher):
    rm = Rueckmeldung()
    tagesstand.laden_und_speichern(EMAIL, cfg, rm, tokens=Tokens(fehlt=True), laden=laden_mit())
    assert rm.art == hintergrund.FEHLER and rm.text == tagesstand.TEXT_ZOHO_FEHLT
    assert staende_im_speicher.neuester() is None


def test_leeres_portfolio_wird_nicht_gespeichert(cfg, staende_im_speicher):
    rm = Rueckmeldung()
    tagesstand.laden_und_speichern(EMAIL, cfg, rm, tokens=Tokens(),
                                   laden=laden_mit(fehler=EmptyPortfolioError("Keine Verkaufsprojekte")))
    assert (rm.art, rm.text) == (hintergrund.FEHLER, "Keine Verkaufsprojekte")
    assert staende_im_speicher.neuester() is None


def test_abbruch_behaelt_den_bisherigen_stand(cfg, staende_im_speicher):
    tagesstand.laden_und_speichern(EMAIL, cfg, Rueckmeldung(), tokens=Tokens(), laden=laden_mit())
    vorher = staende_im_speicher.neuester()
    rm = Rueckmeldung(abbruch=True)
    tagesstand.laden_und_speichern(EMAIL, cfg, rm, tokens=Tokens(),
                                   laden=laden_mit(fehler=RuntimeError("Laden wurde abgebrochen")))
    assert rm.art == hintergrund.ABGEBROCHEN
    assert staende_im_speicher.neuester() == vorher


def test_unerwarteter_fehler_bleibt_ein_fehler(cfg):
    with pytest.raises(RuntimeError, match="kaputt"):
        tagesstand.laden_und_speichern(EMAIL, cfg, Rueckmeldung(), tokens=Tokens(),
                                       laden=laden_mit(fehler=RuntimeError("kaputt")))


def test_nur_die_letzten_staende_bleiben(cfg, staende_im_speicher):
    for _ in range(tagesstand.BEHALTEN + 3):
        tagesstand.laden_und_speichern(EMAIL, cfg, Rueckmeldung(), tokens=Tokens(), laden=laden_mit())
    assert len(staende_im_speicher.zeilen) == tagesstand.BEHALTEN


def test_kurzzeit_tokens_fragen_die_datenbank_nicht_bei_jeder_anfrage():
    innen, jetzt = Tokens(), [0.0]
    tokens = tokenspeicher.KurzzeitTokens(innen, uhr=lambda: jetzt[0])
    for _ in range(500):
        assert tokens.access_token("zoho") == "at"
    assert innen.abrufe == 1
    jetzt[0] += tokenspeicher.KurzzeitTokens.HALTEN_S + 1
    tokens.access_token("zoho")
    assert innen.abrufe == 2
    assert tokens.erneuern("zoho") == "at-neu" and tokens.access_token("zoho") == "at-neu"


def test_postgres_staende(pg_url):
    datenbank.migrieren(pg_url)
    staende = tagesstand.PgStaende(pg_url)
    assert staende.neuester() is None
    basis = tagesstand.TagesstandInfo(id=0, stichtag=date(2026, 12, 1), erstellt=datetime(2026, 12, 1, 7, tzinfo=UTC),
                                      erstellt_von=EMAIL, verkaufsprojekte=5, kunden=4, mit_dracoon=False, groesse=0)
    ids = [staende.speichern(replace(basis, erstellt=basis.erstellt + timedelta(hours=i)), f"daten-{i}".encode())
           for i in range(4)]
    neu = staende.neuester()
    assert neu.id == ids[-1] and neu.groesse == len(b"daten-3") and neu.kunden == 4
    assert staende.daten(ids[0]) == b"daten-0" and staende.daten(999999) is None
    assert staende.aufraeumen(behalten=2) == 2
    assert staende.daten(ids[0]) is None and staende.daten(ids[-1]) == b"daten-3"


# ---------------------------------------------------------------- Seite


class Antwort:
    def __init__(self, daten):
        self.status_code = 200
        self._daten = daten

    def json(self):
        return self._daten


@pytest.fixture(autouse=True)
def leerer_cache():
    rechte.cache_leeren()
    yield
    rechte.cache_leeren()


def angemeldet(monkeypatch, stufe="bearbeiten", *, zoho=True) -> TestClient:
    monkeypatch.setattr(settings, "admin_panel_api_key", SecretStr("ap-test"))
    zeilen = [{"viewKey": "docutago", "level": "lesen"}, {"viewKey": "qualitago", "level": stufe}]
    monkeypatch.setattr(requests, "get", mock.Mock(return_value=Antwort(zeilen)))
    if zoho:
        tokenspeicher.anmeldung_speichern(settings, EMAIL, {"access_token": "a", "refresh_token": "r",
                                                            "expires_in": 3600})
    client = TestClient(app)
    assert client.post("/login", data={"email": EMAIL}, follow_redirects=False).status_code == 303
    return client


def test_seite_ohne_stand_mit_knopf(monkeypatch):
    seite = angemeldet(monkeypatch).get("/qualitago/tagesstand")
    assert seite.status_code == 200
    assert "Im Web wurde noch kein Tagesstand geladen" in seite.text
    assert 'hx-post="/qualitago/tagesstand/laden"' in seite.text
    assert 'href="/qualitago/tagesstand"' in seite.text and 'aria-current="page"' in seite.text


def test_laden_startet_den_job_einmal_und_zeigt_fortschritt(monkeypatch, lauf_im_speicher):
    client = angemeldet(monkeypatch)
    antwort = client.post("/qualitago/tagesstand/laden")
    assert antwort.status_code == 200 and "<html" not in antwort.text
    assert lauf_im_speicher.gestartet == [(jobs.qualitago_tagesstand_laden, (EMAIL,), EMAIL)]
    assert 'hx-trigger="every 2s"' in antwort.text and "wartet auf den Worker" in antwort.text
    assert 'hx-post="/qualitago/tagesstand/abbrechen"' in antwort.text
    zweite = client.post("/qualitago/tagesstand/laden")
    assert "Es läuft bereits ein Ladevorgang" in zweite.text
    assert len(lauf_im_speicher.gestartet) == 1
    assert "Abbruch angefordert" in client.post("/qualitago/tagesstand/abbrechen").text


def test_abfrage_liefert_nur_den_block(monkeypatch, lauf_im_speicher):
    client = angemeldet(monkeypatch)
    client.post("/qualitago/tagesstand/laden")
    lauf_im_speicher.aktuell = replace(lauf_im_speicher.aktuell, prozent=57, text="Termine werden geladen …")
    block = client.get("/qualitago/tagesstand", headers={"HX-Request": "true"}).text
    assert "<html" not in block and "57 %" in block and "Termine werden geladen …" in block


def test_fertiger_lauf_zeigt_ergebnis_und_stand(monkeypatch, lauf_im_speicher, staende_im_speicher):
    client = angemeldet(monkeypatch)
    tagesstand.laden_und_speichern(EMAIL, settings, Rueckmeldung(), tokens=Tokens(), laden=laden_mit(),
                                   heute=date(2026, 12, 2))
    lauf_im_speicher.aktuell = hintergrund.LaufStand(
        job_id="j", laeuft=False, prozent=100, text="", gestartet_von=EMAIL,
        gestartet=datetime(2026, 12, 2, 7, 0), art=hintergrund.OK, ergebnis="Tagesstand vom 02.12.2026 geladen")
    seite = client.get("/qualitago/tagesstand").text
    assert 'hx-trigger="every 2s"' not in seite
    assert "ergebnis ok" in seite and "Tagesstand vom 02.12.2026 geladen" in seite
    assert "02.12.2026, 08:00 Uhr" in seite  # RQ-Zeit (UTC) in deutscher Zeit
    assert "<dd>812</dd>" in seite and "<dd>640</dd>" in seite and "02.12.2026" in seite


def test_ohne_zoho_anmeldung_kein_start(monkeypatch, lauf_im_speicher):
    client = angemeldet(monkeypatch, zoho=False)
    assert "braucht die Web-App deine Zoho-Anmeldung" in client.get("/qualitago/tagesstand").text
    antwort = client.post("/qualitago/tagesstand/laden")
    assert tagesstand.TEXT_ZOHO_FEHLT in antwort.text and lauf_im_speicher.gestartet == []


def test_nur_lesen_darf_nicht_laden(monkeypatch, lauf_im_speicher):
    client = angemeldet(monkeypatch, stufe="lesen")
    seite = client.get("/qualitago/tagesstand")
    assert seite.status_code == 200 and "mindestens „bearbeiten“" in seite.text
    assert 'hx-post="/qualitago/tagesstand/laden"' not in seite.text
    assert client.post("/qualitago/tagesstand/laden").status_code == 403
    assert client.post("/qualitago/tagesstand/abbrechen").status_code == 403
    assert lauf_im_speicher.gestartet == []


def test_groesse_lesbar():
    from web.app.qualitago import _groesse

    assert (_groesse(300), _groesse(48_000), _groesse(4_250_000)) == ("1 KB", "48 KB", "4,2 MB")
