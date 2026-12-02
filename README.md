# Docutago Web

Docutago als Web-App – eigenständiges Projekt **neben** der Docutago-.exe.
Die .exe (Repo `actago/docutago`) wird hier nicht verändert und läuft weiter wie bisher.

Stand: Gerüst aus Phase 1 (P1-07) plus Zoho-Login (P1-07b), Betrieb mit Test- und
Live-Umgebung auf eigenem Server, Arbeitsablauf wie bei der Büro App, alle Einstellungen
und Geheimnisse in **Infisical** (E13) – es gibt keine `.env`-Dateien. Fachmodule kommen ab Phase 4;
seit Phase 2 gibt es den Kern `core/` für die aus der .exe übernommene Fachlogik, seit Phase 3
die verschlüsselt gespeicherte Zoho-Anmeldung (Datenbank-Tabelle `oauth_tokens`).
Plan: siehe Claude Doc „Docutago als Web-App – Umstellungsplan“.

## Überblick: Lokal, Test, Live

| | Lokal (dein PC) | Test | Live |
| --- | --- | --- | --- |
| Adresse | http://127.0.0.1:8000 | https://docutago-test.actago.info | https://docutago.actago.info |
| Ordner | `C:\Projekte\docutago-web` | `/opt/docutago-web-test` | `/opt/docutago-web` |
| Git-Branch | eigener Branch | `test` | `main` |
| Start | PyCharm / `deploy/compose.dev.yaml` | `docker-compose.test.yml` | `docker-compose.yml` (mit Caddy) |
| Einstellungen | Infisical `dev` (dein Login) | Infisical `staging` | Infisical `prod` |
| Zugang | `infisical login` | Datei `infisical-zugang` (Machine Identity staging) | Datei `infisical-zugang` (Machine Identity prod) |
| Daten | lokale Testdatenbank | Volume `docutago-web-test_pgdata` | Volume `docutago-web_pgdata` |
| Kennzeichen | – | roter Balken „TESTUMGEBUNG“, „[TEST]“ im Tab | – |

Test und Live laufen auf **demselben Server**, sind aber komplett getrennt (eigene
Container, eigene Datenbank, eigene Schlüssel). Der Caddy der Live-Installation bedient
beide Adressen. Läuft der Test nicht, antwortet nur dessen Adresse mit Fehler 502.

## Voraussetzungen

- Python 3.14 (wie im Docker-Image): `winget install Python.Python.3.14`, dann im Projektordner
  `py -3.14 -m venv .venv` und `.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt`
- Docker Desktop (für PostgreSQL, redis und den Worker)
- PyCharm (optional)
- Git und GitHub CLI: `winget install GitHub.cli`, PowerShell neu öffnen, `gh auth login`
- Infisical-CLI: `winget install infisical`, PowerShell neu öffnen,
  `infisical login --domain https://intern-infisical.actago.de`

## Infisical einrichten (einmalig)

Alle Werte stehen in Infisical. Welche es gibt, steht (nur mit Namen) in
`deploy/infisical-schluessel.txt` – `install-linux.sh` prüft danach, ob alles da ist.

1. **Projekt** „Docutago“ auf https://intern-infisical.actago.de (ID `0b8a8148-2b3d-451b-ac4d-0729dd809bdd`,
   steht schon in `.infisical.json` und `infisical-zugang.example`), Umgebungen `dev`, `staging`, `prod`.
   **Stand 30.11.2026 angelegt:** prod und staging je `DOCUTAGO_SESSION_SECRET`, `POSTGRES_PASSWORD`
   (Zufallswerte), `DOCUTAGO_ZOHO_REDIRECT_URI`; dev `DOCUTAGO_ZOHO_REDIRECT_URI`; prod `/server` mit
   `APP_DOMAIN`, `APP_DOMAIN_TEST`, `BACKUP_TAGE`. **Fehlt noch:** `DOCUTAGO_ZOHO_CLIENT_ID` und
   `_SECRET` in allen drei Umgebungen.
2. **Werte im Ordner `/`** (bekommen die Container beim Start):

   | Name | dev | staging | prod |
   | --- | --- | --- | --- |
   | `DOCUTAGO_SESSION_SECRET` | – | `openssl rand -hex 32` | eigener Wert `openssl rand -hex 32` |
   | `POSTGRES_PASSWORD` | – | `openssl rand -hex 32` | eigener Wert `openssl rand -hex 32` |
   | `DOCUTAGO_ZOHO_CLIENT_ID` / `_SECRET` | Dev-Client | Client Test | Client Live |
   | `DOCUTAGO_ZOHO_REDIRECT_URI` | `http://127.0.0.1:8000/auth/zoho/callback` | `https://docutago-test.actago.info/auth/zoho/callback` | `https://docutago.actago.info/auth/zoho/callback` |

3. **Ordner `/server`** nur in `prod` (liest nur der Server selbst, alles optional):
   `APP_DOMAIN`, `APP_DOMAIN_TEST`, `BIND_IP`, `CERT_DIR`, `BACKUP_EMPFAENGER`, `BACKUP_TAGE`,
   `BACKUP_EXTERN`.
4. **Machine Identities** (Universal Auth), je eine für `staging` und `prod`, nur **lesen** und nur auf
   ihre Umgebung. Client ID und Client Secret kommen auf den Server in `infisical-zugang`
   (Vorlage `infisical-zugang.example`).
5. Dich selbst mit Leserecht auf `dev` (für PyCharm).

Wichtig:

- `DOCUTAGO_ENV`, `DOCUTAGO_DB_HOST` und `DOCUTAGO_REDIS_URL` **nicht** in Infisical anlegen –
  die setzt Compose je Umgebung.
- Wert geändert → auf dem Server `bash deploy.sh --neu-starten` (die Container holen die Werte
  nur beim Start).
- `POSTGRES_PASSWORD` wirkt nur beim allerersten Start der Datenbank. Später ändern heißt
  zusätzlich in der Datenbank: `docker exec -it docutago-web-db psql -U docutago -c "ALTER USER docutago PASSWORD '…'"`.
- Ist Infisical beim Start nicht erreichbar, startet der Container nicht (Absicht, Plan 9.2);
  laufende Container sind nicht betroffen.

## Einrichten in PyCharm

1. **File → Open** → diesen Ordner `docutago-web` öffnen.
2. Interpreter: **Settings → Project → Python Interpreter → Add Interpreter →
   Virtualenv**, Ordner `.venv` im Projekt, Python 3.14.
3. Im PyCharm-Terminal: `pip install -r requirements-dev.txt`
4. Infisical-CLI installiert und `infisical login` erledigt (siehe oben). Ohne Login startet die
   App trotzdem – dann mit der lokalen Test-Anmeldung statt Zoho.
5. Dienste starten (Terminal):
   ```powershell
   docker compose -f deploy/compose.dev.yaml up --build db redis worker
   ```
6. Oben rechts die Ausführungskonfiguration **Docutago Web** wählen → Start oder Debug.
   Sie startet `werkzeuge/start_lokal.py`: holt die `dev`-Werte aus Infisical (nur in den
   Speicher, keine Datei) und startet die App. In der Ausgabe stehen die Namen der geladenen Werte.
7. Browser: **http://127.0.0.1:8000** (genau so, nicht `localhost`)

Die Konfigurationen **Docutago Web** und **Tests** liegen in `.run/` und erscheinen
in PyCharm automatisch.

## Alternative: alles lokal in Docker

```powershell
infisical run --env=dev -- docker compose -f deploy/compose.dev.yaml up --build
```

(ohne `infisical run --env=dev --` startet die App mit der Test-Anmeldung)

Beenden: `Strg+C`, danach `docker compose -f deploy/compose.dev.yaml down`
(mit `-v` wird auch die lokale Testdatenbank gelöscht).

Hinweis: Läuft auf deinem PC schon ein PostgreSQL auf Port 5432 oder ein redis auf 6379,
startet der jeweilige Container nicht. Dann den lokalen Dienst beenden.

## Arbeitsablauf (ablauf)

Wie bei der Büro App: Jede Änderung entsteht in einem **eigenen Branch**, geht zuerst in die
**Testumgebung** und nach der Abnahme **live**. Auf `main` und `test` wird nie direkt
gearbeitet, nur über Pull Requests. Aufruf im Projektordner (PowerShell: `.\ablauf …`,
Eingabeaufforderung: `ablauf …`):

| Befehl | Was passiert |
| --- | --- |
| `.\ablauf erstmalig` | nur einmal: Ordner mit dem leeren Repo `actago-Daniel/docutago-web` verbinden, erster Commit, `main` und `test` hochladen |
| `.\ablauf neu <name>` | neuen Branch vom aktuellen `main` anlegen |
| `.\ablauf pruefen` | Tests (pytest) und Code-Prüfung (ruff) lokal |
| `.\ablauf test` | Tests und ruff – nur wenn grün: committen (fragt nach neuen Dateien und einem Satz), pushen, PR nach `test` anlegen und mergen, per ssh `deploy.sh` im Testordner, Update-Notiz in Obsidian |
| `.\ablauf live` | nur wenn genau dieser Stand schon in `test` war: Rückfrage („live“ eintippen), PR nach `main`, `deploy.sh` im Live-Ordner (sichert vorher), Update-Notiz, lokal zurück auf `main` |
| `.\ablauf abgleich` | `main` nach `test` übernehmen und die Testumgebung ausrollen |
| `.\ablauf stand` | wo stehe ich, was ist der nächste Schritt |
| `.\ablauf doku` | Entwicklungsdoku in Obsidian auffrischen |

Der Server steht oben in `werkzeuge\ablauf.ps1` bei `$StandardServer` (Benutzer@IP) –
**einmalig eintragen**. Alternativ `setx ABLAUF_SERVER benutzer@ip`. Ordner lassen sich über
`ABLAUF_ORDNER_TEST` und `ABLAUF_ORDNER_LIVE` ändern.

Auf dem Server wird nichts von Hand geändert – nur `deploy.sh` (über `ablauf`).
`deploy.sh` bricht ohne Änderung ab, wenn im Ordner Dateien von Hand geändert wurden, der
Ordner auf dem falschen Branch steht oder der Stand nicht einfach vorgespult werden kann.

## Erstmalig: GitHub-Repo verbinden

Der Code liegt vorerst im Repo **actago-Daniel/docutago-web** (privat). Ein späterer Umzug in die
Organisation **actago** heißt: Repo dort anlegen, `git remote set-url origin …` am PC, auf dem Server
in beiden Ordnern ebenfalls `git remote set-url origin …`, Deploy Key im neuen Repo eintragen und
`$Repo` in `werkzeuge\ablauf.ps1` anpassen.

1. Auf github.com das Repository **docutago-web** anlegen –
   **leer** (ohne README, ohne .gitignore, ohne Lizenz), privat.
2. Im Projektordner: `.\ablauf erstmalig`
3. Im Repo unter *Settings → Branches* optional `main` und `test` schützen
   (kein force-push, kein Löschen).

## Server einrichten (einmalig)

Ausgangslage: frischer Linux-Server (Ubuntu/Debian), noch nichts installiert. Alles als
der Benutzer, mit dem sich `ablauf` per ssh anmeldet.

**1. Docker, Git, age, openssl, Infisical-CLI**

```bash
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker $USER          # danach einmal ab- und wieder anmelden
sudo apt install -y git age openssl
curl -1sLf 'https://artifacts-cli.infisical.com/setup.deb.sh' | sudo -E bash
sudo apt-get update && sudo apt-get install -y infisical
```

**2. Lesender Zugang des Servers zu GitHub (Deploy Key)**

```bash
ssh-keygen -t ed25519 -f ~/.ssh/docutago_web_deploy -N ""
cat ~/.ssh/docutago_web_deploy.pub
```

Den öffentlichen Schlüssel im Repo unter *Settings → Deploy keys → Add deploy key*
eintragen, **ohne** „Allow write access“. Dann `~/.ssh/config` ergänzen:

```
Host github-docutago-web
    HostName github.com
    User git
    IdentityFile ~/.ssh/docutago_web_deploy
    IdentitiesOnly yes
```

Prüfen: `ssh -T github-docutago-web` → „successfully authenticated“.

**3. Ordner anlegen und Code holen**

```bash
sudo mkdir -p /opt/docutago-web /opt/docutago-web-test
sudo chown $USER: /opt/docutago-web /opt/docutago-web-test
git clone -b main git@github-docutago-web:actago-Daniel/docutago-web.git /opt/docutago-web
git clone -b test git@github-docutago-web:actago-Daniel/docutago-web.git /opt/docutago-web-test
```

**4. Von der Systemadministration**

- Interner DNS: `docutago.actago.info` und `docutago-test.actago.info` auf die Server-IP
- Zertifikat: kommt automatisch von **Let's Encrypt** über die DNS-Zone bei Hetzner
  (siehe „Zertifikat“). Dafür ein API-Token in der Hetzner Console anlegen (Projekt mit der
  Zone `actago.info` → Sicherheit → API-Tokens → „Lesen & Schreiben“) und in Infisical
  `prod`, Ordner `/server`, als `HETZNER_API_TOKEN` eintragen, dazu `ACME_EMAIL`
- Zugriff nur intern bzw. über VPN (E11), kein Port-Forwarding

**5. Zoho-Clients** (api-console.zoho.eu, „Server-based Applications“) mit diesen Redirect-URIs,
Client ID und Secret in Infisical eintragen (siehe „Infisical einrichten“):

- Live: `https://docutago.actago.info/auth/zoho/callback`
- Test: `https://docutago-test.actago.info/auth/zoho/callback`

**6. Live einrichten** (Werte in Infisical `prod` müssen angelegt sein)

```bash
cd /opt/docutago-web
bash install-linux.sh        # legt infisical-zugang an (Rechte 600) und hört auf
nano infisical-zugang        # Adresse, Projekt-ID, Client ID/Secret der Machine Identity prod
bash install-linux.sh        # prüft Infisical und Hetzner, baut, startet, wartet auf /health und Zertifikat
```

**7. Test einrichten** (braucht die laufende Live-Installation, deren Caddy auch den Test bedient)

```bash
cd /opt/docutago-web-test
bash install-linux.sh        # legt infisical-zugang an (INFISICAL_ENV=staging)
nano infisical-zugang        # Machine Identity staging – NICHT die von Live
bash install-linux.sh
```

**8. Sicherung einrichten** (nur Live)

```bash
cd /opt/docutago-web
bash backup.sh --schluessel-erzeugen   # privaten Schlüssel in den Passwort-Tresor,
                                       # öffentlichen in Infisical prod /server BACKUP_EMPFAENGER
bash backup.sh                         # erste Sicherung
bash backup.sh --einrichten            # jede Nacht um 01:30 Uhr
```

`BACKUP_EXTERN` in Infisical (`prod`, `/server`) für eine zweite Ablage außerhalb des Servers (P0-08).

**9. Auf dem PC:** Server in `werkzeuge\ablauf.ps1` bei `$StandardServer` eintragen und
einmal `ssh benutzer@ip` aufrufen (Fingerabdruck bestätigen). Ab jetzt läuft alles über
`.\ablauf test` und `.\ablauf live`.

Prüfen: `https://docutago.actago.info/health` → `{"datenbank":true,"redis":true}`

## Zertifikat

Caddy holt das Zertifikat für `docutago.actago.info` und `docutago-test.actago.info` selbst bei
Let's Encrypt und erneuert es rund 30 Tage vor Ablauf automatisch. Weil der Server von außen
nicht erreichbar ist, läuft der Nachweis über DNS (DNS-01): Caddy legt kurz einen
`_acme-challenge`-TXT-Eintrag in der Zone bei Hetzner an und löscht ihn danach wieder.
Den passenden Caddy baut `deploy/Dockerfile.caddy` (mit dem Baustein `caddy-dns/hetzner/v2`).

| Wert (Infisical `prod`, `/server`) | Bedeutung |
|---|---|
| `TLS_MODUS` | `hetzner` (Standard) oder `dateien` |
| `HETZNER_API_TOKEN` | Token aus der Hetzner Console (nicht aus der alten DNS-Console, die gibt es seit Mai 2026 nicht mehr) |
| `ACME_EMAIL` | Kontaktadresse für Let's Encrypt |
| `CERT_DIR` | nur bei `dateien`: Ordner mit `fullchain.pem` und `privkey.pem` (Standard `./zertifikat`) |

Prüfen: `docker logs docutago-web-proxy 2>&1 | grep -i certificate`

Ausgehend braucht der Server https zu `api.hetzner.cloud` und `acme-v02.api.letsencrypt.org`.
Die Namen sind danach im öffentlichen Zertifikatsverzeichnis (crt.sh) sichtbar; die Anwendung
selbst bleibt nur intern erreichbar.

## Sicherung

`backup.sh` sichert die Live-Datenbank (`pg_dump`) sowie `infisical-zugang` und ggf. die Zertifikatsdateien
nach `sicherungen/`, verschlüsselt mit **age**: In Infisical steht nur der öffentliche Schlüssel
(`BACKUP_EMPFAENGER`), der private liegt nur im Passwort-Tresor. Die übrigen Werte liegen in
Infisical und werden dort gesichert (beim Betreiber von Infisical klären, Plan 13.3).
`deploy.sh` sichert vor jedem Live-Update automatisch.

```bash
./backup.sh --liste
./backup.sh --wiederherstellen sicherungen/db-2026-12-01_0130.dump.age   # fragt JA und den privaten Schlüssel
```

Aufbewahrung `BACKUP_TAGE` (30). Die Testumgebung wird nicht gesichert.

## Zoho-Login einrichten (P1-07b)

Lokal:

1. https://api-console.zoho.eu → **Add Client** → **Server-based Applications**
   - Client Name: `Docutago Web DEV <Kürzel>`
   - Homepage URL: `http://127.0.0.1:8000`
   - Authorized Redirect URIs: `http://127.0.0.1:8000/auth/zoho/callback`
2. Client ID, Client Secret und Redirect-URI in Infisical, Umgebung `dev`, Ordner `/` eintragen.
3. Web-App in PyCharm neu starten. Die Test-Anmeldung verschwindet, sobald ein Zoho-Client da ist.

Ablauf: `/auth/zoho/login` → Zoho → `/auth/zoho/callback` mit `code` und `state`
→ Code gegen Access-Token tauschen → Profil (`/oauth/user/info`) und aktiven
CRM-Benutzer (`/crm/v7/users?type=CurrentUser`) lesen → neue Sitzung.

Geprüft wird: `state` (einmalig, höchstens 10 Minuten alt), Rechenzentrum EU
(`accounts-server`), E-Mail aus Profil = E-Mail des CRM-Benutzers, CRM-Benutzer aktiv,
Adresse endet auf `@actago.de`.

Berechtigungen (Scopes, `ZOHO_SCOPES` in `web/app/settings.py`, über `DOCUTAGO_ZOHO_SCOPES`
änderbar): Profil, CRM-Benutzer, CRM-Module, COQL, CRM-Einstellungen und Zoho Projects
(Portale, Projekte, Aufgabenlisten, Aufgaben) – alles nur lesend, so viel wie Qualitago braucht.

### Gespeicherte Anmeldung (Phase 3)

Seit Phase 3 fragt der Login mit `access_type=offline`: Zoho gibt einen **Refresh-Token**
heraus, den die Web-App **verschlüsselt** in der Tabelle `oauth_tokens` speichert (eine Zeile
je Person und Dienst). Damit kann sie später im Hintergrund (Worker) in Zoho lesen – so wie die
.exe mit der Anmeldung im Windows-Keyring.

- Schlüssel: `DOCUTAGO_TOKEN_SCHLUESSEL` in Infisical (staging und prod je ein eigener, Pflicht).
  Ohne ihn starten Test und Live nicht. Lokal gilt ein fester Entwicklungsschlüssel.
- Schlüssel erzeugen (PowerShell im Projektordner):
  `.\.venv\Scripts\python.exe -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`
- Schlüsselwechsel: neuen Schlüssel vorne, alten mit Komma dahinter eintragen
  (`neu,alt`); sobald sich alle einmal neu angemeldet haben, den alten entfernen.
- Zoho gibt den Refresh-Token nur bei Zustimmung heraus. Fehlt er (oder haben sich die
  Berechtigungen geändert), leitet die Web-App einmal mit `prompt=consent` zu Zoho zurück.
- Ein ersetzter Refresh-Token wird an Zoho zurückgegeben (Zoho erlaubt nur wenige je Person).
- Auf **Systemprüfung** kann jede Person ihre gespeicherte Anmeldung löschen
  („Zoho-Verbindung trennen“); sie wird dabei auch bei Zoho widerrufen.
- Für den Kern ist das der Port `TokenStore`: `tokenspeicher.ZohoTokenDb(email, settings)`;
  erneuert das Access-Token 5 Minuten vor Ablauf, mehrere Prozesse nie gleichzeitig
  (Zeilensperre in PostgreSQL). Lehnt Zoho den Refresh-Token ab, wird er gelöscht.

### Datenbank-Migrationen

SQL-Dateien in `web/app/migrationen` (`0001_name.sql`, `0002_…`), angewendet in Zahlenreihenfolge
beim Start der Web-App, jede genau einmal (Tabelle `schema_migrationen`). Eine ausgerollte
Migration wird nie geändert – Änderungen kommen als neue Datei. Lokal startet die App auch ohne
Datenbank (Warnung), Test und Live nicht.

Datenbank-Tests (`web/tests/test_tokenspeicher.py`) laufen gegen eine echte PostgreSQL in einem
eigenen, danach gelöschten Schema: `DOCUTAGO_TEST_DATENBANK_URL`, sonst die lokale Entwicklungs-
Datenbank (`docker compose -f deploy/compose.dev.yaml up db`). Ohne Datenbank werden sie übersprungen.
Genauso die Tests der Hintergrundläufe (`web/tests/test_hintergrund.py`): sie brauchen ein redis
(`DOCUTAGO_TEST_REDIS_URL`, sonst das lokale redis, Datenbank 15 – `… up db redis`). Am PC zeigt
`.\ablauf pruefen` deshalb bis zu 10 „s“, wenn db und redis nicht laufen.

### Hintergrundläufe

Lange Arbeiten laufen im Worker-Container über redis/RQ (`web/app/hintergrund.py`). Warteschlangen:
`schnell` (Test-Job, kurze Aufgaben) und `lang` (z. B. Qualitago-Tagesstand, mehrere Minuten); der
Worker bedient beide und führt nebenher den Zeitplan aus (`python -m web.app.worker`, `web/app/worker.py`). Ein `EinzelLauf` sorgt dafür, dass ein Lauf wie
„Tagesstand laden“ nur einmal gleichzeitig läuft (Sperre in redis), zeigt Fortschritt und Ergebnis
(24 h) und kann abgebrochen werden – der Job fragt den Abbruch regelmäßig ab, wie der
Abbrechen-Knopf der .exe. Der Worker liest die Zoho-Anmeldung der startenden Person aus der
Datenbank (`ZohoTokenDb`, mit `KurzzeitTokens` eine Minute zwischengespeichert).

Lokal: Nach einer Änderung am Worker (z. B. `web/app/worker.py`, Zeile in `deploy/compose.dev.yaml`) den Worker neu starten
(`docker compose -f deploy/compose.dev.yaml up -d --build worker`). Der lokale Worker braucht für
echte Zoho-Läufe dieselben Werte wie die Web-App (Variante B, `infisical run --env=dev -- …`).

## Rechte aus dem Admin-Panel (P0-02a)

Wer was darf, steht nur im Admin-Panel (https://intern-admin-panel.actago.de, Projekt
„Docutago“, Projekt-ID `7bd1e225-75d0-46dd-a07d-f92cbf152d9c`). `web/app/rechte.py` fragt bei der
Anmeldung und bei jedem geschützten Zugriff
`GET /api/permissions/effective?email=…&projectId=…` mit dem Schlüssel `AP_ACCESS_KEY` aus
Infisical (je Umgebung ein eigener Schlüssel aus dem Reiter „Schnittstelle“).

| View-Key | Lesen | Bearbeiten | Verwalten |
| --- | --- | --- | --- |
| `docutago` | anmelden, Startseite | Aufträge (Jobs) starten | – |
| `qualitago` | Prüfergebnisse ansehen | abhaken | – |
| `dokumentenabgleich` | Ergebnisse ansehen | Abgleich durchführen | – |
| `ordnerstruktur` | Plan ansehen | anlegen/ausrollen | auch löschen |
| `verwaltung` | – | – | Aufträge aller Nutzer, Wartung |

- Ohne `docutago` (mindestens lesen) ist keine Anmeldung möglich.
- Die Antwort wird 10 Sekunden zwischengespeichert, ein Entzug wirkt also spätestens nach 10 s.
- Ist das Panel nicht erreichbar, gibt es keinen Zugriff (Seite „Rechteprüfung nicht möglich“, 503).
- 404 vom Panel = Person dort nicht angelegt → Meldung an die Person.
- Lokal ohne `AP_ACCESS_KEY` gelten alle Rechte (nur `DOCUTAGO_ENV=dev`). Test und Live starten ohne
  Schlüssel nicht.
- Die Views im Panel anlegen (Tab Views → Neue View, Key genau wie oben) oder die Liste für das
  Skript `projekt:anlegen` erzeugen: `python -m web.app.rechte`


```powershell
python -m pytest
python -m ruff check .
```

oder `.\ablauf pruefen` bzw. in PyCharm die Konfiguration **Tests**. Zoho wird dabei nur
nachgestellt. `.\ablauf test` lädt nur hoch, wenn beides grün ist.

## Übersicht und Module

Die Startseite zeigt die Module wie die Knöpfe im Hauptfenster der .exe – als Kacheln, und nur
die, für die man im Admin-Panel das Recht hat (`web/app/module.py`). Module, die noch nicht im
Web sind, stehen ausgegraut mit „Noch in der Docutago-.exe“. Ist ein Modul umgezogen, bekommt es
in `module.py` seinen `pfad`, und die Kachel wird zum Link. Rechte, Test-Job und `/health` stehen
auf der Seite **Systemprüfung** (`/system`).

**Aufbau der Seiten (wie in der Büro App):** Links steht eine Seitenleiste mit Übersicht, allen
Modulen (nur die mit Recht) und Systemprüfung; beim aktiven Modul klappen seine Bereiche auf.
Noch nicht umgezogene Module stehen ausgegraut mit „exe“, Bereiche, die noch kommen, mit „folgt“.
Unten: Name, Hell/Dunkel, Abmelden und Einklappen (die Leiste schrumpft auf die Symbole; die Wahl
merkt sich der Browser). Die Seiten passen sich an Fenstergröße und Zoom an: Bei schmalem Fenster
oder starkem Zoom (unter 900 Pixel Breite) wird die Leiste zum Menü oben rechts (☰), die Kacheln
rücken in weniger Spalten, breite Tabellen lassen sich seitlich schieben. Das Docutago-Logo hat
eine Fassung mit heller Schrift für den Dunkelmodus; das Tab-Symbol ist das Dokument-Symbol aus
dem Logo (`static/bilder/`).

| Modul | Recht im Admin-Panel | kommt in |
| --- | --- | --- |
| Basisinfo u. DL-Verzeichnis erstellen | `docutago` | Phase 6 |
| Basisinfo Einrichtungen importieren | `docutago` | Phase 6 |
| Tätigkeitsbericht erstellen | `docutago` | Phase 6 |
| Ordnerstruktur erstellen | `ordnerstruktur` | Phase 8 |
| Dokumentenerstellung | `docutago` | Phase 5 |
| Qualitago QM-Bereich | `qualitago` | Phase 4 |
| Dokumentenabgleich | `dokumentenabgleich` | Phase 7 |

## Qualitago im Web (Phase 4)

Erstes Modul im Web. Die Fachlogik kommt unverändert aus `core/qm` (aus der .exe), hier entsteht
nur die Oberfläche – Schritt für Schritt, jeder einzeln ausgerollt. Zugang: Recht `qualitago`
(mindestens „lesen“). Kennungen wie in der README der .exe.

| Schritt | Inhalt | Stand |
| --- | --- | --- |
| Q1 | Bereiche in der Seitenleiste unter Qualitago, **Prüfkatalog** mit Filtern Prozess, Quelle, Suche (QM-01, QM-10) | fertig |
| Q2 | **Tagesstand** laden im Hintergrund mit Fortschritt und Abbrechen, automatisch jeden Morgen, Stand in der Datenbank (QM-02); ohne DRACOON bis P0-09 | fertig |
| Q3 | CRM-Portfolio (QM-06) | offen |
| Q4 | Kriterienliste und Prüfdetails (QM-07, QM-09) | offen |
| Q5 | Abhaken – dieselbe Datei im DRACOON-Raum wie die .exe (QM-08) | offen, braucht DRACOON |
| Q6 | Dashboard, Wochenfokus, Beratervergleich (QM-03 bis QM-05) | offen |
| Q7 | Excel-Export (QM-11) | offen |

Noch fehlende Bereiche stehen in der Seitenleiste ausgegraut mit „folgt“. Filter laufen über HTMX
(nur die Tabelle wird neu geladen) und stehen in der Adresse, funktionieren also auch ohne JavaScript.

**Tagesstand** (`/qualitago/tagesstand`, `web/app/tagesstand.py`): wie „Tagesdaten neu laden“ in der
.exe, derselbe Ladecode (`core/qm/headless_load.py`). Gestartet wird mit Recht „bearbeiten“; gelesen
wird mit der Zoho-Anmeldung der Person, die startet (also mit ihren CRM-Rechten), nur lesend. Es läuft
immer nur ein Ladevorgang für alle; jeder sieht dessen Fortschritt. Der fertige Stand liegt als
gzip-JSON im Format der Tagesstand-Datei der .exe in der Tabelle `qualitago_tagesstand` (die letzten
10 bleiben). Bis die Web-App sich bei DRACOON anmelden kann (P0-09), stehen die my.actago-Regeln als
„nicht geprüft“ im Stand. Die .exe und ihr DRACOON-Raum bleiben unberührt.

**Automatisch jeden Morgen** (`web/app/zeitplan.py`): Der Worker lädt den Tagesstand jeden Tag um
`DOCUTAGO_QUALITAGO_AUTOLAUF_ZEIT` (Standard 07:00) selbst – mit der gespeicherten Zoho-Anmeldung der
Person in `DOCUTAGO_QUALITAGO_AUTOLAUF` (Infisical, leer = aus). Diese Person muss sich in der
Umgebung einmal mit Zoho angemeldet haben und darf die Verbindung auf der Systemprüfung nicht
trennen; gelesen wird mit ihren CRM-Rechten. Gibt es für den Tag schon einen Stand (von Hand
geladen), fällt der Lauf aus; war der Worker um 07:00 nicht da, wird er nachgeholt. Der Lauf ist
derselbe wie beim Knopf (einer für alle, mit Fortschritt und Abbrechen) und steht auf der Seite als
„automatisch“.

## Kern `core/` (Phase 2)

Die Fachlogik der .exe wird nach `core/` **kopiert** – die .exe selbst bleibt unverändert.
Woher jede Datei stammt und was angepasst wurde, steht in `core/HERKUNFT.md`; ändert sich
die Quelldatei in der .exe später noch, wird die Änderung dort von Hand nachgezogen.

Regeln (Plan 5.4), geprüft vom Import-Wächter `core/tests/test_grenzen.py`:

- kein Qt, kein Windows (win32com, pythoncom, winreg), kein keyring, kein webbrowser;
- `core` importiert nie `web` – die Web-Schicht ruft den Kern auf, nicht umgekehrt;
- Tokens, Fortschritt, Abbruch, Dateien, Einstellungen und „heute“ nur über die Ports in
  `core/ports.py` (TokenStore, Progress, Cancel, FileStore, UserSettings, OfficeOps, Clock);
- Zeitzone immer Europe/Berlin (`ports.SystemUhr`), der Container läuft sonst in UTC.

Die Tests liegen in `core/tests/` und laufen mit `pytest` (und damit in `ablauf`) automatisch mit.

Bisher im Kern:

| Teil | Inhalt |
| --- | --- |
| `core/ports.py`, `core/errors.py` | Schnittstellen zur Umgebung, Fehlerklasse für Meldungen |
| `core/zoho/client.py` | Zoho-Client der .exe (`ZohoCRM`), wörtlich übernommen – CRM, Projects, Anhänge, COQL |
| `core/zoho/auth.py` | Token-Erneuerung bei Zoho, **ohne** eingebauten Client: ID und Secret kommen aus Infisical |
| `core/zoho/sitzung.py` | `ZohoSitzung` ersetzt das Hauptfenster der .exe gegenüber dem Ladecode und holt Tokens über den `TokenStore`; `ZohoTokenSpeicher` erneuert das Access-Token aus dem Refresh-Token |
| `core/dracoon/client.py` | DRACOON-Client der .exe (`DracoonClient`), wörtlich übernommen – Knoten, Räume, Gruppen, Suchen, Hoch- und Herunterladen |
| `core/dracoon/sitzung.py` | `DracoonSitzungsClient`: derselbe Client, holt das Token je Anfrage über den `TokenStore` |
| `core/qm/` | Qualitago aus der .exe (`services/qm`, 23 Dateien): Regeln/Kriterien, Laden aus Zoho und DRACOON, Tagesstand, Zwischenspeicher, Excel-Export. 30 Testdateien der .exe laufen mit (`core/tests/qm/`) |

Kopierter Code bleibt wörtlich, auch wenn ruff daran etwas auszusetzen hätte – die Ausnahmen
stehen je Datei in `pyproject.toml` (`per-file-ignores`).

## Entwicklungsdoku in Obsidian

`werkzeuge\obsidian_doku.py` schreibt die Doku in den Vault **`C:\Projekte\DocutagoWeb-Doku`**
(außerhalb des Repos; in Obsidian einmalig „Ordner als Vault öffnen“):

- **Start** und **Changelog**
- **Module** – je Modul Kurzbeschreibung, Endpunkte, Dateien, Tests, Änderungsverlauf
- **Querschnitt** – je Abschnitt dieser README eine Notiz
- **Updates** – je `ablauf test` / `ablauf live` eine Notiz mit Commits, Endpunkten,
  Einstellungen, Abhängigkeiten und Dateien, dazu Platz für „Was und warum“
- **_Vorlagen** für Entscheidungen und Ideen

Das Skript ändert nur den Bereich zwischen `%% AUTO:START %%` und `%% AUTO:ENDE %%`;
eigene Notizen bleiben. Die Fachmodule aus dem Plan (Qualitago, Dokumentenerstellung,
Basisinfo, Tätigkeitsbericht, Dokumentenabgleich, Ordnerstruktur) erscheinen automatisch,
sobald es `web/app/<modul>/` gibt.

## Aufbau

| Datei | Zweck |
| --- | --- |
| `core/` | Kern: aus der .exe übernommene Fachlogik ohne Qt/Windows, Ports (`ports.py`), Herkunft (`HERKUNFT.md`) |
| `core/tests/` | Tests des Kerns, u. a. Import-Wächter |
| `web/app/main.py` | Routen: Anmeldung (Zoho und Test), Übersicht `/`, Systemprüfung `/system`, Test-Job, Job-Status, /health |
| `web/app/gemeinsam.py` | Gemeinsame Teile aller Seiten: Vorlagen, Anmeldung, Rechteprüfung (`pruefe_recht`), Daten der Seitenleiste (`nav_daten`), `seite()` |
| `web/app/qualitago.py`, `templates/qualitago/` | Qualitago im Web (Phase 4): Bereiche, Prüfkatalog, Tagesstand |
| `web/app/module.py` | Module als Kacheln der Übersicht (wie die Knöpfe der .exe): Titel, nötiges Recht, Phase, `pfad` sobald im Web |
| `web/app/zoho_oauth.py` | Zoho-OAuth: Weiterleitung, `state`, Code-Tausch, Benutzer prüfen |
| `web/app/tokenspeicher.py` | Gespeicherte Anmeldungen: Tabelle `oauth_tokens`, `ZohoTokenDb` (TokenStore), Speichern beim Login, Trennen |
| `web/app/verschluesselung.py` | Verschlüsselung der gespeicherten Tokens (Fernet, Schlüssel aus Infisical, an Person und Dienst gebunden) |
| `web/app/datenbank.py`, `web/app/migrationen/` | Verbindung und SQL-Migrationen (beim Start) |
| `web/app/rechte.py` | Rechte aus dem Admin-Panel: Views, Abfrage, Zwischenspeicher, Stufen |
| `web/app/settings.py` | Einstellungen aus Umgebungsvariablen (`DOCUTAGO_…`, `POSTGRES_PASSWORD`), befüllt aus Infisical |
| `web/app/jobs.py` | Hintergrundjobs (laufen im Worker): Test-Job, Qualitago-Tagesstand |
| `web/app/hintergrund.py` | redis/RQ: Warteschlangen `schnell`/`lang`, `EinzelLauf` (nur ein Lauf, Fortschritt, Abbruch), `JobRueckmeldung` |
| `web/app/tagesstand.py` | Qualitago-Tagesstand laden und speichern (Tabelle `qualitago_tagesstand`) |
| `web/app/zeitplan.py`, `web/app/worker.py` | Zeitplan (Tagesstand jeden Morgen) und Start des Worker-Containers |
| `web/app/templates/` | Seiten (Jinja2), HTMX; Balken „TESTUMGEBUNG“ in `base.html`, Übersicht `index.html`, Systemprüfung `system.html` |
| `web/app/templates/_navigation.html`, `_symbole.html` | Seitenleiste (Logo, Module, Bereiche, Benutzer) und die Symbole dazu |
| `web/app/static/docutago.css` | Aussehen aller Seiten: Farben hell/dunkel, Karten, Kacheln, Tabellen, Filter |
| `web/app/static/navleiste.css`, `navleiste.js` | Seitenleiste: einklappen, Menü bei schmalem Fenster, Hell/Dunkel |
| `web/app/static/bilder/` | Docutago-Logo (hell und dunkel), Symbol, Tab-Symbol (`favicon.ico`) |
| `web/app/static/htmx.min.js` | HTMX 1.9.12, lokal statt aus dem Internet geladen |
| `web/tests/` | Tests (Zoho-Login, Rechte, Übersicht, Basis) |
| `deploy/Dockerfile` | ein Image für web und worker (lokal und Server), mit Infisical-CLI |
| `deploy/Dockerfile.db` | PostgreSQL mit Kennwort aus Infisical (nur Server) |
| `deploy/mit-infisical.sh` | Start im Container: Anmeldung als Machine Identity, dann `infisical run` |
| `deploy/infisical-schluessel.txt` | welche Werte in Infisical stehen (nur Namen) |
| `deploy/compose.dev.yaml` | lokal: db, redis, web, worker; Ports nur auf 127.0.0.1 |
| `docker-compose.yml` | Server Live: web, worker, db, redis, Caddy |
| `docker-compose.test.yml` | Server Test: web, worker, db, redis (ohne Caddy) |
| `Caddyfile` | https für Live und Test, Zertifikat von Let's Encrypt über Hetzner-DNS (oder Dateien) |
| `deploy/Dockerfile.caddy` | Caddy mit dem Hetzner-DNS-Baustein |
| `deploy.sh` | auf dem Server: Stand aus GitHub holen, bauen, auf /health warten (`--neu-starten` nach Änderungen in Infisical) |
| `install-linux.sh` | auf dem Server: erstes Einrichten von Live bzw. Test |
| `backup.sh` | auf dem Server: Sicherung der Live-Datenbank (age-verschlüsselt) |
| `server-infisical.sh` | auf dem Server: gemeinsame Infisical-Funktionen der drei Skripte |
| `infisical-zugang.example` | Vorlage für den Zugang der Machine Identity auf dem Server |
| `.infisical.json` | Projekt-ID für die Infisical-CLI (kein Geheimnis) |
| `werkzeuge/start_lokal.py` | lokaler Start (PyCharm) mit den dev-Werten aus Infisical |
| `ablauf.cmd`, `werkzeuge/ablauf.ps1` | Arbeitsablauf Branch → Test → Live |
| `werkzeuge/obsidian_doku.py` | Entwicklungsdoku in Obsidian |
| `.run/` | PyCharm-Ausführungskonfigurationen |

## Bewusst noch nicht drin

DRACOON-Verbindung im Web (wartet auf die Redirect-URIs, P0-09), CSRF-Token für Formulare, Sitzungen in
der Datenbank, Job-Tabelle, Überwachung mit Uptime Kuma/ntfy (E14). Fachmodule: Qualitago ab Q1, die übrigen folgen. Im Kern bisher Ports, `errors.py`, Zoho- und DRACOON-Client und Qualitago (`core/qm`); noch ohne Web-Seite.
