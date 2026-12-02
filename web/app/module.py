"""Die Module von Docutago als Kacheln auf der Startseite (wie die Knöpfe der .exe).

Reihenfolge und Namen wie im Hauptfenster der Docutago-.exe. Jedes Modul zieht einzeln
ins Web um (Plan Kapitel 15). Solange ``pfad`` leer ist, zeigt die Kachel „noch in der
Docutago-.exe“ und ist nicht anklickbar; ist ein Modul im Web fertig, bekommt es hier
seinen ``pfad`` und die Kachel wird aktiv.

Sichtbar ist eine Kachel nur mit dem passenden Recht aus dem Admin-Panel
(``recht`` mindestens ``stufe``) – wie in der .exe, wo z. B. Qualitago und der
Dokumentenabgleich nur bestimmten Personen angezeigt werden.
"""

from __future__ import annotations

from dataclasses import dataclass

from . import rechte


@dataclass(frozen=True)
class Unterseite:
    """Unterseite eines Moduls in der Navigationsleiste (z. B. Qualitago → Prüfkatalog)."""

    key: str
    titel: str
    pfad: str | None  # None = kommt in einem späteren Schritt
    schritt: str = ""


@dataclass(frozen=True)
class Modul:
    key: str
    titel: str
    beschreibung: str
    recht: str  # View-Key im Admin-Panel
    phase: str  # Phase im Plan, in der das Modul ins Web kommt
    stufe: str = "lesen"
    pfad: str | None = None  # gesetzt, sobald das Modul im Web läuft
    kurz: str = ""  # Name in der Navigationsleiste (sonst titel)
    unterseiten: tuple[Unterseite, ...] = ()

    @property
    def nav_titel(self) -> str:
        return self.kurz or self.titel


# Arbeitsbereiche von Qualitago (wie in der .exe), in der Leiste unter „Qualitago“
QUALITAGO_BEREICHE: tuple[Unterseite, ...] = (
    Unterseite("dashboard", "Dashboard", None, "Q6"),
    Unterseite("berater", "Beratervergleich", None, "Q6"),
    Unterseite("portfolio", "CRM-Portfolio", None, "Q3"),
    Unterseite("katalog", "Prüfkatalog", "/qualitago/katalog", "Q1"),
    Unterseite("tagesstand", "Tagesstand", "/qualitago/tagesstand", "Q2"),
)


MODULE: tuple[Modul, ...] = (
    Modul("basisinfo", "Basisinfo u. DL-Verzeichnis erstellen",
          "Basisinfo und Dienstleisterverzeichnis für einen Mandanten als Excel erstellen.",
          recht="docutago", phase="P6", kurz="Basisinfo erstellen"),
    Modul("basisinfo_import", "Basisinfo Einrichtungen importieren",
          "Einrichtungen aus einer ausgefüllten Basisinfo ins CRM übernehmen.",
          recht="docutago", phase="P6", kurz="Basisinfo importieren"),
    Modul("taetigkeitsbericht", "Tätigkeitsbericht erstellen",
          "DS-Tätigkeitsbericht als Word-Dokument erstellen.",
          recht="docutago", phase="P6", kurz="Tätigkeitsbericht"),
    Modul("ordnerstruktur", "Ordnerstruktur erstellen",
          "Ordnerstruktur und Datei-Rollout in DRACOON.",
          recht="ordnerstruktur", phase="P8", kurz="Ordnerstruktur"),
    Modul("dokumente", "Dokumentenerstellung",
          "Dokumente aus den Vorlagen für Mandanten erstellen, Vorlagen verwalten.",
          recht="docutago", phase="P5"),
    Modul("qualitago", "Qualitago QM-Bereich",
          "Prüfergebnisse der Qualitätssicherung ansehen und abhaken.",
          recht="qualitago", phase="P4", pfad="/qualitago", kurz="Qualitago",
          unterseiten=QUALITAGO_BEREICHE),
    Modul("abgleich", "Dokumentenabgleich",
          "Kundenanpassungen in alten Dokumenten finden und übernehmen.",
          recht="dokumentenabgleich", phase="P7"),
)


@dataclass(frozen=True)
class Kachel:
    modul: Modul
    aktiv: bool  # im Web verfügbar und anklickbar

    @property
    def hinweis(self) -> str:
        return "Im Web verfügbar" if self.aktiv else "Noch in der Docutago-.exe"


def kacheln(vorhanden: dict[str, str]) -> list[Kachel]:
    """Kacheln für eine Person: nur Module, für die sie das Recht hat, in fester Reihenfolge."""
    return [
        Kachel(modul=m, aktiv=bool(m.pfad))
        for m in MODULE
        if rechte.darf(vorhanden, m.recht, m.stufe)
    ]
