"""Beraternamen und Zoho-Rollen für die Qualitago-Anzeige (nur lesend).

Aus dem Controller ausgelagert, damit Docutago und der nächtliche Serverlauf
dieselbe Logik verwenden.
"""

from __future__ import annotations

import logging

LOGGER = logging.getLogger(__name__)


def advisor_key(last_name: str) -> str:
    """Schlüssel wie in der Anzeige: Nachname klein, nur Buchstaben und Ziffern."""
    return "".join(character for character in str(last_name or "").casefold() if character.isalnum())


def build_advisor_directory(users) -> tuple[dict[str, str], dict[str, str]]:
    """Vornamen und Rollen je Berater aus der Zoho-Benutzerliste."""
    advisor_names: dict[str, str] = {}
    advisor_roles: dict[str, str] = {}
    for user in users or ():
        first_name = str(user.get("first_name") or user.get("First_Name") or "").strip()
        last_name = str(user.get("last_name") or user.get("Last_Name") or "").strip()
        full_name = str(
            user.get("full_name") or user.get("Full_Name") or user.get("name") or ""
        ).strip()
        if (not first_name or not last_name) and full_name:
            parts = [part for part in full_name.replace(",", " ").split() if part]
            if len(parts) >= 2:
                first_name = first_name or parts[0]
                last_name = last_name or parts[-1]
        role = user.get("role") or {}
        role_name = str(role.get("name") if isinstance(role, dict) else role or "").strip()
        if last_name:
            key = advisor_key(last_name)
            if first_name:
                advisor_names[key] = f"{first_name} {last_name}"
            if role_name:
                advisor_roles[key] = role_name
    return advisor_names, advisor_roles


def load_advisor_directory(crm, parent) -> tuple[dict[str, str], dict[str, str]]:
    """Liest die aktiven Zoho-Benutzer; ausgeschiedene Berater fehlen daher."""
    users = crm.list_crm_users(parent)
    advisor_names, advisor_roles = build_advisor_directory(users)
    LOGGER.info(
        "Zoho-Benutzerverzeichnis: %s aktive Benutzer, Rollen: %s",
        len(users),
        ", ".join(sorted(set(advisor_roles.values()), key=str.casefold)) or "-",
    )
    return advisor_names, advisor_roles
