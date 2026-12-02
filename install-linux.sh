#!/usr/bin/env bash
# =====================================================================
#  Docutago Web – Einrichtung auf dem Linux-Server
#
#  Aufruf im Projektordner (nach git clone, siehe README → Server einrichten):
#      bash install-linux.sh
#
#  Erkennt die Umgebung am Ordnernamen:
#    /opt/docutago-web        → Live  (Infisical prod,    docker-compose.yml)
#    /opt/docutago-web-test   → Test  (Infisical staging, docker-compose.test.yml)
#
#  Alle Einstellungen stehen in Infisical. Auf dem Server liegt nur die Datei
#  infisical-zugang (Zugang der Machine Identity, Rechte 600).
#
#  Erster Aufruf: legt infisical-zugang an und hört auf – dann den Zugang
#  eintragen. Zweiter Aufruf: prüft Infisical (sind alle Pflicht-Werte da?),
#  das Zertifikat (Live), baut die Container, startet sie und wartet, bis die
#  App bereit ist. Für Updates im Alltag: bash deploy.sh
# =====================================================================
set -euo pipefail
cd "$(dirname "$0")"
# shellcheck source=server-infisical.sh
. ./server-infisical.sh

blau()  { printf '\033[1;34m%s\033[0m\n' "$*"; }
gruen() { printf '\033[1;32m%s\033[0m\n' "$*"; }
rot()   { printf '\033[1;31m%s\033[0m\n' "$*"; }

case "$(basename "$(pwd)")" in
    *-test) UMGEBUNG="test"; INF_UMGEBUNG="staging"; CONTAINER="docutago-web-test"
            COMPOSE=(docker compose -f docker-compose.test.yml) ;;
    *)      UMGEBUNG="live"; INF_UMGEBUNG="prod"; CONTAINER="docutago-web"
            COMPOSE=(docker compose) ;;
esac
blau "Docutago Web – Einrichtung ($UMGEBUNG, Infisical-Umgebung $INF_UMGEBUNG) in $(pwd)"

# ---------- 1. Docker und Infisical-CLI vorhanden? --------------------
if ! command -v docker >/dev/null 2>&1; then
    rot "Docker ist nicht installiert."
    echo "  Ubuntu/Debian:  curl -fsSL https://get.docker.com | sudo sh"
    exit 1
fi
if ! docker compose version >/dev/null 2>&1; then
    rot "Das Docker-Compose-Plugin fehlt:  sudo apt install docker-compose-plugin"
    exit 1
fi
if ! docker info >/dev/null 2>&1; then
    rot "Docker läuft nicht oder der Benutzer darf es nicht bedienen."
    echo "  Dienst starten:     sudo systemctl enable --now docker"
    echo "  Benutzer freigeben: sudo usermod -aG docker \$USER   (danach neu anmelden)"
    exit 1
fi
if ! command -v infisical >/dev/null 2>&1; then
    rot "Die Infisical-CLI fehlt:"
    echo "  curl -1sLf 'https://artifacts-cli.infisical.com/setup.deb.sh' | sudo -E bash"
    echo "  sudo apt-get update && sudo apt-get install -y infisical"
    exit 1
fi

# ---------- 2. Git-Ordner auf dem richtigen Branch? -------------------
erwartet="main"; [ "$UMGEBUNG" = "test" ] && erwartet="test"
if git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    zweig="$(git rev-parse --abbrev-ref HEAD)"
    if [ "$zweig" != "$erwartet" ]; then
        rot "Der Ordner steht auf Branch „$zweig“, für $UMGEBUNG erwartet: „$erwartet“."
        exit 1
    fi
else
    rot "Dieser Ordner ist kein Git-Ordner – bitte per git clone anlegen (README → Server einrichten)."
    exit 1
fi

# ---------- 3. Test braucht die Live-Installation (Caddy, Netz) -------
if [ "$UMGEBUNG" = "test" ] && ! docker network inspect docutago-web_default >/dev/null 2>&1; then
    rot "Das Netz der Live-Installation fehlt. Erst /opt/docutago-web einrichten (bash install-linux.sh dort)."
    exit 1
fi

# ---------- 4. Zugang zu Infisical -----------------------------------
if [ ! -f infisical-zugang ]; then
    blau "Lege infisical-zugang an ..."
    ( umask 077; sed "s|^INFISICAL_ENV=.*|INFISICAL_ENV=$INF_UMGEBUNG|" infisical-zugang.example > infisical-zugang )
    chmod 600 infisical-zugang
    gruen "  infisical-zugang angelegt (Rechte 600)."
    echo
    rot "Jetzt bitte den Zugang eintragen, bevor es weitergeht:"
    echo "    INFISICAL_UNIVERSAL_AUTH_CLIENT_ID und _SECRET der Machine Identity für $INF_UMGEBUNG"
    echo "    (Adresse und Projekt-ID sind schon eingetragen)"
    echo
    echo "    nano infisical-zugang   und danach dieses Skript erneut starten."
    exit 0
fi
chmod 600 infisical-zugang

blau "Prüfe Infisical ..."
infisical_vorbereiten
if [ "$INFISICAL_ENV" != "$INF_UMGEBUNG" ]; then
    rot "In infisical-zugang steht INFISICAL_ENV=$INFISICAL_ENV, für $UMGEBUNG erwartet: $INF_UMGEBUNG."
    exit 1
fi
gruen "  Anmeldung ok: $INF_DOMAIN, Umgebung $INFISICAL_ENV"

if ! export_ausgabe="$(infisical_export / 2>&1)"; then
    rot "Die Werte im Ordner / konnten nicht gelesen werden. Meldung von Infisical (Werte ausgeblendet):"
    printf '%s\n' "$export_ausgabe" | tail -n 5 | sed 's/^\([A-Za-z_][A-Za-z0-9_]*\)=.*/\1=***/'
    echo "  Bei „403 Forbidden“: Die Machine Identity ist dem Projekt Docutago noch nicht zugeordnet"
    echo "  (Projekt → Access Control → Machine Identities → Add Identity, Rolle Viewer)."
    exit 1
fi
vorhanden="$(printf '%s\n' "$export_ausgabe" | sed -n 's/^\([A-Za-z_][A-Za-z0-9_]*\)=.*/\1/p')"
fehlt=""
while read -r ordner name umgebungen art _; do
    case "$ordner" in "#"*|"") continue ;; esac
    [ "$ordner" = "/" ] && [ "$art" = "pflicht" ] || continue
    case ",$umgebungen," in *",$INF_UMGEBUNG,"*) ;; *) continue ;; esac
    printf '%s\n' "$vorhanden" | grep -qx "$name" || fehlt="$fehlt $name"
done < deploy/infisical-schluessel.txt
if [ -n "$fehlt" ]; then
    rot "In Infisical ($INF_UMGEBUNG, Ordner /) fehlen:$fehlt"
    echo "  Beschreibung je Wert: deploy/infisical-schluessel.txt"
    echo "  Zufallswerte erzeugen mit:  openssl rand -hex 32"
    echo "  Danach dieses Skript erneut starten."
    exit 1
fi
gruen "  Alle Pflicht-Werte sind in Infisical angelegt."

# ---------- 5. Zertifikat (nur Live, Caddy läuft dort) ---------------
if [ "$UMGEBUNG" = "live" ]; then
    server_werte_laden
    domain="${APP_DOMAIN:-docutago.actago.info}"
    domain_test="${APP_DOMAIN_TEST:-docutago-test.actago.info}"
    TLS_MODUS="${TLS_MODUS:-hetzner}"
    if [ "$TLS_MODUS" = "hetzner" ]; then
        blau "Zertifikat: Let's Encrypt über Hetzner-DNS (erneuert sich selbst)"
        fehlt=""
        [ -n "${HETZNER_API_TOKEN:-}" ] || fehlt="$fehlt HETZNER_API_TOKEN"
        [ -n "${ACME_EMAIL:-}" ] || fehlt="$fehlt ACME_EMAIL"
        if [ -n "$fehlt" ]; then
            rot "In Infisical (prod, Ordner /server) fehlen:$fehlt"
            echo "  HETZNER_API_TOKEN: Hetzner Console → Projekt mit der DNS-Zone actago.info →"
            echo "                     Sicherheit → API-Tokens → Token erzeugen, Rechte „Lesen & Schreiben“"
            echo "  ACME_EMAIL:        Adresse für Hinweise von Let's Encrypt (z. B. it@actago.de)"
            exit 1
        fi
        zone="${domain#*.}"   # docutago.actago.info → actago.info
        antwort="$(curl -sS -m 15 -H "Authorization: Bearer $HETZNER_API_TOKEN" \
            "https://api.hetzner.cloud/v1/zones?name=$zone" -w '\n%{http_code}' 2>&1 || true)"
        code="$(printf '%s\n' "$antwort" | tail -n 1)"
        if [ "$code" != "200" ]; then
            rot "Hetzner-API antwortet nicht mit 200 (HTTP $code)."
            echo "  401: Token falsch oder aus der alten DNS-Console (dort erzeugte Tokens gehen nicht mehr)."
            echo "  000: Der Server erreicht api.hetzner.cloud nicht (Firewall/Proxy)."
            exit 1
        fi
        if ! printf '%s\n' "$antwort" | grep -q "\"name\": *\"$zone\""; then
            rot "Die Zone $zone ist mit diesem Token nicht sichtbar – Token aus dem Hetzner-Projekt erzeugen, in dem die Zone liegt."
            exit 1
        fi
        gruen "  Hetzner-API ok, Zone $zone gefunden."
        le="$(curl -sS -m 15 -o /dev/null -w '%{http_code}' https://acme-v02.api.letsencrypt.org/directory 2>/dev/null || true)"
        if [ "$le" != "200" ]; then
            rot "Der Server erreicht Let's Encrypt nicht (HTTP $le) – ausgehend https zu acme-v02.api.letsencrypt.org freigeben."
            exit 1
        fi
        gruen "  Let's Encrypt erreichbar."
    else
        blau "Zertifikat: Dateien der Systemadministration (TLS_MODUS=dateien)"
        certdir="${CERT_DIR:-./zertifikat}"
        fc="$certdir/fullchain.pem"; pk="$certdir/privkey.pem"
        for datei in "$fc" "$pk"; do
            if [ ! -f "$datei" ]; then
                rot "Zertifikatsdatei fehlt: $datei"
                echo "  fullchain.pem und privkey.pem in $certdir ablegen (oder CERT_DIR in Infisical /server setzen)"
                echo "  und dieses Skript erneut starten."
                exit 1
            fi
        done
        if ! command -v openssl >/dev/null 2>&1; then
            echo "  Hinweis: openssl fehlt – das Zertifikat wird nicht geprüft."
        elif [ ! -r "$pk" ]; then
            echo "  Hinweis: privkey.pem ist für $(id -un) nicht lesbar – Prüfung übersprungen."
        else
            openssl x509 -in "$fc" -noout >/dev/null 2>&1 \
                || { rot "fullchain.pem ist kein gültiges Zertifikat (PEM)."; exit 1; }
            openssl pkey -in "$pk" -passin pass: -noout </dev/null >/dev/null 2>&1 \
                || { rot "privkey.pem ist kein gültiger Schlüssel (oder mit Kennwort geschützt)."; exit 1; }
            if [ "$(openssl x509 -in "$fc" -noout -pubkey | openssl sha256)" != \
                 "$(openssl pkey -in "$pk" -passin pass: -pubout </dev/null | openssl sha256)" ]; then
                rot "privkey.pem gehört nicht zu fullchain.pem."
                exit 1
            fi
            for name in "$domain" "$domain_test"; do
                if ! openssl x509 -in "$fc" -noout -checkhost "$name" 2>/dev/null | grep -q "does match"; then
                    rot "Das Zertifikat lautet nicht auf $name."
                    [ "$name" = "$domain" ] && exit 1
                fi
            done
            openssl x509 -in "$fc" -noout -checkend 0 >/dev/null 2>&1 \
                || { rot "Das Zertifikat ist abgelaufen."; exit 1; }
            gruen "  Zertifikat passt, gültig bis $(openssl x509 -in "$fc" -noout -enddate | cut -d= -f2)"
        fi
    fi
    chmod +x deploy.sh backup.sh 2>/dev/null || true
fi

# ---------- 6. Bauen und starten -------------------------------------
blau "Baue und starte die Container ..."
"${COMPOSE[@]}" up -d --build

blau "Warte auf die Anwendung ..."
zustand="unbekannt"
for _ in $(seq 1 40); do
    zustand="$(docker inspect -f '{{.State.Health.Status}}' "$CONTAINER" 2>/dev/null || echo unbekannt)"
    [ "$zustand" = "healthy" ] && break
    sleep 3
done
if [ "$zustand" != "healthy" ]; then
    rot "Die Anwendung meldet sich nicht als bereit ($zustand). Protokoll:"
    docker logs --tail 40 "$CONTAINER" || true
    exit 1
fi

if [ "$UMGEBUNG" = "live" ] && [ "$TLS_MODUS" = "hetzner" ]; then
    blau "Warte auf das Zertifikat von Let's Encrypt (bis zu 3 Minuten) ..."
    ergebnis="unbekannt"
    for _ in $(seq 1 36); do
        if docker logs docutago-web-proxy 2>&1 | grep -q "certificate obtained successfully"; then
            ergebnis="ok"; break
        fi
        if docker logs docutago-web-proxy 2>&1 | grep -qi "could not get certificate\|obtaining certificate.*error"; then
            ergebnis="fehler"; break
        fi
        sleep 5
    done
    aussteller="$(echo | openssl s_client -connect 127.0.0.1:443 -servername "$domain" 2>/dev/null | openssl x509 -noout -issuer 2>/dev/null || true)"
    if printf '%s' "$aussteller" | grep -qi "let's encrypt"; then
        gruen "  Zertifikat von Let's Encrypt ist aktiv: $aussteller"
    else
        rot "  Noch kein Let's-Encrypt-Zertifikat aktiv ($ergebnis). Letzte Meldungen von Caddy:"
        docker logs --tail 25 docutago-web-proxy 2>&1 | grep -i "tls\|acme\|certificate\|error" | tail -10 || true
        echo "  Caddy versucht es selbst weiter. Später prüfen:  docker logs docutago-web-proxy | grep -i certificate"
    fi
fi

# ---------- 7. Zusammenfassung ---------------------------------------
if [ "$UMGEBUNG" = "live" ]; then adresse="$domain"; else adresse="docutago-test.actago.info"; fi
echo
gruen "============================================================"
gruen "  Fertig ($UMGEBUNG). Erreichbar unter:  https://$adresse"
echo
echo "  Prüfen:   https://$adresse/health   → {\"datenbank\":true,\"redis\":true}"
echo
echo "  Noch zu erledigen (falls nicht schon geschehen):"
echo "   1. Internen DNS-Eintrag $adresse auf diesen Server zeigen lassen (192.168.0.50)"
echo "   2. Im Zoho-Client als Redirect-URI eintragen:"
echo "      https://$adresse/auth/zoho/callback"
[ "$UMGEBUNG" = "live" ] && \
echo "   3. Sicherung einrichten:  bash backup.sh --schluessel-erzeugen  und  bash backup.sh --einrichten"
echo
echo "  Werte ändern:    in Infisical ändern, dann  bash deploy.sh --neu-starten"
echo "  Aktualisieren:   bash deploy.sh   (normalerweise per  ablauf test / ablauf live  vom PC)"
gruen "============================================================"
