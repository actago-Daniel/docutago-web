#!/usr/bin/env bash
# =====================================================================
#  Docutago Web – Einrichtung auf dem Linux-Server
#
#  Aufruf im Projektordner (nach git clone, siehe README → Server einrichten):
#      ./install-linux.sh
#
#  Erkennt die Umgebung am Ordnernamen:
#    /opt/docutago-web        → Live  (.env,      docker-compose.yml)
#    /opt/docutago-web-test   → Test  (.env.test, docker-compose.test.yml)
#
#  Erster Aufruf: legt .env bzw. .env.test an, würfelt Sitzungsschlüssel und
#  Datenbank-Kennwort und hört auf – dann die Zoho-Werte eintragen.
#  Zweiter Aufruf: prüft alles, baut die Container, startet sie und wartet,
#  bis die App bereit ist. Weitere Aufrufe ändern an .env und Daten nichts.
#  Für Updates im Alltag: ./deploy.sh
# =====================================================================
set -euo pipefail
cd "$(dirname "$0")"

blau()  { printf '\033[1;34m%s\033[0m\n' "$*"; }
gruen() { printf '\033[1;32m%s\033[0m\n' "$*"; }
rot()   { printf '\033[1;31m%s\033[0m\n' "$*"; }
wert()  { grep -E "^$1=" "$2" 2>/dev/null | tail -1 | cut -d= -f2- | tr -d '"' || true; }
wuerfeln() { openssl rand -hex 32 2>/dev/null || head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n'; }

case "$(basename "$(pwd)")" in
    *-test) UMGEBUNG="test"; ENVDATEI=".env.test"; VORLAGE="env-test.example"
            CONTAINER="docutago-web-test"
            COMPOSE=(docker compose --env-file .env.test -f docker-compose.test.yml) ;;
    *)      UMGEBUNG="live"; ENVDATEI=".env"; VORLAGE="env-server.example"
            CONTAINER="docutago-web"
            COMPOSE=(docker compose) ;;
esac
blau "Docutago Web – Einrichtung ($UMGEBUNG) in $(pwd)"

# ---------- 1. Docker vorhanden? -------------------------------------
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
    rot "Das Netz der Live-Installation fehlt. Erst /opt/docutago-web einrichten (./install-linux.sh dort)."
    exit 1
fi

# ---------- 4. Einstellungen -----------------------------------------
if [ ! -f "$ENVDATEI" ]; then
    blau "Lege $ENVDATEI an ..."
    cp "$VORLAGE" "$ENVDATEI"
    chmod 600 "$ENVDATEI"
    sed -i "s|^DOCUTAGO_SESSION_SECRET=.*|DOCUTAGO_SESSION_SECRET=$(wuerfeln)|" "$ENVDATEI"
    sed -i "s|^DB_PASSWORT=.*|DB_PASSWORT=$(wuerfeln)|" "$ENVDATEI"
    gruen "  $ENVDATEI angelegt, Sitzungsschlüssel und Datenbank-Kennwort gewürfelt."
    echo
    rot "Jetzt bitte $ENVDATEI ausfüllen, bevor es weitergeht:"
    echo "    DOCUTAGO_ZOHO_CLIENT_ID, DOCUTAGO_ZOHO_CLIENT_SECRET   (Zoho API Console)"
    [ "$UMGEBUNG" = "live" ] && echo "    APP_DOMAIN, APP_DOMAIN_TEST, BIND_IP                   (bei Bedarf)"
    echo
    echo "    nano $ENVDATEI   und danach dieses Skript erneut starten."
    exit 0
fi
chmod 600 "$ENVDATEI"

fehlt=""
for schluessel in DOCUTAGO_SESSION_SECRET DB_PASSWORT DOCUTAGO_ZOHO_CLIENT_ID \
                  DOCUTAGO_ZOHO_CLIENT_SECRET DOCUTAGO_ZOHO_REDIRECT_URI; do
    [ -n "$(wert "$schluessel" "$ENVDATEI")" ] || fehlt="$fehlt $schluessel"
done
if [ -n "$fehlt" ]; then
    rot "In $ENVDATEI fehlen Werte:$fehlt"
    echo "    nano $ENVDATEI   und danach dieses Skript erneut starten."
    exit 1
fi
case "$(wert DOCUTAGO_ZOHO_REDIRECT_URI "$ENVDATEI")" in
    https://*) ;;
    *) rot "DOCUTAGO_ZOHO_REDIRECT_URI muss mit https:// beginnen."; exit 1 ;;
esac

# ---------- 5. Zertifikat (nur Live, Caddy läuft dort) ---------------
if [ "$UMGEBUNG" = "live" ]; then
    domain="$(wert APP_DOMAIN .env)";           domain="${domain:-docutago.actago.info}"
    domain_test="$(wert APP_DOMAIN_TEST .env)"; domain_test="${domain_test:-docutago-test.actago.info}"
    certdir="$(wert CERT_DIR .env)";            certdir="${certdir:-.}"
    fc="$certdir/fullchain.pem"; pk="$certdir/privkey.pem"
    for datei in "$fc" "$pk"; do
        if [ ! -f "$datei" ]; then
            rot "Zertifikatsdatei fehlt: $datei"
            echo "  fullchain.pem und privkey.pem von der Systemadministration in"
            echo "  $(cd "$certdir" 2>/dev/null && pwd || echo "$certdir") ablegen (oder CERT_DIR in der .env anpassen)"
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
                rot "Das Zertifikat lautet nicht auf $name:"
                openssl x509 -in "$fc" -noout -subject -ext subjectAltName 2>/dev/null || true
                [ "$name" = "$domain" ] && exit 1
                echo "  (Nur die Testadresse fehlt – Live geht trotzdem, Test erst mit erweitertem Zertifikat.)"
            fi
        done
        openssl x509 -in "$fc" -noout -checkend 0 >/dev/null 2>&1 \
            || { rot "Das Zertifikat ist abgelaufen."; exit 1; }
        gruen "  Zertifikat passt, gültig bis $(openssl x509 -in "$fc" -noout -enddate | cut -d= -f2)"
        openssl x509 -in "$fc" -noout -checkend 2592000 >/dev/null 2>&1 \
            || rot "  Achtung: läuft in weniger als 30 Tagen ab – Systemadministration informieren."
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

# ---------- 7. Zusammenfassung ---------------------------------------
if [ "$UMGEBUNG" = "live" ]; then adresse="$domain"; else
    adresse="$(wert APP_DOMAIN_TEST .env.test)"; adresse="${adresse:-docutago-test.actago.info}"; fi
echo
gruen "============================================================"
gruen "  Fertig ($UMGEBUNG). Erreichbar unter:  https://$adresse"
echo
echo "  Prüfen:   https://$adresse/health   → {\"datenbank\":true,\"redis\":true}"
echo
echo "  Noch zu erledigen (falls nicht schon geschehen):"
echo "   1. Internen DNS-Eintrag $adresse auf diesen Server zeigen lassen"
echo "   2. Im Zoho-Client als Redirect-URI eintragen:"
echo "      https://$adresse/auth/zoho/callback"
[ "$UMGEBUNG" = "live" ] && \
echo "   3. Sicherung einrichten:  ./backup.sh --schluessel-erzeugen  und  ./backup.sh --einrichten"
echo
echo "  Aktualisieren:   ./deploy.sh   (normalerweise per  ablauf test / ablauf live  vom PC)"
gruen "============================================================"
