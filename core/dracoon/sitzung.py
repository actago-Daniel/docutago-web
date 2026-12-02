"""DRACOON-Client mit Token aus dem TokenStore (statt fest übergebenem Token).

In der .exe bekommt ``DracoonClient`` beim Anlegen ein fertiges Access-Token
(Parameter ``token_getter``, trotz des Namens ein Text) und nutzt es für jede Anfrage.
Im Web laufen Aufträge im Worker und können länger dauern; deshalb holt
``DracoonSitzungsClient`` das Token bei jeder Anfrage neu aus dem ``TokenStore`` –
der erneuert es rechtzeitig. Alles andere (Pfade, Wiederholungen, Hochladen) ist
der unveränderte Client aus der .exe.
"""

from __future__ import annotations

from core.dracoon.client import DracoonClient
from core.ports import DIENST_DRACOON, TokenStore

# Adresse wie in der .exe (util/dracoon_login.py DEFAULT_BASE, services/qm/headless_load.py)
DRACOON_BASIS_URL = "https://my.actago.de"


class DracoonSitzungsClient(DracoonClient):
    """``DracoonClient`` der .exe, Token je Anfrage aus dem TokenStore."""

    def __init__(self, tokens: TokenStore, base_url: str = DRACOON_BASIS_URL):
        super().__init__(base_url, "")
        self._tokens = tokens

    def clone(self) -> DracoonSitzungsClient:
        return DracoonSitzungsClient(self._tokens, self.base)

    def _bearer(self) -> str:
        return "Bearer " + self._tokens.access_token(DIENST_DRACOON)
