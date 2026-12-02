# core/zoho/client.py (Quelle: Docutago-.exe util/zoho_client.py)
from __future__ import annotations

import os
from datetime import datetime, timedelta
from typing import Callable, List, Dict, Any, Tuple, Optional
from typing import Iterable
import requests, urllib3
from collections import OrderedDict

# Docutago Web: aus der .exe übernommen (util/zoho_client.py, 6.6.8), nur diese Importe geändert.
# Siehe core/HERKUNFT.md.
from core.zoho.auth import refresh_parent_tokens as zoho_refresh
from core.errors import UserFacingError

class ZohoAuthError(RuntimeError): ...
class ZohoApiResponseError(UserFacingError): ...
class ZohoPermissionError(ZohoApiResponseError): ...

class ZohoCRM:
    def __init__(self, token_getter: Callable[[], str], dc: str = "eu"):
        self._tok = token_getter
        self.base = f"https://www.zohoapis.eu/crm/v8"
        self.proj_base = "https://projectsapi.zoho.eu/restapi"
        self.my_actago_base = "https://my.actago.de/node"
        self.s = requests.Session()

    def _h(self):
        t = self._tok()
        if not t: raise ZohoAuthError("Missing Zoho OAuth token")
        return {"Authorization": "Zoho-oauthtoken " + t, "Content-Type": "application/json"}
    def coql(self, query: str) -> List[Dict[str, Any]]:
        r = self.s.post(self.base + "/coql", json={"select_query": query}, headers=self._h(), timeout=30)
        if r.status_code == 401: raise ZohoAuthError("Unauthorized")
        r.raise_for_status()
        return r.json().get("data", [])

    def crm_coql_paginated(self, parent, base_query: str, batch_size=200) -> list[dict]:
        all_data = []
        offset = 0

        while True:
            query = f"{base_query} LIMIT {offset}, {batch_size}"

            data = self.crm_coql(parent, query)

            if not data:
                break

            all_data.extend(data)

            if len(data) < batch_size:
                break

            offset += batch_size

        return all_data

    def _multipart(self, fields: dict[str, str]) -> tuple[bytes, str]:
        body, ctype = urllib3.encode_multipart_formdata(fields)
        return body, ctype

    def _crm_headers(self, parent) -> dict:
        return {
            "Authorization": "Zoho-oauthtoken " + parent.get_zoho_grant(),
            "Content-Type": "application/json",
        }

    def _crm_auth_headers(self, parent) -> dict:
        headers = self._crm_headers(parent).copy()
        headers.pop("Content-Type", None)
        return headers

    def _do(self, parent, func):
        """Einheitlicher Wrapper: läuft durch parent._apicall (Zeit-Refresh) und macht 1x Retry bei 401."""

        def once():
            r = func()
            if r.status_code == 401:
                # harter 401 – noch ein Versuch (parent._apicall hat ggf. schon refreshed)
                r = func()
            if r.status_code not in (200, 201, 202, 204):
                self._raise_for_response_status(r)
            return r

        # parent._apicall kann je nach Zeitstempel refresh vorab anstoßen
        r = parent._apicall(once)
        # raise_for_status im once()
        return r

    @staticmethod
    def _module_from_response(response: requests.Response) -> str:
        path = response.url.split("?", 1)[0]
        path_parts = [part for part in path.split("/") if part]
        try:
            version_index = next(
                i for i, part in enumerate(path_parts)
                if part.startswith("v") and part[1:].isdigit()
            )
        except StopIteration:
            return ""

        if len(path_parts) > version_index + 1:
            return path_parts[version_index + 1]
        return ""

    @staticmethod
    def _zoho_error_payload(response: requests.Response) -> dict:
        try:
            payload = response.json()
        except ValueError:
            return {}

        if isinstance(payload, dict):
            data = payload.get("data")
            if isinstance(data, list) and data and isinstance(data[0], dict):
                return data[0]
            return payload
        return {}

    def _raise_for_response_status(self, response: requests.Response) -> None:
        payload = self._zoho_error_payload(response)
        code = str(payload.get("code") or "").strip()
        message = str(payload.get("message") or "").strip()
        module = self._module_from_response(response)

        permission_codes = {
            "AUTHORIZATION_FAILED",
            "INVALID_MODULE",
            "NO_PERMISSION",
            "OAUTH_SCOPE_MISMATCH",
        }

        if response.status_code in (400, 401, 403) and code in permission_codes:
            module_text = f" auf das Zoho-CRM-Modul '{module}'" if module else " auf das angeforderte Zoho-CRM-Modul"
            raise ZohoPermissionError(
                "Der angemeldete Zoho-Benutzer hat keine ausreichende Berechtigung"
                f"{module_text}.\n\n"
                "Bitte pruefe die Zoho-Rolle bzw. das Profil des Benutzers oder melde dich mit einem Benutzer an, "
                "der Zugriff auf dieses Modul hat."
            )

        if message or code:
            detail = message or "Zoho hat die Anfrage abgelehnt."
            if code:
                detail = f"{detail} ({code})"
            raise ZohoApiResponseError(f"Zoho-CRM-Anfrage fehlgeschlagen: {detail}")

        response.raise_for_status()

    @staticmethod
    def _raise_for_zoho_data_errors(response_json: dict, *, action_label: str) -> None:
        data = response_json.get("data")
        if not isinstance(data, list) or not data:
            raise ZohoApiResponseError(
                f"{action_label} fehlgeschlagen: Zoho hat keine verwertbare Antwort geliefert."
            )

        errors: list[str] = []
        for item in data:
            status = str(item.get("status") or "").strip().lower()
            if status and status != "success":
                code = str(item.get("code") or "").strip()
                message = str(item.get("message") or "").strip()
                details = item.get("details") or {}

                detail_parts: list[str] = []
                if isinstance(details, dict):
                    for key in ("api_name", "id", "expected_data_type", "parent_api_name"):
                        value = details.get(key)
                        if value:
                            detail_parts.append(f"{key}={value}")

                error_text = message or "Unbekannter Zoho-Fehler"
                if code:
                    error_text = f"{error_text} ({code})"
                if detail_parts:
                    error_text = f"{error_text} - {', '.join(detail_parts)}"
                errors.append(error_text)

        if errors:
            raise ZohoApiResponseError(f"{action_label} fehlgeschlagen: {'; '.join(errors)}")

    # -------------------- ZOHO CRM --------------------

    def crm_coql(self, parent, select: str) -> list[dict]:
        """COQL-Query: select-String z. B. 'SELECT id, Account_Name FROM Accounts WHERE id = ...'"""
        url = f"{self.base}/coql"
        payload = {"select_query": select}

        def req():
            return requests.post(url, headers=self._crm_headers(parent), json=payload, timeout=30)
        r = self._do(parent, req)
        if r.status_code == 204 or not r.content:
            return []
        return r.json().get("data", [])

    def get_account(self, parent, account_id: str) -> dict | None:
        rows = self.crm_coql(parent,
                        f"SELECT id, Account_Name, Account_Number, Website, Phone, Billing_Street, Billing_City"
                        f", Billing_Code, Billing_State, Billing_Country, Berater_DSB, Berater_ISB, Rolle_DS_ASP, Anrede_ASP_DS"
                        f", Anrede_ASP_IS, Rolle_IS_ASP, Bundesland FROM Accounts WHERE id = '{account_id}'")
        return rows[0] if rows else None

    def list_crm_users(self, parent, status: str = "ActiveUsers", per_page: int = 200) -> list[dict]:
        """
        Liest Benutzer aus Zoho CRM (/crm/v8/users).
        status: "ActiveUsers" | "AllUsers" | "DeactiveUsers" | "ConfirmedUsers" ...
        Holt automatisch alle Seiten.
        """
        url = f"{self.base}/users"
        headers = self._crm_headers(parent)
        page = 1
        out: list[dict] = []

        while True:
            def req():
                return requests.get(
                    url,
                    headers=headers,
                    params={"type": status, "page": page, "per_page": per_page},
                    timeout=30,
                )

            r = self._do(parent, req)
            if r.status_code == 204 or not r.content:
                break
            data = r.json().get("users", [])
            if not data:
                break
            out.extend(data)
            # Abbruch, wenn weniger als per_page zurückkam (keine nächste Seite)
            if len(data) < per_page:
                break
            page += 1

        return out

    def get_won_accounts(self, parent) -> list[dict]:
        """
        Alle Accounts mit gewonnenen Deals (Phasen: 'Gewonnen', 'Closed Won' etc.) – passt ggf. an eure Feldnamen an.
        """
        # Beispielhaft: pickt Account + Deal-Stage
        q = ("SELECT id, Account_Name FROM Accounts WHERE id in "
             "(SELECT Account_Name FROM Deals WHERE Stage like 'Gewonnen' or Stage like 'Closed Won')")
        return self.crm_coql(parent, q)

    def get_closed_events_for_account(self, parent, account_id: str) -> list[dict]:
        """
        Sucht Kickoff/Jahresgespräch-Events des Accounts, gefiltert auf 'durchgeführt'/'completed'.
        Liefert Felder inkl. Start_DateTime.
        """
        headers = self._crm_headers(parent)
        base = f"{self.base}/Events/search"
        keywords = ["Kickoff", "Kick-off", "Jahresgespr", "Jahres Gespräch", "Jahresgespräch"]
        all_rows = []
        for kw in keywords:
            criteria = f"(What_Id:equals:{account_id})and((Subject:contains:{kw})or(Event_Title:contains:{kw}))"

            def req():
                return requests.get(base, headers=headers, params={"criteria": criteria, "per_page": 200}, timeout=30)

            r = self._do(parent, req)
            all_rows.extend(r.json().get("data", []))
        # status filtern
        closed = {"held", "completed", "durchgeführt", "abgehalten"}
        filtered = [e for e in all_rows if str((e.get("Event_Status") or e.get("Status") or "")).lower() in closed]
        # unique by id
        uniq = {e["id"]: e for e in filtered if "id" in e}
        return list(uniq.values())

    def _coql_page(self, parent, select_query: str, limit: int = 200, max_pages: int = 10) -> list[dict]:
        """
        Führt die COQL-Abfrage mit LIMIT/OFFSET seitenweise aus (v8).
        """
        out: list[dict] = []
        offset = 0
        for _ in range(max_pages):
            q = f"{select_query} LIMIT {limit} OFFSET {offset}"
            data = self.crm_coql(parent, q)
            if not data:
                break
            out.extend(data)
            if len(data) < limit:
                break
            offset += limit
        return out

    @staticmethod
    def _is_event_closed(e: dict) -> bool:
        # Status-Feld kann je nach Org variieren; du hast "Event_Status" im Einsatz – das respektieren wir
        st = str(e.get("Event_Status") or e.get("Status") or "").strip().lower()
        return st in {"held", "completed", "durchgeführt", "durchgefuehrt", "abgehalten"}

    def _esc_sql(self, val: str) -> str:
        # COQL/SQL: Singlequotes doppeln
        return val.replace("'", "''")

    def fold_binary(self, preds: list[str], op: str, right_assoc: bool = True, empty_stub: str = "1=0") -> str:
        """
        Faltet ['A','B','C'] zu 'A op (B op C)' (right_assoc=True)
        bzw. zu '(A op B) op C' (right_assoc=False).
        Bei leerer Liste liefert empty_stub (für OR: 1=0, für AND: 1=1).
        """
        preds = [p for p in preds if p and p.strip()]
        if not preds:
            return empty_stub
        if len(preds) == 1:
            return preds[0]
        if right_assoc:
            expr = preds[-1]
            for p in reversed(preds[:-1]):
                expr = f"({p} {op} {expr})"
            return expr
        else:
            expr = preds[0]
            for p in preds[1:]:
                expr = f"({expr} {op} {p})"
            return expr

    def events_by_period_and_keywords_coql(
            self, parent, account_id: str, start_iso: str, end_iso: str, keywords: list[str]
    ) -> list[dict]:
        """
        Holt Events via COQL:
          - What_Id = account_id
          - Start_DateTime BETWEEN start_iso AND end_iso
          - Event_Title LIKE '%kw%'
          - nur 'durchgeführt'
        """

        def esc(s: str) -> str:  # COQL: single quotes doppeln
            return s.replace("'", "''")

        def or_event_title_like(keywords: list[str]) -> str:
            preds = [f"Event_Title like '%{self._esc_sql(kw)}%'" for kw in keywords]
            # Rechtsassoziativ: A OR (B OR C)
            return self.fold_binary(preds, op="OR", right_assoc=True, empty_stub="1=0")

        # Verwendung im COQL-Querybau:
        or_kw = or_event_title_like(keywords)

        # KW-Teil als OR-Liste bauen
        #or_kw = " OR ".join([f"Event_Title like '%{esc(kw)}%'" for kw in keywords])
        if not or_kw:
            or_kw = "1=1"  # falls leer, alles nehmen (sollte nicht passieren)

        base = f"""
            SELECT id, Event_Title, Start_DateTime, End_DateTime, What_Id, Owner, Produkt
            FROM Events
            WHERE (Start_DateTime between '{esc(start_iso)}' and '{esc(end_iso)}') and ((What_Id = '{esc(account_id)}') and ({or_kw}))
            """
        # and (Start_DateTime between '{esc(start_iso)}' and '{esc(end_iso)}')
        #What_Id = '{esc(account_id)}' and ({or_kw}) and

        rows = self._coql_page(parent, base, limit=200, max_pages=10)
        # nur 'durchgeführt' + uniq nach id
        return list(rows)

    def events_grouped_by_topic_coql(self, parent, account_id: str, start_iso: str, end_iso: str) -> dict[
        str, list[dict]]:
        topics = {
            "kickoff": ["Kickoff", "Kick-off"],
            "jahresgespraech": ["Jahresgespräch", "Jahres Gespräch", "Jahresgespr"],
            "sensibilisierung": ["Sensibilisierung", "Awareness", "Schulung", "Training"],
            "statusgespraech": ["Quartalsgespräch", "Statusgespräch"]
        }
        grouped: dict[str, list[dict]] = {}
        from datetime import datetime, MINYEAR
        for key, kws in topics.items():
            evs = self.events_by_period_and_keywords_coql(parent, account_id, start_iso, end_iso, kws)

            def _dt(s):
                try:
                    return datetime.fromisoformat(s or "")
                except:
                    return None

            evs.sort(key=lambda e: (_dt(e.get("Start_DateTime")) or datetime(MINYEAR, 1, 1)))
            grouped[key] = evs
        return grouped

    def _related_list(self, parent, module: str, record_id: str, related: str,
                      per_page: int = 200, max_pages: int = 10) -> list[dict]:
        """
        Liest eine Related List seitenweise, z.B. Deals zu einem Account:
          /crm/v8/Accounts/{record_id}/Deals
        Gibt [] zurück, wenn 204 oder leer.
        """
        url = f"{self.base}/{module}/{record_id}/{related}"
        hdr = self._crm_headers(parent)
        out = []
        for page in range(1, max_pages + 1):
            def req():
                return requests.get(url, headers=hdr,
                                    params={"fields":"projektid,Produkt", "per_page": per_page, "page": page},
                                    timeout=30)

            r = self._do(parent, req)
            if r.status_code == 204 or not r.content:
                break
            data = r.json().get("data", [])
            if not data:
                break
            out.extend(data)
            if len(data) < per_page:
                break
        return out

    def _unique_preserve_order(self, items: list[str]) -> list[str]:
        """Dedupliziert bei Erhalt der Reihenfolge."""
        # OrderedDict.fromkeys bewahrt Reihenfolge und dedupliziert
        return list(OrderedDict.fromkeys([x for x in items if x]))

    def get_account_deal_project_ids(self, parent,
                                     account_id: str,
                                     products: List[str],
                                     project_field: str = "projektid"):
        """
        Holt alle Deals (Verkaufsprojekte) zu einem Account und extrahiert die
        hinterlegte Projects-ID (Feldname anpassbar).
        Ablauf:
          1) Related-List: /crm/v8/Accounts/{id}/Deals
          2) Fallback COQL: SELECT id, <project_field> FROM Deals WHERE Account_Name = '{account_id}'
             (mit Alternativ-Feldern, falls das Standardfeld fehlt)
        Ergebnis: Liste eindeutiger Project-IDs (Strings), Reihenfolge = erstes Auftreten.
        """
        # --- 1) Related-List ---
        deals = self._related_list(parent, "Accounts", account_id, "Deals")
        ids = []
        if deals:
            # primär gewünschtes Feld
            for d in deals:
                val = d.get(project_field)
                prod = d.get("Produkt")
                if val and prod in products:
                    ids.append(str(val).strip())

        return self._unique_preserve_order(ids)


    # -------------------- ZOHO PROJECTS --------------------

    def _proj_headers(self, parent) -> dict:
        return {"Authorization": "Zoho-oauthtoken " + parent.get_zoho_grant()}

    def list_projects_for_account(self, parent, portal_id: str, account_id: str) -> list[dict]:
        """
        Liefert Projekte (id, name) zu einem Kunden. Je nach eurer Datenpflege:
        - Entweder Mapping per benutzerdefiniertem Feld im Deal/Account (Project_ID).
        - Oder alle Projekte im Portal, die den Accountnamen im Titel tragen (Fallback).
        """
        url = f"{self.proj_base}/portal/{portal_id}/projects/"

        def req():
            return requests.get(url, headers=self._proj_headers(parent), params={"status": "active"}, timeout=30)

        data = self._do(parent, req).json()
        items = data.get("projects", [])
        # Einfacher Fallback: match über Account_Name im Projektnamen
        acc = self.get_account(parent, account_id)
        acc_name = (acc.get("Account_Name") if acc else "") or ""
        matched = [p for p in items if acc_name and acc_name.lower() in (p.get("name", "").lower())]
        return matched or items

    def get_tasklist_id_by_name(self, parent, portal_id: str, project_id: str, name: str) -> str | None:
        url = f"{self.proj_base}/portal/{portal_id}/projects/{project_id}/tasklists/"

        def req():
            return requests.get(url, headers=self._proj_headers(parent), timeout=30)

        for tl in self._do(parent, req).json().get("tasklists", []):
            if (tl.get("name") or "").strip().lower() == name.strip().lower():
                return tl.get("id")
        return None

    def list_tasks_in_tasklist(self, parent, portal_id: str, project_id: str, tasklist_id: str) -> list[dict]:
        url = f"{self.proj_base}/portal/{portal_id}/projects/{project_id}/tasklists/{tasklist_id}/tasks/"

        def req():
            return requests.get(url, headers=self._proj_headers(parent), params={"status": "all", "view": "all"}, timeout=30)

        items = self._do(parent, req).json().get("tasks", [])
        # normalize
        out = []
        for t in items:
            out.append({
                "id": t.get("id"),
                "title": t.get("name"),
                "status": t.get("status", {}).get("type") or t.get("status", {}).get("name"),
                "owner": (t.get("owner") or {}).get("name"),
                "created": (t.get("created_time_long_fmt") or t.get("created_time")),
                "closed": (t.get("closed_time_long_fmt") or t.get("closed_time")),
            })
        return out

    def collect_customer_inquiries(self, parent, project_ids: Iterable[str]) -> list[dict]:
        """Holt alle Tasks aus der Taskliste 'Kundenanfragen' für die gegebenen Projekte."""
        res = []
        portal_id = "actago"
        for pid in project_ids:
            tlid = self.get_tasklist_id_by_name(parent, portal_id, pid, "Kundenanfragen")
            if not tlid:
                continue
            tasks = self.list_tasks_in_tasklist(parent, portal_id, pid, tlid)
            for t in tasks:
                t2 = dict(t)
                t2["project_id"] = pid
                res.append(t2)
        return res

    # --- Kundensuche ---
    def zoho_functions_call(self, parent, fields: dict) -> dict:
        """
        Führt einen Zoho CRM Search-Call aus, inkl. Token-Refresh/Retry.

        Erwartete `fields` Keys:
            - module: Zoho-Modul, z. B. "Accounts"
            - field_name: Feldname, z. B. "Account_Name"
            - param: Suchparameter (String)

        Args:
            parent: Parent object
            fields: Parameter-Dict (module/field_name/param).

        Returns:
            JSON-Dict der Zoho-API Antwort mit Key "data".

        Raises:
            requests.HTTPError: Wenn nach Retry ein HTTP-Fehlerstatus verbleibt.
        """
        module = fields["module"]
        field_name = fields["field_name"]
        value = fields["param"]

        url = f"{self.base}/{module}/search"
        criteria = f"({field_name}:starts_with:{value})"

        def _do_request() -> requests.Response:
            grant = parent.get_zoho_grant()
            headers = {
                "Authorization": "Zoho-oauthtoken " + grant,
            }
            return requests.get(
                url,
                headers=headers,
                params={"criteria": criteria},
                timeout=30,
            )

        resp = parent._apicall(_do_request)

        if resp.status_code == 401:
            try:
                zoho_refresh(parent, parent.get_zoho_refresh())
            except Exception:
                pass
            resp = _do_request()
        elif resp.status_code == 204:
            return {"data": []}

        resp.raise_for_status()
        return resp.json()

    def get_myactago_nodeid(self, acc_id: int) -> int | None:
        base = f"""
            SELECT my_actago
            FROM Accounts
            WHERE id = {acc_id}
            """ # keine Injection möglich, da acc_id ein int sein muss

        response = self.coql(base)

        # Wenn mehr als ein Datensatz gefunden wurde, obwohl die
        # ID eigentlich eindeutig sein müsste, dann gib None zurück.
        # Wenn kein Datensatz gefunden wurde, gib auch None zurück.
        if len(response) != 1:
            return None

        url = response[0]["my_actago"]

        # Wenn noch keine URL eingetragen gib None zurück
        if url is None:
            return None

        node_id = int(url.split("/")[-1]) # extrahiere die node_id aus der URL
        return node_id

    def update_myactago_nodeid(self, acc_id: int, node_id: int):
        url = f'{self.base}/Accounts/{acc_id}'

        payload = {
            "data": [
                {
                    "my_actago": f'{self.my_actago_base}/{node_id}'
                }
            ]
        }

        r = self.s.put(
            url,
            json=payload,
            headers=self._h(),
            timeout=30,
        )
        r.raise_for_status()
        return r.json()

    def get(self, path: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        url = f"{self.base}/{path.lstrip('/')}"
        r = requests.get(url, headers=self._h(), params=params, timeout=30)
        if r.status_code >= 400:
            raise RuntimeError(f"Zoho GET failed {r.status_code}: {r.text}")
        if r.status_code == 204:
            return {"data": []}
        return r.json()

    def get_record_by_id(self, module: str, record_id: str, fields: Optional[List[str]] = None) -> Dict[str, Any]:
        params = {"fields": ",".join(fields)} if fields else None
        data = self.get(f"{module}/{record_id}", params=params)
        return (data.get("data") or [{}])[0]

    def get_related_records(
            self,
            related_list_api_name: str,
            parent_module: str,
            parent_id: str,
            fields: List[str],
            page: int = 1,
            per_page: int = 200,
    ) -> List[Dict[str, Any]]:
        # v6 erwartet i.d.R. fields
        params = {
            "fields": ",".join(fields),
            "page": page,
            "per_page": per_page,
        }
        data = self.get(f"{parent_module}/{parent_id}/{related_list_api_name}", params=params)
        return data.get("data") or []

    def get_record(self, parent, module: str, record_id: str, fields: list[str] | None = None) -> dict[str, Any]:
        url = f"{self.base}/{module}/{record_id}"
        params = {}
        if fields:
            params["fields"] = ",".join(fields)

        def req():
            return requests.get(
                url,
                headers=self._crm_headers(parent),
                params=params,
                timeout=30,
            )

        data = self._do(parent, req).json()
        rows = data.get("data", [])
        if not rows:
            raise ValueError(f"Kein Record gefunden: {module}/{record_id}")
        return rows[0]

    def list_records(
            self,
            parent,
            module: str,
            fields: list[str],
            per_page: int = 200,
            max_pages: int = 100,
    ) -> list[dict[str, Any]]:
        url = f"{self.base}/{module}"
        rows: list[dict[str, Any]] = []

        for page in range(1, max_pages + 1):
            def req():
                return requests.get(
                    url,
                    headers=self._crm_headers(parent),
                    params={
                        "fields": ",".join(fields),
                        "page": page,
                        "per_page": per_page,
                    },
                    timeout=30,
                )

            response = self._do(parent, req)
            if response.status_code == 204 or not response.content:
                break

            data = response.json().get("data") or []
            if not data:
                break

            rows.extend(data)
            if len(data) < per_page:
                break

        return rows

    @staticmethod
    def extract_zfs_file_id(response_json: dict) -> str:
        data = response_json.get("data") or []
        if not data:
            return ""

        details = (data[0] or {}).get("details") or {}
        return str(details.get("id") or "").strip()

    def upload_file_to_zfs(self, parent, file_path: str, upload_filename: str | None = None) -> dict:
        url = f"{self.base}/files"

        with open(file_path, "rb") as f:
            sent_filename = upload_filename or os.path.basename(file_path)
            files = {"file": (sent_filename, f)}

            def req():
                return requests.post(
                    url,
                    headers=self._crm_auth_headers(parent),
                    files=files,
                    timeout=120,
                )

            response = self._do(parent, req)

        response_json = response.json() if response.content else {}
        # Diese ID wird spaeter im Datei-Feld der Dokumentenversion gespeichert.
        file_id = self.extract_zfs_file_id(response_json)
        if not file_id:
            raise ZohoApiResponseError(
                f"Upload von {os.path.basename(file_path)} fehlgeschlagen: {response_json}"
            )

        return {
            "file_id": file_id,
            "response": response_json,
        }

    def download_zfs_file(self, parent, file_id: str) -> bytes:
        url = f"{self.base}/files"

        def req():
            return requests.get(
                url,
                headers=self._crm_auth_headers(parent),
                params={"id": file_id},
                timeout=120,
                allow_redirects=True,
            )

        response = self._do(parent, req)
        response.raise_for_status()
        return response.content

    def get_related_attachments(
            self,
            parent,
            entity: str,
            record_id: str,
            page: int = 1,
            per_page: int = 200,
    ) -> list[dict]:
        url = f"{self.base}/{entity}/{record_id}/Attachments"
        params = {
            "fields": "id,File_Name,$file_id",
            "page": page,
            "per_page": per_page,
        }

        def req():
            return requests.get(
                url,
                headers=self._crm_headers(parent),
                params=params,
                timeout=30,
            )

        resp = self._do(parent, req)
        if resp.status_code == 204 or not resp.content:
            return []

        data = resp.json()
        return data.get("data", [])

    def get_all_related_attachments(
            self,
            parent,
            entity: str,
            record_id: str,
            per_page: int = 200,
            max_pages: int = 50,
    ) -> list[dict]:
        attachments: list[dict] = []

        for page in range(1, max_pages + 1):
            rows = self.get_related_attachments(
                parent=parent,
                entity=entity,
                record_id=record_id,
                page=page,
                per_page=per_page,
            )
            if not rows:
                break

            attachments.extend(rows)
            if len(rows) < per_page:
                break

        return attachments

    def download_attachment(
            self,
            parent,
            module: str,
            record_id: str,
            attachment_id: str,
    ) -> bytes:
        url = f"{self.base}/{module}/{record_id}/Attachments/{attachment_id}"

        def req():
            return requests.get(
                url,
                headers=self._crm_headers(parent),
                timeout=60,
                allow_redirects=True,
            )

        resp = self._do(parent, req)

        resp.raise_for_status()
        return resp.content

    def delete_attachment(self, parent, module: str, record_id: str, attachment_id: str) -> dict:
        url = f"{self.base}/{module}/{record_id}/Attachments/{attachment_id}"

        def req():
            return requests.delete(
                url,
                headers=self._crm_auth_headers(parent),
                timeout=60,
                allow_redirects=True,
            )

        resp = self._do(parent, req)
        resp.raise_for_status()
        return resp.json()

    def upload_attachment(
            self,
            parent,
            module: str,
            record_id: str,
            file_path: str,
            upload_filename: str | None = None,
    ) -> dict:
        url = f"{self.base}/{module}/{record_id}/Attachments"

        with open(file_path, "rb") as f:
            sent_filename = upload_filename or os.path.basename(file_path)

            files = {
                "file": (sent_filename, f)
            }

            def req():
                return requests.post(
                    url,
                    headers=self._crm_auth_headers(parent),
                    files=files,
                    timeout=60,
                )

            resp = self._do(parent, req)
            resp.raise_for_status()
            return resp.json()

    def get_modules(self, parent) -> list[dict[str, Any]]:
        url = f"{self.base}/settings/modules"

        def req():
            return requests.get(url, headers=self._crm_headers(parent), timeout=30)

        return self._do(parent, req).json().get("modules", [])

    def get_fields(self, parent, module: str) -> list[dict[str, Any]]:
        url = f"{self.base}/settings/fields"
        params = {
            "module": module,
            "type": "all",
        }

        def req():
            return requests.get(
                url,
                headers=self._crm_headers(parent),
                params=params,
                timeout=30,
            )

        return self._do(parent, req).json().get("fields", [])

    def get_dokumentierte_information(self, parent, acc_id: int) -> list[dict]:
        base_query = (
            "select id, Doc_ID, Name, DS, erstellt, freigegeben, " # TODO: Feld "IS" api namen umbenennen, da ein sql keyword -> syntax error
            "interne_Version, Version "
            "from Dokumentierte_Information "
            f"where Kunde = '{acc_id}' and (Version is not null and interne_Version is not null) "
        )

        a = self.crm_coql_paginated(parent, base_query, batch_size=200)
        return a

    def create_dokumentierte_information_record(self, parent, payload: dict) -> dict:
        url = f"{self.base}/Dokumentierte_Information"

        def req():
            return requests.post(
                url,
                headers=self._crm_headers(parent),
                json=payload,
                timeout=30,
            )

        response = self._do(parent, req)
        return response.json() if response.content else {}

    def find_dokumentierte_information_record(self, parent, acc_id: str, document_name: str) -> dict | None:
        """
        Sucht bestehenden Datensatz für Mandant + Dokumentname.
        """
        safe_name = document_name.replace("'", "\\'")
        query = (
            "SELECT id, Name, interne_Version, Version "
            "FROM Dokumentierte_Information "
            f"WHERE Kunde = '{acc_id}' AND Name = '{safe_name}' "
            "LIMIT 0, 1"
        )

        result = self.crm_coql(parent, query)
        return result[0] if result else None

    def update_record(self, parent, module: str, record_id: str, payload: dict) -> dict:
        """
        Updated einen bestehenden Datensatz in einem beliebigen Modul.
        """
        url = f"{self.base}/{module}"

        def req():
            return requests.put(
                url,
                headers=self._crm_headers(parent),
                json={
                    "data": [
                        {
                            "id": record_id,
                            **payload,
                        }
                    ]
                },
                timeout=30,
            )

        response = self._do(parent, req)
        return response.json() if response.content else {}

    # Zoho erlaubt höchstens 500 Datensätze je Tag-Anfrage
    TAG_BATCH_SIZE = 500

    def _change_tags(self, parent, module: str, action: str, record_ids: list[str], tag_names: list[str]) -> list[dict]:
        """Tags an Datensätzen setzen ("add_tags") oder entfernen ("remove_tags").

        Die Tags werden über ihren Namen angegeben. Gibt die Antworten je Block
        zurück (höchstens 500 Datensätze je Anfrage).
        """
        url = f"{self.base}/{module}/actions/{action}"
        ids = [str(record_id) for record_id in record_ids if str(record_id or "").strip()]
        tags = [{"name": str(name).strip()} for name in tag_names if str(name or "").strip()]
        results: list[dict] = []
        if not ids or not tags:
            return results

        for start in range(0, len(ids), self.TAG_BATCH_SIZE):
            payload = {"tags": tags, "ids": ids[start:start + self.TAG_BATCH_SIZE]}

            def req(payload=payload):
                return requests.post(
                    url,
                    headers=self._crm_headers(parent),
                    json=payload,
                    timeout=30,
                )

            response = self._do(parent, req)
            results.append(response.json() if response.content else {})
        return results

    def add_tags(self, parent, module: str, record_ids: list[str], tag_names: list[str]) -> list[dict]:
        return self._change_tags(parent, module, "add_tags", record_ids, tag_names)

    def remove_tags(self, parent, module: str, record_ids: list[str], tag_names: list[str]) -> list[dict]:
        return self._change_tags(parent, module, "remove_tags", record_ids, tag_names)

    def delete_record(self, parent, module: str, record_id: str) -> dict:
        """
        Löscht einen bestehenden Datensatz in einem beliebigen Modul.
        """
        url = f"{self.base}/{module}/{record_id}"

        def req():
            return requests.delete(
                url,
                headers=self._crm_headers(parent),
                timeout=30,
            )

        response = self._do(parent, req)
        return response.json() if response.content else {}

    def create_record(self, parent, module: str, payload: dict) -> dict:
        """
        Erstellt einen Datensatz in einem beliebigen CRM-Modul.
        """
        url = f"{self.base}/{module}"

        def req():
            return requests.post(
                url,
                headers=self._crm_headers(parent),
                json={"data": [payload]},
                timeout=30,
            )

        response = self._do(parent, req)
        response_json = response.json() if response.content else {}
        self._raise_for_zoho_data_errors(
            response_json,
            action_label=f"Anlegen in {module}",
        )
        return response_json

    def find_record_by_name(self, parent, module: str, name: str, name_field: str = "Name") -> dict | None:
        """
        Sucht einen bestehenden Datensatz per exaktem Namen.
        """
        safe_name = self._esc_sql(name)
        query = (
            f"SELECT id, {name_field} "
            f"FROM {module} "
            f"WHERE {name_field} = '{safe_name}' "
            "LIMIT 0, 1"
        )

        result = self.crm_coql(parent, query)
        return result[0] if result else None

    def find_or_create_backoffice_document(self, parent, document_name: str) -> dict:
        existing = self.find_record_by_name(parent, "BackofficeDokumente", document_name, "Name")
        if existing:
            return existing

        response = self.create_record(parent, "BackofficeDokumente", {"Name": document_name})
        row = (response.get("data") or [{}])[0]
        details = row.get("details") or {}
        record_id = details.get("id")
        if not record_id:
            raise ZohoApiResponseError(
                f"Anlegen in BackofficeDokumente fehlgeschlagen: keine ID in Antwort {response}"
            )
        return {
            "id": str(record_id),
            "Name": document_name,
        }

    def get_picklist(self, parent, module: str, fields: list[str] | None = None) -> list[dict]:
        url = f"{self.base}/settings/fields?module={module}"

        def req():
            return requests.get(
                url,
                headers=self._crm_headers(parent),
                timeout=30,
            )

        r = self._do(parent, req)
        json_response = r.json() if r.content else {}

        response_fields = json_response.get("fields", [])
        wanted_fields = set(fields or [])

        result = []

        for field in response_fields:
            api_name = field.get("api_name")

            if wanted_fields and api_name not in wanted_fields:
                continue

            pick_list_values = field.get("pick_list_values", []) or []

            options = []
            for value in pick_list_values:
                options.append(
                    {
                        "display_value": value.get("display_value"),
                        "actual_value": value.get("actual_value"),
                        "sequence_number": value.get("sequence_number"),
                    }
                )

            result.append(
                {
                    "api_name": api_name,
                    "display_name": field.get("display_label") or field.get("field_label"),
                    "options": options,
                }
            )

        return result

    def get_version_history(self, parent, document_name: str) -> list[dict] | None:
        """
        Sucht bestehenden Datensatz für Mandant + Dokumentname.
        """
        document = self.find_record_by_name(parent, "BackofficeDokumente", document_name, "Name")
        document_id = str((document or {}).get("id") or "").strip()
        if not document_id:
            return None

        rows = self.list_records(
            parent,
            "Dokumentenversionen",
            ["id", "Versionsbeschreibung", "Versionsnummer", "Created_Time", "Dokument"],
        )

        result = []
        for row in rows:
            row_document = row.get("Dokument") or {}
            row_document_id = str(row_document.get("id") or "").strip()
            if row_document_id == document_id:
                result.append(row)

        return result if result else None

    def create_version_history_entry(
            self,
            parent,
            document_name: str,
            version: str,
            beschreibung: str,
            document_id: str | None = None,
            file_id: str | None = None,
    ) -> dict:
        url = f"{self.base}/Dokumentenversionen"

        row = {
            "Name": document_name,
            "Versionsbeschreibung": beschreibung,
            "Versionsnummer": version,
        }
        if document_id:
            row["Dokument"] = document_id
        if file_id:
            row["Datei"] = [{"File_Id__s": file_id}]

        payload = {"data": [row]}

        def req():
            return requests.post(
                url,
                headers=self._crm_headers(parent),
                json=payload,
                timeout=30,
            )

        response = self._do(parent, req)
        response_json = response.json() if response.content else {}
        self._raise_for_zoho_data_errors(
            response_json,
            action_label="Anlegen des Versionsverlaufs",
        )
        return response_json

    def get_berater_from_nodeid(self, parent, nodeid):
        query = (
            f"SELECT Berater_DSB, Berater_ISB "
            f"FROM Accounts "
            f"WHERE my_actago = 'https://my.actago.de/node/{nodeid}' "
            "LIMIT 0, 1"
        )

        result = self.crm_coql(parent, query)
        return result[0] if result else None
