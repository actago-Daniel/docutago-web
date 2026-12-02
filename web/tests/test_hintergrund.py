"""Tests für Hintergrundläufe (web/app/hintergrund.py) mit echtem redis und RQ-Worker im Testprozess."""

from __future__ import annotations

import secrets

import pytest
import redis
from rq import Queue, SimpleWorker

from web.app import hintergrund
from web.app.hintergrund import ABGEBROCHEN, FEHLER, OK, EinzelLauf, JobRueckmeldung

EMAIL = "max.muster@actago.de"


# Job-Funktionen (der Worker im Testprozess ruft sie über ihren Namen auf)

def zaehlen(schritte: int) -> str:
    rm = JobRueckmeldung()
    try:
        for i in range(1, schritte + 1):
            if rm.abgebrochen():
                return rm.ergebnis(ABGEBROCHEN, "abgebrochen")
            rm.fortschritt(i * 100 // schritte)
            rm.status(f"Schritt {i}")
        return rm.ergebnis(OK, f"{schritte} Schritte fertig")
    finally:
        rm.freigeben()


def kaputt() -> str:
    raise ValueError("unerwartet")


@pytest.fixture()
def umgebung(redis_url):
    conn = redis.Redis.from_url(redis_url)
    marke = secrets.token_hex(4)
    queue = Queue(f"test-{marke}", connection=conn)
    lauf = EinzelLauf(f"test-{marke}", queue=queue, timeout_s=60)
    yield conn, queue, lauf
    for schluessel in conn.scan_iter(f"*{marke}*"):
        conn.delete(schluessel)
    for job_id in queue.get_job_ids():
        conn.delete(f"rq:job:{job_id}")


def abarbeiten(queue):
    SimpleWorker([queue], connection=queue.connection).work(burst=True)


def test_nur_ein_lauf_gleichzeitig(umgebung):
    _conn, _queue, lauf = umgebung
    assert lauf.stand() is None
    stand, neu = lauf.starten(zaehlen, 3, email=EMAIL)
    assert neu and stand.laeuft and stand.gestartet_von == EMAIL
    assert stand.text == "wartet auf den Worker …"
    zweiter, neu = lauf.starten(zaehlen, 3, email="jemand.anders@actago.de")
    assert not neu and zweiter.job_id == stand.job_id


def test_lauf_meldet_fortschritt_und_ergebnis_und_gibt_frei(umgebung):
    conn, queue, lauf = umgebung
    stand, _ = lauf.starten(zaehlen, 4, email=EMAIL)
    abarbeiten(queue)
    fertig = lauf.stand()
    assert fertig.job_id == stand.job_id and not fertig.laeuft
    assert (fertig.art, fertig.ergebnis, fertig.prozent) == (OK, "4 Schritte fertig", 100)
    assert conn.get(hintergrund._sperre(lauf.name)) is None
    _neuer, neu = lauf.starten(zaehlen, 1, email=EMAIL)
    assert neu


def test_abbrechen(umgebung):
    conn, queue, lauf = umgebung
    stand, _ = lauf.starten(zaehlen, 5, email=EMAIL)
    assert lauf.abbrechen()
    assert lauf.stand().abbruch_angefordert
    abarbeiten(queue)
    fertig = lauf.stand()
    assert (fertig.art, fertig.ergebnis) == (ABGEBROCHEN, "abgebrochen")
    assert not conn.exists(hintergrund._abbruch(stand.job_id))
    assert not lauf.abbrechen()  # nichts mehr zu tun


def test_absturz_im_job_wird_als_fehler_gezeigt_und_gibt_frei(umgebung):
    conn, queue, lauf = umgebung
    lauf.starten(kaputt, email=EMAIL)
    abarbeiten(queue)
    fertig = lauf.stand()
    assert fertig.art == FEHLER and "unerwarteten Fehler" in fertig.ergebnis
    assert conn.get(hintergrund._sperre(lauf.name)) is None


def test_rueckmeldung_ohne_job_tut_nichts():
    rm = JobRueckmeldung(job=None)
    rm.fortschritt(50)
    rm.status("x")
    rm.freigeben()
    assert rm.abgebrochen() is False and rm.ergebnis(OK, "gut") == "gut"
