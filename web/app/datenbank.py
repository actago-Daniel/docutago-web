"""Datenbank: Verbindung und Migrationen.

Migrationen sind schlichte SQL-Dateien in ``web/app/migrationen`` (``0001_name.sql``,
``0002_name.sql`` …), angewendet in Zahlenreihenfolge, jede genau einmal. Welche schon
gelaufen sind, steht in der Tabelle ``schema_migrationen``. Die Web-App wendet fehlende
Migrationen beim Start an; eine Sperre (Advisory Lock) verhindert, dass zwei Prozesse
das gleichzeitig tun. Eine einmal ausgerollte Migration wird nie geändert – Änderungen
kommen als neue Datei.

(Der Plan nannte Alembic. Alembic bringt SQLAlchemy mit, das die App sonst nicht
braucht; reine SQL-Dateien sind hier einfacher zu lesen und zu prüfen.)
"""

from __future__ import annotations

import logging
import re
from pathlib import Path

import psycopg

LOGGER = logging.getLogger("docutago.datenbank")

MIGRATIONEN = Path(__file__).parent / "migrationen"
_SPERRE = 4_711_2026  # beliebige feste Zahl für pg_advisory_lock
_DATEINAME = re.compile(r"^(\d{4})_[a-z0-9_]+\.sql$")


def verbinden(url: str, **kwargs) -> psycopg.Connection:
    return psycopg.connect(url, connect_timeout=5, **kwargs)


def migrationen_auflisten(ordner: Path = MIGRATIONEN) -> list[tuple[str, Path]]:
    dateien = []
    for datei in sorted(ordner.glob("*.sql")):
        treffer = _DATEINAME.match(datei.name)
        if not treffer:
            raise RuntimeError(f"Migration mit ungültigem Namen: {datei.name} (erwartet 0001_name.sql)")
        dateien.append((treffer.group(1), datei))
    nummern = [n for n, _ in dateien]
    if len(nummern) != len(set(nummern)):
        raise RuntimeError("Zwei Migrationen haben dieselbe Nummer.")
    return dateien


def migrieren(url: str, ordner: Path = MIGRATIONEN) -> list[str]:
    """Wendet fehlende Migrationen an. Gibt die Namen der neu angewendeten zurück."""
    neu: list[str] = []
    with verbinden(url, autocommit=True) as conn:
        conn.execute("SELECT pg_advisory_lock(%s)", (_SPERRE,))
        try:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS schema_migrationen ("
                " version TEXT PRIMARY KEY, name TEXT NOT NULL, angewendet TIMESTAMPTZ NOT NULL DEFAULT now())"
            )
            vorhanden = {zeile[0] for zeile in conn.execute("SELECT version FROM schema_migrationen")}
            for version, datei in migrationen_auflisten(ordner):
                if version in vorhanden:
                    continue
                LOGGER.info("Migration %s wird angewendet", datei.name)
                with conn.transaction():
                    conn.execute(datei.read_text(encoding="utf-8"))
                    conn.execute("INSERT INTO schema_migrationen (version, name) VALUES (%s, %s)", (version, datei.name))
                neu.append(datei.name)
        finally:
            conn.execute("SELECT pg_advisory_unlock(%s)", (_SPERRE,))
    return neu
