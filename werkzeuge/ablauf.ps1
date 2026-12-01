<#
=====================================================================
 Docutago Web – Arbeitsablauf: eigener Branch -> Testumgebung -> Live

 Aufruf im Ordner docutago-web (PowerShell oder Eingabeaufforderung):

     .\ablauf erstmalig    nur einmal: Ordner mit dem leeren GitHub-Repo
                           actago-Daniel/docutago-web verbinden (main + test)
     .\ablauf neu <name>   neuen Branch vom aktuellen main anlegen
     .\ablauf pruefen      Tests und Code-Prüfung lokal laufen lassen
     .\ablauf test         Tests, Änderungen committen, pushen, PR nach
                           test anlegen und mergen, Testumgebung ausrollen
     .\ablauf live         nach der Abnahme: PR nach main anlegen und
                           mergen, Live-App ausrollen (mit Rückfrage)
     .\ablauf abgleich     main in test übernehmen (PR main -> test) und
                           die Testumgebung ausrollen
     .\ablauf stand        Wo stehe ich? Branch, Änderungen, test, main
     .\ablauf doku         Entwicklungsdoku in Obsidian auffrischen
                           (test und live schreiben sie automatisch,
                           siehe werkzeuge\obsidian_doku.py; Vault:
                           C:\Projekte\DocutagoWeb-Doku)
     .\ablauf hilfe        diese Übersicht

 ablauf.cmd im Hauptordner startet dieses Skript – auch dann, wenn
 PowerShell-Skripte auf dem Rechner sonst gesperrt sind.

 Einmalig nötig:
   * GitHub CLI:  winget install GitHub.cli
                  danach PowerShell neu öffnen und  gh auth login
   * ssh auf den Server (fragt das Kennwort ab, oder ein SSH-Schlüssel
     ist eingerichtet)
   * Server unten bei $StandardServer eintragen (benutzer@ip-adresse)
   * Python-Umgebung .venv im Projektordner (für die Tests)

 Server und Ordner lassen sich bei Bedarf über Umgebungsvariablen ändern:
   ABLAUF_SERVER       Standard: $StandardServer (unten)
   ABLAUF_ORDNER_TEST  Standard /opt/docutago-web-test
   ABLAUF_ORDNER_LIVE  Standard /opt/docutago-web

 Das Skript ändert nie etwas direkt auf main oder test – nur über Pull
 Requests –, setzt nichts zurück und überschreibt nichts per force-push.
=====================================================================
#>
param(
    [Parameter(Position = 0)] [string] $Befehl = "hilfe",
    [Parameter(Position = 1)] [string] $Name = ""
)

$ErrorActionPreference = "Continue"
Set-StrictMode -Version 2

function Wert([string] $Variable, [string] $Standard) {
    $w = [Environment]::GetEnvironmentVariable($Variable)
    if ($w) { return $w.Trim() }
    return $Standard
}

# >>> Hier einmalig den Server eintragen (Benutzer@IP), z. B. "administrator@192.168.0.50"
$StandardServer = "docutago@192.168.0.50"   # srvpdf01
# <<<

$Server     = Wert "ABLAUF_SERVER" $StandardServer
$OrdnerTest = Wert "ABLAUF_ORDNER_TEST" "/opt/docutago-web-test"
$OrdnerLive = Wert "ABLAUF_ORDNER_LIVE" "/opt/docutago-web"
$AdresseTest = "https://docutago-test.actago.info"
$AdresseLive = "https://docutago.actago.info"
$Repo        = "actago-Daniel/docutago-web"   # später: actago/docutago-web
$Geschuetzt = @("main", "test")


# ---------------------------------------------------------------------------
# Ausgabe
# ---------------------------------------------------------------------------

function Melde([string] $Text) {
    Write-Host ""
    Write-Host "== $Text" -ForegroundColor Cyan
}

function Hinweis([string] $Text) {
    Write-Host "   $Text" -ForegroundColor DarkGray
}

function Fertig([string] $Text) {
    Write-Host ""
    Write-Host $Text -ForegroundColor Green
}

function Abbruch([string] $Text) {
    throw "ABLAUF-ABBRUCH: $Text"
}


# ---------------------------------------------------------------------------
# Hilfsfunktionen für git und gh
# ---------------------------------------------------------------------------

function Git-Aufruf {
    # git ausführen, Ausgabe direkt anzeigen, bei Fehler abbrechen
    & git @args
    if ($LASTEXITCODE -ne 0) {
        Abbruch "git $($args -join ' ') ist fehlgeschlagen (siehe oben)."
    }
}

function Git-Text {
    # git ausführen und die Ausgabe als Text zurückgeben (ohne Abbruch)
    $aus = & git -c core.quotepath=off @args 2>$null
    if ($LASTEXITCODE -ne 0) { return "" }
    return (($aus | Out-String).Trim())
}

function Git-Zeilen {
    # git ausführen und die Ausgabe als Liste von Zeilen zurückgeben
    $aus = & git -c core.quotepath=off @args 2>$null
    if ($LASTEXITCODE -ne 0) { return @() }
    return @($aus | Where-Object { $_ -and $_.Trim() })
}

function Temp-Datei([string] $Inhalt) {
    $pfad = [IO.Path]::GetTempFileName()
    [IO.File]::WriteAllText($pfad, $Inhalt, (New-Object Text.UTF8Encoding $false))
    return $pfad
}

function Ist-Enthalten([string] $Stand, [string] $In) {
    # Ist der Stand $Stand vollständig in $In enthalten?
    & git merge-base --is-ancestor $Stand $In 2>$null
    return ($LASTEXITCODE -eq 0)
}

function Voraussetzungen([switch] $MitGitHub) {
    if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
        Abbruch "git wurde nicht gefunden."
    }
    $wurzel = Split-Path $PSScriptRoot -Parent
    Set-Location $wurzel
    if ((Git-Text rev-parse --show-toplevel) -eq "") {
        Abbruch "Der Ordner $wurzel ist kein Git-Ordner."
    }
    if ($MitGitHub) {
        if (-not (Get-Command gh -ErrorAction SilentlyContinue)) {
            Abbruch ("Die GitHub CLI fehlt. Einmalig: winget install GitHub.cli - danach " +
                     "PowerShell neu öffnen und: gh auth login")
        }
        & gh auth status *> $null
        if ($LASTEXITCODE -ne 0) {
            Abbruch "Die GitHub CLI ist nicht angemeldet. Einmalig: gh auth login"
        }
    }
}

function Aktueller-Branch {
    return (Git-Text rev-parse --abbrev-ref HEAD)
}

function Eigener-Branch {
    $b = Aktueller-Branch
    if (-not $b -or $b -eq "HEAD") {
        Abbruch "Es ist kein Branch ausgewählt."
    }
    if ($Geschuetzt -contains $b) {
        Abbruch ("Du bist auf '$b'. Auf main und test wird nicht direkt gearbeitet - " +
                 "bitte zuerst einen eigenen Branch anlegen: .\ablauf neu <name>")
    }
    return $b
}

function Geaenderte-Dateien {
    # bereits bekannte Dateien mit Änderungen (ohne neue Dateien)
    return @(Git-Zeilen status --porcelain --untracked-files=no)
}

function Neue-Dateien {
    # Dateien, die noch nicht in Git sind (ohne die aus .gitignore)
    return @(Git-Zeilen ls-files --others --exclude-standard)
}


# ---------------------------------------------------------------------------
# Bausteine
# ---------------------------------------------------------------------------

function Nie-Mehr-Fragen([string[]] $Dateien) {
    # Dateien nur auf diesem Rechner ausblenden (.git/info/exclude, nicht im Repository)
    $pfad = Git-Text rev-parse --git-path info/exclude
    if (-not $pfad) { Abbruch "Die Datei info/exclude wurde nicht gefunden." }
    if (-not [IO.Path]::IsPathRooted($pfad)) { $pfad = Join-Path (Get-Location).Path $pfad }
    $ordner = Split-Path $pfad -Parent
    if (-not (Test-Path -LiteralPath $ordner)) { New-Item -ItemType Directory -Path $ordner | Out-Null }
    $zeilen = "`n# ausgeblendet mit ablauf.ps1`n" + (($Dateien | ForEach-Object { "/" + $_ }) -join "`n") + "`n"
    [IO.File]::AppendAllText($pfad, $zeilen, (New-Object Text.UTF8Encoding $false))
    Hinweis "Diese Dateien werden künftig nicht mehr angeboten (eingetragen in .git/info/exclude)."
}

function Aenderungen-Committen {
    $geaendert = @(Geaenderte-Dateien)
    $neu = @(Neue-Dateien)
    if ($geaendert.Count -eq 0 -and $neu.Count -eq 0) {
        Hinweis "Keine neuen Änderungen zum Committen."
        return
    }
    if ($geaendert.Count -gt 0) {
        Melde "Geänderte Dateien"
        foreach ($z in $geaendert) { Write-Host "   $z" }
    }
    $aufnehmen = @()
    if ($neu.Count -gt 0) {
        Melde "Neue Dateien (noch nicht in Git)"
        for ($i = 0; $i -lt $neu.Count; $i++) {
            Write-Host ("   {0}) {1}" -f ($i + 1), $neu[$i])
        }
        Hinweis "Nummern mit Komma (z. B. 1,3) = diese mit hinein, 'alle' = alle, Enter = keine,"
        Hinweis "'nie' = keine und bei diesen Dateien künftig nicht mehr fragen (nur auf diesem Rechner)"
        $wahl = "$(Read-Host 'Welche neuen Dateien sollen mit hinein')".Trim()
        if ($wahl.ToLower() -eq "alle") {
            $aufnehmen = $neu
        } elseif ($wahl.ToLower() -eq "nie") {
            Nie-Mehr-Fragen $neu
        } elseif (@("n", "nein", "keine", "0") -contains $wahl.ToLower()) {
            $aufnehmen = @()
        } elseif ($wahl) {
            foreach ($teil in ($wahl -split '[,; ]+')) {
                if (-not $teil) { continue }
                if ($teil -notmatch '^\d+$' -or [int]$teil -lt 1 -or [int]$teil -gt $neu.Count) {
                    Abbruch "Unbekannte Auswahl: $teil - es wurde nichts committet."
                }
                $aufnehmen += $neu[[int]$teil - 1]
            }
        }
    }
    if ($geaendert.Count -eq 0 -and $aufnehmen.Count -eq 0) {
        Hinweis "Keine Datei ausgewählt - es wird nichts committet."
        return
    }
    $nachricht = ""
    for ($versuch = 1; $versuch -le 3 -and -not $nachricht; $versuch++) {
        $nachricht = "$(Read-Host 'Was hast du geändert? (ein kurzer Satz für den Commit)')".Trim()
    }
    if (-not $nachricht) { Abbruch "Ohne einen Satz zur Änderung wird nichts committet." }
    if ($geaendert.Count -gt 0) { Git-Aufruf add -u }
    foreach ($datei in $aufnehmen) { Git-Aufruf add ":(literal)$datei" }
    $tmp = Temp-Datei $nachricht
    try {
        Git-Aufruf commit -q -F $tmp
    } finally {
        Remove-Item $tmp -ErrorAction SilentlyContinue
    }
    Hinweis ("Committet: " + (Git-Text log -1 --format="%h %s"))
}

function Offener-PR([string] $Von, [string] $Nach) {
    $aus = & gh pr list --head $Von --base $Nach --state open --json number --jq ".[].number"
    if ($LASTEXITCODE -ne 0) { Abbruch "Abfrage der Pull Requests bei GitHub fehlgeschlagen." }
    $nummern = @($aus | Where-Object { $_ -and "$_".Trim() })
    if ($nummern.Count -eq 0) { return "" }
    return "$($nummern[0])".Trim()
}

function PR-Mergen([string] $Von, [string] $VonStand, [string] $Nach) {
    # PR $Von -> $Nach anlegen (falls noch keiner offen ist) und mergen
    Melde "Pull Request $Von -> $Nach"
    $nr = Offener-PR $Von $Nach
    if ($nr) {
        Hinweis "PR #$nr ist schon offen und wird verwendet."
    } else {
        $commits = @(Git-Zeilen log --reverse --format="- %s" "origin/$Nach..$VonStand")
        if ($Von -eq "main") {
            $titel = "main nach test übernehmen"
        } elseif ($commits.Count -eq 1) {
            $titel = $commits[0].Substring(2)
        } else {
            $titel = "$Von nach $Nach"
        }
        $titel = $titel -replace '"', "'"
        $text = "Angelegt mit werkzeuge/ablauf.ps1.`n`nEnthalten:`n" + ($commits -join "`n")
        $tmp = Temp-Datei $text
        try {
            & gh pr create --base $Nach --head $Von --title $titel --body-file $tmp
            $ok = ($LASTEXITCODE -eq 0)
        } finally {
            Remove-Item $tmp -ErrorAction SilentlyContinue
        }
        if (-not $ok) { Abbruch "Der Pull Request konnte nicht angelegt werden (siehe oben)." }
        $nr = Offener-PR $Von $Nach
        if (-not $nr) { Abbruch "Der neue Pull Request wurde bei GitHub nicht gefunden." }
    }
    & gh pr merge $nr --merge
    if ($LASTEXITCODE -ne 0) {
        Write-Host ""
        Write-Host ("PR #$nr konnte nicht automatisch gemergt werden (zum Beispiel wegen eines " +
                    "Konflikts oder weil eine Freigabe nötig ist). Er wird im Browser geöffnet.") -ForegroundColor Yellow
        & gh pr view $nr --web *> $null
        [void] (Read-Host "Bitte im Browser prüfen und mergen, danach hier Enter drücken")
        $zustand = "$(& gh pr view $nr --json state --jq '.state')".Trim()
        if ($zustand -ne "MERGED") {
            Abbruch ("PR #$nr ist nicht gemergt (Stand: $zustand). Bei einem Konflikt: " +
                     "git merge origin/main, Konflikt lösen, committen und erneut .\ablauf test.")
        }
    }
    Hinweis "PR #$nr ist gemergt."
}

function Server-Pruefen {
    if (-not $Server -or $Server -like "*BENUTZER@SERVER-IP*") {
        Abbruch ("Der Server ist noch nicht eingetragen. In werkzeuge\ablauf.ps1 oben bei " +
                 "`$StandardServer Benutzer@IP eintragen (z. B. administrator@192.168.0.50) " +
                 "oder einmalig: setx ABLAUF_SERVER benutzer@ip")
    }
    if (-not (Get-Command ssh -ErrorAction SilentlyContinue)) {
        Abbruch "ssh wurde nicht gefunden (Windows: Einstellungen > Optionale Features > OpenSSH-Client)."
    }
}

function Ausrollen([string] $Umgebung) {
    Server-Pruefen
    if ($Umgebung -eq "live") { $ordner = $OrdnerLive } else { $ordner = $OrdnerTest }
    Melde "Auf dem Server ausrollen ($Umgebung): $Server, Ordner $ordner"
    Hinweis "Falls gefragt: Kennwort des Benutzers auf dem Server eingeben."
    & ssh $Server "cd $ordner && bash ./deploy.sh"
    if ($LASTEXITCODE -ne 0) {
        Abbruch "Das Ausrollen ist fehlgeschlagen (siehe Ausgabe von deploy.sh oben)."
    }
}

function Python-Finden {
    # bevorzugt die Projektumgebung .venv, sonst python/py aus dem Pfad
    $projekt = Split-Path $PSScriptRoot -Parent
    $python = Join-Path $projekt ".venv\Scripts\python.exe"
    if (Test-Path $python) { return $python }
    $befehl = Get-Command python -ErrorAction SilentlyContinue
    if (-not $befehl) { $befehl = Get-Command py -ErrorAction SilentlyContinue }
    if ($befehl) { return $befehl.Source }
    return ""
}

function Tests-Laufen {
    # Tests und Code-Prüfung lokal – schlägt etwas fehl, wird nichts hochgeladen
    $python = Python-Finden
    if (-not $python) {
        Abbruch "Kein Python gefunden. Einmalig im Projektordner: python -m venv .venv  und  .venv\Scripts\pip install -r requirements-dev.txt"
    }
    & $python -c "import pytest, ruff" *> $null
    if ($LASTEXITCODE -ne 0) {
        Abbruch "pytest/ruff fehlen. Einmalig: .venv\Scripts\pip install -r requirements-dev.txt"
    }
    Melde "Tests (pytest)"
    & $python -m pytest -q
    if ($LASTEXITCODE -ne 0) { Abbruch "Tests fehlgeschlagen (siehe oben) - es wurde nichts hochgeladen." }
    Melde "Code-Prüfung (ruff)"
    & $python -m ruff check .
    if ($LASTEXITCODE -ne 0) { Abbruch "ruff meldet Fehler (siehe oben) - es wurde nichts hochgeladen." }
}

function Doku-Schreiben([string] $Stufe, [string] $Zweig, $Commits) {
    # Entwicklungsdoku in Obsidian (werkzeuge\obsidian_doku.py): frischt die
    # Modul-Notizen auf und legt eine Update-Notiz mit allen Änderungen an.
    # Ein Fehler hier bricht den Ablauf nie ab – ausgerollt ist dann schon.
    $skript = Join-Path $PSScriptRoot "obsidian_doku.py"
    if (-not (Test-Path $skript)) { return }
    $python = Python-Finden
    if (-not $python) {
        Hinweis "Doku übersprungen: kein Python gefunden."
        return
    }
    Melde "Entwicklungsdoku in Obsidian schreiben ($Stufe)"
    $liste = $null
    try {
        $liste = Temp-Datei ((@($Commits) | Where-Object { $_ }) -join "`n")
        $argumente = @($skript, "--stufe", $Stufe, "--commits-datei", $liste)
        if ($Zweig) { $argumente += @("--branch", $Zweig) }
        & $python @argumente
        if ($LASTEXITCODE -ne 0) {
            Hinweis "Die Doku konnte nicht geschrieben werden (siehe oben) - am Ausrollen ändert das nichts."
        }
    } catch {
        Hinweis "Doku übersprungen: $($_.Exception.Message)"
    } finally {
        if ($liste) { Remove-Item $liste -ErrorAction SilentlyContinue }
    }
}


# ---------------------------------------------------------------------------
# Befehle
# ---------------------------------------------------------------------------

function Befehl-Neu([string] $Name) {
    Voraussetzungen
    if (-not $Name) {
        $Name = "$(Read-Host 'Name für den neuen Branch (z. B. kachel-farben)')"
    }
    $Name = $Name.Trim()
    if ($Name -notmatch '^[A-Za-z0-9][A-Za-z0-9._-]*$') {
        Abbruch "Ungültiger Name '$Name' - bitte nur Buchstaben, Ziffern, - und _ (keine Umlaute, keine Leerzeichen)."
    }
    if ($Geschuetzt -contains $Name) {
        Abbruch "'$Name' ist kein eigener Branch."
    }
    if (Git-Text rev-parse --verify --quiet "refs/heads/$Name") {
        Abbruch "Den Branch '$Name' gibt es schon. Wechseln mit: git checkout $Name"
    }
    $geaendert = @(Geaenderte-Dateien)
    if ($geaendert.Count -gt 0) {
        foreach ($z in $geaendert) { Write-Host "   $z" }
        Abbruch ("Im Branch '$(Aktueller-Branch)' gibt es noch nicht committete Änderungen (siehe oben). " +
                 "Erst hochladen (.\ablauf test) oder verwerfen.")
    }
    Melde "Aktuellen Stand von main holen"
    Git-Aufruf checkout -q main
    Git-Aufruf pull --ff-only origin main
    Git-Aufruf checkout -q -b $Name
    Fertig ("Neuer Branch '$Name' auf dem Stand von main. Jetzt lokal entwickeln und ausprobieren, " +
            "danach: .\ablauf test")
}

function Befehl-Test {
    Voraussetzungen -MitGitHub
    Server-Pruefen
    $b = Eigener-Branch
    Melde "Branch: $b"
    Tests-Laufen
    Aenderungen-Committen
    Melde "Hochladen nach GitHub"
    Git-Aufruf push -u origin $b
    Git-Aufruf fetch -q origin
    $neu = @(Git-Zeilen log --oneline "origin/test..$b")
    if ($neu.Count -eq 0) {
        Hinweis "Alles aus '$b' ist schon in test."
        $antwort = "$(Read-Host 'Testumgebung trotzdem neu ausrollen? (j/n)')".Trim().ToLower()
        if ($antwort -ne "j" -and $antwort -ne "ja") {
            Fertig "Nichts weiter zu tun."
            return
        }
    } else {
        Melde "Das kommt in die Testumgebung"
        foreach ($z in $neu) { Write-Host "   $z" }
        PR-Mergen $b $b "test"
    }
    Ausrollen "test"
    Doku-Schreiben "test" $b $neu
    Fertig "Fertig. Jetzt auf $AdresseTest ausprobieren. Wenn alles passt: .\ablauf live"
}

function Befehl-Live {
    Voraussetzungen -MitGitHub
    Server-Pruefen
    $b = Eigener-Branch
    $geaendert = @(Geaenderte-Dateien)
    if ($geaendert.Count -gt 0) {
        foreach ($z in $geaendert) { Write-Host "   $z" }
        Abbruch ("Es gibt noch nicht committete Änderungen (siehe oben). Live geht nur, was vorher " +
                 "in der Testumgebung war: erst .\ablauf test")
    }
    Git-Aufruf fetch -q origin
    $lokal = Git-Text rev-parse $b
    $github = Git-Text rev-parse --verify --quiet "origin/$b"
    if (-not $github) { Abbruch "Der Branch '$b' ist noch nicht auf GitHub. Erst: .\ablauf test" }
    if ($lokal -ne $github) {
        Abbruch "Dein Branch und der Stand auf GitHub unterscheiden sich. Erst: .\ablauf test"
    }
    if (-not (Ist-Enthalten $b "origin/test")) {
        Abbruch "Dieser Stand war noch nicht in der Testumgebung. Erst: .\ablauf test"
    }
    $neu = @(Git-Zeilen log --oneline "origin/main..$b")
    if ($neu.Count -eq 0) {
        Abbruch "Alles aus '$b' ist schon in main - es gibt nichts Neues für die Live-App."
    }
    Melde "Das geht live ($AdresseLive)"
    foreach ($z in $neu) { Write-Host "   $z" }
    $ok = "$(Read-Host "Wirklich live ausrollen? Zum Bestätigen 'live' eintippen")".Trim().ToLower()
    if ($ok -ne "live") { Abbruch "Nicht bestätigt - es wurde nichts geändert." }
    PR-Mergen $b $b "main"
    Ausrollen "live"
    Doku-Schreiben "live" $b $neu
    Melde "Lokal zurück auf main"
    Git-Aufruf checkout -q main
    Git-Aufruf pull --ff-only origin main
    Fertig ("Fertig: '$b' ist live. Nächstes Thema: .\ablauf neu <name>  " +
            "(ab und zu: .\ablauf abgleich, damit test den Live-Stand enthält)")
}

function Befehl-Abgleich {
    Voraussetzungen -MitGitHub
    Git-Aufruf fetch -q origin
    $neu = @(Git-Zeilen log --oneline --no-merges "origin/test..origin/main")
    if ($neu.Count -eq 0) {
        Fertig "test enthält schon alles aus main - nichts zu tun."
        return
    }
    Melde "Aus main kommt nach test"
    foreach ($z in $neu) { Write-Host "   $z" }
    PR-Mergen "main" "origin/main" "test"
    Ausrollen "test"
    Fertig "Fertig: Die Testumgebung enthält jetzt den Stand von main."
}

function Befehl-Stand {
    Voraussetzungen
    & git fetch -q origin 2>$null
    $b = Aktueller-Branch
    Melde "Branch: $b"
    $geaendert = @(Geaenderte-Dateien)
    $neu = @(Neue-Dateien)
    if ($geaendert.Count -gt 0) {
        Write-Host "   Nicht committete Änderungen:"
        foreach ($z in $geaendert) { Write-Host "     $z" }
    } else {
        Write-Host "   Keine nicht committeten Änderungen."
    }
    if ($neu.Count -gt 0) { Hinweis "$($neu.Count) neue Datei(en), die nicht in Git sind." }
    Melde "Nächster Schritt"
    if ($Geschuetzt -contains $b -or $b -eq "HEAD") {
        Write-Host "   Neues Thema beginnen: .\ablauf neu <name>"
    } else {
        $eigene = @(Git-Zeilen log --oneline "origin/main..$b")
        $inTest = ($eigene.Count -gt 0) -and (Ist-Enthalten $b "origin/test")
        if (-not (Git-Text rev-parse --verify --quiet "origin/$b")) {
            $github = "noch nicht hochgeladen"
        } elseif ((Git-Text rev-parse $b) -eq (Git-Text rev-parse "origin/$b")) {
            $github = "aktuell"
        } else {
            $github = "nicht aktuell"
        }
        if ($eigene.Count -eq 0 -and $geaendert.Count -eq 0) {
            Write-Host "   Noch nichts geändert (der Branch steht auf dem Stand von main)."
            Write-Host "   Lokal entwickeln und ausprobieren, dann: .\ablauf test"
        } elseif ($geaendert.Count -gt 0 -or -not $inTest) {
            Write-Host "   Lokal fertig ausprobieren, dann: .\ablauf test"
        } else {
            Write-Host "   Auf $AdresseTest abnehmen lassen, dann: .\ablauf live"
        }
        Write-Host ""
        Write-Host "   Eigene Commits: $($eigene.Count)   Auf GitHub: $github"
        if ($inTest) { Write-Host "   In der Testumgebung: ja" } else { Write-Host "   In der Testumgebung: nein" }
    }
    # Commits aus main, die test noch fehlen (Merge-Commits zählen nicht – deren
    # Inhalt kam schon über den eigenen Branch nach test)
    $fehlt = @(Git-Zeilen log --oneline --no-merges "origin/test..origin/main")
    if ($fehlt.Count -gt 0) {
        Hinweis "main hat $($fehlt.Count) Commit(s), die noch nicht in test sind: .\ablauf abgleich"
    }
}

function Befehl-Pruefen {
    Voraussetzungen
    Tests-Laufen
    Fertig "Alles grün. Weiter mit: .\ablauf test"
}

function Befehl-Erstmalig {
    # Ordner einmalig mit dem (leeren) GitHub-Repo verbinden: main + test
    if (-not (Get-Command git -ErrorAction SilentlyContinue)) { Abbruch "git wurde nicht gefunden." }
    $wurzel = Split-Path $PSScriptRoot -Parent
    Set-Location $wurzel
    if (Test-Path (Join-Path $wurzel ".git")) {
        Abbruch "Hier gibt es schon ein Git-Repository - erstmalig ist nicht mehr nötig. Weiter mit: .\ablauf neu <name>"
    }
    if (-not (Get-Command gh -ErrorAction SilentlyContinue)) {
        Abbruch "Die GitHub CLI fehlt. Einmalig: winget install GitHub.cli - danach PowerShell neu öffnen und: gh auth login"
    }
    & gh auth status *> $null
    if ($LASTEXITCODE -ne 0) { Abbruch "Die GitHub CLI ist nicht angemeldet. Einmalig: gh auth login" }
    & gh repo view $Repo --json name *> $null
    if ($LASTEXITCODE -ne 0) {
        Abbruch ("Das Repository $Repo gibt es auf GitHub noch nicht (oder du hast keinen Zugriff). " +
                 "Bitte auf github.com in der Organisation actago LEER anlegen (ohne README, ohne .gitignore).")
    }
    $vorhanden = "$(& gh api "repos/$Repo/branches" --jq 'length' 2>$null)".Trim()
    if ($vorhanden -and $vorhanden -ne "0") {
        Abbruch "Das Repository $Repo ist nicht leer. erstmalig ist nur für ein leeres Repository gedacht."
    }
    Melde "Lokales Repository anlegen"
    Git-Aufruf init -q -b main
    Git-Aufruf add -A
    # Skripte für den Linux-Server ausführbar markieren (Windows kennt das Recht nicht)
    Git-Aufruf update-index --chmod=+x deploy.sh install-linux.sh backup.sh server-infisical.sh deploy/mit-infisical.sh
    Melde "Diese Dateien kommen in den ersten Stand"
    foreach ($z in (Git-Zeilen diff --cached --name-only)) { Write-Host "   $z" }
    Hinweis "infisical-zugang, .env-Dateien, Zertifikate, .venv und .idea sind über .gitignore ausgeschlossen."
    $ok = "$(Read-Host 'Ersten Stand so committen und hochladen? (j/n)')".Trim().ToLower()
    if ($ok -ne "j" -and $ok -ne "ja") {
        Abbruch "Nicht bestätigt - lokal ist ein Git-Ordner angelegt, aber nichts committet und nichts hochgeladen."
    }
    $tmp = Temp-Datei "Erster Stand: Gerüst mit Zoho-Login, Server-Betrieb (Live/Test) und Ablauf"
    try { Git-Aufruf commit -q -F $tmp } finally { Remove-Item $tmp -ErrorAction SilentlyContinue }
    Git-Aufruf remote add origin "https://github.com/$Repo.git"
    Melde "Hochladen: main und test"
    Git-Aufruf push -u origin main
    Git-Aufruf push origin main:test
    Doku-Schreiben "lokal" "main" @()
    Fertig ("Fertig: $Repo hat jetzt main und test. Als Nächstes den Server einrichten " +
            "(README, Abschnitt Server einrichten), danach: .\ablauf neu <name>")
}

function Befehl-Doku {
    $b = ""
    try { $b = Aktueller-Branch } catch { }
    Doku-Schreiben "lokal" $b @()
    Fertig "Fertig. Den Ordner C:\Projekte\DocutagoWeb-Doku in Obsidian als Vault öffnen (einmalig)."
}

function Befehl-Hilfe {
    Write-Host ""
    Write-Host "Docutago Web - Arbeitsablauf" -ForegroundColor Cyan
    Write-Host ""
    Write-Host "  .\ablauf erstmalig    nur einmal: Ordner mit GitHub verbinden (main + test)"
    Write-Host "  .\ablauf neu <name>   neuen Branch vom aktuellen main anlegen"
    Write-Host "  .\ablauf pruefen      Tests und Code-Prüfung lokal"
    Write-Host "  .\ablauf test         Tests, committen, pushen, PR nach test mergen, Testumgebung ausrollen"
    Write-Host "  .\ablauf live         nach der Abnahme: PR nach main mergen, Live-App ausrollen"
    Write-Host "  .\ablauf abgleich     main in test übernehmen und Testumgebung ausrollen"
    Write-Host "  .\ablauf stand        wo stehe ich gerade?"
    Write-Host "  .\ablauf doku         Entwicklungsdoku in Obsidian auffrischen"
    Write-Host ""
    Write-Host "  Einmalig: winget install GitHub.cli  und danach  gh auth login"
    Write-Host ""
}


# ---------------------------------------------------------------------------
# Start
# ---------------------------------------------------------------------------

$alteKodierung = [Console]::OutputEncoding
$code = 0
try {
    # git liefert Dateinamen in UTF-8 (Umlaute)
    [Console]::OutputEncoding = New-Object Text.UTF8Encoding $false
    switch ($Befehl.ToLower()) {
        "erstmalig" { Befehl-Erstmalig }
        "pruefen"  { Befehl-Pruefen }
        "neu"      { Befehl-Neu $Name }
        "test"     { Befehl-Test }
        "live"     { Befehl-Live }
        "abgleich" { Befehl-Abgleich }
        "stand"    { Befehl-Stand }
        "doku"     { Befehl-Doku }
        "hilfe"    { Befehl-Hilfe }
        default {
            Befehl-Hilfe
            Abbruch "Unbekannter Befehl '$Befehl'."
        }
    }
} catch {
    $meldung = "$($_.Exception.Message)"
    Write-Host ""
    if ($meldung.StartsWith("ABLAUF-ABBRUCH: ")) {
        Write-Host ("ABBRUCH: " + $meldung.Substring(16)) -ForegroundColor Red
    } else {
        Write-Host "FEHLER: $meldung" -ForegroundColor Red
    }
    $code = 1
} finally {
    try { [Console]::OutputEncoding = $alteKodierung } catch { }
}
exit $code
