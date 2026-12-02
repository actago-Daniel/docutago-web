from __future__ import annotations

import getpass


# Qualitago wird über die E-Mail-Adresse des angemeldeten Zoho-Benutzers
# freigeschaltet, unabhängig vom Windows-Konto.
QUALITAGO_ALLOWED_EMAILS = frozenset({
    "spinnler@actago.de",
    "guennewig@actago.de",
    "wiesmann@actago.de",
    "mulaj@actago.de",  # Entwicklung
})


# Prüfpunkte abhaken (Feedback A3) dürfen nur die QM-Verantwortlichen.
ACKNOWLEDGEMENT_ALLOWED_EMAILS = frozenset({
    "mulaj@actago.de",
    "wiesmann@actago.de",
    "spinnler@actago.de",
})


def can_acknowledge(email: str | None) -> bool:
    """Gibt zurück, ob die Zoho-E-Mail Prüfpunkte abhaken bzw. Haken entfernen darf."""
    return str(email or "").strip().casefold() in ACKNOWLEDGEMENT_ALLOWED_EMAILS


def has_qualitago_access(email: str | None) -> bool:
    """Gibt zurück, ob die Zoho-E-Mail für Qualitago freigeschaltet ist."""
    return str(email or "").strip().casefold() in QUALITAGO_ALLOWED_EMAILS


def current_windows_user() -> str:
    """Bestehende lokale Berechtigung der separaten QM-DRACOON-Ansicht."""
    raw_user = str(getpass.getuser() or "").strip()
    return raw_user.rsplit("\\", 1)[-1].split("@", 1)[0].casefold()


def has_local_qualitago_access() -> bool:
    """Kompatibilität für die separate QM-DRACOON-Ansicht."""
    return current_windows_user() == "l.edhofer57"
