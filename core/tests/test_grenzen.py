"""Import-Wächter für den Kern (Plan 5.3/5.4).

Durchsucht alle Python-Dateien unter ``core/`` (ohne die Tests) nach Importen,
die dort nicht vorkommen dürfen: Oberfläche (Qt), Windows, Keyring, Browser und
die Web-Schicht. Schlägt der Test an, ist der Lauf rot – auch in ``ablauf``.
"""

from __future__ import annotations

import ast
from datetime import datetime, timezone
from pathlib import Path

import pytest

from core import ports

KERN = Path(__file__).resolve().parents[1]

# Oberste Paketnamen, die im Kern verboten sind
VERBOTEN = {
    "PySide6": "Qt-Oberfläche",
    "PySide2": "Qt-Oberfläche",
    "PyQt5": "Qt-Oberfläche",
    "PyQt6": "Qt-Oberfläche",
    "shiboken6": "Qt-Oberfläche",
    "win32com": "Windows/COM",
    "win32api": "Windows",
    "win32con": "Windows",
    "pythoncom": "Windows/COM",
    "pywintypes": "Windows",
    "winreg": "Windows-Registry",
    "keyring": "Windows-Anmeldeinformationen",
    "webbrowser": "Browser auf dem PC",
    "tkinter": "Oberfläche",
    "web": "Web-Schicht (der Kern darf nicht von der Web-App abhängen)",
}


def _kern_dateien() -> list[Path]:
    return sorted(p for p in KERN.rglob("*.py") if "tests" not in p.relative_to(KERN).parts)


def _importe(datei: Path) -> list[tuple[int, str]]:
    baum = ast.parse(datei.read_text(encoding="utf-8"), filename=str(datei))
    gefunden: list[tuple[int, str]] = []
    for knoten in ast.walk(baum):
        if isinstance(knoten, ast.Import):
            gefunden += [(knoten.lineno, alias.name) for alias in knoten.names]
        elif isinstance(knoten, ast.ImportFrom) and knoten.module and knoten.level == 0:
            gefunden.append((knoten.lineno, knoten.module))
        elif isinstance(knoten, ast.Call) and getattr(knoten.func, "id", None) == "__import__":
            if knoten.args and isinstance(knoten.args[0], ast.Constant) and isinstance(knoten.args[0].value, str):
                gefunden.append((knoten.lineno, knoten.args[0].value))
    return gefunden


def test_kern_hat_dateien():
    assert _kern_dateien(), "core/ enthält keine Python-Dateien – stimmt der Pfad?"


def test_keine_verbotenen_importe_im_kern():
    verstoesse = []
    for datei in _kern_dateien():
        for zeile, modul in _importe(datei):
            oben = modul.split(".")[0]
            if oben in VERBOTEN:
                verstoesse.append(f"{datei.relative_to(KERN.parent)}:{zeile} importiert {modul} ({VERBOTEN[oben]})")
    assert not verstoesse, "Verbotene Importe im Kern:\n" + "\n".join(verstoesse)


def test_waechter_erkennt_verbotene_importe(tmp_path):
    # Der Wächter selbst muss funktionieren, sonst ist ein grüner Lauf nichts wert
    probe = tmp_path / "probe.py"
    probe.write_text(
        "import PySide6.QtWidgets\nfrom win32com import client\nimport keyring as kr\n"
        "from web.app import main\nx = __import__('winreg')\nimport os\n",
        encoding="utf-8",
    )
    oben = {m.split(".")[0] for _, m in _importe(probe)}
    assert {"PySide6", "win32com", "keyring", "web", "winreg"} <= oben
    assert {"PySide6", "win32com", "keyring", "web", "winreg"} <= oben & VERBOTEN.keys()
    assert "os" not in VERBOTEN


# ---------------------------------------------------------------- Ports


def test_einfache_umsetzungen_erfuellen_die_ports():
    assert isinstance(ports.KeinFortschritt(), ports.Progress)
    assert isinstance(ports.NieAbbrechen(), ports.Cancel)
    assert isinstance(ports.SystemUhr(), ports.Clock)
    assert isinstance(ports.SpeicherEinstellungen(), ports.UserSettings)


def test_systemuhr_rechnet_in_europe_berlin():
    jetzt = ports.SystemUhr().jetzt()
    assert jetzt.tzinfo is not None
    assert jetzt.utcoffset() == jetzt.astimezone(ports.ZEITZONE).utcoffset()
    assert str(jetzt.tzinfo) == "Europe/Berlin"


def test_feste_uhr_kurz_vor_mitternacht_utc_ist_in_berlin_schon_der_naechste_tag():
    # 31.12.2026 23:30 UTC = 01.01.2027 00:30 in Berlin – genau der Fehler, den ein Container in UTC sonst macht
    uhr = ports.FesteUhr(datetime(2026, 12, 31, 23, 30, tzinfo=timezone.utc))
    assert uhr.heute().isoformat() == "2027-01-01"


def test_feste_uhr_ohne_zeitzone_gilt_als_berlin():
    uhr = ports.FesteUhr(datetime(2026, 7, 1, 8, 0))
    assert uhr.jetzt().utcoffset().total_seconds() == 2 * 3600  # Sommerzeit


def test_nie_abbrechen_und_abgebrochen():
    ports.NieAbbrechen().pruefen()  # wirft nichts

    class Abbruch:
        def abgebrochen(self) -> bool:
            return True

        def pruefen(self) -> None:
            if self.abgebrochen():
                raise ports.Abgebrochen()

    assert isinstance(Abbruch(), ports.Cancel)
    with pytest.raises(ports.Abgebrochen):
        Abbruch().pruefen()


def test_speicher_einstellungen():
    einstellungen = ports.SpeicherEinstellungen({"wochenfokus": "Regel 8"})
    assert einstellungen.lesen("wochenfokus") == "Regel 8"
    assert einstellungen.lesen("fehlt", 5) == 5
    einstellungen.schreiben("fehlt", 7)
    assert einstellungen.lesen("fehlt") == 7


def test_token_fehlt_nennt_den_dienst():
    fehler = ports.TokenFehlt(ports.DIENST_DRACOON)
    assert fehler.dienst == "dracoon"
    assert "dracoon" in str(fehler)
