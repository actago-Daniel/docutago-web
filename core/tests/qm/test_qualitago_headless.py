# Aus der .exe übernommen (tests/test_qualitago_headless.py, 6.6.8) – nur die Teile für den Kern.
#
# Weggelassen: Import ohne Qt (prüft hier der Import-Wächter), Fehlerfenster, Dienstkonto-Anmeldung,
# .env-Datei und das Server-Skript scripts/qualitago_tagesstand.py (bleibt auf SARTAGO). Die Tests
# zur Token-Erneuerung ohne eingebauten Client stehen in core/tests/test_zoho.py.
"""Nachtlauf Schritt 1: Tagesstand ohne Fenster laden und als Datei schreiben."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from dataclasses import replace
from datetime import date, datetime
from pathlib import Path
from unittest import mock

from core.qm import headless_load
from core.qm.advisor_directory import build_advisor_directory
from core.qm.headless_load import EmptyPortfolioError, ZohoTokenSession, load_published_snapshot
from core.qm.published_snapshot import (
    FILE_NAME,
    FORMAT,
    PublishedSnapshot,
    compress_published_snapshot,
    decode_published_snapshot,
    encode_published_snapshot,
)
from core.qm.snapshot_publisher import PublishVerificationError, publish_snapshot
from core.tests.qm.test_daily_snapshot import build_snapshot
from core.zoho import auth as zoho_auth

PROJECT_ROOT = Path(__file__).resolve().parents[1]


class FakeClock:
    def __init__(self, value: float = 1000.0) -> None:
        self.value = value

    def __call__(self) -> float:
        return self.value


class FakeRefresher:
    def __init__(self) -> None:
        self.calls = []

    def __call__(self, refresh_token, **kwargs):
        self.calls.append((refresh_token, kwargs))
        return {"access_token": f"access-{len(self.calls)}"}


class ZohoTokenSessionTests(unittest.TestCase):
    def setUp(self):
        self.clock = FakeClock()
        self.refresher = FakeRefresher()

    def session(self, **kwargs):
        kwargs.setdefault("client_id", "web-id")
        kwargs.setdefault("client_secret", "web-secret")
        return ZohoTokenSession(
            "refresh-1", clock=self.clock, refresher=self.refresher, **kwargs
        )

    def test_first_call_refreshes_and_reuses_token(self):
        session = self.session()
        self.assertEqual(session.get_zoho_grant(), "access-1")
        self.clock.value += 2999
        self.assertEqual(session.get_zoho_grant(), "access-1")
        self.assertEqual(len(self.refresher.calls), 1)

    def test_token_is_renewed_after_3000_seconds(self):
        session = self.session(access_token="alt", obtained_at=self.clock.value)
        self.assertEqual(session.get_zoho_grant(), "alt")
        self.clock.value += 3000
        self.assertEqual(session.get_zoho_grant(), "access-1")
        self.assertEqual(session.refresh_count, 1)

    def test_apicall_ensures_token_and_calls_function(self):
        session = self.session()
        self.assertEqual(session._apicall(lambda value: value * 2, 21), 42)
        self.assertEqual(len(self.refresher.calls), 1)

    def test_own_client_is_used_for_refresh(self):
        session = ZohoTokenSession(
            "refresh-1",
            client_id="server-id",
            client_secret="server-secret",
            clock=self.clock,
            refresher=self.refresher,
        )
        session.get_zoho_grant()
        _token, kwargs = self.refresher.calls[0]
        self.assertEqual(kwargs["client_id"], "server-id")
        self.assertEqual(kwargs["client_secret"], "server-secret")

    def test_401_path_in_zoho_client_uses_session_refresh(self):
        session = self.session(access_token="alt", obtained_at=self.clock.value)
        with mock.patch.object(zoho_auth, "request_refreshed_tokens") as docutago_client:
            zoho_auth.refresh_parent_tokens(session, session.get_zoho_refresh())
        docutago_client.assert_not_called()
        self.assertEqual(session.get_zoho_grant(), "access-1")

    def test_missing_refresh_token_is_rejected(self):
        with self.assertRaises(ValueError):
            ZohoTokenSession("", client_id="i", client_secret="s")

    def test_without_client_there_is_no_default(self):
        # Docutago Web: kein eingebauter Client der .exe als Standard
        with self.assertRaises(TypeError):
            ZohoTokenSession("refresh-1")


class PublishedSnapshotTests(unittest.TestCase):
    def published(self, **changes):
        base = PublishedSnapshot(
            snapshot=build_snapshot(),
            business_date=date(2026, 10, 27),
            created_at=datetime(2026, 10, 27, 3, 31).astimezone(),
            created_by="SARTAGO-Server",
            advisor_names={"fischer": "Anna Fischer"},
            advisor_roles={"fischer": "Berater"},
        )
        return replace(base, **changes)

    def test_roundtrip(self):
        decoded = decode_published_snapshot(encode_published_snapshot(self.published()))
        self.assertEqual(decoded.business_date, date(2026, 10, 27))
        self.assertEqual(decoded.created_by, "SARTAGO-Server")
        self.assertEqual(decoded.advisor_names, {"fischer": "Anna Fischer"})
        self.assertEqual(decoded.snapshot.projects[0].project.name, "DS | Test")
        self.assertEqual(len(decoded.snapshot.results), 1)

    def test_file_names_its_format(self):
        payload = json.loads(encode_published_snapshot(self.published()))
        self.assertEqual(payload["format"], FORMAT)
        self.assertEqual(payload["business_date"], "2026-10-27")

    def test_compressed_file_is_smaller_and_readable(self):
        published = self.published()
        compressed = compress_published_snapshot(published)
        self.assertLess(len(compressed), len(encode_published_snapshot(published)))
        self.assertEqual(compressed[:2], b"\x1f\x8b")
        self.assertEqual(decode_published_snapshot(compressed).created_by, "SARTAGO-Server")
        self.assertTrue(FILE_NAME.endswith(".json.gz"))

    def test_snapshot_room_is_separate_from_acknowledgements(self):
        from core.qm import published_snapshot, shared_storage

        with mock.patch.dict("os.environ", {"QUALITAGO_SNAPSHOT_ROOM_ID": "", "QUALITAGO_ROOM_ID": ""}):
            self.assertEqual(published_snapshot.snapshot_room_id(), 1589744)
            self.assertNotEqual(published_snapshot.snapshot_room_id(), shared_storage.shared_room_id())
        with mock.patch.dict("os.environ", {"QUALITAGO_SNAPSHOT_ROOM_ID": "1571381"}):
            self.assertEqual(published_snapshot.snapshot_room_id(), 1571381)

    def test_broken_gzip_is_rejected(self):
        compressed = compress_published_snapshot(self.published())
        with self.assertRaises(ValueError):
            decode_published_snapshot(compressed[: len(compressed) // 2])

    def test_foreign_or_broken_files_are_rejected(self):
        for data in (b"kein json", b'{"items": []}', b'{"format": "' + FORMAT.encode() + b'", "format_version": 99}'):
            with self.subTest(data=data[:20]):
                with self.assertRaises(ValueError):
                    decode_published_snapshot(data)


class LoadPublishedSnapshotTests(unittest.TestCase):
    def load(self, snapshot, directory=None, directory_error=None):
        reader = mock.Mock()
        reader.load_active_contract_portfolio.return_value = snapshot
        advisor = mock.Mock(
            side_effect=directory_error, return_value=directory or ({}, {})
        )
        session = ZohoTokenSession("rt", client_id="i", client_secret="s", access_token="a", obtained_at=9e12, clock=lambda: 9e12)
        with mock.patch.object(headless_load, "QualitagoZohoReader", return_value=reader), \
                mock.patch.object(headless_load, "load_advisor_directory", advisor):
            return load_published_snapshot(
                session,
                "dracoon-token",
                business_date=date(2026, 10, 27),
                created_by="test",
                now=lambda: datetime(2026, 10, 27, 3, 45).astimezone(),
            ), reader

    def test_returns_snapshot_with_advisor_directory(self):
        published, reader = self.load(
            build_snapshot(), directory=({"fischer": "Anna Fischer"}, {"fischer": "Berater"})
        )
        self.assertEqual(published.business_date, date(2026, 10, 27))
        self.assertEqual(published.advisor_names["fischer"], "Anna Fischer")
        self.assertEqual(
            reader.load_active_contract_portfolio.call_args.kwargs["today"], date(2026, 10, 27)
        )

    def test_empty_portfolio_is_not_published(self):
        with self.assertRaises(EmptyPortfolioError):
            self.load(replace(build_snapshot(), source_deal_count=0))

    def test_cancelled_load_is_not_published(self):
        with self.assertRaises(RuntimeError):
            self.load(replace(build_snapshot(), cancelled=True))

    def test_missing_user_rights_keep_snapshot_usable(self):
        published, _reader = self.load(build_snapshot(), directory_error=PermissionError("users"))
        self.assertEqual(published.advisor_names, {})
        self.assertEqual(len(published.snapshot.results), 1)


class LoadWithDracoonClientTests(unittest.TestCase):
    """Docutago Web: load_published_snapshot nimmt einen fertigen DRACOON-Client (z. B. DracoonSitzungsClient)."""

    def test_given_dracoon_client_is_passed_to_the_reader(self):
        reader = mock.Mock()
        reader.load_active_contract_portfolio.return_value = build_snapshot()
        eigener_client = mock.Mock()
        session = ZohoTokenSession("rt", client_id="i", client_secret="s", access_token="a", obtained_at=9e12, clock=lambda: 9e12)
        with mock.patch.object(headless_load, "QualitagoZohoReader", return_value=reader) as reader_klasse, \
                mock.patch.object(headless_load, "ZohoProjectsReader"), \
                mock.patch.object(headless_load, "DracoonClient") as dracoon_klasse, \
                mock.patch.object(headless_load, "load_advisor_directory", return_value=({}, {})):
            load_published_snapshot(session, dracoon_client=eigener_client, business_date=date(2026, 12, 2),
                                    created_by="test")
        dracoon_klasse.assert_not_called()
        self.assertIs(reader_klasse.call_args.kwargs["dracoon_client"], eigener_client)

    def test_without_dracoon_the_reader_gets_no_client(self):
        """Docutago Web: ohne DRACOON-Anmeldung kein Client mit leerem Token."""
        reader = mock.Mock()
        reader.load_active_contract_portfolio.return_value = build_snapshot()
        session = ZohoTokenSession("rt", client_id="i", client_secret="s", access_token="a", obtained_at=9e12, clock=lambda: 9e12)
        with mock.patch.object(headless_load, "QualitagoZohoReader", return_value=reader) as reader_klasse, \
                mock.patch.object(headless_load, "ZohoProjectsReader"), \
                mock.patch.object(headless_load, "DracoonClient") as dracoon_klasse, \
                mock.patch.object(headless_load, "load_advisor_directory", return_value=({}, {})):
            load_published_snapshot(session, business_date=date(2026, 12, 2), created_by="test")
        dracoon_klasse.assert_not_called()
        self.assertIsNone(reader_klasse.call_args.kwargs["dracoon_client"])


class FakeRoom:
    """DRACOON-Raum im Speicher: upload_file/download_file/find_child."""

    def __init__(self, *, return_id=True, tamper=None):
        self.files = {}
        self.uploads = []
        self.return_id = return_id
        self.tamper = tamper

    def upload_file(self, parent_id, name, data, *, overwrite=True):
        self.uploads.append((parent_id, name, overwrite, len(data)))
        self.files[name] = bytes(data)
        return {"id": 500, "name": name} if self.return_id else {}

    def find_child(self, parent_id, name, node_type=None):
        return {"id": 500, "name": name} if name in self.files else None

    def download_file(self, file_id):
        data = next(iter(self.files.values()))
        return self.tamper(data) if self.tamper else data


class PublishSnapshotTests(unittest.TestCase):
    def published(self, **changes):
        return PublishedSnapshotTests().published(**changes)

    def test_upload_replaces_file_and_is_verified(self):
        room = FakeRoom()
        result = publish_snapshot(room, 1571381, self.published())
        self.assertEqual(room.uploads[0][:3], (1571381, FILE_NAME, True))
        self.assertEqual(result.node_id, 500)
        self.assertEqual(result.size, room.uploads[0][3])

    def test_node_id_is_looked_up_if_upload_returns_none(self):
        result = publish_snapshot(FakeRoom(return_id=False), 1, self.published())
        self.assertEqual(result.node_id, 500)

    def test_other_content_in_room_fails_verification(self):
        older = compress_published_snapshot(self.published(business_date=date(2026, 10, 26)))
        room = FakeRoom(tamper=lambda _data: older)
        with self.assertRaises(PublishVerificationError):
            publish_snapshot(room, 1, self.published())


class AdvisorDirectoryTests(unittest.TestCase):
    def test_names_and_roles_from_zoho_users(self):
        names, roles = build_advisor_directory(
            [
                {"first_name": "Anna", "last_name": "Fischer", "role": {"name": "Berater"}},
                {"full_name": "Weiß, Tom", "role": "Vertrieb"},
                {"full_name": "Einwort"},
            ]
        )
        self.assertEqual(names, {"fischer": "Anna Fischer", "tom": "Weiß Tom"})
        self.assertEqual(roles, {"fischer": "Berater", "tom": "Vertrieb"})


if __name__ == "__main__":
    unittest.main()
