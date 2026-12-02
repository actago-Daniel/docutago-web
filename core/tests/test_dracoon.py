"""Tests für die DRACOON-Anbindung im Kern (core/dracoon). DRACOON wird nie wirklich aufgerufen."""

from __future__ import annotations

from unittest import mock

import pytest
import requests

from core import ports
from core.dracoon.client import DracoonClient
from core.dracoon.sitzung import DRACOON_BASIS_URL, DracoonSitzungsClient


class Tokens:
    """TokenStore-Attrappe: zählt hoch, damit man sieht, wann ein Token geholt wird."""

    def __init__(self):
        self.ausgegeben = 0

    def access_token(self, dienst: str) -> str:
        if dienst != ports.DIENST_DRACOON:
            raise ports.TokenFehlt(dienst)
        self.ausgegeben += 1
        return f"tok-{self.ausgegeben}"

    def erneuern(self, dienst: str) -> str:
        return self.access_token(dienst)


def antwort(status=200, daten=None, headers=None):
    r = mock.Mock(status_code=status, headers=headers or {})
    r.json.return_value = daten if daten is not None else {}
    if status >= 400:
        r.raise_for_status.side_effect = requests.HTTPError(f"{status}")
    return r


@pytest.fixture()
def client():
    c = DracoonSitzungsClient(Tokens())
    c.RETRY_BASE_DELAY_SECONDS = 0  # in Tests nicht warten
    return c


def test_ist_der_client_der_exe_mit_adresse_wie_dort(client):
    assert isinstance(client, DracoonClient)
    assert isinstance(Tokens(), ports.TokenStore)
    assert client.base == DRACOON_BASIS_URL == "https://my.actago.de"
    assert client.s.trust_env is False  # wie in der .exe: keine Proxy-Variablen


def test_token_kommt_je_anfrage_aus_dem_tokenstore(client):
    with mock.patch.object(client.s, "request", return_value=antwort(daten={"id": 7})) as anfrage:
        assert client.get_node(7) == {"id": 7}
        client.get_node(7)
    kopf = [aufruf.kwargs["headers"]["Authorization"] for aufruf in anfrage.call_args_list]
    assert kopf == ["Bearer tok-1", "Bearer tok-2"]
    assert anfrage.call_args.args == ("GET", "https://my.actago.de/api/v4/nodes/7")
    assert anfrage.call_args.kwargs["timeout"] == 30


def test_401_wird_einmal_mit_neuem_token_wiederholt(client):
    # Der Client der .exe ändert denselben Header-Dict – deshalb beim Aufruf festhalten
    gesehen = []
    antworten = iter([antwort(401), antwort(daten={"id": 1})])

    def anfrage(method, url, headers, **kw):
        gesehen.append(headers["Authorization"])
        return next(antworten)

    with mock.patch.object(client.s, "request", side_effect=anfrage):
        assert client.get_node(1) == {"id": 1}
    assert gesehen == ["Bearer tok-1", "Bearer tok-2"]


def test_lesen_wird_bei_429_wiederholt_schreiben_nicht(client):
    with mock.patch.object(client.s, "request", side_effect=[antwort(429), antwort(daten={"id": 1})]) as anfrage:
        client.get_node(1)
    assert anfrage.call_count == 2

    with mock.patch.object(client.s, "request", return_value=antwort(503)) as anfrage:
        with pytest.raises(requests.HTTPError):
            client.create_folder(1, "Neu")
    assert anfrage.call_count == 1  # kein doppelt angelegter Ordner


def test_clone_behaelt_den_tokenstore(client):
    kopie = client.clone()
    assert isinstance(kopie, DracoonSitzungsClient)
    assert kopie._tokens is client._tokens and kopie is not client


def test_ohne_dracoon_verbindung_kommt_token_fehlt():
    class OhneDracoon(Tokens):
        def access_token(self, dienst):
            raise ports.TokenFehlt(dienst)

    c = DracoonSitzungsClient(OhneDracoon())
    with mock.patch.object(c.s, "request") as anfrage, pytest.raises(ports.TokenFehlt):
        c.get_node(1)
    anfrage.assert_not_called()


def test_namen_bereinigen_wie_in_der_exe(client):
    assert client._sanitize_name('-Bericht: 2026?.') == "Bericht 2026"
    assert client._sanitize_name("A  /  B") == "A B"
    assert client._sanitize_name("CON.txt") == "CON.txt_"
