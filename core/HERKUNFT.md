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
| `zoho/client.py` | `util/zoho_client.py` | 6.6.8 | nur die Importe (`core.zoho.auth`, `core.errors`) und die Kopfzeile; sonst wörtlich. ruff-Ausnahmen in `pyproject.toml`, damit die Kopie unverändert bleibt |
| `zoho/auth.py` | `util/zoho_auth.py` | 6.6.8 | ohne fest eingebauten OAuth-Client (`DOCUTAGO_CLIENT_ID`/`_SECRET` der .exe): Client-ID und Secret müssen übergeben werden (aus Infisical); `refresh_parent_tokens` erneuert nur über das Parent-Objekt, kein Rückfall auf den Client der .exe |
| `zoho/sitzung.py` | `services/qm/headless_load.py` (`ZohoTokenSession`) | 6.6.8 | aufgeteilt: `ZohoSitzung` (Parent-Ersatz, holt Tokens über den Port `TokenStore`) und `ZohoTokenSpeicher` (TokenStore im Arbeitsspeicher, gleiche Erneuerungslogik: nach 3000 s, Lock); kein Standard-Client; abgelehnte Erneuerung → `TokenFehlt` |
| `dracoon/client.py` | `util/dracoon_client.py` | 6.6.8 | nur die Kopfzeile; sonst wörtlich (braucht openpyxl und python-dateutil, obwohl nur importiert). ruff-Ausnahmen in `pyproject.toml` |
| `dracoon/sitzung.py` | – (neu) | – | `DracoonSitzungsClient`: Unterklasse des Clients der .exe, holt das Token je Anfrage über den Port `TokenStore` statt eines festen Tokens; Adresse `https://my.actago.de` wie in der .exe |
| – | `util/dracoon_login.py`, `util/dracoon_service_auth.py` | – | **nicht übernommen**: Anmeldung über lokalen Empfänger/Browser/Keyring bzw. Dienstkonto gibt es im Web nicht; DRACOON-Anmeldung je Nutzer kommt in Phase 3 |
| `tests/test_zoho.py` | `tests/test_qualitago_headless.py` (ZohoTokenSessionTests, ZohoAuthTests) | 6.6.8 | auf TokenStore/ZohoSitzung angepasst, dazu 401-Wiederholung im Client und Prüfung „keine Zugangsdaten im Kern“ |
| `tests/test_dracoon.py` | – (neu) | – | Token je Anfrage, 401-Wiederholung, Wiederholung nur beim Lesen, Namensbereinigung wie in der .exe |
| `qm/*.py` (23 Dateien) | `services/qm/*.py` | 6.6.8 | nur Import-Zeilen (`services.qm` → `core.qm`, `util.*` → `core.zoho`/`core.dracoon`/`core.errors`); sonst wörtlich. Ausnahmen siehe die nächsten zwei Zeilen. ruff-Ausnahmen in `pyproject.toml` |
| `qm/headless_load.py` | `services/qm/headless_load.py` | 6.6.8 | `ZohoTokenSession` ohne eingebauten Zoho-Client als Standard (Client-ID/Secret Pflicht); `load_published_snapshot` nimmt wahlweise `dracoon_client=` (z. B. `DracoonSitzungsClient`) statt eines Tokens; ohne Client und Token läuft es ohne DRACOON (statt eines Clients mit leerem Token) |
| `qm/calls_cache.py` | `services/qm/calls_cache.py` | 6.6.8 | **Fehlerbehebung**: `_connect` schließt die SQLite-Verbindung jetzt (wie `snapshot_repository._connect` in der .exe); vorher blieben Verbindungen offen (ResourceWarning unter Python 3.14). In der .exe nicht geändert |
| `tests/qm/*.py` (30 Dateien) | `tests/test_*.py` (Qualitago) | 6.6.8 | nur Modulnamen ersetzt; zusätzlich Client-ID/Secret für `ZohoTokenSession` und ein Test für `dracoon_client=` |
| `tests/qm/test_qualitago_headless.py` | `tests/test_qualitago_headless.py` | 6.6.8 | nur die Kern-Teile; weggelassen: Qt-Importprüfung, Fehlerfenster, Dienstkonto, .env-Datei, Server-Skript |
| – | `tests/test_project_start_detail.py`, `tests/test_qualitago_room_snapshot.py` | – | **nicht übernommen**: brauchen die Qt-Oberfläche bzw. `controllers` |
| – | `scripts/qualitago_tagesstand.py` | – | **nicht übernommen**: Nachtlauf bleibt vorerst auf SARTAGO (Plan Phase 4: später Nachtlauf in der Web-App) |
