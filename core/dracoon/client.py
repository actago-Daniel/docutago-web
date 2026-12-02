# core/dracoon/client.py (Quelle: Docutago-.exe util/dracoon_client.py)
# Docutago Web: wörtlich übernommen (6.6.8), nur diese Kopfzeile geändert. Siehe core/HERKUNFT.md.
from datetime import datetime, timezone, date
import re
import time
from urllib.parse import quote

import requests
from dateutil.relativedelta import relativedelta
from openpyxl import Workbook


class DracoonClient:
    ILLEGAL_NAMES = {
        "CON", "PRN", "AUX", "NUL",
        "COM1", "COM2", "COM3", "COM4", "COM5", "COM6", "COM7", "COM8", "COM9",
        "LPT1", "LPT2", "LPT3", "LPT4", "LPT5", "LPT6", "LPT7", "LPT8", "LPT9",
    }

    ILLEGAL_CHARS_PATTERN = r'[\\<>:"|?*/]'

    def __init__(self, base_url: str, token_getter):
        self.base = base_url.rstrip("/")
        self.s = requests.Session()
        self.s.trust_env = False
        self.token_getter = token_getter

    def clone(self) -> "DracoonClient":
        return DracoonClient(self.base, self.token_getter)

    def _bearer(self): return "Bearer " + self.token_getter

    # Lesende Anfragen werden bei vorübergehenden Fehlern (Rate-Limit,
    # Serverfehler, Timeout) automatisch wiederholt; schreibende nicht, damit
    # kein Ordner/Raum doppelt angelegt wird.
    RETRY_STATUS_CODES = {429, 500, 502, 503, 504}
    RETRY_ATTEMPTS = 3
    RETRY_BASE_DELAY_SECONDS = 1.5

    def _req(self, method, path, **kw):
        url = f"{self.base}{path}"
        headers = kw.pop("headers", {})
        retryable = method.upper() == "GET"
        attempts = self.RETRY_ATTEMPTS if retryable else 1
        last_exc: Exception | None = None
        for attempt in range(1, attempts + 1):
            headers["Authorization"] = self._bearer()
            try:
                r = self.s.request(method, url, headers=headers, timeout=30, **kw)
                if r.status_code == 401:  # einmal neu mit frischem Token
                    headers["Authorization"] = self._bearer()
                    r = self.s.request(method, url, headers=headers, timeout=30, **kw)
                if retryable and r.status_code in self.RETRY_STATUS_CODES and attempt < attempts:
                    time.sleep(self._retry_delay(attempt, r))
                    continue
                r.raise_for_status()
                return r
            except (requests.ConnectionError, requests.Timeout) as exc:
                last_exc = exc
                if not retryable or attempt >= attempts:
                    raise
                time.sleep(self._retry_delay(attempt, None))
        assert last_exc is not None  # nur zur Sicherheit, Schleife endet sonst per return/raise
        raise last_exc

    def _retry_delay(self, attempt: int, response) -> float:
        retry_after = None
        if response is not None:
            retry_after = response.headers.get("Retry-After")
        try:
            if retry_after is not None:
                return max(float(retry_after), 0.5)
        except ValueError:
            pass
        return self.RETRY_BASE_DELAY_SECONDS * attempt

    def _sanitize_name(self, name: str) -> str:
        if not name:
            return ""

        name = re.sub(self.ILLEGAL_CHARS_PATTERN, "", name) # illegale Zeichen entfernen
        name = name.lstrip("-") # Führendes "-" entfernen
        name = name.rstrip(".") # Abschließende Punkte entfernen
        name = re.sub(r"\s+", " ", name).strip() # Mehrfach-Leerzeichen reduzieren

        # Prüfen auf reservierte Windows-Namen (auch mit Extension)
        base_name = name.split(".")[0].upper()
        if base_name in self.ILLEGAL_NAMES:
            name = f"{name}_"

        return name

    def get_node(self, node_id: int) -> dict:
        return self._req("GET", f"/api/v4/nodes/{node_id}").json()

    def list_children(self, parent_id: int, limit: int = 500):
        return self.list_children_paginated(parent_id, limit=limit)

    def list_children_paginated(self, parent_id: int, limit: int = 500) -> list[dict]:
        items = []
        offset = 0

        while True:
            batch = self._list_children_page(parent_id, offset=offset, limit=limit)
            items.extend(batch)

            if len(batch) < limit:
                break

            offset += len(batch)

        return items

    def _list_children_page(self, parent_id: int, offset: int, limit: int) -> list[dict]:
        # 1) Standardweg
        try:
            r = self._req("GET", f"/api/v4/nodes",
                          params={"parent_id": parent_id, "offset": offset, "limit": limit})
            return r.json().get("items", [])
        except requests.HTTPError as e:
            if e.response is None or e.response.status_code != 404:
                raise
        # 2) Fallback über Suche (liefert flache Liste unter parentId)
        r = self._req("GET", "/api/v4/nodes/search",
                      params={
                          "search_string": "*",
                          "depth_level": 0,
                          "parent_id": parent_id,
                          "offset": offset,
                          "limit": limit,
                      })
        return r.json().get("items", [])

    def find_path_segment(self, parent_id: int, segment_name: str):
        elements = self.list_children(parent_id, limit=500)
        for it in elements:
            if ((it.get("type") == "folder" or it.get("type") == "room")
                    and (it.get("name") or "").strip() == segment_name):
                return it.get("id")
        return None

    def _normalize_start(self, node_id: int) -> int:
        info = self.get_node(node_id)
        t = info.get("type")
        if t == "file":
            pid = info.get("parentId")
            if not pid:
                raise ValueError(f"Node {node_id} ist eine Datei ohne parentId – ungeeignet als Start.")
            return pid
        if t not in {"room", "folder"}:
            raise ValueError(f"Node {node_id} ist kein Raum/Ordner (type={t}).")
        return node_id

    def resolve_path(self, start_node_id: int, segments: list[str]) -> int | None:
        cur = self._normalize_start(start_node_id)
        for seg in segments:
            nid = self.find_path_segment(cur, seg)
            if not nid:
                return None
            cur = nid
        return cur

    def create_folder(self, parent_id: int, name: str) -> dict:
        name = self._sanitize_name(name)
        payload = {
            "name": name,
            "parentId": parent_id
        }
        r = self._req("POST", "/api/v4/nodes/folders", json=payload)
        return r.json()

    def create_room(self, parent_id: int, name: str, inherit_perms: bool = True) -> dict:
        name = self._sanitize_name(name)
        payload = {
            "name": name,
            "parentId": parent_id,
            "inheritPermissions": inherit_perms
        }
        r = self._req("POST", "/api/v4/nodes/rooms", json=payload)
        return r.json()

    def copy_nodes(
            self,
            target_id: int,
            items: list[dict],
            resolution_strategy: str = "autorename",
            keep_share_links: bool = False
    ) -> dict:

        if not items:
            raise ValueError("items darf nicht leer sein")

        payload = {
            "items": items,
            "resolutionStrategy": resolution_strategy,
            "keepShareLinks": keep_share_links
        }

        r = self._req(
            "POST",
            f"/api/v4/nodes/{target_id}/copy_to",
            json=payload
        )

        return r.json()

    def update_room_groups(
            self,
            room_id: int,
            group_id: int,
            permissions: dict
    ):
        payload = {
            "items": [
                {
                    "id": group_id,
                    "permissions": permissions
                }
            ]
        }

        r = self._req(
            "PUT",
            f"/api/v4/nodes/rooms/{room_id}/groups",
            json=payload
        )
        return r.json()

    def list_subtree(self, parent_id: int, limit: int = 500):
        items = []
        offset = 0

        while True:
            r = self._req(
                "GET",
                "/api/v4/nodes/search",
                params={
                    "search_string": "*",
                    "depth_level": -1,  # kompletter Baum
                    "parent_id": parent_id,
                    "offset": offset,
                    "limit": limit
                }
            )
            data = r.json()
            batch = data.get("items", [])
            items.extend(batch)

            total = data.get("range", {}).get("total", 0)
            offset += limit

            if offset >= total:
                break

        return items

    def search_files_below_node(self, parent_id: int, limit: int = 500) -> list[dict]:
        items = []
        offset = 0

        while True:
            r = self._req(
                "GET",
                "/api/v4/nodes/search",
                params={
                    "search_string": "*",
                    "depth_level": -1,
                    "parent_id": parent_id,
                    "filter": "type:eq:file",
                    "offset": offset,
                    "limit": limit,
                    "sort": "name:asc",
                },
            )
            batch = r.json().get("items", [])
            items.extend(batch)

            if len(batch) < limit:
                break

            offset += len(batch)

        return items

    def move_nodes(self, target_id: int, items: list[dict], resolution_strategy: str = "autorename", keep_share_links: bool = False) -> dict:
        if not items:
            raise ValueError("items darf nicht leer sein")
        payload = {
            "items": items,
            "resolutionStrategy": resolution_strategy,
            "keepShareLinks": keep_share_links
        }
        r = self._req(
            "POST",
            f"/api/v4/nodes/{target_id}/move_to",
            json=payload
        )
        return r.json()

    def delete_node(self, node_id: int):
        self._req(
            "DELETE",
            f"/api/v4/nodes/{node_id}"
        )

    def create_group(self, name: str, enable_expiration: bool = False, expires_at: datetime | None = None) -> int:
        expiration: dict[str, object] = {
            "enableExpiration": enable_expiration
        }

        if enable_expiration:
            if expires_at is None:
                raise ValueError("expires_at must be provided if enable_expiration is True")

            # Sicherstellen, dass UTC
            expires_at = expires_at.astimezone(timezone.utc)

            expiration["expireAt"] = (
                    expires_at.strftime('%Y-%m-%dT%H:%M:%S.%f')[:-3] + 'Z'
            )

        payload = {
            "name": name,
            "expiration": expiration
        }

        r = self._req("POST", "/api/v4/groups", json=payload)

        return r.json().get("id")

    def add_group_to_room(self, room_id: int, group_id: int, permissions: dict, new_group_member_acceptance: str = "autoallow"):
        payload = {
            "items": [
                {
                    "id": group_id,
                    "permissions": permissions,
                    "newGroupMemberAcceptance": new_group_member_acceptance
                }
            ]
        }
        self._req(
            "PUT",
            f"/api/v4/nodes/rooms/{room_id}/groups",
            json=payload
        )

    def get_group_by_name(self, name: str) -> int | None:
        r = self._req(
            "GET",
            f"/api/v4/groups?filter=name:cn:{name}&limit=1"
        )

        data = r.json()
        items = data.get("items", [])

        if not items:
            return None

        return items[0]["id"]

    def get_group_of_room(self, room_id: int, group_id: int) -> dict | None:
        r = self._req(
            "GET",
            f"/api/v4/nodes/rooms/{room_id}/groups?filter=groupId:eq:{group_id}"
        )
        data = r.json()
        items = data.get("items", [])
        if not items:
            return None
        return items[0]

    def has_subfolder_structure(self,mandant_node_id: int) -> tuple[bool, None]:
        node = self.get_node(mandant_node_id)
        name = node.get("name")
        sub_path_id = self.find_path_segment(mandant_node_id, name)
        if sub_path_id:
            return True, sub_path_id
        return False, None

    # Dateien hoch- und herunterladen (#36346 Punkt 2, gemeinsame Abhak-Datei).
    # DRACOON Cloud arbeitet nur noch mit S3-Direktupload/-download: Die Daten
    # gehen direkt an eine vorab signierte S3-Adresse, die API verwaltet nur
    # den Upload-Kanal. An die S3-Adresse wird deshalb kein Token geschickt.
    UPLOAD_POLL_ATTEMPTS = 12
    UPLOAD_POLL_DELAY_SECONDS = 0.5
    TRANSFER_TIMEOUT_SECONDS = 60

    def find_child(self, parent_id: int, name: str, node_type: str | None = None) -> dict | None:
        """Sucht einen Eintrag direkt unter ``parent_id`` (Name ohne Groß-/Kleinschreibung)."""
        wanted = str(name or "").casefold()
        for item in self.list_children_paginated(parent_id):
            if str(item.get("name") or "").casefold() != wanted:
                continue
            if node_type is not None and str(item.get("type") or "") != node_type:
                continue
            return item
        return None

    def download_file(self, file_id: int) -> bytes:
        """Lädt den Inhalt einer Datei herunter."""
        response = self._req("POST", f"/api/v4/nodes/files/{file_id}/downloads")
        download_url = str(response.json().get("downloadUrl") or "")
        if not download_url:
            raise RuntimeError(f"DRACOON hat keine Download-Adresse für Datei {file_id} geliefert")
        if download_url.startswith("/"):
            download_url = f"{self.base}{download_url}"
        data = self.s.get(download_url, timeout=self.TRANSFER_TIMEOUT_SECONDS)
        data.raise_for_status()
        return data.content

    def upload_file(self, parent_id: int, name: str, data: bytes, *, overwrite: bool = True) -> dict:
        """Lädt ``data`` als Datei ``name`` nach ``parent_id`` hoch und liefert den neuen Knoten.

        ``overwrite=True`` ersetzt eine vorhandene Datei gleichen Namens; die alte
        Fassung landet je nach Raumeinstellung im Papierkorb bzw. in der Versionierung.
        """
        payload = bytes(data)
        channel = self._req(
            "POST",
            "/api/v4/nodes/files/uploads",
            json={"parentId": parent_id, "name": name, "size": len(payload), "directS3Upload": True},
        ).json()
        upload_id = channel["uploadId"]
        try:
            urls = self._req(
                "POST",
                f"/api/v4/nodes/files/uploads/{upload_id}/s3_urls",
                json={"firstPartNumber": 1, "lastPartNumber": 1, "size": len(payload)},
            ).json().get("urls") or []
            if not urls:
                raise RuntimeError("DRACOON hat keine Upload-Adresse geliefert")
            put = self.s.put(
                urls[0]["url"],
                data=payload,
                headers={"Content-Length": str(len(payload))},
                timeout=self.TRANSFER_TIMEOUT_SECONDS,
            )
            put.raise_for_status()
            etag = str(put.headers.get("ETag") or "").replace('"', "")
            self._req(
                "PUT",
                f"/api/v4/nodes/files/uploads/{upload_id}/s3",
                json={
                    "parts": [{"partNumber": int(urls[0].get("partNumber") or 1), "partEtag": etag}],
                    "resolutionStrategy": "overwrite" if overwrite else "fail",
                    "keepShareLinks": True,
                },
            )
        except Exception:
            try:
                self._req("DELETE", f"/api/v4/nodes/files/uploads/{upload_id}")
            except Exception:  # noqa: BLE001 - Aufräumen darf den eigentlichen Fehler nicht verdecken
                pass
            raise
        return self._wait_for_upload(upload_id)

    def _wait_for_upload(self, upload_id: str) -> dict:
        """Wartet, bis DRACOON den S3-Upload übernommen hat."""
        delay = self.UPLOAD_POLL_DELAY_SECONDS
        for _attempt in range(self.UPLOAD_POLL_ATTEMPTS):
            status = self._req("GET", f"/api/v4/nodes/files/uploads/{upload_id}").json()
            state = str(status.get("status") or "").lower()
            if state == "done":
                return status.get("node") or {}
            if state == "error":
                details = status.get("errorDetails") or {}
                raise RuntimeError(f"DRACOON-Upload fehlgeschlagen: {details.get('message') or details}")
            time.sleep(delay)
            delay = min(delay * 2, 4.0)
        raise TimeoutError("DRACOON hat den Upload nicht rechtzeitig abgeschlossen")

    def rename_node(self, node_id: int, new_name: str) -> None:

        node = self.get_node(node_id)
        parent_id = node["parentId"]
        new_name = self._sanitize_name(new_name)
        payload = {
            "items": [
                {
                    "id": node_id,
                    "name": new_name
                }
            ]
        }
        self._req(
            "POST",
            f"/api/v4/nodes/{parent_id}/move_to",
            json=payload
        )
