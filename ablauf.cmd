@echo off
rem =====================================================================
rem  Docutago Web - Arbeitsablauf: eigener Branch -> Test -> Live
rem
rem      ablauf erstmalig   ablauf neu NAME   ablauf pruefen
rem      ablauf test        ablauf live       ablauf abgleich
rem      ablauf stand       ablauf doku       ablauf hilfe
rem
rem  Startet werkzeuge\ablauf.ps1 - auch wenn PowerShell-Skripte auf dem
rem  Rechner sonst gesperrt sind. Beschreibung siehe dort und README.
rem =====================================================================
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0werkzeuge\ablauf.ps1" %*
exit /b %ERRORLEVEL%
