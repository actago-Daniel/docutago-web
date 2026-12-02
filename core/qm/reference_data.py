"""Schreibgeschützte Stammdaten für den lokalen Qualitago-Prototyp.

Die Qualitätskriterien wurden am 03.08.2026 aus dem bereitgestellten
Qualitätsanforderungskatalog übernommen. Die Beraterübersicht ist ein lokaler
Snapshot der in Zoho CRM an Accounts hinterlegten Felder ``Berater_DSB`` und
``Berater_ISB`` vom selben Tag. Es sind keine Mandantennamen, E-Mail-Adressen
oder Zugangsdaten enthalten.
"""

from __future__ import annotations


ADVISOR_SNAPSHOT_DATE = "03.08.2026"
ADVISOR_ACCOUNT_COUNT = 3698

# (Name, Zuordnungen in Berater_DSB, Zuordnungen in Berater_ISB)
ADVISORS: tuple[tuple[str, int, int], ...] = (
    ("Aminzada", 11, 20),
    ("Finkl", 6, 0),
    ("Fischer", 11, 25),
    ("Funer", 29, 24),
    ("Geiss", 29, 29),
    ("Gioftsiou", 37, 38),
    ("Grinninger", 37, 36),
    ("Guglberger", 10, 6),
    ("Hirsch", 22, 33),
    ("Kampfl", 0, 29),
    ("Lang", 1, 0),
    ("Leistner", 6, 10),
    ("Limbrunner", 0, 52),
    ("Nuss", 3, 0),
    ("Ostheimer", 29, 0),
    ("Pflügler", 15, 0),
    ("Piekenbrock", 22, 24),
    ("Pirngadi", 24, 21),
    ("Schmerbeck", 4, 0),
    ("Schmidt", 27, 16),
    ("Staudacher", 24, 24),
    ("Sturm", 18, 8),
    ("Stühler", 27, 2),
    ("Treimer", 15, 0),
    ("Unterberg", 14, 11),
    ("Unterreithmeier", 0, 1),
    ("Wallek", 10, 0),
    ("Wawacek", 19, 12),
    ("Wilhelm", 0, 1),
)


# Spalten: ID, Prozessschritt, Kennzahl, Beschreibung, Umsetzungsnachweis,
# Quelle, Sollzustand, Orange, Rot, Eskalation, Hinweise.
QUALITY_REQUIREMENTS: tuple[tuple[str, ...], ...] = (
    (
        "1", "Projektstart", "Ersttelefonat",
        "Durchführung des rechtzeitigen Erstkontakts mit neu-übernommenen Kunden",
        "Der Eintrag muss im CRM als \"Aktivität\" hinterlegt sein UND eine Dauer von mindestens 20 Minuten umfassen.",
        "CRM", "spätestens 5 Werktage vor Projektstart", "5 Werktage vor Projektstart",
        "2 Werktage vor Projektstart", "1 Werktag vor Projektstart", "",
    ),
    (
        "2", "Projektstart", "Nachvollziehbare Vereinbarung Ersttermin",
        "Eintragung der Termine zum Kickoff und zur GAP-Analyse",
        "Eine erledigte Aufgabe mit Kick-off-/Ersttermin- und GAP-Bezug muss in Zoho Projects vorhanden sein; das Startdatum ist der Terminnachweis.",
        "Projects", "am Tag des Ersttelefonats", "1 Werktag nach Ersttelefonat",
        "3 Werktage nach Ersttelefonat", "5 Werktage nach Ersttelefonat", "",
    ),
    (
        "3", "Projektstart", "Dauer Ersttermin", "Dauer des Kickoff- und GAP-Termins",
        "Der Eintrag \"Kick-Off + GAP-Analyse\" muss im CRM als \"Meeting\" hinterlegt sein UND dabei mindestens 6 Stunden umfassen.",
        "CRM", "Umfang von mindestens 6 Std.", "-", "Umfang < 6 Std.", "-", "",
    ),
    (
        "4", "Projektstart", "Anstoßen der Durchführung Webcheck", "Rechtzeitiges Anstoßen des Webchecks",
        "Die Aufgabe \"Web-Check durchführen\" muss erledigt und einem der zuständigen Teams \"Backoffice\" oder \"Team Web-Check\" zugeordnet sein.",
        "Projects", "spätestens 10 Werktage nach Projektstart", "11 Werktage nach Projektstart",
        "16 Werktage nach Projektstart", "20 Werktage nach Projektstart", "",
    ),
    (
        "5", "Projektstart", "Meldung Aufsichtsbehörde",
        "Rechtzeitige Meldung bei der Aufsichtsbehörde, sobald die PDF vorhanden ist",
        "Die Aufgabe \"Neumeldung des DSB bei der Aufsichtsbehörde\" muss erledigt und einem Team zugeordnet sein.",
        "Projects", "spätestens 10 Werktage nach Projektstart", "11 Werktage nach Projektstart",
        "16 Werktage nach Projektstart", "20 Werktage nach Projektstart", "",
    ),
    (
        "6", "Projektstart", "Vereinbarung Zielgespräch",
        "Vereinbarung des Termins zum Zielgespräch für die Ergebnispräsentation",
        "Ein CRM-Meeting mit dem Titel \"Ergebnispräsentation\" muss stattgefunden haben.",
        "CRM", "spätestens zum Ende des dritten Projektmonats",
        "31 Werktage nach Abschluss der GAP-Analyse", "50 Werktage nach Abschluss der GAP-Analyse",
        "60 Werktage nach Abschluss der GAP-Analyse",
        "Erinnerung erfolgt vor Ablauf der Frist, damit noch rechtzeitiges Handeln möglich ist",
    ),
    (
        "7", "Projektstart", "Abschluss Erstaufwand", "Abschluss des Erstaufwandes",
        "Die Aufgabe \"Erstaufwand abgeschlossen\" ist in Projects als \"erledigt\" markiert",
        "Projects", "spätestens zum Ende des dritten Projektmonats",
        "31 Werktage nach Abschluss der GAP-Analyse", "50 Werktage nach Abschluss der GAP-Analyse",
        "60 Werktage nach Abschluss der GAP-Analyse",
        "Erinnerung erfolgt vor Ablauf der Frist, damit noch rechtzeitiges Handeln möglich ist",
    ),
    (
        "8", "Projektstart", "Ablage Maßnahmenplan", "Ablage des Maßnahmenplans als Excel-Datei im Kundenordner",
        "Der \"Maßnahmenplan\" muss unter \"\\Informationssicherheit\\05. Maßnahmenplan\" abgelegt sein. (Empfehlung: Suche nach \"Maßnahme*\")",
        "my.actago", "spätestens 5 Werktage nach der Ergebnispräsentation",
        "6 Werktage nach Termin Ergebnispräsentation", "10 Werktage nach Termin Ergebnispräsentation",
        "14 Werktage nach Termin Ergebnispräsentation", "",
    ),
    (
        "9", "Projektstart", "Dokumente der GAP-Analyse",
        "Ablage mitgeltender Dokumente der GAP-Analyse (Begehungsprotokoll, Mitschriften, Compliance Tool)",
        "Die genannten Dokumente müssen in den jeweiligen Unterordnern des übergeordneten Pfads abgelegt sein: \"\\Intern\\1_DS_ISEC\\13_GAP-Analyse_Begehungen\"",
        "my.actago", "spätestens 5 Werktage nach der Ergebnispräsentation",
        "6 Werktage nach Termin Ergebnispräsentation", "14 Werktage nach Termin Ergebnispräsentation",
        "20 Werktage nach Termin Ergebnispräsentation", "",
    ),
    (
        "10", "Projektstart", "Terminvereinbarung Erst-Sensibilisierung (Erstaufwand)",
        "Vereinbarung des Termins zur ersten Sensibilisierungsmaßnahme bis zum Zielgespräch",
        "tbd IT", "CRM", "spätestens 10 Werktage nach Ergebnispräsentation", "-",
        "> 10 Werktage nach Ergebnispräsentation noch kein Eintrag im CRM vorhanden", "-", "",
    ),
    (
        "11", "Flatrate", "Vereinbarung der Sensibilisierungstermine",
        "Vereinbarung der Sensibilisierungstermine sowie die Ablage der mitgeltenden Dokumentation",
        "tbd IT", "CRM", "mindestens jährlich nach Abschluss der Ergebnispräsentation", "-",
        "letzte Sensibilisierung > 220 Werktage her", "letzte Sensibilisierung > 240 Werktage",
        "Sollte ein Kunde nur den Erstaufwand und keine Flat besitzen, muss die Terminvereinbarung auch binnen des Erstaufwands erfolgen",
    ),
    (
        "12", "Flatrate", "Erstellung Flatdokumente",
        "Fertigstellen der Flat-Dokumente (insb. IT-BHB, IT-NFHB, Schulungskonzept)",
        "Mitgeltende Aufgaben, die den Zusatz \"(Flat)\" im Titel haben, müssen den Status \"erledigt\" haben",
        "Projects", "Fertigstellung spätestens ein Jahr nachdem Zielgespräch",
        "> 110 Werktage nach Zielgespräch", "> 150 Werktage nach Zielgespräch", "> 200 Werktage nach Zielgespräch",
        "Erinnerung erfolgt vor Ablauf der Frist, damit noch rechtzeitiges Handeln möglich ist",
    ),
    (
        "13", "Flatrate", "Regelmäßiger Kundenkontakt",
        "Ein regelmäßiger persönlicher Kontakt mit dem Kunden ist vorauszusetzen",
        "Mindestens ein Termin pro Quartal muss im CRM unter \"Meetings\" hinterlegt sein (unabhängig des Orts oder ob es sich um ein Quartalsgespräch oder um regelmäßige Jour Fixe-Termine handelt)",
        "CRM", "-", "letzter Kontakt > 50 Werktage", "letzter Kontakt > 60 Werktage",
        "letzter Kontakt > 70 Werktage", "",
    ),
    (
        "14", "Flatrate", "Erster Tätigkeitsbericht",
        "Anstoßen und Übermittlung des ersten Tätigkeitsbericht an den Kunden",
        "tbd IT", "Projects", "Spätestens zum Jahreswechsel (ca. 20.01.)", "-",
        "> 250 Werktage nach Ergebnispräsentation (TBD)", "-",
        "Keine Eskalationsstufe erforderlich, da bei roter Ampfel direkt Kontakt mit TASP und anschl. Automatisierte Erstellung unter Berücksichtigung von Berater-Wünschen",
    ),
    (
        "15", "Flatrate", "Tätigkeitsbericht",
        "Anstoßen und Übermittlung des Tätigkeitsbericht an den Kunden",
        "tbd IT", "Projects", "mindestens jährlich, spätestens zum Jahreswechsel (ca. 20.01.)", "-",
        "> 250 Werktage nach letztem Tätigkeitsbericht", "-",
        "Keine Eskalationsstufe erforderlich, da bei roter Ampfel direkt Kontakt mit TASP und anschl. Automatisierte Erstellung unter Berücksichtigung von Berater-Wünschen",
    ),
    (
        "16", "Flatrate", "Termineinstellung des ersten Jahresgesprächs",
        "Vereinbarung des Jahresgesprächs (inkl. Durchführung jährliche Begehung)",
        "Der Eintrag \"Jahresgespräch\" muss im CRM als \"Meeting\" hinterlegt sein",
        "CRM", "spätestens 12 Monate nach Ergebnispräsentation",
        "> 200 Werktage nach Ergebnispräsentation (noch kein Termin im CRM hinterlegt)",
        "> 250 Werktage nach Ergebnispräsentation", "> 260 Werktage nach Ergebnispräsentation", "",
    ),
    (
        "17", "Flatrate", "Termineinstellung des Jahresgesprächs",
        "Vereinbarung des Jahresgesprächs (inkl. Durchführung jährliche Begehung)",
        "Der Eintrag \"Jahresgespräch\" muss im CRM als \"Meeting\" hinterlegt sein",
        "CRM", "spätestens 12 Monate nach letztem Jahresgespräch",
        "> 200 Werktage nach letztem Jahresgespräch (noch kein Termin im CRM hinterlegt)",
        "> 250 Werktage nach letztem Jahresgespräch", "> 260 Werktage nach letztem Jahresgespräch", "",
    ),
    (
        "18", "Flatrate", "Dauer Jahresgespräch",
        "Jahresgespräch sollte mindestens 2 Stunden andauern, damit auch die jährliche Begehung stattfinden kann",
        "Der Eintrag \"Jahresgespräch\" muss im CRM als \"Meeting\" hinterlegt sein UND mindestens 2 Stunden umfassen",
        "CRM", "Umfang von mindestens 2 Std.", "-", "Umfang < 2 Std.", "-", "",
    ),
    (
        "19", "Flatrate", "Regelmäßiger Review", "Durchführung des regelmäßigen Reviews",
        "Für DSB muss die Aufgabe \"Review DSMS-Dokumente (bei Bedarf Aufgaben erstellen)\", für ISB die Aufgabe \"Review ISEC-Dokumente (bei Bedarf Aufgaben erstellen)\" dem \"Backoffice\" als zuständiges Team zugewiesen sein.",
        "Projects", "alle 2 Jahre", "-", "> 500 Werktage seit Dokumenten-Ersterstellung bzw. letztem Review", "-", "",
    ),
    (
        "20", "Flatrate", "Regelmäßiger Webcheck", "Durchführung des regelmäßigen Webchecks",
        "Die Aufgabe \"Review Web-Check und DSE\" muss dem \"Backoffice\" als zuständiges Team zugewiesen sein.",
        "Projects", "jährlich", "-", "> 250 Werktage seit Dokumenten-Ersterstellung bzw. letztem Review", "-", "",
    ),
    (
        "21", "Flatrate", "Abschluss Kundenanfragen (inkl. Aufsichtsbehörde)",
        "Abschluss der Kundenanfragen in Projects (Unter Berücksichtigung der Reaktionszeit von 24 Stunden)",
        "Alle Aufgaben der Aufgabenliste \"Kundenanfragen\" in Projects müssen \"erledigt\" sein.\n\nHinweis zur Filterung der Kundenanfragen: \"verknüpftes Team\" ist leer und der Status auf \"in Arbeit\" oder \"Zur Überprüfung Berater\"",
        "Projects", "spätestens nach 24 Stunden", "> 25 Stunden (Reminder für die Pflege und Abschluss der Anfrage)",
        "> 48 Stunden", "> 96 Stunden",
        "Projects: Entweder \"verknüpftes Team\" ist leer und der Status auf \"in Arbeit\" oder \"Zur Überprüfung Berater\"\n\n--> zusätzlich neuer Status \"Rückfrage an Kunde\" gewährleistet, dass offene Themen nicht im Controlling ausgespielt werden",
    ),
    (
        "22", "Flatrate", "Status \"Rückfrage an Kunde\"",
        "Der Status \"Rückfrage an Kunde\" sollte nicht dauerhaft verwendet, sondern nochmals auf den Kunden zugegangen werden.",
        "Hinweis an IT: in diesem Fall gibt es keinen klassischen Umsetzungsnachweis. Entweder wird der Status verwendet oder nicht, wird er verwendet greift die Ampel.",
        "Projects", "spätestens innerhalb von 9 Werktagen", "> 10 Werktage Status unverändert",
        "> 14 Werktage", "> 16 Werktage",
        "Projects: Zeitstempel des Status \"Rückfrage an Kunde\" und Zeitstempel des letzten Kommentars",
    ),
    (
        "23", "Flatrate", "Reaktionszeit Betroffenenrechte",
        "Einhaltung der Reaktionszeiten bei Betroffenenrechte",
        "Aufgaben zu den Betroffenenrechten muss als \"erledigt\" hinterlegt sein. (TBD Filterung \"Betroffenenrechte\")",
        "Projects", "spätestens nach 20 Werktagen", "> 10 Werktage nach Eingang",
        "> 15 Werktage nach Eingang", "> 18 Werktage",
        "Erinnerung erfolgt vor Ablauf der Frist, damit noch rechtzeitiges Handeln möglich ist",
    ),
    (
        "24", "Beraterwechsel", "Vereinbarung Termin \"Beraterwechsel\"",
        "Der Termin zum Kennenlernen nach einem Beraterwechsel muss 4 Wochen nach Übernahme des Kunden im CRM hinterlegt sein",
        "Der Eintrag \"Beraterwechsel\" oder \"Kennenlern*\" muss im CRM als \"Meeting\" hinterlegt sein.",
        "CRM", "spätestens nach 20 Werktagen", "> 10 Werktage (Reminder für Terminvereinbarung)",
        "> 15 Werktage (Reminder für Terminvereinbarung)", "> 20 Werktage",
        "Erinnerung erfolgt vor Ablauf der Frist, damit noch rechtzeitiges Handeln möglich ist",
    ),
    (
        "25", "Kunden-Offboarding", "Vereinbarung des Offboarding-Termins mit dem Kunden",
        "Vereinbarung des Termins zum Kunden-Offboarding. Der Termin sollte 6 Wochen vor Projektende vereinbart sein",
        "Der Eintrag \"Offboarding\" muss im CRM als \"Meeting\" hinterlegt sein",
        "CRM", "-", "< 30 Werktage bis zum Projektende", "< 25 Werktage bis zum Projektende",
        "< 20 Werktage bis zum Projektende", "",
    ),
    (
        "26", "Allgemein", "Aktualität des Maßnahmenplans",
        "Regelmäßige Aktualisierung des Maßnahmenplans (mind. 1x jährlich)",
        "tbd technische Umsetzung anhand von Zeitstempel", "my.actago", "mindestens jährlich", "-",
        "letzte Änderung > 220 Werktage her", "-",
        "Wie ist die technische Nachvollziehbarkeit möglich? (Dateigröße? Zeitstempel??)",
    ),
    (
        "27", "Allgemein", "Dokumentenübermittlung", "Korrekte Ablage von Kundendokumente",
        "In den definierten Kundenordnern dürfen keine Worddateien abgelegt sein:\n\nISEC: 01, 02, 03\nDS: alle außer 03.2 und 03.3",
        "my.actago", "keine Word-Dateien im Live-Ordner", "-",
        "Sobald Word-Dateien im Live-Ordner abgelegt sind", "Sofern Nachbesserung nicht erfolgt",
        "Skript, muss mehrfach täglich durchlaufen - bestenfalls Echtzeit/ongoing -> mindestens 2 Mal täglich -> für bestimmte Ordner",
    ),
    (
        "28", "Allgemein", "LSI-Siegel im CRM",
        "Aktualisierung des LSI-Siegels im CRM nach Projektabschluss",
        "Die CRM-Felder \"Erteilt am\" und \"gültig bis\" müssen gepflegt sein.",
        "CRM", "Spätestens 14 Werktage nach Projektabschluss", "> 15 Werktage",
        "> 30 Werktage", "> 40 Werktage", "",
    ),
    (
        "29", "Allgemein", "Eintragung der Kundeninformationen bei Projektstart in CRM",
        "Initiales Hinterlegen der Einrichtungen des Kunden im CRM",
        "Typen \"Kommunale\" Kunden und \"kirchliche Trägerschaften\": Unter \"Einrichtungen\" müssen mindestens drei Angaben hinterlegt sein. (d.h. mindestens das Rathaus und zwei weitere Einrichtungen.)\n\nTyp privatwirtschaftliche Kunden: Unter \"Einrichtungen\" muss mindestens eine Angabe hinterlegt sein.",
        "CRM", "Spätestens 4 Werktage nach Projektstart", "> 5 Werktage nach Projektstart",
        "> 15 Werktage nach Projektstart", "> 25 Werktage nach Projektstart", "",
    ),
)
