"""Hintergrundläufe über redis/RQ: Warteschlangen, „nur ein Lauf gleichzeitig“, Fortschritt, Abbruch.

Lange Läufe (z. B. Qualitago-Tagesstand, mehrere Minuten) laufen in der Warteschlange
``lang`` im Worker-Container. Für so einen Lauf gibt es einen ``EinzelLauf``:

* ``starten``   – reiht den Job ein, wenn nicht schon einer läuft (Sperre in redis,
                  ``SET NX``); sonst bekommt man den laufenden zurück.
* ``stand``     – Fortschritt, Text, Ergebnis des laufenden oder zuletzt beendeten Laufs.
* ``abbrechen`` – setzt eine Markierung, die der Job regelmäßig abfragt (wie der
                  Abbrechen-Knopf in der .exe: der Lauf hört an der nächsten Stelle auf).

Im Job meldet ``JobRueckmeldung`` Fortschritt und Text (``job.meta``) und fragt den
Abbruch ab. Stürzt der Worker ab, gibt ``stand`` die Sperre frei, sobald RQ den Job
nicht mehr als laufend führt; spätestens läuft sie nach ``timeout + 15 min`` ab.
"""

from __future__ import annotations

import logging
import time
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

import redis
from rq import Queue, get_current_job
from rq.exceptions import NoSuchJobError
from rq.job import Job

from .settings import settings

LOGGER = logging.getLogger(__name__)

redis_conn = redis.Redis.from_url(settings.redis_url, socket_connect_timeout=3, socket_timeout=5)
queue_fast = Queue("schnell", connection=redis_conn)
queue_lang = Queue("lang", connection=redis_conn)

# Wie lange das Ergebnis eines Laufs sichtbar bleibt
ERGEBNIS_HALTEN_S = 24 * 3600

# Ergebnis-Arten (job.meta["art"]); ein unerwarteter Fehler im Job ergibt "fehler"
OK = "ok"
FEHLER = "fehler"
ABGEBROCHEN = "abgebrochen"


def _sperre(name: str) -> str:
    return f"docutago:lauf:{name}"


def _letzter(name: str) -> str:
    return f"docutago:lauf:{name}:letzter"


def _abbruch(job_id: str) -> str:
    return f"docutago:abbruch:{job_id}"


@dataclass(frozen=True)
class LaufStand:
    job_id: str
    laeuft: bool
    prozent: int
    text: str
    gestartet_von: str
    gestartet: datetime | None
    art: str = ""  # OK / FEHLER / ABGEBROCHEN, sobald der Lauf beendet ist
    ergebnis: str = ""
    abbruch_angefordert: bool = False
    automatisch: bool = False  # vom Zeitplan gestartet (web/app/zeitplan.py)


class Laeufe(Protocol):
    """Schnittstelle von ``EinzelLauf`` (Tests nutzen eine Fassung im Speicher)."""

    def stand(self) -> LaufStand | None: ...

    def starten(self, funktion, *args, email: str, automatisch: bool = False) -> tuple[LaufStand, bool]: ...

    def abbrechen(self) -> bool: ...


class EinzelLauf:
    def __init__(self, name: str, *, queue: Queue | None = None, timeout_s: int = 3600):
        self.name = name
        self._queue = queue or queue_lang
        self._redis = self._queue.connection
        self._timeout_s = timeout_s

    # -- lesen

    def _job(self, job_id: str | None) -> Job | None:
        if not job_id:
            return None
        try:
            return Job.fetch(job_id.decode() if isinstance(job_id, bytes) else job_id, connection=self._redis)
        except NoSuchJobError:
            return None

    def _stand_aus(self, job: Job) -> LaufStand:
        status = job.get_status(refresh=True)
        meta = job.get_meta(refresh=True)
        laeuft = status in ("queued", "started", "deferred", "scheduled")
        art, ergebnis = meta.get("art", ""), meta.get("ergebnis", "")
        if not laeuft and not art:
            art = OK if status == "finished" else FEHLER
            ergebnis = (job.return_value() if status == "finished" else None) or (
                "Der Lauf ist mit einem unerwarteten Fehler beendet worden – Details im Worker-Log."
            )
        text = meta.get("text") or ("wartet auf den Worker …" if status == "queued" else "")
        return LaufStand(
            job_id=job.id, laeuft=laeuft, prozent=int(meta.get("progress", 0)), text=text,
            gestartet_von=meta.get("user", ""), gestartet=job.enqueued_at, art=art, ergebnis=str(ergebnis),
            abbruch_angefordert=bool(self._redis.exists(_abbruch(job.id))),
            automatisch=bool(meta.get("automatisch")),
        )

    def stand(self) -> LaufStand | None:
        """Der laufende Lauf, sonst der zuletzt beendete (bis 24 h), sonst None."""
        job_id = self._redis.get(_sperre(self.name))
        job = self._job(job_id)
        if job is not None:
            stand = self._stand_aus(job)
            if stand.laeuft:
                return stand
        if job_id is not None:  # beendet oder verschwunden: Sperre frei machen
            self._freigeben(job_id)
        letzter = self._job(self._redis.get(_letzter(self.name)))
        return self._stand_aus(letzter) if letzter is not None else None

    # -- steuern

    def _freigeben(self, job_id) -> None:
        wert = job_id if isinstance(job_id, bytes) else str(job_id).encode()
        if self._redis.get(_sperre(self.name)) == wert:
            self._redis.delete(_sperre(self.name))

    def starten(self, funktion, *args, email: str, automatisch: bool = False) -> tuple[LaufStand, bool]:
        """Startet den Lauf; läuft schon einer, kommt dieser zurück (zweiter Wert False)."""
        laufend = self.stand()
        if laufend is not None and laufend.laeuft:
            return laufend, False
        job_id = uuid.uuid4().hex
        if not self._redis.set(_sperre(self.name), job_id, nx=True, ex=self._timeout_s + 900):
            laufend = self.stand()
            if laufend is not None and laufend.laeuft:
                return laufend, False
        try:
            job = self._queue.enqueue(
                funktion, *args, job_id=job_id, job_timeout=self._timeout_s,
                result_ttl=ERGEBNIS_HALTEN_S, failure_ttl=ERGEBNIS_HALTEN_S,
                meta={"user": email, "lauf": self.name, "progress": 0, "automatisch": automatisch},
            )
        except Exception:
            self._freigeben(job_id)
            raise
        self._redis.set(_letzter(self.name), job_id, ex=ERGEBNIS_HALTEN_S)
        LOGGER.info("Lauf %s gestartet von %s%s (Job %s)", self.name, email,
                    " (Zeitplan)" if automatisch else "", job_id)
        return self._stand_aus(job), True

    def abbrechen(self) -> bool:
        stand = self.stand()
        if stand is None or not stand.laeuft:
            return False
        self._redis.set(_abbruch(stand.job_id), "1", ex=self._timeout_s + 900)
        return True


# ---------------------------------------------------------------- im Job (Worker)


class Rueckmeldung(Protocol):
    def fortschritt(self, prozent: int) -> None: ...

    def status(self, text: str) -> None: ...

    def abgebrochen(self) -> bool: ...

    def ergebnis(self, art: str, text: str) -> str: ...


class JobRueckmeldung:
    """Fortschritt/Text nach ``job.meta``, Abbruch aus redis – höchstens alle 0,5 s bzw. 1 s."""

    def __init__(self, job: Job | None = None, *, uhr=time.monotonic):
        self._job = job or get_current_job()
        self._uhr = uhr
        self._gespeichert = 0.0
        self._geprueft = 0.0
        self._abgebrochen = False

    def _speichern(self, *, sofort: bool = False) -> None:
        if self._job is None:
            return
        jetzt = self._uhr()
        if sofort or jetzt - self._gespeichert >= 0.5:
            self._job.save_meta()
            self._gespeichert = jetzt

    def fortschritt(self, prozent: int) -> None:
        if self._job is None:
            return
        prozent = max(0, min(100, int(prozent)))
        if prozent != self._job.meta.get("progress"):
            self._job.meta["progress"] = prozent
            self._speichern()

    def status(self, text: str) -> None:
        if self._job is None:
            return
        self._job.meta["text"] = str(text)
        self._speichern()

    def abgebrochen(self) -> bool:
        if self._abgebrochen or self._job is None:
            return self._abgebrochen
        jetzt = self._uhr()
        if jetzt - self._geprueft >= 1.0:
            self._geprueft = jetzt
            self._abgebrochen = bool(self._job.connection.exists(_abbruch(self._job.id)))
        return self._abgebrochen

    def ergebnis(self, art: str, text: str) -> str:
        if self._job is not None:
            self._job.meta.update({"art": art, "ergebnis": text, "progress": 100 if art == OK else
                                   self._job.meta.get("progress", 0)})
            self._speichern(sofort=True)
        return text

    def freigeben(self) -> None:
        """Am Ende des Jobs: Sperre und Abbruch-Markierung entfernen."""
        if self._job is None:
            return
        name = self._job.meta.get("lauf")
        conn = self._job.connection
        if name and conn.get(_sperre(name)) == self._job.id.encode():
            conn.delete(_sperre(name))
        conn.delete(_abbruch(self._job.id))
