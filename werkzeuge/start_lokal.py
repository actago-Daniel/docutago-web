#!/usr/bin/env python3
"""Docutago Web lokal starten – mit den Werten aus Infisical (Umgebung dev).

PyCharm: Ausführungskonfiguration „Docutago Web“ (Start und Debug).
Kommandozeile im Projektordner:  python werkzeuge\\start_lokal.py

Ablauf:
  1. holt mit deinem Infisical-Login die Werte der Umgebung dev
     (Projekt aus .infisical.json) – nur in den Speicher dieses Prozesses,
     es wird keine Datei geschrieben
  2. startet die Web-App auf http://127.0.0.1:8000

Einmalig nötig:  winget install infisical   und
                 infisical login --domain https://intern-infisical.actago.de

Ohne Infisical-CLI oder ohne Login startet die App trotzdem – dann ohne
Zoho-Client, mit der lokalen Test-Anmeldung.

Umgebungsvariablen (optional):
  INFISICAL_LOKAL_ENV   andere Infisical-Umgebung als dev
  INFISICAL_DOMAIN      andere Infisical-Adresse (Standard https://intern-infisical.actago.de)
  DOCUTAGO_PORT         anderer Port als 8000
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

PROJEKT = Path(__file__).resolve().parent.parent
INFISICAL_STANDARD = "https://intern-infisical.actago.de"


def hinweis(text: str) -> None:
    print(f"[start_lokal] {text}", flush=True)


def infisical_befehl() -> list[str] | None:
    exe = shutil.which("infisical")
    if not exe:
        return None
    # Neuere CLI: „infisical secrets-manager export“, ältere: „infisical export“.
    # Nur wenn „export“ dort wirklich als Unterbefehl aufgeführt ist, sonst der alte Befehl.
    neu = subprocess.run([exe, "secrets-manager", "--help"], capture_output=True, text=True, timeout=30)
    hat_export = neu.returncode == 0 and any(z.split()[:1] == ["export"] for z in neu.stdout.splitlines() if z.startswith(" "))
    return [exe, "secrets-manager"] if hat_export else [exe]


def projekt_id() -> str:
    datei = PROJEKT / ".infisical.json"
    try:
        wert = str(json.loads(datei.read_text(encoding="utf-8")).get("workspaceId", ""))
    except (OSError, ValueError):
        return ""
    return "" if "EINTRAGEN" in wert else wert


def werte_holen() -> dict[str, str]:
    befehl = infisical_befehl()
    if not befehl:
        hinweis("Infisical-CLI nicht gefunden (winget install infisical) – Start ohne Werte, Test-Anmeldung.")
        return {}
    pid = projekt_id()
    if not pid:
        hinweis("In .infisical.json steht noch keine Projekt-ID – Start ohne Werte, Test-Anmeldung.")
        return {}
    umgebung = os.environ.get("INFISICAL_LOKAL_ENV", "dev")
    aufruf = befehl + ["export", f"--env={umgebung}", f"--projectId={pid}", "--format=json"]
    aufruf.append(f"--domain={os.environ.get('INFISICAL_DOMAIN', INFISICAL_STANDARD)}")
    try:
        erg = subprocess.run(aufruf, cwd=PROJEKT, capture_output=True, text=True, timeout=60,
                             env={**os.environ, "INFISICAL_DISABLE_UPDATE_CHECK": "true"})
    except subprocess.TimeoutExpired:
        hinweis("Infisical antwortet nicht – Start ohne Werte, Test-Anmeldung.")
        return {}
    if erg.returncode != 0:
        meldung = (erg.stderr or erg.stdout).strip().splitlines()[-1:] or ["?"]
        hinweis(f"Infisical: {meldung[0]}")
        hinweis(f"Angemeldet? Einmalig:  infisical login --domain {INFISICAL_STANDARD}  – Start ohne Werte, Test-Anmeldung.")
        return {}
    try:
        daten = json.loads(erg.stdout)
    except ValueError:
        hinweis("Antwort von Infisical nicht lesbar – Start ohne Werte, Test-Anmeldung.")
        return {}
    if isinstance(daten, dict):
        return {str(k): str(v) for k, v in daten.items()}
    return {str(d["key"]): str(d.get("value", "")) for d in daten if isinstance(d, dict) and "key" in d}


def main() -> int:
    werte = werte_holen()
    for name, wert in werte.items():
        os.environ.setdefault(name, wert)  # was schon gesetzt ist, gewinnt
    if werte:
        # nur die Namen ausgeben, nie die Werte
        hinweis(f"{len(werte)} Werte aus Infisical ({os.environ.get('INFISICAL_LOKAL_ENV', 'dev')}): "
                + ", ".join(sorted(werte)))
    os.chdir(PROJEKT)
    sys.path.insert(0, str(PROJEKT))

    import uvicorn

    port = int(os.environ.get("DOCUTAGO_PORT", "8000"))
    hinweis(f"Docutago Web läuft auf http://127.0.0.1:{port}  (Beenden: Stopp in PyCharm bzw. Strg+C)")
    uvicorn.run("web.app.main:app", host="127.0.0.1", port=port)
    return 0


if __name__ == "__main__":
    sys.exit(main())
