"""Tests für den Zoho-Login im Gerüst (P1-07b). Zoho wird nie wirklich aufgerufen.

Start aus dem Projektordner:  python -m pytest  (oder in PyCharm: Ausführungskonfiguration "Tests")
"""

from __future__ import annotations

import time
from contextlib import ExitStack
from unittest import mock
from urllib.parse import parse_qs, urlparse

import pytest
import requests
from fastapi.testclient import TestClient
from pydantic import SecretStr

from web.app import zoho_oauth
from web.app.main import app
from web.app.settings import settings


class FakeResponse:
    def __init__(self, status_code: int, payload):
        self.status_code = status_code
        self._payload = payload

    def json(self):
        if isinstance(self._payload, Exception):
            raise self._payload
        return self._payload


TOKENS = {"access_token": "at-123", "api_domain": "https://www.zohoapis.eu", "token_type": "Bearer", "expires_in": 3600}
PROFILE = {"Email": "Max.Muster@actago.de", "Display_Name": "max", "ZUID": "2000123", "First_Name": "Max", "Last_Name": "Muster"}
CRM = {"users": [{"id": "45000001", "email": "max.muster@actago.de", "full_name": "Max Muster", "status": "active"}]}


@pytest.fixture()
def zoho_settings(monkeypatch):
    monkeypatch.setattr(settings, "zoho_client_id", "1000.TEST")
    monkeypatch.setattr(settings, "zoho_client_secret", SecretStr("geheim"))
    monkeypatch.setattr(settings, "zoho_redirect_uri", "http://testserver/auth/zoho/callback")
    return settings


@pytest.fixture()
def client():
    return TestClient(app)


def fake_http(token_resp=None, profile_resp=None, crm_resp=None):
    http = mock.Mock()
    http.post.return_value = token_resp or FakeResponse(200, TOKENS)

    def get(url, **kwargs):
        if url.endswith("/oauth/user/info"):
            return profile_resp or FakeResponse(200, PROFILE)
        if "/crm/v7/users" in url:
            return crm_resp or FakeResponse(200, CRM)
        raise AssertionError(f"unerwartete URL {url}")

    http.get.side_effect = get
    return http


def patch_zoho(http):
    """Ersetzt die echten HTTP-Aufrufe zu Zoho durch die Attrappe."""
    stack = ExitStack()
    stack.enter_context(mock.patch.object(requests, "post", http.post))
    stack.enter_context(mock.patch.object(requests, "get", http.get))
    return stack


def start_login(client) -> str:
    """Ruft /auth/zoho/login auf und gibt den state aus der Weiterleitung zurück."""
    resp = client.get("/auth/zoho/login", follow_redirects=False)
    assert resp.status_code == 303
    target = urlparse(resp.headers["location"])
    assert target.netloc == "accounts.zoho.eu"
    query = parse_qs(target.query)
    assert query["client_id"] == ["1000.TEST"]
    assert query["response_type"] == ["code"]
    assert query["access_type"] == ["online"]
    assert query["redirect_uri"] == ["http://testserver/auth/zoho/callback"]
    assert "AaaServer.profile.Read" in query["scope"][0]
    return query["state"][0]


# ---------------------------------------------------------------- Login-Seite

def test_ohne_zoho_client_nur_test_anmeldung(client, monkeypatch):
    monkeypatch.setattr(settings, "zoho_client_id", "")
    resp = client.get("/login")
    assert "Mit Zoho anmelden" not in resp.text
    assert 'action="/login"' in resp.text
    assert client.get("/auth/zoho/login", follow_redirects=False).status_code == 404


def test_mit_zoho_client_keine_test_anmeldung(client, zoho_settings):
    resp = client.get("/login")
    assert "Mit Zoho anmelden" in resp.text
    assert 'action="/login"' not in resp.text
    assert client.post("/login", data={"email": "a@actago.de"}).status_code == 404


# ---------------------------------------------------------------- erfolgreicher Ablauf

def test_login_erfolgreich(client, zoho_settings):
    state = start_login(client)
    http = fake_http()
    with patch_zoho(http):
        resp = client.get(
            "/auth/zoho/callback",
            params={"code": "c-1", "state": state, "location": "eu", "accounts-server": "https://accounts.zoho.eu"},
            follow_redirects=False,
        )
    assert resp.status_code == 303 and resp.headers["location"] == "/"
    sent = http.post.call_args.kwargs["data"]
    assert sent["code"] == "c-1" and sent["client_secret"] == "geheim"
    assert http.get.call_args_list[0].kwargs["headers"]["Authorization"] == "Zoho-oauthtoken at-123"

    start = client.get("/")
    assert "Hallo Max Muster" in start.text
    assert "Zoho verbunden" in start.text
    assert "45000001" in client.get("/system").text  # CRM-Benutzer steht auf der Systemseite


def test_state_gilt_nur_einmal(client, zoho_settings):
    state = start_login(client)
    http = fake_http()
    with patch_zoho(http):
        client.get("/auth/zoho/callback", params={"code": "c-1", "state": state}, follow_redirects=False)
        client.post("/logout")
        zweiter = client.get("/auth/zoho/callback", params={"code": "c-1", "state": state})
    assert zweiter.status_code == 400
    assert "abgelaufen oder ungültig" in zweiter.text


# ---------------------------------------------------------------- Fehlerfälle

def test_falscher_state(client, zoho_settings):
    start_login(client)
    resp = client.get("/auth/zoho/callback", params={"code": "c", "state": "falsch"})
    assert resp.status_code == 400
    assert "abgelaufen oder ungültig" in resp.text


def test_callback_ohne_vorherigen_login(client, zoho_settings):
    resp = client.get("/auth/zoho/callback", params={"code": "c", "state": "irgendwas"})
    assert resp.status_code == 400


def test_abgelaufener_state(client, zoho_settings, monkeypatch):
    state = start_login(client)
    echte_zeit = time.time()
    monkeypatch.setattr(zoho_oauth.time, "time", lambda: echte_zeit + settings.zoho_state_max_age_s + 5)
    resp = client.get("/auth/zoho/callback", params={"code": "c", "state": state})
    assert resp.status_code == 400


def test_zugriff_abgelehnt(client, zoho_settings):
    state = start_login(client)
    resp = client.get("/auth/zoho/callback", params={"error": "access_denied", "state": state})
    assert resp.status_code == 400
    assert "abgelehnt" in resp.text


def test_anderes_rechenzentrum(client, zoho_settings):
    state = start_login(client)
    http = fake_http()
    with patch_zoho(http):
        resp = client.get(
            "/auth/zoho/callback",
            params={"code": "c", "state": state, "accounts-server": "https://accounts.zoho.com"},
        )
    assert resp.status_code == 400
    http.post.assert_not_called()  # Code wird nicht eingelöst


def test_ungueltiger_code(client, zoho_settings):
    state = start_login(client)
    http = fake_http(token_resp=FakeResponse(200, {"error": "invalid_code"}))
    with patch_zoho(http):
        resp = client.get("/auth/zoho/callback", params={"code": "c", "state": state})
    assert resp.status_code == 400
    assert "invalid_code" in resp.text
    assert client.get("/", follow_redirects=False).status_code == 303  # nicht angemeldet


@pytest.mark.parametrize(
    "profile, crm, text",
    [
        ({**PROFILE, "Email": "max@extern.de"}, {"users": [{**CRM["users"][0], "email": "max@extern.de"}]}, "Nur Adressen"),
        (PROFILE, {"users": [{**CRM["users"][0], "status": "disabled"}]}, "nicht aktiv"),
        (PROFILE, {"users": [{**CRM["users"][0], "email": "jemand.anders@actago.de"}]}, "passen nicht zusammen"),
        (PROFILE, {"users": []}, "keinen CRM-Benutzer"),
    ],
)
def test_benutzer_wird_abgelehnt(client, zoho_settings, profile, crm, text):
    state = start_login(client)
    http = fake_http(profile_resp=FakeResponse(200, profile), crm_resp=FakeResponse(200, crm))
    with patch_zoho(http):
        resp = client.get("/auth/zoho/callback", params={"code": "c", "state": state})
    assert resp.status_code == 400
    assert text in resp.text


def test_crm_nicht_erlaubt(client, zoho_settings):
    state = start_login(client)
    http = fake_http(crm_resp=FakeResponse(401, {"code": "OAUTH_SCOPE_MISMATCH"}))
    with patch_zoho(http):
        resp = client.get("/auth/zoho/callback", params={"code": "c", "state": state})
    assert resp.status_code == 400
    assert "CRM-Benutzer konnte nicht gelesen werden" in resp.text


def test_fremde_api_domain(zoho_settings):
    with pytest.raises(zoho_oauth.ZohoLoginError):
        zoho_oauth.fetch_user(settings, {**TOKENS, "api_domain": "https://evil.example"}, http=fake_http())


def test_zoho_nicht_erreichbar(client, zoho_settings):
    state = start_login(client)
    http = fake_http()
    http.post.side_effect = requests.ConnectionError("weg")
    with patch_zoho(http):
        resp = client.get("/auth/zoho/callback", params={"code": "c", "state": state})
    assert resp.status_code == 400
    assert "nicht erreichbar" in resp.text
