#!/usr/bin/env bash
# =====================================================================
#  Docutago Web – ausrollen
#
#  Holt den aktuellen Stand aus GitHub und baut die App neu.
#      ./deploy.sh              nur wenn es etwas Neues gibt
#      ./deploy.sh --neu-bauen  auch ohne neuen Stand neu bauen
#
#  Erkennt die Umgebung selbst:
#    * Live  (/opt/docutago-web)       Branch main, vorher ./backup.sh,
#                                      Caddy wird bei Bedarf neu geladen
#    * Test  (/opt/docutago-web-test)  Branch test – erkannt an der Datei
#                                      .env.test, docker-compose.test.yml
#
#  Bricht ab, ohne etwas zu ändern, wenn
#    * der Ordner kein Git-Ordner ist oder auf dem falschen Branch steht,
#    * im Ordner Dateien von Hand geändert wurden (sonst gingen sie verloren),
#    * der Stand auf GitHub nicht einfach „vorgespult“ werden kann.
#  .env, .env.test, Zertifikat und Daten fasst das Skript nie an.
# =====================================================================
set -euo pipefail
cd "$(dirname "$0")"

melde() { printf '\n== %s\n' "$*"; }
abbruch() { printf '\nABBRUCH: %s\n' "$*" >&2; exit 1; }

if [ -f .env.test ]; then
    UMGEBUNG="test"; ZWEIG="test"; CONTAINER="docutago-web-test"
    COMPOSE=(docker compose --env-file .env.test -f docker-compose.test.yml)
else
    UMGEBUNG="live"; ZWEIG="main"; CONTAINER="docutago-web"
    COMPOSE=(docker compose)
    [ -f .env ] || abbruch "Die .env fehlt – erst ./install-linux.sh ausführen."
fi
NEU_BAUEN="false"
[ "${1:-}" = "--neu-bauen" ] && NEU_BAUEN="true"

melde "Umgebung: $UMGEBUNG (Branch $ZWEIG) in $(pwd)"

git rev-parse --is-inside-work-tree >/dev/null 2>&1 \
    || abbruch "Dieser Ordner ist kein Git-Ordner (siehe README → Server einrichten)."
aktuell="$(git rev-parse --abbrev-ref HEAD)"
[ "$aktuell" = "$ZWEIG" ] || abbruch "Der Ordner steht auf Branch „$aktuell“, erwartet „$ZWEIG“."
if ! git diff --quiet || ! git diff --cached --quiet; then
    git status --short
    abbruch "Im Ordner wurden Dateien von Hand geändert (siehe oben). Erst klären, dann erneut starten."
fi

git fetch --quiet origin "$ZWEIG"
alt="$(git rev-parse HEAD)"
neu="$(git rev-parse "origin/$ZWEIG")"

if [ "$alt" = "$neu" ] && [ "$NEU_BAUEN" = "false" ]; then
    melde "Schon aktuell ($(git log -1 --format='%h %s')). Nichts zu tun."
    exit 0
fi

if [ "$alt" != "$neu" ]; then
    git merge-base --is-ancestor "$alt" "$neu" \
        || abbruch "Der Stand auf dem Server ist nicht im Stand von GitHub enthalten – bitte von Hand prüfen."
    melde "Neu seit dem letzten Ausrollen:"
    git --no-pager log --oneline "$alt..$neu"
    geaendert="$(git diff --name-only "$alt" "$neu")"
else
    geaendert=""
fi

# Live: vorher sichern, aber nur wenn die Datenbank schon läuft (beim ersten
# Ausrollen gibt es noch nichts zu sichern)
if [ "$UMGEBUNG" = "live" ] && docker inspect docutago-web-db >/dev/null 2>&1; then
    melde "Sicherung"
    bash ./backup.sh
fi

if [ "$alt" != "$neu" ]; then
    git merge --ff-only --quiet "origin/$ZWEIG"
fi

melde "Bauen und starten"
"${COMPOSE[@]}" up -d --build --remove-orphans

# Live: Caddyfile wird nur gelesen, wenn Caddy startet
if [ "$UMGEBUNG" = "live" ] && printf '%s\n' "$geaendert" | grep -qx 'Caddyfile'; then
    melde "Caddyfile geändert – Caddy neu starten"
    docker compose restart caddy
fi

melde "Warte, bis die App bereit ist"
zustand="unbekannt"
for _ in $(seq 1 40); do
    zustand="$(docker inspect -f '{{.State.Health.Status}}' "$CONTAINER" 2>/dev/null || echo unbekannt)"
    [ "$zustand" = "healthy" ] && break
    sleep 3
done

melde "Fertig: $UMGEBUNG auf $(git log -1 --format='%h %s') – Zustand: $zustand"
[ "$zustand" = "healthy" ] || {
    echo "Die App meldet sich nicht als bereit. Letzte Zeilen aus dem Protokoll:"
    docker logs --tail 40 "$CONTAINER" || true
    exit 1
}
