# Herkunft der Dateien in `core/`

Die Fachlogik wird aus der Docutago-.exe **kopiert** (Repo `actago/docutago`, Ordner
`C:\Projekte\docutago\docutago`). Die .exe wird dabei nicht verändert.

Damit später klar ist, welche Änderungen der .exe noch nachgezogen werden müssen,
steht hier je Datei: Quelle, Stand der .exe beim Kopieren und was angepasst wurde.
Ändert sich eine Quelldatei in der .exe danach noch, muss die Änderung hier von Hand
nachgezogen werden (deshalb gilt je Modul ein Feature-Freeze in der .exe, Plan 14).

Stand der .exe: `_info.py` → `__version__` 6.6.8, baramundi 0.5.4.5.

| Datei in `core/` | Quelle in der .exe | Stand | Anpassungen |
| --- | --- | --- | --- |
| `errors.py` | `util/errors.py` | 6.6.8 | keine |
| `ports.py` | – (neu, Plan 5.2) | – | – |
