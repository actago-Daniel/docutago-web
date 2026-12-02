"""Zoho-OAuth ohne Qt: Token erneuern.

Übernommen aus der .exe (``util/zoho_auth.py``, Docutago 6.6.8) mit zwei Änderungen:

* Kein fest eingebauter OAuth-Client. In der .exe stehen Client-ID und Secret im Code
  (``DOCUTAGO_CLIENT_ID`` / ``DOCUTAGO_CLIENT_SECRET``); die Web-App bekommt ihre Werte
  ausschließlich aus Infisical und gibt sie ausdrücklich mit.
* ``refresh_parent_tokens`` erneuert nur über das Parent-Objekt selbst
  (``refresh_zoho_tokens``). Den Rückfall auf den eingebauten Client der .exe gibt es
  hier nicht – ohne eigene Erneuerung wird nur gewarnt.
"""

from __future__ import annotations

import logging

import requests

LOGGER = logging.getLogger(__name__)

ZOHO_ACCOUNTS_URL = "https://accounts.zoho.eu"
TOKEN_TIMEOUT_SECONDS = 30


class ZohoTokenRefreshError(RuntimeError):
    """Zoho hat kein neues Access-Token ausgegeben."""


def request_refreshed_tokens(
    refresh_token: str,
    *,
    client_id: str,
    client_secret: str,
    accounts_url: str = ZOHO_ACCOUNTS_URL,
    session=None,
) -> dict:
    """Tauscht den Refresh-Token gegen ein neues Access-Token."""
    if not str(refresh_token or "").strip():
        raise ZohoTokenRefreshError("Kein Zoho-Refresh-Token vorhanden")
    if not str(client_id or "").strip() or not str(client_secret or "").strip():
        raise ZohoTokenRefreshError("Zoho-Client-ID oder -Secret fehlt (Infisical)")
    http = session or requests
    response = http.post(
        f"{accounts_url.rstrip('/')}/oauth/v2/token",
        params={
            "refresh_token": refresh_token,
            "client_id": client_id,
            "client_secret": client_secret,
            "grant_type": "refresh_token",
        },
        timeout=TOKEN_TIMEOUT_SECONDS,
    )
    if response.status_code != 200:
        raise ZohoTokenRefreshError(
            f"Zoho-Token konnte nicht erneuert werden: {response.status_code} {response.text[:200]}"
        )
    tokens = response.json()
    if not tokens.get("access_token"):
        # Zoho antwortet bei falschem Client oder Token auch mit 200 und {"error": ...}
        raise ZohoTokenRefreshError(
            f"Zoho-Token konnte nicht erneuert werden: {tokens.get('error') or 'keine Antwort'}"
        )
    return tokens


def refresh_parent_tokens(parent, refresh_token: str) -> None:
    """Wie ``zoho_refresh`` in der .exe: Fehler nur melden, nicht abbrechen.

    ``ZohoCRM`` ruft das nach einem 401 auf. Im Web erneuert immer das Parent-Objekt
    (``ZohoSitzung``) selbst über den TokenStore; ``refresh_token`` wird nicht gebraucht.
    """
    own_refresh = getattr(parent, "refresh_zoho_tokens", None)
    if not callable(own_refresh):
        LOGGER.warning("Zoho-Token kann nicht erneuert werden: Parent ohne refresh_zoho_tokens")
        return
    try:
        own_refresh()
    except Exception as exc:  # noqa: BLE001 - wie in der .exe: nur melden
        LOGGER.warning("%s", exc)
