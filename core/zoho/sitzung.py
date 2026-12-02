"""Zoho-Tokens für den Ladecode aus der .exe, ohne Fenster und ohne Keyring.

Der Ladecode der .exe (``ZohoCRM`` und die Qualitago-Leser) erwartet ein „Parent“-Objekt
mit ``get_zoho_grant``, ``get_zoho_refresh``, ``save_tokens`` und ``_apicall`` – in der
.exe ist das das Hauptfenster, im Nachtlauf ``ZohoTokenSession``
(``services/qm/headless_load.py``). Hier gibt es dafür zwei Teile:

* ``ZohoSitzung``       – das Parent-Objekt. Holt jedes Token über den Port ``TokenStore``
                          und erneuert darüber; kennt selbst weder Refresh-Token noch Client.
* ``ZohoTokenSpeicher`` – ein ``TokenStore`` für Zoho im Arbeitsspeicher, angepasst aus
                          ``ZohoTokenSession`` der .exe: erneuert nach 3000 s wie das
                          Hauptfenster, nur ein Thread erneuert gleichzeitig. Die Web-App
                          legt den Refresh-Token später verschlüsselt in der Datenbank ab
                          (Phase 3) und nutzt dann einen eigenen TokenStore.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable

from core.ports import DIENST_ZOHO, TokenFehlt, TokenStore
from core.zoho.auth import ZOHO_ACCOUNTS_URL, ZohoTokenRefreshError, request_refreshed_tokens

LOGGER = logging.getLogger(__name__)


class ZohoSitzung:
    """Ersatz für das Hauptfenster der .exe gegenüber dem Zoho-Ladecode."""

    def __init__(self, tokens: TokenStore):
        self._tokens = tokens

    def get_zoho_grant(self) -> str:
        return self._tokens.access_token(DIENST_ZOHO)

    def refresh_zoho_tokens(self) -> str:
        return self._tokens.erneuern(DIENST_ZOHO)

    def get_zoho_refresh(self) -> str:
        # Der Refresh-Token verlässt den TokenStore nie; erneuert wird über refresh_zoho_tokens.
        return ""

    def save_tokens(self, data: dict) -> None:
        # Tokens verwaltet der TokenStore; Aufrufe aus altem Code werden ignoriert.
        return None

    def _apicall(self, func, *args, **kwargs):
        self.get_zoho_grant()
        return func(*args, **kwargs)


class ZohoTokenSpeicher:
    """TokenStore nur für Zoho: hält Refresh- und Access-Token im Arbeitsspeicher."""

    # Zoho-Access-Tokens gelten 3600 s; wie im Hauptfenster der .exe nach 3000 s erneuern.
    REFRESH_AFTER_SECONDS = 3000

    def __init__(
        self,
        refresh_token: str,
        *,
        client_id: str,
        client_secret: str,
        accounts_url: str = ZOHO_ACCOUNTS_URL,
        access_token: str = "",
        obtained_at: float = 0.0,
        clock: Callable[[], float] = time.time,
        refresher: Callable[..., dict] = request_refreshed_tokens,
    ) -> None:
        if not str(refresh_token or "").strip():
            raise ValueError("Zoho-Refresh-Token fehlt")
        self._refresh_token = refresh_token
        self._client_id = client_id
        self._client_secret = client_secret
        self._accounts_url = accounts_url
        self._access_token = access_token or ""
        self._obtained_at = float(obtained_at or 0.0)
        self._clock = clock
        self._refresher = refresher
        self._lock = threading.Lock()
        self.refresh_count = 0

    def _is_fresh(self) -> bool:
        return bool(self._access_token) and (self._clock() - self._obtained_at) < self.REFRESH_AFTER_SECONDS

    def _pruefe_dienst(self, dienst: str) -> None:
        if dienst != DIENST_ZOHO:
            raise TokenFehlt(dienst)

    def _erneuern(self) -> str:
        try:
            tokens = self._refresher(
                self._refresh_token,
                client_id=self._client_id,
                client_secret=self._client_secret,
                accounts_url=self._accounts_url,
            )
        except ZohoTokenRefreshError as exc:
            LOGGER.warning("Zoho-Token konnte nicht erneuert werden: %s", exc)
            raise TokenFehlt(DIENST_ZOHO) from exc
        self._access_token = str(tokens["access_token"])
        if tokens.get("refresh_token"):
            self._refresh_token = str(tokens["refresh_token"])
        self._obtained_at = self._clock()
        self.refresh_count += 1
        LOGGER.info("Zoho-Access-Token erneuert")
        return self._access_token

    def access_token(self, dienst: str) -> str:
        self._pruefe_dienst(dienst)
        # Mehrere Lese-Threads fragen gleichzeitig; nur einer erneuert.
        with self._lock:
            if not self._is_fresh():
                self._erneuern()
            return self._access_token

    def erneuern(self, dienst: str) -> str:
        self._pruefe_dienst(dienst)
        with self._lock:
            return self._erneuern()
