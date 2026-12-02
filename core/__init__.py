"""Docutago-Kern: Fachlogik ohne Oberfläche (Plan Kapitel 5).

Hier liegt die Fachlogik, die aus der Docutago-.exe (Repo actago/docutago) in die
Web-App übernommen wird. Die .exe selbst bleibt unverändert; die Dateien werden
kopiert und nur so weit angepasst, wie es ohne Qt und Windows nötig ist. Woher
jede Datei stammt, steht in ``core/HERKUNFT.md``.

Regeln für alles unter ``core/`` (Plan 5.4), geprüft von ``core/tests/test_grenzen.py``:

* keine Oberfläche und kein Windows: kein PySide6/PyQt, kein win32com/pythoncom,
  kein keyring/winreg, kein webbrowser;
* keine Abhängigkeit von der Web-Schicht: ``core`` importiert nie ``web``;
* kein globaler Zustand mit Nutzerbezug: Clients werden je Auftrag mit dem Token
  des Nutzers gebaut, Tokens kommen über den Port ``TokenStore``;
* Fortschritt, Abbruch, Dateien, Einstellungen und „heute“ nur über die Ports in
  ``core/ports.py``;
* jeder externe Aufruf mit Zeitlimit, Zeitzone immer ausdrücklich Europe/Berlin;
* keine Tokens und keine Dokumentinhalte im Log.
"""
