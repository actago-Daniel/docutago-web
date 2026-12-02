"""Read-only client for Zoho Projects tasks used by Qualitago."""

from __future__ import annotations

import os
import threading
import time
from datetime import date
from typing import Any, Callable

import requests

from core.qm.projects_task_cache import ProjectsTaskCache


class ZohoProjectsApiError(RuntimeError):
    """Raised when Zoho Projects cannot be read safely."""


class ZohoProjectsReader:
    """Loads tasks for a Projects project using the existing Zoho OAuth token.

    Erfolgreich geladene Aufgaben werden standardmaessig fuer den jeweiligen
    Kalendertag lokal gespeichert. Dadurch wird dasselbe Projects-Projekt pro
    PC und Tag hoechstens einmal ueber die Projects-API gelesen - auch wenn die
    manuelle Mandantenpruefung und die Portfolioansicht nacheinander laufen.
    """

    DEFAULT_API_BASE = "https://projectsapi.zoho.eu/restapi"
    DEFAULT_REQUEST_INTERVAL_SECONDS = 1.25
    DEFAULT_PAGE_SIZE = 200

    def __init__(
        self,
        access_token_getter: Callable[[], str],
        *,
        portal_id: str | None = None,
        api_base: str | None = None,
        request_interval_seconds: float | None = None,
        timeout_seconds: float = 30.0,
        session: requests.Session | None = None,
        task_cache: ProjectsTaskCache | None = None,
        cache_enabled: bool | None = None,
        business_date_getter: Callable[[], date] | None = None,
    ) -> None:
        self._access_token_getter = access_token_getter
        self._portal_id = str(
            portal_id or os.getenv("ZOHO_PROJECTS_PORTAL_ID", "")
        ).strip() or None
        self.api_base = str(
            api_base or os.getenv("ZOHO_PROJECTS_API_BASE", self.DEFAULT_API_BASE)
        ).rstrip("/")
        interval_value = (
            request_interval_seconds
            if request_interval_seconds is not None
            else float(
                os.getenv(
                    "QUALITAGO_PROJECTS_REQUEST_INTERVAL",
                    str(self.DEFAULT_REQUEST_INTERVAL_SECONDS),
                )
            )
        )
        self.request_interval_seconds = max(0.0, float(interval_value))
        self.timeout_seconds = max(1.0, float(timeout_seconds))
        self.session = session or requests.Session()
        self._last_request_monotonic = 0.0
        self._request_lock = threading.Lock()
        self._business_date_getter = business_date_getter or date.today

        if cache_enabled is None:
            cache_enabled = _environment_flag(
                "QUALITAGO_PROJECTS_DAILY_CACHE",
                default=True,
            )
        self.cache_enabled = bool(cache_enabled)
        self.task_cache = task_cache or (
            ProjectsTaskCache.default() if self.cache_enabled else None
        )

    @property
    def portal_id(self) -> str:
        if self._portal_id is None:
            self._portal_id = self._discover_portal_id()
        return self._portal_id

    def load_project_tasks(
        self,
        project_id: str,
        *,
        include_subtasks: bool = True,
        cancel_flag: Callable[[], bool] | None = None,
        force_refresh: bool = False,
        business_date: date | None = None,
    ) -> tuple[dict[str, Any], ...]:
        """Returns all readable tasks for one numeric Projects project ID.

        Ohne ``force_refresh`` wird zuerst der lokale Tagescache geprueft. Ein
        Cache-Treffer benoetigt weder OAuth-Token noch Projects-API-Aufruf.
        """

        normalized_project_id = str(project_id or "").strip()
        if not normalized_project_id.isdigit():
            raise ValueError("Die Zoho-Projects-Projekt-ID muss rein numerisch sein.")

        effective_date = business_date or self._business_date_getter()
        if self.cache_enabled and self.task_cache is not None and not force_refresh:
            cached = self.task_cache.load(
                effective_date,
                normalized_project_id,
                include_subtasks=include_subtasks,
            )
            if cached is not None:
                return cached.tasks

        cancelled = cancel_flag or (lambda: False)
        rows: list[dict[str, Any]] = []
        index = 1
        page_size = self.DEFAULT_PAGE_SIZE

        while not cancelled():
            payload = self._get_json(
                f"/portal/{self.portal_id}/projects/{normalized_project_id}/tasks/",
                params={
                    "index": index,
                    "range": page_size,
                    "all_tasks": "true" if include_subtasks else "false",
                    "sort_column": "created_time",
                    "sort_order": "ascending",
                },
            )
            page = payload.get("tasks", ()) if isinstance(payload, dict) else ()
            if not isinstance(page, list):
                raise ZohoProjectsApiError(
                    "Zoho Projects lieferte fuer die Aufgaben keine gueltige Liste."
                )
            rows.extend(dict(task) for task in page if isinstance(task, dict))
            if len(page) < page_size:
                break
            index += page_size

        result = tuple(rows)
        # Abgebrochene oder nur teilweise geladene Antworten niemals speichern.
        if (
            not cancelled()
            and self.cache_enabled
            and self.task_cache is not None
        ):
            self.task_cache.save(
                effective_date,
                normalized_project_id,
                result,
                include_subtasks=include_subtasks,
            )
        return result

    def _discover_portal_id(self) -> str:
        payload = self._get_json("/portals/")
        portals = payload.get("portals", ()) if isinstance(payload, dict) else ()
        if not isinstance(portals, list) or not portals:
            raise ZohoProjectsApiError(
                "Kein Zoho-Projects-Portal gefunden. "
                "ZOHO_PROJECTS_PORTAL_ID kann alternativ gesetzt werden."
            )
        portal_id = str(portals[0].get("id") or "").strip()
        if not portal_id:
            raise ZohoProjectsApiError("Das gefundene Projects-Portal besitzt keine ID.")
        return portal_id

    def _get_json(self, path: str, *, params: dict[str, Any] | None = None) -> Any:
        token = str(self._access_token_getter() or "").strip()
        if not token:
            raise ZohoProjectsApiError("Kein Zoho-OAuth-Token verfuegbar.")

        self._throttle()
        url = f"{self.api_base}{path}"
        response = self.session.get(
            url,
            params=params,
            headers={"Authorization": f"Zoho-oauthtoken {token}"},
            timeout=self.timeout_seconds,
        )
        if response.status_code in {401, 403}:
            raise ZohoProjectsApiError(
                "Zoho Projects verweigert den Zugriff. Pruefe die OAuth-Scopes "
                "ZohoProjects.portals.READ und ZohoProjects.tasks.READ und melde dich neu an."
            )
        if response.status_code == 429:
            raise ZohoProjectsApiError(
                "Zoho Projects API-Limit erreicht. Der letzte Tages-Snapshot bleibt erhalten."
            )
        if not response.ok:
            detail = response.text[:500].strip()
            raise ZohoProjectsApiError(
                f"Zoho Projects antwortete mit HTTP {response.status_code}: {detail}"
            )
        try:
            return response.json()
        except ValueError as exc:
            raise ZohoProjectsApiError(
                "Zoho Projects lieferte keine gueltige JSON-Antwort."
            ) from exc

    def _throttle(self) -> None:
        with self._request_lock:
            now = time.monotonic()
            remaining = self.request_interval_seconds - (
                now - self._last_request_monotonic
            )
            if remaining > 0:
                time.sleep(remaining)
            self._last_request_monotonic = time.monotonic()


def _environment_flag(name: str, *, default: bool) -> bool:
    value = os.getenv(name, "").strip().casefold()
    if not value:
        return default
    return value not in {"0", "false", "no", "off", "nein"}
