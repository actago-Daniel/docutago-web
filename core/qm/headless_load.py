"""Qualitago-Tagesstand ohne Docutago-Fenster laden (nächtlicher Lauf).

Docutago Web: aus der .exe übernommen (services/qm/headless_load.py, 6.6.8). Geändert
(siehe core/HERKUNFT.md): kein fest eingebauter Zoho-Client als Standard –
``ZohoTokenSession`` braucht Client-ID und Secret ausdrücklich (aus Infisical);
``load_published_snapshot`` nimmt wahlweise einen fertigen DRACOON-Client
(``dracoon_client``, z. B. ``DracoonSitzungsClient``) statt eines Tokens; ohne beides
läuft es ohne DRACOON (my.actago-Regeln „nicht geprüft“).

Der Ladecode erwartet ein „Parent“-Objekt mit Zoho-Token (bisher das
Hauptfenster). ``ZohoTokenSession`` übernimmt diese Rolle ohne Qt und erneuert
das Access-Token selbst über den Refresh-Token.
"""

from __future__ import annotations

import logging
import socket
import threading
import time
from datetime import date, datetime
from typing import Callable

from core.qm.advisor_directory import load_advisor_directory
from core.qm.projects_reader import ZohoProjectsReader
from core.qm.published_snapshot import PublishedSnapshot
from core.qm.zoho_reader import QualitagoZohoReader
from core.dracoon.client import DracoonClient
from core.zoho.auth import (
    ZOHO_ACCOUNTS_URL,
    request_refreshed_tokens,
)
from core.zoho.client import ZohoCRM

LOGGER = logging.getLogger(__name__)

MYACTAGO_BASE_URL = "https://my.actago.de"


class EmptyPortfolioError(RuntimeError):
    """Zoho hat keine Verkaufsprojekte geliefert; so ein Stand wird nicht veröffentlicht."""


class ZohoTokenSession:
    """Ersatz für das Hauptfenster: liefert ein gültiges Zoho-Access-Token.

    Dieselben Methoden wie ``MainWindow`` (``get_zoho_grant``, ``get_zoho_refresh``,
    ``_apicall``, ``save_tokens``), damit der vorhandene Ladecode unverändert bleibt.
    Neue Tokens werden nur im Speicher gehalten, nichts wird in den Keyring geschrieben.
    """

    # Zoho-Access-Tokens gelten 3600 s; wie im Hauptfenster nach 3000 s erneuern.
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
        return bool(self._access_token) and (
            self._clock() - self._obtained_at
        ) < self.REFRESH_AFTER_SECONDS

    def refresh_zoho_tokens(self) -> str:
        tokens = self._refresher(
            self._refresh_token,
            client_id=self._client_id,
            client_secret=self._client_secret,
            accounts_url=self._accounts_url,
        )
        self.save_tokens(tokens)
        self.refresh_count += 1
        LOGGER.info("Zoho-Access-Token erneuert")
        return self._access_token

    def get_zoho_grant(self) -> str:
        # Mehrere Lese-Threads fragen gleichzeitig; nur einer erneuert.
        with self._lock:
            if not self._is_fresh():
                self.refresh_zoho_tokens()
            return self._access_token

    def get_zoho_refresh(self) -> str:
        return self._refresh_token

    def save_tokens(self, data: dict) -> None:
        self._access_token = str(data["access_token"])
        if data.get("refresh_token"):
            self._refresh_token = str(data["refresh_token"])
        self._obtained_at = self._clock()

    def _apicall(self, func, *args, **kwargs):
        self.get_zoho_grant()
        return func(*args, **kwargs)


def load_published_snapshot(
    session: ZohoTokenSession,
    dracoon_token: str = "",
    *,
    dracoon_client: DracoonClient | None = None,
    business_date: date | None = None,
    progress_cb=None,
    status_cb=None,
    cancel_flag=None,
    created_by: str | None = None,
    now: Callable[[], datetime] | None = None,
) -> PublishedSnapshot:
    """Lädt den kompletten Tagesstand wie „Tagesdaten neu laden“ in Docutago."""
    business_date = business_date or date.today()
    status = status_cb or (lambda _text: None)
    clock = now or (lambda: datetime.now().astimezone())

    crm = ZohoCRM(session.get_zoho_grant)
    projects_reader = ZohoProjectsReader(session.get_zoho_grant)
    if dracoon_client is not None:
        dracoon = dracoon_client
    elif dracoon_token:
        dracoon = DracoonClient(MYACTAGO_BASE_URL, dracoon_token)
    else:
        # Docutago Web: ohne DRACOON-Anmeldung kein leerer Client – der Leser meldet
        # die my.actago-Regeln dann als „Keine DRACOON-Anmeldung; … nicht geprüft“.
        dracoon = None
    reader = QualitagoZohoReader(crm, session, projects_reader, dracoon_client=dracoon)
    snapshot = reader.load_active_contract_portfolio(
        today=business_date,
        progress_cb=progress_cb,
        status_cb=status_cb,
        cancel_flag=cancel_flag,
    )
    if snapshot.cancelled:
        raise RuntimeError("Laden wurde abgebrochen")
    if snapshot.source_deal_count <= 0:
        raise EmptyPortfolioError(
            "Keine DSB-/ISB-Verkaufsprojekte aus Zoho CRM erhalten; Tagesstand wird nicht veröffentlicht"
        )

    advisor_names: dict[str, str] = {}
    advisor_roles: dict[str, str] = {}
    try:
        status("Beraternamen werden aus Zoho CRM ergänzt ...")
        advisor_names, advisor_roles = load_advisor_directory(crm, session)
    except Exception as exc:  # noqa: BLE001 - wie in Docutago: Stand bleibt nutzbar
        LOGGER.warning("Zoho-Benutzerverzeichnis konnte nicht gelesen werden: %s", exc)

    return PublishedSnapshot(
        snapshot=snapshot,
        business_date=business_date,
        created_at=clock(),
        created_by=created_by if created_by is not None else socket.gethostname(),
        advisor_names=advisor_names,
        advisor_roles=advisor_roles,
    )
