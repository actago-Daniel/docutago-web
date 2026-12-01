#!/usr/bin/env bash
# =====================================================================
#  Docutago Web – Startbefehl im Container mit den Werten aus Infisical
#
#  Einstiegspunkt (ENTRYPOINT) der Images web/worker und db:
#      mit-infisical <befehl …>
#
#  * Mit Zugang (INFISICAL_UNIVERSAL_AUTH_CLIENT_ID aus der Datei
#    infisical-zugang auf dem Server): meldet sich als Machine Identity an
#    und startet den Befehl über „infisical run“ – die Geheimnisse stehen
#    dann nur im Speicher des Prozesses, nie in einer Datei.
#  * Ohne Zugang (lokal): startet den Befehl unverändert.
#
#  Ist Infisical nicht erreichbar, startet der Container NICHT (Absicht,
#  Plan 9.2). Laufende Container sind davon nicht betroffen.
# =====================================================================
set -euo pipefail

if [ -z "${INFISICAL_UNIVERSAL_AUTH_CLIENT_ID:-}" ]; then
    exec "$@"
fi

: "${INFISICAL_DOMAIN:?INFISICAL_DOMAIN fehlt in infisical-zugang}"
: "${INFISICAL_PROJECT_ID:?INFISICAL_PROJECT_ID fehlt in infisical-zugang}"
: "${INFISICAL_ENV:?INFISICAL_ENV fehlt in infisical-zugang}"
: "${INFISICAL_UNIVERSAL_AUTH_CLIENT_SECRET:?INFISICAL_UNIVERSAL_AUTH_CLIENT_SECRET fehlt in infisical-zugang}"
export INFISICAL_DISABLE_UPDATE_CHECK=true

anmelden() {
    infisical login --method=universal-auth --silent --plain --domain "$1" 2>/dev/null | tail -n 1
}

# Manche selbst betriebenen Instanzen erwarten die Adresse mit /api am Ende
domain="${INFISICAL_DOMAIN%/}"
token="$(anmelden "$domain" || true)"
if [ -z "$token" ] && [[ "$domain" != */api ]]; then
    domain="$domain/api"
    token="$(anmelden "$domain" || true)"
fi
if [ -z "$token" ]; then
    echo "FEHLER: Anmeldung bei Infisical ($INFISICAL_DOMAIN, Umgebung $INFISICAL_ENV) fehlgeschlagen – Container startet nicht." >&2
    exit 1
fi

# Neuere CLI: „infisical secrets-manager run“, ältere: „infisical run“.
# Nur wenn „run“ dort wirklich als Unterbefehl aufgeführt ist, sonst der alte Befehl.
if infisical secrets-manager --help 2>/dev/null | grep -qE '^[[:space:]]+run[[:space:]]'; then
    cli=(infisical secrets-manager)
else
    cli=(infisical)
fi

# Zugangsdaten der Machine Identity nicht an die Anwendung weiterreichen
exec env -u INFISICAL_UNIVERSAL_AUTH_CLIENT_ID -u INFISICAL_UNIVERSAL_AUTH_CLIENT_SECRET \
    "${cli[@]}" run --token "$token" --projectId "$INFISICAL_PROJECT_ID" --env "$INFISICAL_ENV" \
    --path "${INFISICAL_PATH:-/}" --domain "$domain" -- "$@"
