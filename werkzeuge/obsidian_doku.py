#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Docutago Web – Entwicklungsdoku in Obsidian
===========================================

Erzeugt und aktualisiert einen Obsidian-Vault mit der Entwicklungsdoku von
Docutago Web – direkt aus dem Code, ohne dass jemand etwas abtippen muss
(nach dem Vorbild der Büro App):

  * je Modul eine Notiz (Kurzbeschreibung, Endpunkte, Dateien, Tests,
    Änderungsverlauf)
  * Querschnittsthemen aus README.md (je Abschnitt „## …“ eine Notiz)
  * je Update eine eigene Notiz unter „Updates“ (was hat sich seit dem letzten
    Stand dieser Stufe geändert: Module, Endpunkte, Einstellungen,
    Abhängigkeiten, Dateien, Doku) – mit Platz für „Was und warum“
  * Changelog und Startseite mit allen Modulen und den letzten Updates

Eigene Notizen bleiben erhalten: Das Skript ändert in bestehenden Notizen nur
den Bereich zwischen  %% AUTO:START %%  und  %% AUTO:ENDE %%.

Aufruf (im Ordner docutago-web):

    python werkzeuge\\obsidian_doku.py                  nur Notizen auffrischen
    python werkzeuge\\obsidian_doku.py --stufe lokal    + Update-Notiz, falls sich
                                                        seit dem letzten lokalen
                                                        Lauf etwas geändert hat
    .\\ablauf doku                                      dasselbe über den Ablauf

Automatisch: „.\\ablauf test“ und „.\\ablauf live“ rufen das Skript nach dem
Ausrollen mit --stufe test bzw. --stufe live auf (Commits und Branch werden
übergeben). Ein Fehler hier bricht das Ausrollen nie ab.

Vault-Ordner: --vault <Pfad>, sonst Umgebungsvariable OBSIDIAN_VAULT, sonst
der Ordner „DocutagoWeb-Doku“ neben dem Projektordner
(C:\\Projekte\\DocutagoWeb-Doku). Er liegt bewusst außerhalb des Git-Repos.

Nur Standardbibliothek, liest den Code nur (ast), führt nichts davon aus und
liest keine Zugangsdaten (aus den .env-Vorlagen nur die Namen der Schlüssel).
"""
from __future__ import annotations

import argparse
import ast
import datetime as _dt
import hashlib
import json
import os
import re
import sys
from pathlib import Path

VERSION = 1
PROJEKTNAME = "Docutago Web"
TAG = "docutago-web"

AUTO_START = "%% AUTO:START – wird bei jedem Doku-Lauf neu erzeugt, bitte hier nichts ändern %%"
AUTO_ENDE = "%% AUTO:ENDE %%"
_AUTO_RE = re.compile(r"^%% AUTO:START.*?%%[ \t]*$.*?^%% AUTO:ENDE %%[ \t]*$", re.M | re.S)

STUFEN = ("test", "live", "lokal")
STUFE_NAME = {"test": "Test", "live": "Live", "lokal": "Lokal"}

# Module: Schlüssel → (Name der Notiz, Kurzbeschreibung). Die Fachmodule aus dem
# Umstellungsplan sind schon vorbelegt; sie erscheinen, sobald es Dateien gibt
# (Ordner web/app/<schlüssel>/ oder web/app/templates/<schlüssel>/).
MODULE = {
    "basis": ("Basis und Plattform",
              "Gerüst der Web-App: FastAPI, Sitzung, Startseite, Einstellungen, Hintergrundjobs, /health."),
    "anmeldung": ("Anmeldung und Rechte",
                  "Login über Zoho-OAuth (Plan 4.1) und Rechte aus dem Admin-Panel (P0-02a)."),
    "betrieb": ("Betrieb und Ablauf",
                "Docker, Caddy, Live/Test auf dem Server, deploy.sh, install-linux.sh, backup.sh, ablauf."),
    "qualitago": ("Qualitago", "Qualitago im Web inkl. Nachtlauf (P4)."),
    "dokumente": ("Dokumentenerstellung", "Dokumentenerstellung und Vorlagen im Web (P5)."),
    "basisinfo": ("Basisinfo", "Basisinfo im Web (P6)."),
    "taetigkeitsbericht": ("Tätigkeitsbericht", "Tätigkeitsbericht im Web (P6)."),
    "abgleich": ("Dokumentenabgleich", "Dokumentenabgleich im Web (P7)."),
    "ordnerstruktur": ("Ordnerstruktur und Rollout", "Ordnerstruktur und Rollout im Web (P8)."),
}
# Dateien, deren Modul sich nicht aus dem Ordner ergibt
DATEI_MODUL = {
    "web/app/zoho_oauth.py": "anmeldung",
    "web/app/rechte.py": "anmeldung",
    "web/app/templates/kein_zugriff.html": "anmeldung",
    "web/tests/test_rechte.py": "anmeldung",
    "web/app/templates/login.html": "anmeldung",
    "web/tests/test_zoho_login.py": "anmeldung",
}
# Endpunkte nach erstem Pfadteil (wenn die Route nicht in der Datei des Moduls steht)
PFAD_MODUL = {"auth": "anmeldung", "login": "anmeldung", "logout": "anmeldung"}
BETRIEB_DATEIEN = {"docker-compose.yml", "docker-compose.test.yml", "Caddyfile", "deploy.sh",
                   "install-linux.sh", "backup.sh", "ablauf.cmd", "server-infisical.sh",
                   "infisical-zugang.example", ".infisical.json", ".gitattributes", ".dockerignore",
                   ".gitignore"}

AUSSCHLUSS_ORDNER = {".git", ".venv", "venv", "__pycache__", ".idea", ".vscode", "sicherungen",
                     ".pytest_cache", ".ruff_cache", "node_modules", "static", "zertifikat", "letsencrypt"}
AUSSCHLUSS_DATEIEN = {".env", ".env.test", ".env.lokal"}
AUSSCHLUSS_ENDUNGEN = {".pyc", ".pyo", ".db", ".log", ".gz", ".zip", ".tar", ".pem", ".key", ".crt",
                       ".png", ".jpg", ".jpeg", ".gif", ".ico", ".pdf", ".docx", ".xlsx", ".pptx"}
ROUTE_METHODEN = {"get", "post", "put", "delete", "patch", "api_route", "route"}


# ---------------------------------------------------------------------------
# Hilfen
# ---------------------------------------------------------------------------

def jetzt() -> _dt.datetime:
    return _dt.datetime.now().replace(microsecond=0)


def lesen(pfad: Path) -> str:
    try:
        return pfad.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        return pfad.read_text(encoding="latin-1")


def schreiben(pfad: Path, inhalt: str) -> bool:
    """Schreibt nur, wenn sich etwas ändert (Obsidian lädt sonst unnötig neu)."""
    inhalt = inhalt.replace("\r\n", "\n")
    if not inhalt.endswith("\n"):
        inhalt += "\n"
    if pfad.exists() and lesen(pfad).replace("\r\n", "\n") == inhalt:
        return False
    pfad.parent.mkdir(parents=True, exist_ok=True)
    tmp = pfad.with_name(pfad.name + ".tmp")
    tmp.write_text(inhalt, encoding="utf-8", newline="\n")
    os.replace(tmp, pfad)
    return True


def dateiname(text: str) -> str:
    """Notizname, der unter Windows und in Obsidian-Links funktioniert."""
    t = re.sub(r"\s*:\s+", " – ", text)
    t = re.sub(r'[\\/:*?"<>|#^\[\]]', "-", t).strip(" .")
    t = re.sub(r"\s+", " ", t)
    return t[:110] or "Notiz"


def zelle(text) -> str:
    return str(text or "").replace("|", "\\|").replace("\n", " ").strip()


def kurz(text: str, n: int = 110) -> str:
    text = re.sub(r"\s+", " ", text or "").strip()
    return text if len(text) <= n else text[: n - 1].rstrip() + "…"


def tausender(n: int) -> str:
    return f"{n:,}".replace(",", ".")


def yaml_wert(v) -> str:
    if isinstance(v, list):
        return "[" + ", ".join(yaml_wert(x) for x in v) + "]"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return str(v)
    s = str(v)
    if s == "" or re.search(r'[:#\[\]{},&*!|>\'"%@`]', s) or s.strip() != s:
        return json.dumps(s, ensure_ascii=False)
    return s


def frontmatter(fm: dict) -> str:
    return "---\n" + "".join(f"{k}: {yaml_wert(v)}\n" for k, v in fm.items()) + "---\n"


def frontmatter_trennen(text: str) -> tuple[dict, str]:
    m = re.match(r"^---\n(.*?)\n---\n?", text, re.S)
    if not m:
        return {}, text
    fm = {}
    for zeile in m.group(1).splitlines():
        if ":" in zeile:
            k, v = zeile.split(":", 1)
            v = v.strip()
            if v.startswith("[") and v.endswith("]"):
                fm[k.strip()] = [x.strip().strip('"') for x in v[1:-1].split(",") if x.strip()]
            else:
                fm[k.strip()] = v.strip('"')
    return fm, text[m.end():]


def link(ziel: str, text: str = "", tabelle: bool = False) -> str:
    trenner = "\\|" if tabelle else "|"
    return f"[[{ziel}{trenner}{text}]]" if text and text != ziel else f"[[{ziel}]]"


def update_verweis(x: dict) -> str:
    """Link auf eine Update-Notiz: „2026-11-30 15:15 · Test · Titel“."""
    wann = x["zeitpunkt"][:16].replace("T", " ")
    return link(x["name"], f"{wann} · {STUFE_NAME.get(x['stufe'], x['stufe'])} · {x['titel']}")


def notiz_aktualisieren(pfad: Path, fm: dict, kopf: str, auto: str, eigener_teil: str) -> bool:
    """Neue Notiz anlegen oder in einer bestehenden nur den AUTO-Bereich ersetzen."""
    block = f"{AUTO_START}\n{auto.rstrip()}\n{AUTO_ENDE}"
    if pfad.exists():
        alt_fm, alt_rumpf = frontmatter_trennen(lesen(pfad).replace("\r\n", "\n"))
        neu_fm = {**alt_fm, **fm}
        if _AUTO_RE.search(alt_rumpf):
            rumpf = _AUTO_RE.sub(lambda _: block, alt_rumpf, count=1)
        else:
            rumpf = alt_rumpf.rstrip() + "\n\n" + block + "\n"
        return schreiben(pfad, frontmatter(neu_fm) + rumpf)
    return schreiben(pfad, frontmatter(fm) + f"{kopf}\n\n{block}\n\n{eigener_teil}\n")


# ---------------------------------------------------------------------------
# Stand aus dem Code erfassen
# ---------------------------------------------------------------------------

def modul_von(rel: str) -> str:
    if rel in DATEI_MODUL:
        return DATEI_MODUL[rel]
    teile = rel.split("/")
    if rel in BETRIEB_DATEIEN or teile[0] in {"deploy", "werkzeuge", ".run"}:
        return "betrieb"
    if len(teile) >= 4 and teile[:3] == ["web", "app", "templates"]:
        return teile[3].lower() if len(teile) > 4 else "basis"
    if len(teile) >= 4 and teile[:2] == ["web", "app"]:
        return teile[2].lower()
    if len(teile) == 3 and teile[:2] == ["web", "tests"]:
        m = re.match(r"test_([a-z0-9]+)", teile[2])
        if m and m.group(1) in MODULE:
            return m.group(1)
    return "basis"


def modul_name(key: str) -> str:
    return MODULE.get(key, (key.replace("_", " ").title(), ""))[0]


def dateien_sammeln(projekt: Path):
    for wurzel, ordner, dateien in os.walk(projekt):
        ordner[:] = sorted(o for o in ordner if o not in AUSSCHLUSS_ORDNER)
        for name in sorted(dateien):
            if name in AUSSCHLUSS_DATEIEN or name.endswith(".tmp"):
                continue
            if Path(name).suffix.lower() in AUSSCHLUSS_ENDUNGEN:
                continue
            pfad = Path(wurzel) / name
            yield pfad, pfad.relative_to(projekt).as_posix()


def endpunkte_aus(pfad: Path, rel: str) -> list:
    try:
        baum = ast.parse(lesen(pfad))
    except SyntaxError:
        return []
    aus = []
    for knoten in ast.walk(baum):
        if not isinstance(knoten, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for deko in knoten.decorator_list:
            if not (isinstance(deko, ast.Call) and isinstance(deko.func, ast.Attribute)):
                continue
            methode = deko.func.attr
            if methode not in ROUTE_METHODEN or not deko.args:
                continue
            arg = deko.args[0]
            if not (isinstance(arg, ast.Constant) and isinstance(arg.value, str)):
                continue
            doc = (ast.get_docstring(knoten) or "").strip().splitlines()
            aus.append({
                "methode": "ANY" if methode in {"api_route", "route"} else methode.upper(),
                "pfad": arg.value,
                "funktion": knoten.name,
                "text": doc[0] if doc else "",
                "datei": rel,
                "modul": PFAD_MODUL.get(arg.value.strip("/").split("/")[0], modul_von(rel)),
            })
    return aus


def einstellungen_aus(projekt: Path) -> list:
    namen = set()
    settings = projekt / "web" / "app" / "settings.py"
    if settings.exists():
        try:
            baum = ast.parse(lesen(settings))
            for k in ast.walk(baum):
                if isinstance(k, ast.ClassDef) and k.name == "Settings":
                    for e in k.body:
                        if isinstance(e, ast.AnnAssign) and isinstance(e.target, ast.Name):
                            namen.add("DOCUTAGO_" + e.target.id.upper())
        except SyntaxError:
            pass
    # Werte in Infisical (nur die Namen) – deploy/infisical-schluessel.txt
    liste = projekt / "deploy" / "infisical-schluessel.txt"
    if liste.exists():
        for z in lesen(liste).splitlines():
            teile = z.split()
            if len(teile) >= 2 and teile[0].startswith("/") and re.match(r"^[A-Z][A-Z0-9_]*$", teile[1]):
                namen.add(teile[1])
    return sorted(namen)


def abhaengigkeiten_aus(projekt: Path) -> dict:
    aus = {}
    for datei in ("requirements.txt", "requirements-dev.txt"):
        p = projekt / datei
        if not p.exists():
            continue
        for z in lesen(p).splitlines():
            z = z.split("#", 1)[0].strip()
            if not z or z.startswith("-"):
                continue
            m = re.match(r"^([A-Za-z0-9_.\-\[\]]+)\s*(.*)$", z)
            if m:
                aus[m.group(1).lower()] = m.group(2).strip()
    return aus


def readme_abschnitte(projekt: Path) -> list:
    p = projekt / "README.md"
    if not p.exists():
        return []
    text = lesen(p).replace("\r\n", "\n")
    teile = re.split(r"^## +(.+)$", text, flags=re.M)
    aus = []
    for i in range(1, len(teile), 2):
        titel = teile[i].strip()
        inhalt = teile[i + 1].strip()
        aus.append({"titel": titel, "inhalt": inhalt,
                    "hash": hashlib.sha1(inhalt.encode()).hexdigest()[:12]})
    return aus


def tests_zaehlen(pfad: Path) -> int:
    return len(re.findall(r"^def test_", lesen(pfad), flags=re.M))


def stand_erfassen(projekt: Path) -> dict:
    dateien, endpunkte, tests = {}, [], {}
    for pfad, rel in dateien_sammeln(projekt):
        try:
            roh = pfad.read_bytes()
        except OSError:
            continue
        zeilen = roh.count(b"\n") + (1 if roh and not roh.endswith(b"\n") else 0)
        dateien[rel] = {"hash": hashlib.sha1(roh).hexdigest()[:12], "zeilen": zeilen, "modul": modul_von(rel)}
        if rel.startswith("web/app/") and rel.endswith(".py"):
            endpunkte += endpunkte_aus(pfad, rel)
        if rel.startswith("web/tests/") and Path(rel).name.startswith("test_"):
            tests[rel] = tests_zaehlen(pfad)
    module = {}
    for d in dateien.values():
        module.setdefault(d["modul"], {"dateien": 0})["dateien"] += 1
    for key in ("basis", "anmeldung", "betrieb"):
        module.setdefault(key, {"dateien": 0})
    return {
        "version": VERSION,
        "zeitpunkt": jetzt().isoformat(),
        "dateien": dateien,
        "endpunkte": sorted(endpunkte, key=lambda e: (e["pfad"], e["methode"])),
        "einstellungen": einstellungen_aus(projekt),
        "abhaengigkeiten": abhaengigkeiten_aus(projekt),
        "readme": readme_abschnitte(projekt),
        "tests": tests,
        "module": sorted(module),
    }


# ---------------------------------------------------------------------------
# Vergleich zweier Stände
# ---------------------------------------------------------------------------

def vergleichen(alt: dict | None, neu: dict) -> dict:
    alt = alt or {}
    u = {"dateien": [], "endpunkte": [], "einstellungen": [], "abhaengigkeiten": [], "doku": [],
         "module": set(), "erster_lauf": not alt}
    ad, nd = alt.get("dateien", {}), neu["dateien"]
    for rel in sorted(set(ad) | set(nd)):
        a, n = ad.get(rel), nd.get(rel)
        if a and not n:
            u["dateien"].append((rel, a["modul"], "entfernt"))
            u["module"].add(a["modul"])
        elif n and not a:
            u["dateien"].append((rel, n["modul"], f"neu ({tausender(n['zeilen'])} Zeilen)"))
            u["module"].add(n["modul"])
        elif a["hash"] != n["hash"]:
            diff = n["zeilen"] - a["zeilen"]
            u["dateien"].append((rel, n["modul"], f"geändert ({tausender(a['zeilen'])} → "
                                                  f"{tausender(n['zeilen'])} Zeilen, {diff:+d})"))
            u["module"].add(n["modul"])

    schluessel = lambda e: (e["methode"], e["pfad"])  # noqa: E731
    ae = {schluessel(e): e for e in alt.get("endpunkte", [])}
    ne = {schluessel(e): e for e in neu["endpunkte"]}
    for k in sorted(set(ae) | set(ne), key=lambda x: (x[1], x[0])):
        a, n = ae.get(k), ne.get(k)
        if n and not a:
            u["endpunkte"].append(("➕", n))
        elif a and not n:
            u["endpunkte"].append(("➖", a))
        elif (a["funktion"], a["text"]) != (n["funktion"], n["text"]):
            u["endpunkte"].append(("✏️", n))

    ae_set, ne_set = set(alt.get("einstellungen", [])), set(neu["einstellungen"])
    u["einstellungen"] = [("➕", x) for x in sorted(ne_set - ae_set)] + [("➖", x) for x in sorted(ae_set - ne_set)]

    aa, na = alt.get("abhaengigkeiten", {}), neu["abhaengigkeiten"]
    for k in sorted(set(aa) | set(na)):
        if k not in aa:
            u["abhaengigkeiten"].append(f"➕ `{k}{na[k]}`")
        elif k not in na:
            u["abhaengigkeiten"].append(f"➖ `{k}{aa[k]}`")
        elif aa[k] != na[k]:
            u["abhaengigkeiten"].append(f"✏️ `{k}` {aa[k] or '(ohne Version)'} → {na[k] or '(ohne Version)'}")

    ar = {r["titel"]: r["hash"] for r in alt.get("readme", [])}
    for r in neu["readme"]:
        if ar.get(r["titel"]) != r["hash"]:
            u["doku"].append(r["titel"])
    u["module"] = sorted(u["module"])
    return u


def hat_aenderungen(u: dict) -> bool:
    return bool(u["dateien"] or u["endpunkte"] or u["einstellungen"] or u["abhaengigkeiten"] or u["doku"])


# ---------------------------------------------------------------------------
# Vault
# ---------------------------------------------------------------------------

class Vault:
    def __init__(self, pfad: Path):
        self.pfad = pfad
        self.module = pfad / "Module"
        self.querschnitt = pfad / "Querschnitt"
        self.updates = pfad / "Updates"
        self.system = pfad / "_System"

    def stand_laden(self, stufe: str) -> dict | None:
        p = self.system / f"stand-{stufe}.json"
        if not p.exists():
            return None
        try:
            return json.loads(lesen(p))
        except ValueError:
            return None

    def stand_speichern(self, stufe: str, stand: dict):
        schreiben(self.system / f"stand-{stufe}.json", json.dumps(stand, ensure_ascii=False, indent=1))


def grundgeruest(v: Vault):
    vorlagen = {
        "Entscheidung.md": (f"---\ntyp: entscheidung\ndatum: {{{{date:YYYY-MM-DD}}}}\nstatus: beschlossen\n"
                            f"module: []\ntags: [{TAG}/entscheidung]\n---\n# {{{{title}}}}\n\n## Ausgangslage\n"
                            "_Was war das Problem bzw. der Wunsch? Von wem?_\n\n## Entscheidung\n"
                            "_Was wurde beschlossen?_\n\n## Verworfene Alternativen\n-\n\n## Folgen\n"
                            "_Was ändert sich für Nutzer, Betrieb, Datenschutz/VdS 10000?_\n\n## Verweise\n"
                            "- Modul: [[ ]]\n- Update: [[ ]]\n- Plan: E… / P…\n"),
        "Idee.md": (f"---\ntyp: idee\ndatum: {{{{date:YYYY-MM-DD}}}}\nstatus: offen\nvon:\nmodule: []\n"
                    f"tags: [{TAG}/idee]\n---\n# {{{{title}}}}\n\n## Idee / Wunsch\n"
                    "_Was soll die App können? Wer hat es angeregt?_\n\n## Nutzen\n\n## Offene Fragen\n\n"
                    "## Umsetzung\n_Wenn umgesetzt: Link auf die Update-Notiz_ [[ ]]\n"),
        "Was und warum.md": ("## Was und warum\n_Anlass bzw. Wunsch (von wem?), was sich für die Nutzer ändert, "
                             "Entscheidungen, offene Punkte._\n"),
    }
    for name, inhalt in vorlagen.items():
        p = v.pfad / "_Vorlagen" / name
        if not p.exists():
            schreiben(p, inhalt)
    for ordner in ("Entscheidungen", "Ideen"):
        (v.pfad / ordner).mkdir(parents=True, exist_ok=True)
    t = v.pfad / ".obsidian" / "templates.json"
    if not t.exists():
        schreiben(t, '{\n  "folder": "_Vorlagen"\n}')


def updates_einlesen(v: Vault) -> list:
    aus = []
    if not v.updates.exists():
        return aus
    for p in v.updates.rglob("*.md"):
        fm, _ = frontmatter_trennen(lesen(p).replace("\r\n", "\n"))
        if fm.get("typ") != "update":
            continue
        aus.append({"name": p.stem, "zeitpunkt": fm.get("zeitpunkt", ""), "stufe": fm.get("stufe", ""),
                    "titel": fm.get("titel", p.stem), "branch": fm.get("branch", ""),
                    "module": fm.get("module", []) if isinstance(fm.get("module"), list) else []})
    return sorted(aus, key=lambda u: u["zeitpunkt"], reverse=True)


def update_notiz_schreiben(v: Vault, stufe: str, zweig: str, commits: list, titel_vorgabe: str,
                           u: dict, updates: list) -> str:
    t = jetzt()
    if titel_vorgabe:
        titel = titel_vorgabe
    elif commits:
        erste = re.sub(r"^[0-9a-f]{7,40}\s+", "", commits[0])
        titel = erste if len(commits) == 1 else f"{erste} (+{len(commits) - 1})"
    elif u["erster_lauf"]:
        titel = "Erstdokumentation"
    else:
        titel = "Änderungen " + ", ".join(modul_name(m) for m in u["module"][:3])
    titel = kurz(titel, 90)
    name = dateiname(f"{t:%Y-%m-%d %H%M} {STUFE_NAME[stufe]} – {titel}")
    module = [modul_name(m) for m in u["module"]]

    z = [f"**Stufe:** {STUFE_NAME[stufe]}" + (f" · **Branch:** `{zweig}`" if zweig else "")]
    if commits:
        z += ["", "## Commits", ""] + [f"- {c}" for c in commits]
    if stufe == "live":
        letzte_live = next((x["zeitpunkt"] for x in updates if x["stufe"] == "live"), "")
        enthalten = [x for x in updates if x["stufe"] == "test" and x["zeitpunkt"] > letzte_live
                     and (not zweig or x["branch"] == zweig)]
        if enthalten:
            z += ["", "## Enthaltene Test-Updates", ""] + [f"- [[{x['name']}]]" for x in reversed(enthalten)]
    if u["erster_lauf"]:
        z += ["", "_Erster Doku-Lauf für diese Stufe – unten steht der komplette Stand._"]
    if u["module"]:
        z += ["", "## Betroffene Module", ""]
        for m in u["module"]:
            anz = sum(1 for d in u["dateien"] if d[1] == m)
            ep = sum(1 for e in u["endpunkte"] if e[1]["modul"] == m)
            z.append(f"- [[{modul_name(m)}]] – {anz} Datei(en)" + (f", {ep} Endpunkt-Änderung(en)" if ep else ""))
    if u["endpunkte"]:
        z += ["", "## Endpunkte", "", "| | Methode | Pfad | Modul | Funktion |", "|---|---|---|---|---|"]
        for zeichen, e in u["endpunkte"]:
            text = f" – {zelle(e['text'])}" if e["text"] else ""
            z.append(f"| {zeichen} | {e['methode']} | `{e['pfad']}` | {link(modul_name(e['modul']), tabelle=True)} "
                     f"| `{e['funktion']}`{text} |")
    if u["einstellungen"]:
        z += ["", "## Einstellungen (Infisical / DOCUTAGO_…)", ""] + [f"- {zeichen} `{n}`" for zeichen, n in u["einstellungen"]]
    if u["abhaengigkeiten"]:
        z += ["", "## Abhängigkeiten", ""] + [f"- {a}" for a in u["abhaengigkeiten"]]
    if u["dateien"]:
        z += ["", "## Dateien", "", "| Datei | Modul | Änderung |", "|---|---|---|"]
        for rel, m, was in u["dateien"]:
            z.append(f"| `{zelle(rel)}` | {link(modul_name(m), tabelle=True)} | {zelle(was)} |")
    if u["doku"]:
        z += ["", "## Doku geändert (README.md)", ""] + [f"- [[{dateiname(t_)}]]" for t_ in u["doku"]]

    fm = {"typ": "update", "datum": f"{t:%Y-%m-%d}", "uhrzeit": f"{t:%H:%M}", "zeitpunkt": t.isoformat(),
          "stufe": stufe, "branch": zweig, "titel": titel, "module": module,
          "tags": [f"{TAG}/update", f"{TAG}/{stufe}"]}
    kopf = f"# {STUFE_NAME[stufe]}-Update {t:%d.%m.%Y %H:%M} – {titel}"
    eigen = ("## Was und warum\n\n_Hier kurz festhalten: Anlass bzw. Wunsch (von wem?), was sich für die "
             "Nutzer ändert, Entscheidungen, offene Punkte._")
    notiz_aktualisieren(v.updates / f"{t:%Y}" / f"{name}.md", fm, kopf, "\n".join(z), eigen)
    return name


def modul_notizen_schreiben(v: Vault, stand: dict, updates: list):
    for key in stand["module"]:
        name = modul_name(key)
        beschreibung = MODULE.get(key, ("", ""))[1]
        init = Path(stand.get("_projekt", ".")) / "web" / "app" / key / "__init__.py"
        if not beschreibung and init.exists():
            beschreibung = (ast.get_docstring(ast.parse(lesen(init))) or "").strip().splitlines()[0:1]
            beschreibung = beschreibung[0] if beschreibung else ""
        dateien = sorted((rel, d) for rel, d in stand["dateien"].items() if d["modul"] == key)
        endpunkte = [e for e in stand["endpunkte"] if e["modul"] == key]
        tests = sum(n for rel, n in stand["tests"].items() if stand["dateien"].get(rel, {}).get("modul") == key)
        verlauf = [x for x in updates if name in x["module"]][:15]

        z = [f"> {beschreibung or '_Noch keine Kurzbeschreibung._'}", "",
             f"**Dateien:** {len(dateien)} · **Zeilen:** {tausender(sum(d['zeilen'] for _, d in dateien))} · "
             f"**Endpunkte:** {len(endpunkte)} · **Tests:** {tests}"]
        if endpunkte:
            z += ["", "## Endpunkte", "", "| Methode | Pfad | Funktion | Datei |", "|---|---|---|---|"]
            for e in endpunkte:
                text = f" – {zelle(e['text'])}" if e["text"] else ""
                z.append(f"| {e['methode']} | `{e['pfad']}` | `{e['funktion']}`{text} | `{e['datei']}` |")
        if dateien:
            z += ["", "## Dateien", "", "| Datei | Zeilen |", "|---|---|"]
            z += [f"| `{zelle(rel)}` | {tausender(d['zeilen'])} |" for rel, d in dateien]
        z += ["", "## Änderungsverlauf", ""]
        z += [f"- {update_verweis(x)}" for x in verlauf] or ["_Noch keine Updates._"]
        fm = {"typ": "modul", "modul": key, "tags": [f"{TAG}/modul"]}
        notiz_aktualisieren(v.module / f"{dateiname(name)}.md", fm, f"# {name}", "\n".join(z),
                            "## Eigene Notizen\n\n_Alles ab hier gehört dir – das Skript ändert es nicht._")


def querschnitt_schreiben(v: Vault, stand: dict) -> list:
    namen = []
    for r in stand["readme"]:
        name = dateiname(r["titel"])
        namen.append(name)
        auto = ("> [!info] Aus README.md (Abschnitt „" + r["titel"] + "“) übernommen – wird bei jedem "
                "Doku-Lauf aktualisiert.\n\n" + r["inhalt"])
        fm = {"typ": "querschnitt", "quelle": "README.md", "tags": [f"{TAG}/querschnitt"]}
        notiz_aktualisieren(v.querschnitt / f"{name}.md", fm, f"# {r['titel']}", auto,
                            "## Eigene Notizen\n\n_Alles ab hier gehört dir – das Skript ändert es nicht._")
    return namen


def changelog_schreiben(v: Vault, updates: list):
    monate = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September",
              "Oktober", "November", "Dezember"]
    z = [f"Alle Updates von {PROJEKTNAME}, neueste oben. Jede Zeile führt zur Update-Notiz mit den Einzelheiten."]
    aktuell = ""
    for x in updates:
        try:
            d = _dt.datetime.fromisoformat(x["zeitpunkt"])
        except ValueError:
            continue
        monat = f"{monate[d.month - 1]} {d.year}"
        if monat != aktuell:
            z += ["", f"## {monat}", ""]
            aktuell = monat
        z.append(f"- {d:%d.%m. %H:%M} · **{STUFE_NAME.get(x['stufe'], x['stufe'])}** · "
                 f"{link(x['name'], x['titel'])}" + (f" · {', '.join(x['module'])}" if x["module"] else ""))
    if not updates:
        z += ["", "_Noch keine Updates._"]
    notiz_aktualisieren(v.pfad / "Changelog.md", {"typ": "changelog", "tags": [f"{TAG}/changelog"]},
                        "# Changelog", "\n".join(z), "")


def start_schreiben(v: Vault, stand: dict, updates: list, querschnitt: list, zweig: str):
    zeilen_gesamt = sum(d["zeilen"] for d in stand["dateien"].values())
    zeilen_py = sum(d["zeilen"] for rel, d in stand["dateien"].items() if rel.endswith(".py"))
    z = [f"Letzter Doku-Lauf: **{jetzt():%d.%m.%Y %H:%M}**" + (f" · Branch `{zweig}`" if zweig else ""), "",
         "| Module | Endpunkte | Tests | Dateien | Zeilen gesamt | davon Python |", "|---|---|---|---|---|---|",
         f"| {len(stand['module'])} | {len(stand['endpunkte'])} | {sum(stand['tests'].values())} | "
         f"{len(stand['dateien'])} | {tausender(zeilen_gesamt)} | {tausender(zeilen_py)} |",
         "", "## Module", "", "| Modul | Kurzbeschreibung | Endpunkte | zuletzt geändert |", "|---|---|---|---|"]
    for key in stand["module"]:
        name = modul_name(key)
        ep = sum(1 for e in stand["endpunkte"] if e["modul"] == key)
        letzte = next((x for x in updates if name in x["module"]), None)
        wann = link(letzte["name"], letzte["zeitpunkt"][:10], tabelle=True) if letzte else "–"
        z.append(f"| {link(dateiname(name), name, tabelle=True)} | {zelle(kurz(MODULE.get(key, ('', ''))[1]))} "
                 f"| {ep} | {wann} |")
    z += ["", "## Letzte Updates", ""]
    z += [f"- {update_verweis(x)}" for x in updates[:10]] or ["_Noch keine Updates._"]
    z += ["", "→ alle: [[Changelog]]"]
    if querschnitt:
        z += ["", "## Querschnitt (aus README.md)", "", " · ".join(f"[[{q}]]" for q in querschnitt)]
    z += ["", "## So entsteht diese Doku", "",
          "- `.\\ablauf test` und `.\\ablauf live` schreiben nach dem Ausrollen automatisch eine Update-Notiz "
          "(Ordner **Updates**) und frischen alle Modul-Notizen auf.",
          "- `.\\ablauf doku` frischt lokal auf (Update-Notiz „Lokal“, wenn sich seit dem letzten Lauf etwas geändert hat).",
          "- In den Notizen ändert das Skript nur den Bereich zwischen den AUTO-Markierungen – "
          "„Was und warum“ und „Eigene Notizen“ gehören dir.",
          "- Vorlagen für **Entscheidungen** und **Ideen** liegen in `_Vorlagen` (Obsidian: Vorlage einfügen)."]
    notiz_aktualisieren(v.pfad / "Start.md", {"typ": "start", "tags": [TAG]},
                        f"# {PROJEKTNAME} – Entwicklungsdoku", "\n".join(z),
                        "## Eigene Notizen\n\n_Alles ab hier gehört dir – das Skript ändert es nicht._")


# ---------------------------------------------------------------------------
# Start
# ---------------------------------------------------------------------------

def vault_pfad(args, projekt: Path) -> Path:
    if args.vault:
        return Path(args.vault)
    if os.environ.get("OBSIDIAN_VAULT"):
        return Path(os.environ["OBSIDIAN_VAULT"])
    return projekt.parent / "DocutagoWeb-Doku"


def commits_lesen(datei: str) -> list:
    if not datei:
        return []
    try:
        return [z.strip() for z in Path(datei).read_text(encoding="utf-8-sig").splitlines() if z.strip()]
    except OSError:
        return []


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=f"{PROJEKTNAME} – Entwicklungsdoku in Obsidian")
    ap.add_argument("--projekt", default=str(Path(__file__).resolve().parent.parent),
                    help="Projektordner (Standard: Ordner über werkzeuge)")
    ap.add_argument("--vault", default="", help="Obsidian-Vault (Standard: ..\\DocutagoWeb-Doku)")
    ap.add_argument("--stufe", choices=STUFEN, default="",
                    help="test, live oder lokal: zusätzlich eine Update-Notiz schreiben")
    ap.add_argument("--branch", default="", help="Branch-Name (für die Update-Notiz)")
    ap.add_argument("--commits-datei", default="", help="Textdatei mit einem Commit je Zeile")
    ap.add_argument("--notiz", default="", help="Titel für die Update-Notiz")
    args = ap.parse_args(argv)

    projekt = Path(args.projekt).resolve()
    v = Vault(vault_pfad(args, projekt))
    grundgeruest(v)

    stand = stand_erfassen(projekt)
    stand["_projekt"] = str(projekt)
    commits = commits_lesen(args.commits_datei)
    updates = updates_einlesen(v)

    neue_notiz = ""
    if args.stufe:
        u = vergleichen(v.stand_laden(args.stufe), stand)
        if hat_aenderungen(u) or commits:
            neue_notiz = update_notiz_schreiben(v, args.stufe, args.branch, commits, args.notiz, u, updates)
            updates = updates_einlesen(v)
        gespeichert = {k: w for k, w in stand.items() if k != "_projekt"}
        v.stand_speichern(args.stufe, gespeichert)

    modul_notizen_schreiben(v, stand, updates)
    querschnitt = querschnitt_schreiben(v, stand)
    changelog_schreiben(v, updates)
    start_schreiben(v, stand, updates, querschnitt, args.branch)
    schreiben(v.system / "zustand.json", json.dumps(
        {"letzter_lauf": jetzt().isoformat(), "stufe": args.stufe, "branch": args.branch,
         "update_notiz": neue_notiz, "version": VERSION}, ensure_ascii=False, indent=1))

    print(f"Doku aktualisiert: {v.pfad}")
    if neue_notiz:
        print(f"   Update-Notiz: {neue_notiz}")
    elif args.stufe:
        print("   Keine Änderungen seit dem letzten Lauf dieser Stufe – keine neue Update-Notiz.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
