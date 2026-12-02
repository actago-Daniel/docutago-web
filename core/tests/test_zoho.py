"""Tests für die Zoho-Anbindung im Kern (core/zoho).

Die Tests für den Token-Speicher sind aus der .exe übernommen
(tests/test_qualitago_headless.py, ZohoTokenSessionTests/ZohoAuthTests) und auf
den TokenStore angepasst. Zoho wird nie wirklich aufgerufen.
"""

from __future__ import annotations

import re
from pathlib import Path
from unittest import mock

import pytest

from core import ports
from core.zoho import auth
from core.zoho.client import ZohoCRM
from core.zoho.sitzung import ZohoSitzung, ZohoTokenSpeicher

KERN = Path(__file__).resolve().parents[1]


class Uhr:
    def __init__(self):
        self.value = 1_000_000.0

    def __call__(self):
        return self.value


class Erneuerer:
    def __init__(self):
        self.calls = []

    def __call__(self, refresh_token, **kwargs):
        self.calls.append((refresh_token, kwargs))
        return {"access_token": f"access-{len(self.calls)}"}


@pytest.fixture()
def uhr():
    return Uhr()


@pytest.fixture()
def erneuerer():
    return Erneuerer()


def speicher(uhr, erneuerer, **kwargs):
    return ZohoTokenSpeicher("refresh-1", client_id="web-id", client_secret="web-secret",
                             clock=uhr, refresher=erneuerer, **kwargs)


# ---------------------------------------------------------------- ZohoTokenSpeicher


def test_erster_aufruf_erneuert_und_nutzt_token_weiter(uhr, erneuerer):
    s = speicher(uhr, erneuerer)
    assert isinstance(s, ports.TokenStore)
    assert s.access_token("zoho") == "access-1"
    uhr.value += 2999
    assert s.access_token("zoho") == "access-1"
    assert len(erneuerer.calls) == 1


def test_token_wird_nach_3000_sekunden_erneuert(uhr, erneuerer):
    s = speicher(uhr, erneuerer, access_token="alt", obtained_at=uhr.value)
    assert s.access_token("zoho") == "alt"
    uhr.value += 3000
    assert s.access_token("zoho") == "access-1"
    assert s.refresh_count == 1


def test_eigener_client_wird_verwendet(uhr, erneuerer):
    speicher(uhr, erneuerer).access_token("zoho")
    token, kwargs = erneuerer.calls[0]
    assert token == "refresh-1"
    assert kwargs["client_id"] == "web-id" and kwargs["client_secret"] == "web-secret"


def test_neuer_refresh_token_wird_uebernommen(uhr):
    antworten = iter([{"access_token": "a1", "refresh_token": "refresh-2"}, {"access_token": "a2"}])
    gesehen = []

    def erneuerer(refresh_token, **_):
        gesehen.append(refresh_token)
        return next(antworten)

    s = ZohoTokenSpeicher("refresh-1", client_id="i", client_secret="s", clock=uhr, refresher=erneuerer)
    s.access_token("zoho")
    s.erneuern("zoho")
    assert gesehen == ["refresh-1", "refresh-2"]


def test_fehlender_refresh_token_wird_abgelehnt():
    with pytest.raises(ValueError):
        ZohoTokenSpeicher("", client_id="i", client_secret="s")


def test_anderer_dienst_heisst_token_fehlt(uhr, erneuerer):
    with pytest.raises(ports.TokenFehlt):
        speicher(uhr, erneuerer).access_token("dracoon")


def test_abgelehnte_erneuerung_heisst_neu_anmelden(uhr):
    def kaputt(*_a, **_k):
        raise auth.ZohoTokenRefreshError("invalid_code")

    s = ZohoTokenSpeicher("rt", client_id="i", client_secret="s", clock=uhr, refresher=kaputt)
    with pytest.raises(ports.TokenFehlt) as fehler:
        s.access_token("zoho")
    assert fehler.value.dienst == "zoho"


# ---------------------------------------------------------------- ZohoSitzung (Parent-Ersatz)


def test_sitzung_holt_token_aus_dem_tokenstore(uhr, erneuerer):
    sitzung = ZohoSitzung(speicher(uhr, erneuerer))
    assert sitzung.get_zoho_grant() == "access-1"
    assert sitzung._apicall(lambda wert: wert * 2, 21) == 42
    assert sitzung.get_zoho_refresh() == ""  # Refresh-Token verlässt den Speicher nie


def test_401_pfad_im_client_erneuert_ueber_die_sitzung(uhr, erneuerer):
    sitzung = ZohoSitzung(speicher(uhr, erneuerer, access_token="alt", obtained_at=uhr.value))
    auth.refresh_parent_tokens(sitzung, sitzung.get_zoho_refresh())
    assert sitzung.get_zoho_grant() == "access-1"


def test_parent_ohne_eigene_erneuerung_ruft_keinen_eingebauten_client(caplog):
    parent = mock.Mock(spec=["save_tokens"])
    with mock.patch.object(auth, "request_refreshed_tokens") as eingebaut:
        auth.refresh_parent_tokens(parent, "rt")
    eingebaut.assert_not_called()
    parent.save_tokens.assert_not_called()
    assert "kann nicht erneuert werden" in caplog.text


def test_zoho_client_nutzt_die_sitzung_und_wiederholt_einmal_bei_401(uhr, erneuerer):
    sitzung = ZohoSitzung(speicher(uhr, erneuerer))
    crm = ZohoCRM(sitzung.get_zoho_grant)
    antworten = [mock.Mock(status_code=401), mock.Mock(status_code=200)]
    antworten[1].json.return_value = {"data": [{"id": "1"}]}
    with mock.patch("core.zoho.client.requests.post", side_effect=antworten) as post:
        daten = crm.crm_coql(sitzung, "select id from Accounts where id is not null")
    assert daten == [{"id": "1"}]
    assert post.call_count == 2
    assert post.call_args.kwargs["headers"]["Authorization"] == "Zoho-oauthtoken access-1"
    assert post.call_args.kwargs["timeout"] == 30


# ---------------------------------------------------------------- auth


def test_fehlerantwort_mit_status_200_wird_erkannt():
    antwort = mock.Mock(status_code=200)
    antwort.json.return_value = {"error": "invalid_code"}
    http = mock.Mock()
    http.post.return_value = antwort
    with pytest.raises(auth.ZohoTokenRefreshError):
        auth.request_refreshed_tokens("rt", client_id="i", client_secret="s", session=http)


def test_ohne_client_wird_zoho_gar_nicht_gefragt():
    http = mock.Mock()
    with pytest.raises(auth.ZohoTokenRefreshError):
        auth.request_refreshed_tokens("rt", client_id="", client_secret="", session=http)
    http.post.assert_not_called()


def test_erneuerung_schickt_client_und_refresh_token():
    antwort = mock.Mock(status_code=200)
    antwort.json.return_value = {"access_token": "neu"}
    http = mock.Mock()
    http.post.return_value = antwort
    assert auth.request_refreshed_tokens("rt", client_id="i", client_secret="s", session=http) == {"access_token": "neu"}
    aufruf = http.post.call_args
    assert aufruf.args[0] == "https://accounts.zoho.eu/oauth/v2/token"
    assert aufruf.kwargs["params"]["grant_type"] == "refresh_token"
    assert aufruf.kwargs["timeout"] == auth.TOKEN_TIMEOUT_SECONDS


# ---------------------------------------------------------------- keine Zugangsdaten im Kern


def test_keine_zoho_zugangsdaten_im_kern():
    # Zoho-Client-IDs haben die Form 1000.<Großbuchstaben/Ziffern>, Secrets sind lange Hex-Werte.
    muster = re.compile(r"1000\.[A-Z0-9]{20,}|\b[0-9a-f]{40,}\b")
    funde = [f"{p.relative_to(KERN.parent)}" for p in KERN.rglob("*.py")
             if "tests" not in p.relative_to(KERN).parts and muster.search(p.read_text(encoding="utf-8"))]
    assert not funde, f"Mögliche Zugangsdaten im Code: {funde}"
