"""Zoho-OAuth für den Web-Login (P1-07b, Plan Kapitel 4.1).

Ablauf: /auth/zoho/login → Zoho → /auth/zoho/callback mit `code` und `state`
→ Code gegen Access-Token tauschen → Profil und CRM-Benutzer lesen → Sitzung.

Seit Phase 3 mit ``access_type=offline``: Zoho gibt einen Refresh-Token heraus,
den die Web-App verschlüsselt speichert (web/app/tokenspeicher.py). Zoho liefert
ihn nur, wenn die Person zustimmt – beim ersten Mal von selbst, danach nur mit
``prompt=consent`` (``zustimmung=True``), z. B. wenn sich die Berechtigungen ändern.
"""

from __future__ import annotations

import secrets
import time
from dataclasses import dataclass
from urllib.parse import urlencode, urlparse

import requests

from .settings import Settings


class ZohoLoginError(RuntimeError):
    """Anmeldung über Zoho ist fehlgeschlagen. Der Text ist für den Nutzer gedacht."""


@dataclass(frozen=True)
class ZohoUser:
    email: str
    name: str
    zuid: str
    crm_user_id: str


# ---------------------------------------------------------------- state (CSRF-Schutz)

def new_state() -> dict:
    """Zufallswert für den Parameter `state`, mit Zeitstempel für die Sitzung."""
    return {"value": secrets.token_urlsafe(32), "created": int(time.time())}


def state_is_valid(stored: dict | None, received: str | None, max_age_s: int) -> bool:
    if not stored or not received:
        return False
    if int(time.time()) - int(stored.get("created", 0)) > max_age_s:
        return False
    return secrets.compare_digest(str(stored.get("value", "")), str(received))


# ---------------------------------------------------------------- Zoho-Aufrufe

def authorize_url(cfg: Settings, state: str, *, zustimmung: bool = False) -> str:
    params = {
        "response_type": "code",
        "client_id": cfg.zoho_client_id,
        "scope": cfg.zoho_scopes,
        "redirect_uri": cfg.zoho_redirect_uri,
        "access_type": "offline",  # mit Refresh-Token, siehe Modultext
        "state": state,
    }
    if zustimmung:
        params["prompt"] = "consent"
    return f"{cfg.zoho_accounts_url.rstrip('/')}/oauth/v2/auth?{urlencode(params)}"


def revoke(cfg: Settings, refresh_token: str, http=None) -> None:
    """Gibt einen Refresh-Token an Zoho zurück (nach Ersatz oder beim Trennen)."""
    http = http or requests
    response = http.post(
        f"{cfg.zoho_accounts_url.rstrip('/')}/oauth/v2/token/revoke",
        params={"token": refresh_token},
        timeout=cfg.http_timeout_s,
    )
    if response.status_code != 200:
        raise ZohoLoginError(f"Zoho hat den Widerruf abgelehnt (HTTP {response.status_code}).")


def check_accounts_server(cfg: Settings, accounts_server: str | None) -> None:
    """Zoho meldet im Callback, aus welchem Rechenzentrum der Code stammt.

    Docutago arbeitet nur mit dem EU-Rechenzentrum. Kommt der Code von woanders,
    wird er nicht eingelöst (der Tausch ginge sonst an den falschen Server).
    """
    if not accounts_server:
        return
    expected = urlparse(cfg.zoho_accounts_url).netloc.lower()
    if urlparse(accounts_server).netloc.lower() != expected:
        raise ZohoLoginError("Die Anmeldung kam aus einem anderen Zoho-Rechenzentrum als erwartet.")


def exchange_code(cfg: Settings, code: str, http=None) -> dict:
    """Tauscht den Code gegen ein Access-Token. Gibt die Antwort von Zoho zurück."""
    http = http or requests
    try:
        response = http.post(
            f"{cfg.zoho_accounts_url.rstrip('/')}/oauth/v2/token",
            data={
                "grant_type": "authorization_code",
                "client_id": cfg.zoho_client_id,
                "client_secret": cfg.zoho_client_secret.get_secret_value(),
                "redirect_uri": cfg.zoho_redirect_uri,
                "code": code,
            },
            timeout=cfg.http_timeout_s,
        )
    except requests.RequestException as exc:
        raise ZohoLoginError("Zoho ist gerade nicht erreichbar. Bitte später erneut versuchen.") from exc
    try:
        tokens = response.json()
    except ValueError:
        tokens = {}
    # Zoho antwortet bei falschem Code oder Client auch mit 200 und {"error": ...}
    if response.status_code != 200 or not tokens.get("access_token"):
        fehler = tokens.get("error") or f"HTTP {response.status_code}"
        raise ZohoLoginError(f"Zoho hat die Anmeldung nicht bestätigt ({fehler}).")
    return tokens


def _api_domain(tokens: dict) -> str:
    domain = str(tokens.get("api_domain") or "https://www.zohoapis.eu").rstrip("/")
    parsed = urlparse(domain)
    if parsed.scheme != "https" or not parsed.netloc.endswith(".zohoapis.eu"):
        raise ZohoLoginError("Zoho hat eine unerwartete API-Adresse gemeldet.")
    return domain


def fetch_user(cfg: Settings, tokens: dict, http=None) -> ZohoUser:
    """Liest Profil (AaaServer) und den aktiven CRM-Benutzer und prüft, ob beide passen."""
    http = http or requests
    headers = {"Authorization": f"Zoho-oauthtoken {tokens['access_token']}"}
    try:
        profile_resp = http.get(
            f"{cfg.zoho_accounts_url.rstrip('/')}/oauth/user/info",
            headers=headers,
            timeout=cfg.http_timeout_s,
        )
        crm_resp = http.get(
            f"{_api_domain(tokens)}/crm/v7/users",
            params={"type": "CurrentUser"},
            headers=headers,
            timeout=cfg.http_timeout_s,
        )
    except requests.RequestException as exc:
        raise ZohoLoginError("Zoho ist gerade nicht erreichbar. Bitte später erneut versuchen.") from exc

    if profile_resp.status_code != 200:
        raise ZohoLoginError(f"Zoho-Profil konnte nicht gelesen werden (HTTP {profile_resp.status_code}).")
    if crm_resp.status_code != 200:
        raise ZohoLoginError(
            f"Dein Zoho-CRM-Benutzer konnte nicht gelesen werden (HTTP {crm_resp.status_code})."
        )

    profile = profile_resp.json()
    crm_users = (crm_resp.json() or {}).get("users") or []
    if not crm_users:
        raise ZohoLoginError("Zu deinem Zoho-Konto gibt es keinen CRM-Benutzer.")
    crm_user = crm_users[0]

    email = str(profile.get("Email") or "").strip().lower()
    crm_email = str(crm_user.get("email") or "").strip().lower()
    if not email or email != crm_email:
        raise ZohoLoginError("Zoho-Konto und CRM-Benutzer passen nicht zusammen.")
    if str(crm_user.get("status") or "").lower() != "active":
        raise ZohoLoginError("Dein CRM-Benutzer ist nicht aktiv.")
    if not email.endswith("@" + cfg.allowed_domain.lower()):
        raise ZohoLoginError(f"Nur Adressen @{cfg.allowed_domain} sind erlaubt.")

    name = str(crm_user.get("full_name") or profile.get("Display_Name") or email.split("@")[0])
    return ZohoUser(
        email=email,
        name=name,
        zuid=str(profile.get("ZUID") or ""),
        crm_user_id=str(crm_user.get("id") or ""),
    )
