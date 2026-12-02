"""Hintergrundjobs (laufen im Worker-Container, nicht im Webprozess)."""

from __future__ import annotations

import time

from rq import get_current_job


def demo_job(seconds: int = 10) -> str:
    """Test-Job: zählt hoch und meldet Fortschritt, wie später z. B. „Dokumente erstellen“."""
    job = get_current_job()
    for step in range(1, seconds + 1):
        time.sleep(1)
        if job is not None:
            job.meta["progress"] = int(step * 100 / seconds)
            job.meta["text"] = f"Schritt {step} von {seconds}"
            job.save_meta()
    return f"Test-Job nach {seconds} Sekunden fertig."


def qualitago_tagesstand_laden(email: str) -> str:
    """Qualitago-Tagesstand mit der Zoho-Anmeldung von ``email`` laden (Warteschlange „lang“)."""
    from . import tagesstand
    from .hintergrund import JobRueckmeldung
    from .settings import settings

    rueckmeldung = JobRueckmeldung()
    try:
        return tagesstand.laden_und_speichern(email, settings, rueckmeldung)
    finally:
        rueckmeldung.freigeben()
