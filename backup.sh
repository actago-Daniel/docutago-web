#!/usr/bin/env bash
# =====================================================================
#  Docutago Web – Sicherung der LIVE-Datenbank (nur /opt/docutago-web)
#
#      ./backup.sh                          jetzt sichern (ruft deploy.sh auch selbst auf)
#      ./backup.sh --liste                  vorhandene Sicherungen zeigen
#      ./backup.sh --schluessel-erzeugen    Schlüsselpaar für die Verschlüsselung anlegen
#      ./backup.sh --einrichten             jede Nacht um 01:30 Uhr sichern (crontab)
#      ./backup.sh --wiederherstellen DATEI Datenbank aus einer Sicherung zurückspielen
#
#  Je Lauf zwei Dateien in sicherungen/ (STEMPEL = JJJJ-MM-TT_HHMM):
#      db-STEMPEL.dump[.age]        PostgreSQL (pg_dump, Custom-Format)
#      konfig-STEMPEL.tar.gz[.age]  .env und Zertifikat
#
#  Verschlüsselung mit age: Auf dem Server liegt nur der ÖFFENTLICHE Schlüssel
#  (BACKUP_EMPFAENGER in der .env). Der private Schlüssel gehört in den
#  Passwort-Tresor und wird nur zum Zurückspielen gebraucht. Ohne
#  BACKUP_EMPFAENGER wird unverschlüsselt gesichert (mit Warnung).
#
#  Einstellungen in der .env: BACKUP_EMPFAENGER, BACKUP_TAGE (30),
#  BACKUP_EXTERN (eingehängter Ordner oder benutzer@host:/pfad, P0-08).
# =====================================================================
set -euo pipefail
cd "$(dirname "$0")"

ZIEL="sicherungen"
DB_CONTAINER="docutago-web-db"
PROTOKOLL="$ZIEL/backup.log"

melde()   { printf '\n== %s\n' "$*"; }
abbruch() { printf '\nABBRUCH: %s\n' "$*" >&2; exit 1; }
wert()    { grep -E "^$1=" .env 2>/dev/null | tail -1 | cut -d= -f2- | tr -d '"' || true; }
log()     { mkdir -p "$ZIEL"; printf '%s %s\n' "$(date '+%F %T')" "$*" >> "$PROTOKOLL"; }

[ -f .env.test ] && abbruch "Das ist die Testumgebung – gesichert wird nur Live (/opt/docutago-web)."
[ -f .env ] || abbruch "Die .env fehlt – hier ist keine Live-Installation."

EMPFAENGER="$(wert BACKUP_EMPFAENGER)"
TAGE="$(wert BACKUP_TAGE)"; TAGE="${TAGE:-30}"
EXTERN="$(wert BACKUP_EXTERN)"

verschluesseln() {
    # liest stdin, schreibt nach $1 (mit .age, wenn ein Schlüssel eingetragen ist)
    local ziel="$1" args=()
    if [ -n "$EMPFAENGER" ]; then
        command -v age >/dev/null 2>&1 || abbruch "age fehlt:  sudo apt install age"
        for e in $EMPFAENGER; do args+=(-r "$e"); done
        age "${args[@]}" -o "$ziel.age"
        echo "$ziel.age"
    else
        cat > "$ziel"
        echo "$ziel"
    fi
}

sichern() {
    docker inspect "$DB_CONTAINER" >/dev/null 2>&1 || abbruch "Der Datenbank-Container $DB_CONTAINER läuft nicht."
    mkdir -p "$ZIEL"; chmod 700 "$ZIEL"
    umask 077
    stempel="$(date +%F_%H%M)"
    [ -n "$EMPFAENGER" ] || echo "WARNUNG: BACKUP_EMPFAENGER fehlt – Sicherung wird NICHT verschlüsselt (./backup.sh --schluessel-erzeugen)."

    melde "Datenbank sichern"
    db_datei="$(docker exec "$DB_CONTAINER" pg_dump -U docutago -d docutago -Fc | verschluesseln "$ZIEL/db-$stempel.dump")"
    [ -s "$db_datei" ] || abbruch "Die Datenbanksicherung ist leer."
    echo "   $db_datei ($(du -h "$db_datei" | cut -f1))"

    melde "Konfiguration sichern (.env, Zertifikat)"
    certdir="$(wert CERT_DIR)"; certdir="${certdir:-.}"
    dateien=(.env)
    for d in "$certdir/fullchain.pem" "$certdir/privkey.pem"; do [ -r "$d" ] && dateien+=("$d"); done
    konfig_datei="$(tar czf - "${dateien[@]}" 2>/dev/null | verschluesseln "$ZIEL/konfig-$stempel.tar.gz")"
    echo "   $konfig_datei"

    if [ -n "$EXTERN" ]; then
        melde "Zweite Ablage: $EXTERN"
        if [[ "$EXTERN" == *:* ]]; then
            if scp -q "$db_datei" "$konfig_datei" "$EXTERN/"; then log "extern kopiert: $EXTERN"
            else echo "WARNUNG: Kopie nach $EXTERN fehlgeschlagen."; log "WARNUNG extern fehlgeschlagen: $EXTERN"; fi
        elif [ -d "$EXTERN" ] && [ -w "$EXTERN" ]; then
            cp "$db_datei" "$konfig_datei" "$EXTERN/"; log "extern kopiert: $EXTERN"
        else
            echo "WARNUNG: $EXTERN ist nicht eingehängt oder nicht beschreibbar – nichts kopiert."
            log "WARNUNG extern nicht erreichbar: $EXTERN"
        fi
    else
        echo "Hinweis: Keine zweite Ablage (BACKUP_EXTERN) – bei einem Plattenausfall wäre auch die Sicherung weg."
    fi

    find "$ZIEL" -maxdepth 1 -type f \( -name 'db-*' -o -name 'konfig-*' \) -mtime +"$TAGE" -delete
    log "gesichert: $db_datei $konfig_datei"
    melde "Fertig"
}

liste() {
    ls -lh "$ZIEL" 2>/dev/null | grep -E 'db-|konfig-' || echo "Noch keine Sicherungen in $ZIEL/."
    [ -f "$PROTOKOLL" ] && { echo; echo "Letzte Einträge im Protokoll:"; tail -5 "$PROTOKOLL"; }
}

schluessel_erzeugen() {
    command -v age-keygen >/dev/null 2>&1 || abbruch "age fehlt:  sudo apt install age"
    [ -z "$EMPFAENGER" ] || abbruch "BACKUP_EMPFAENGER ist schon gesetzt. Neuen Schlüssel nur bewusst: Zeile in der .env leeren."
    privat="$(age-keygen 2>/dev/null)"
    oeffentlich="$(printf '%s\n' "$privat" | age-keygen -y)"
    echo
    echo "PRIVATER SCHLÜSSEL – jetzt in den Passwort-Tresor kopieren, er wird nur EINMAL angezeigt:"
    echo
    printf '%s\n' "$privat" | grep '^AGE-SECRET-KEY'
    echo
    read -r -p "Zur Probe den privaten Schlüssel aus dem Tresor wieder einfügen: " probe
    [ "$(printf '%s\n' "$probe" | age-keygen -y 2>/dev/null || true)" = "$oeffentlich" ] \
        || abbruch "Der eingefügte Schlüssel passt nicht – nichts eingetragen. Bitte erneut starten."
    if grep -q '^BACKUP_EMPFAENGER=' .env; then
        sed -i "s|^BACKUP_EMPFAENGER=.*|BACKUP_EMPFAENGER=$oeffentlich|" .env
    else
        echo "BACKUP_EMPFAENGER=$oeffentlich" >> .env
    fi
    echo "Öffentlicher Schlüssel in der .env eingetragen: $oeffentlich"
}

einrichten() {
    zeile="30 1 * * * cd $(pwd) && ./backup.sh >> $(pwd)/$PROTOKOLL 2>&1"
    if ! command -v crontab >/dev/null 2>&1; then
        echo "crontab fehlt. Alternativ als systemd-Timer einrichten, der täglich ausführt:"
        echo "    $zeile"
        exit 1
    fi
    ( crontab -l 2>/dev/null | grep -v 'docutago-web.*backup.sh' || true; echo "$zeile" ) | crontab -
    echo "Eingerichtet: jede Nacht um 01:30 Uhr."
    crontab -l | grep backup.sh
}

wiederherstellen() {
    datei="${1:-}"
    [ -f "$datei" ] || abbruch "Sicherung nicht gefunden: $datei   (./backup.sh --liste)"
    docker inspect "$DB_CONTAINER" >/dev/null 2>&1 || abbruch "Der Datenbank-Container $DB_CONTAINER läuft nicht."
    echo "Die Datenbank wird durch den Stand aus $datei ERSETZT."
    read -r -p "Zum Bestätigen JA eintippen: " ok
    [ "$ok" = "JA" ] || abbruch "Nicht bestätigt – nichts geändert."
    melde "Vorher den aktuellen Stand sichern"
    sichern
    lesen=(cat "$datei")
    if [[ "$datei" == *.age ]]; then
        command -v age >/dev/null 2>&1 || abbruch "age fehlt:  sudo apt install age"
        schluessel="$(mktemp -p /dev/shm)"; trap 'rm -f "$schluessel"' EXIT
        read -r -s -p "Privaten Schlüssel aus dem Tresor einfügen: " s; echo
        printf '%s\n' "$s" > "$schluessel"
        lesen=(age -d -i "$schluessel" "$datei")
    fi
    melde "Web und Worker anhalten"
    docker compose stop web worker
    melde "Zurückspielen"
    "${lesen[@]}" | docker exec -i "$DB_CONTAINER" pg_restore -U docutago -d docutago --clean --if-exists --no-owner
    melde "Web und Worker starten"
    docker compose start web worker
    log "wiederhergestellt aus $datei"
    echo "Fertig."
}

case "${1:-}" in
    "")                    sichern ;;
    --liste)               liste ;;
    --schluessel-erzeugen) schluessel_erzeugen ;;
    --einrichten)          einrichten ;;
    --wiederherstellen)    wiederherstellen "${2:-}" ;;
    *) sed -n '2,25p' "$0"; exit 1 ;;
esac
