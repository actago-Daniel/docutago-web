"""Fehlerklassen ohne Qt-Abhängigkeit.

Übernommen aus der .exe (``util/errors.py``, Docutago 6.6.8), unverändert.
Die Web-Schicht zeigt ``user_message`` als Meldung an, statt wie die .exe ein
QMessageBox-Fenster zu öffnen.
"""

from __future__ import annotations


class UserFacingError(RuntimeError):
    def __init__(self, message: str, *, title: str | None = None):
        super().__init__(message)
        self.user_message = message
        self.user_title = title
