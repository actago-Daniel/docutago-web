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
| `tests/test_zoho.py` | `tests/test_qualitago_headless.py` (ZohoTokenSessionTests, ZohoAuthTests) | 6.6.8 | auf TokenStore/ZohoSitzung angepasst, dazu 401-Wiederholung im Client und Prüfung „keine Zugangsdaten im Kern“ |
