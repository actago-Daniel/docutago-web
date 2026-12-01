# shellcheck shell=bash
# =====================================================================
#  Docutago Web – gemeinsame Funktionen für deploy.sh, install-linux.sh und
#  backup.sh: Zugang zu Infisical auf dem SERVER (wird per „source“ geladen).
#
#  Der Server selbst braucht aus Infisical nur den Ordner /server (Adressen,
#  BIND_IP, Sicherung). Die Geheimnisse der App (Ordner /) holen sich die
#  Container beim Start selbst (deploy/mit-infisical.sh) – sie landen nie in
#  der Shell dieser Skripte.
# =====================================================================

INF_TOKEN=""
INF_DOMAIN=""
INF_CLI=()

infisical_abbruch() { printf '\nABBRUCH: %s\n' "$*" >&2; exit 1; }

infisical_vorbereiten() {
    command -v infisical >/dev/null 2>&1 || infisical_abbruch "Die Infisical-CLI fehlt auf dem Server:
    curl -1sLf 'https://artifacts-cli.infisical.com/setup.deb.sh' | sudo -E bash
    sudo apt-get update && sudo apt-get install -y infisical"
    [ -f infisical-zugang ] || infisical_abbruch "Die Datei infisical-zugang fehlt – erst ./install-linux.sh ausführen."
    set -a
    # shellcheck disable=SC1091
    . ./infisical-zugang
    set +a
    local v
    for v in INFISICAL_DOMAIN INFISICAL_PROJECT_ID INFISICAL_ENV \
             INFISICAL_UNIVERSAL_AUTH_CLIENT_ID INFISICAL_UNIVERSAL_AUTH_CLIENT_SECRET; do
        [ -n "${!v:-}" ] || infisical_abbruch "In infisical-zugang fehlt $v."
    done
    case "$INFISICAL_DOMAIN" in
        *INFISICAL-ADRESSE*) infisical_abbruch "In infisical-zugang steht bei INFISICAL_DOMAIN noch der Platzhalter." ;;
    esac
    export INFISICAL_DISABLE_UPDATE_CHECK=true

    INF_DOMAIN="${INFISICAL_DOMAIN%/}"
    INF_TOKEN="$(infisical login --method=universal-auth --silent --plain --domain "$INF_DOMAIN" 2>/dev/null | tail -n 1 || true)"
    if [ -z "$INF_TOKEN" ] && [[ "$INF_DOMAIN" != */api ]]; then
        INF_DOMAIN="$INF_DOMAIN/api"
        INF_TOKEN="$(infisical login --method=universal-auth --silent --plain --domain "$INF_DOMAIN" 2>/dev/null | tail -n 1 || true)"
    fi
    [ -n "$INF_TOKEN" ] || infisical_abbruch "Anmeldung bei Infisical ($INFISICAL_DOMAIN) fehlgeschlagen.
    Prüfen: Adresse, Client ID/Secret der Machine Identity, ist sie dem Projekt zugeordnet?"

    # Neuere CLI: „infisical secrets-manager export“, ältere: „infisical export“.
    # Nur wenn „export“ dort wirklich als Unterbefehl aufgeführt ist, sonst der alte Befehl.
    if infisical secrets-manager --help 2>/dev/null | grep -qE '^[[:space:]]+export[[:space:]]'; then
        INF_CLI=(infisical secrets-manager)
    else
        INF_CLI=(infisical)
    fi
}

# Werte eines Ordners im dotenv-Format ausgeben (KEY='wert')
infisical_export() {
    "${INF_CLI[@]}" export --token "$INF_TOKEN" --projectId "$INFISICAL_PROJECT_ID" \
        --env "$INFISICAL_ENV" --path "$1" --domain "$INF_DOMAIN" --format dotenv
}

# Nur die NAMEN der Werte eines Ordners (für Prüfungen, nie die Werte selbst)
infisical_namen() {
    infisical_export "$1" 2>/dev/null | sed -n 's/^\([A-Za-z_][A-Za-z0-9_]*\)=.*/\1/p'
}

# Ordner /server in diese Shell holen (APP_DOMAIN, BIND_IP, BACKUP_* …)
server_werte_laden() {
    local werte
    if werte="$(infisical_export /server 2>/dev/null)" && [ -n "$werte" ]; then
        set -a
        eval "$werte"
        set +a
    else
        echo "Hinweis: In Infisical gibt es (noch) keinen Ordner /server für $INFISICAL_ENV – es gelten die Standardwerte."
    fi
}
