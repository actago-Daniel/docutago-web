"""Start des Worker-Containers: RQ-Worker für die Warteschlangen „schnell“ und „lang“ plus Zeitplan.

Aufruf (docker-compose*.yml, deploy/compose.dev.yaml):  python -m web.app.worker

Ersetzt ``rq worker schnell lang``: zusätzlich läuft hier der Zeitplan (web/app/zeitplan.py),
der den Qualitago-Tagesstand jeden Morgen automatisch lädt.
"""

from __future__ import annotations

import logging

import redis
from rq import Worker

from . import zeitplan
from .hintergrund import queue_fast, queue_lang
from .settings import settings


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    # eigene Verbindung ohne kurze Zeitgrenze: der Worker wartet blockierend auf neue Jobs
    conn = redis.Redis.from_url(settings.redis_url)
    zeitplan.im_hintergrund_starten(settings, conn)
    Worker([queue_fast.name, queue_lang.name], connection=conn).work(logging_level="INFO")


if __name__ == "__main__":
    main()
