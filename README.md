# Docutago Web

Docutago als Web-App – eigenständiges Projekt **neben** der Docutago-.exe.
Die .exe (Repo `actago/docutago`) wird hier nicht verändert und läuft weiter wie bisher.

Stand: Gerüst aus Phase 1 (P1-07) plus Zoho-Login (P1-07b), Betrieb mit Test- und
Live-Umgebung auf eigenem Server, Arbeitsablauf wie bei der Büro App. Fachmodule kommen ab Phase 4.
Plan: siehe Claude Doc „Docutago als Web-App – Umstellungsplan“.

## Überblick: Lokal, Test, Live

| | Lokal (dein PC) | Test | Live |
| --- | --- | --- | --- |
| Adresse | http://127.0.0.1:8000 | https://docutago-test.actago.info | https://docutago.actago.info |
| Ordner | `C:\Projekte\docutago-web` | `/opt/docutago-web-test` | `/opt/docutago-web` |
| Git-Branch | eigener Branch | `test` | `main` |
| Start | PyCharm / `deploy/compose.dev.yaml` | `docker-compose.test.yml` | `docker-compose.yml` (mit Caddy) |
| Einstellungen | `.env` (Vorlage `.env.example`) | `.env.test` (Vorlage `env-test.example`) | `.env` (Vorlage `env-server.example`) |
| Daten | lokale Testdatenbank | Volume `docutago-web-test_pgdata` | Volume `docutago-web_pgdata` |
| Kennzeichen | – | roter Balken „TESTUMGEBUNG“, „[TEST]“ im Tab | – |

Test und Live laufen auf **demselben Server**, sind aber komplett getrennt (eigene
Container, eigene Datenbank, eigene Schlüssel). Der Caddy der Live-Installation bedient
beide Adressen. Läuft der Test nicht, antwortet nur dessen Adresse mit Fehler 502.

## Voraussetzungen

- Python 3.12 (wie im Docker-Image)
- Docker Desktop (für PostgreSQL, redis und den Worker)
- PyCharm (optional)
- Git und GitHub CLI: `winget install GitHub.cli`, PowerShell neu öffnen, `gh auth login`

## Einrichten in PyCharm

1. **File → Open** → diesen Ordner `docutago-web` öffnen.
2. Interpreter: **Settings → Project → Python Interpreter → Add Interpreter →
   Virtualenv**, Ordner `.venv` im Projekt, Python 3.12.
3. Im PyCharm-Terminal: `pip install -r requirements-dev.txt`
4. `.env.example` kopieren als `.env` (Zoho-Werte vorerst leer lassen → Test-Anmeldung).
5. Dienste starten (Terminal):
   ```powershell
   docker compose -f deploy/compose.dev.yaml up --build db redis worker
   ```
6. Oben rechts die Ausführungskonfiguration **Docutago Web** wählen → Start oder Debug.
7. Browser: **http://127.0.0.1:8000** (genau so, nicht `localhost`)

Die Konfigurationen **Docutago Web** und **Tests** liegen in `.run/` und erscheinen
in PyCharm automatisch.

## Alternative: alles lokal in Docker

```powershell
docker compose -f deploy/compose.dev.yaml up --build
```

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
| `.\ablauf erstmalig` | nur einmal: Ordner mit dem leeren Repo `actago/docutago-web` verbinden, erster Commit, `main` und `test` hochladen |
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

1. Auf github.com in der Organisation **actago** das Repository **docutago-web** anlegen –
   **leer** (ohne README, ohne .gitignore, ohne Lizenz), privat.
2. Im Projektordner: `.\ablauf erstmalig`
3. Im Repo unter *Settings → Branches* optional `main` und `test` schützen
   (kein force-push, kein Löschen).

## Server einrichten (einmalig)

Ausgangslage: frischer Linux-Server (Ubuntu/Debian), noch nichts installiert. Alles als
der Benutzer, mit dem sich `ablauf` per ssh anmeldet.

**1. Docker, Git, age, openssl**

```bash
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker $USER          # danach einmal ab- und wieder anmelden
sudo apt install -y git age openssl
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
git clone -b main git@github-docutago-web:actago/docutago-web.git /opt/docutago-web
git clone -b test git@github-docutago-web:actago/docutago-web.git /opt/docutago-web-test
```

**4. Von der Systemadministration**

- Interner DNS: `docutago.actago.info` und `docutago-test.actago.info` auf die Server-IP
- Zertifikat für **beide** Namen (oder `*.actago.info`): `fullchain.pem` (mit
  Zwischenzertifikaten) und `privkey.pem` (ohne Kennwort) nach `/opt/docutago-web/`,
  danach `chmod 600 /opt/docutago-web/privkey.pem`
- Zugriff nur intern bzw. über VPN (E11), kein Port-Forwarding

**5. Zoho-Clients** (api-console.zoho.eu, „Server-based Applications“), Redirect-URIs:

- Live: `https://docutago.actago.info/auth/zoho/callback`
- Test: `https://docutago-test.actago.info/auth/zoho/callback`

**6. Live einrichten**

```bash
cd /opt/docutago-web
bash install-linux.sh        # legt .env an, würfelt Schlüssel und DB-Kennwort
nano .env                    # Zoho-Client-ID und -Secret eintragen, bei Bedarf BIND_IP
bash install-linux.sh        # prüft Zertifikat, baut, startet, wartet auf /health
```

**7. Test einrichten** (braucht die laufende Live-Installation, deren Caddy auch den Test bedient)

```bash
cd /opt/docutago-web-test
bash install-linux.sh        # legt .env.test an (eigene Schlüssel, keine Kopie von Live)
nano .env.test               # Zoho-Werte für Test
bash install-linux.sh
```

**8. Sicherung einrichten** (nur Live)

```bash
cd /opt/docutago-web
./backup.sh --schluessel-erzeugen   # privaten Schlüssel in den Passwort-Tresor
./backup.sh                         # erste Sicherung
./backup.sh --einrichten            # jede Nacht um 01:30 Uhr
```

`BACKUP_EXTERN` in der `.env` für eine zweite Ablage außerhalb des Servers (P0-08).

**9. Auf dem PC:** Server in `werkzeuge\ablauf.ps1` bei `$StandardServer` eintragen und
einmal `ssh benutzer@ip` aufrufen (Fingerabdruck bestätigen). Ab jetzt läuft alles über
`.\ablauf test` und `.\ablauf live`.

Prüfen: `https://docutago.actago.info/health` → `{"datenbank":true,"redis":true}`

## Sicherung

`backup.sh` sichert die Live-Datenbank (`pg_dump`) und die Konfiguration (`.env`,
Zertifikat) nach `sicherungen/`, verschlüsselt mit **age**: Auf dem Server liegt nur der
öffentliche Schlüssel (`BACKUP_EMPFAENGER`), der private liegt nur im Passwort-Tresor.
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
2. Client-ID und Client-Secret in die `.env` eintragen.
3. Web-App neu starten. Die Test-Anmeldung verschwindet, sobald ein Zoho-Client eingetragen ist.

Ablauf: `/auth/zoho/login` → Zoho → `/auth/zoho/callback` mit `code` und `state`
→ Code gegen Access-Token tauschen → Profil (`/oauth/user/info`) und aktiven
CRM-Benutzer (`/crm/v7/users?type=CurrentUser`) lesen → neue Sitzung.

Geprüft wird: `state` (einmalig, höchstens 10 Minuten alt), Rechenzentrum EU
(`accounts-server`), E-Mail aus Profil = E-Mail des CRM-Benutzers, CRM-Benutzer aktiv,
Adresse endet auf `@actago.de`.

Scopes im Gerüst: `AaaServer.profile.Read,ZohoCRM.users.READ` (über
`DOCUTAGO_ZOHO_SCOPES` änderbar). Die vollständige Scope-Liste kommt in Phase 3.

## Tests

```powershell
python -m pytest
python -m ruff check .
```

oder `.\ablauf pruefen` bzw. in PyCharm die Konfiguration **Tests**. Zoho wird dabei nur
nachgestellt. `.\ablauf test` lädt nur hoch, wenn beides grün ist.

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
| `web/app/main.py` | Routen: Anmeldung (Zoho und Test), Startseite, Test-Job, Job-Status, /health |
| `web/app/zoho_oauth.py` | Zoho-OAuth: Weiterleitung, `state`, Code-Tausch, Benutzer prüfen |
| `web/app/settings.py` | Einstellungen aus `.env` bzw. Umgebungsvariablen (`DOCUTAGO_…`) |
| `web/app/jobs.py` | Hintergrundjobs (laufen im Worker) |
| `web/app/templates/` | Seiten (Jinja2), HTMX; Balken „TESTUMGEBUNG“ in `base.html` |
| `web/app/static/htmx.min.js` | HTMX 1.9.12, lokal statt aus dem Internet geladen |
| `web/tests/` | Tests (Zoho-Login, Basis) |
| `deploy/Dockerfile` | ein Image für web und worker (lokal und Server) |
| `deploy/compose.dev.yaml` | lokal: db, redis, web, worker; Ports nur auf 127.0.0.1 |
| `docker-compose.yml` | Server Live: web, worker, db, redis, Caddy |
| `docker-compose.test.yml` | Server Test: web, worker, db, redis (ohne Caddy) |
| `Caddyfile` | https für Live und Test mit dem Zertifikat der Systemadministration |
| `deploy.sh` | auf dem Server: Stand aus GitHub holen, bauen, auf /health warten |
| `install-linux.sh` | auf dem Server: erstes Einrichten von Live bzw. Test |
| `backup.sh` | auf dem Server: Sicherung der Live-Datenbank (age-verschlüsselt) |
| `.env.example` / `env-server.example` / `env-test.example` | Vorlagen lokal / Live / Test |
| `ablauf.cmd`, `werkzeuge/ablauf.ps1` | Arbeitsablauf Branch → Test → Live |
| `werkzeuge/obsidian_doku.py` | Entwicklungsdoku in Obsidian |
| `.run/` | PyCharm-Ausführungskonfigurationen |

## Bewusst noch nicht drin

Token-Speicher mit Verschlüsselung und Refresh-Token (Plan 4.3), Rechte aus dem
Admin-Panel (P0-02a), DRACOON-Verbindung, CSRF-Token für Formulare, Sitzungen in
der Datenbank, Job-Tabelle und Datenbank-Migrationen, Geheimnisse aus Infisical (E13),
Überwachung mit Uptime Kuma/ntfy (E14), Fachmodule.
