"""Ausschliesslich lesender Zoho-Zugriff fuer den lokalen Qualitago-Bereich."""

from __future__ import annotations

from collections import defaultdict
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, as_completed, wait
from dataclasses import dataclass
from datetime import date, datetime, timedelta
import logging
import re
from sqlite3 import Error as SQLiteError
import threading
import time
from typing import Any, Callable, Iterable
import unicodedata

from core.qm.calls_cache import CallsCache

LOGGER = logging.getLogger(__name__)

# Ordnerpfade in my.actago (DRACOON), Vergleich erfolgt ohne Groß-/Kleinschreibung.
MYACTAGO_DSB_MEASURE_PLAN_PATH = ("Datenschutz", "04. TOM", "4.1 Maßnahmenpläne")
MYACTAGO_ISB_MEASURE_PLAN_PATH = ("Informationssicherheit", "05. Maßnahmenplan")
MYACTAGO_GAP_FOLDER_NAMES = (
    "13-1_Compliance-Tool",
    "13-2_Begehungsprotokolle",
    "13-3_Mitschriften",
)
from core.qm.criteria import (
    ContactCheckResult,
    RelevantSalesProject,
    TrafficLight,
    evaluate_authority_notification_task,
    evaluate_advisor_change_meeting,
    evaluate_customer_inquiries,
    evaluate_customer_follow_up_status,
    evaluate_customer_facilities,
    evaluate_customer_offboarding,
    evaluate_lsi_seal,
    evaluate_measure_plan_file,
    evaluate_customer_document_filing,
    normalize_product,
    product_filter_clause,
    evaluate_gap_analysis_documents,
    evaluate_annual_meeting_duration,
    evaluate_first_annual_meeting,
    evaluate_flat_documents,
    evaluate_initial_meeting_duration,
    evaluate_initial_phone_call,
    evaluate_initial_effort_task,
    evaluate_result_presentation_meeting,
    evaluate_regular_annual_meeting,
    evaluate_regular_document_review,
    evaluate_regular_webcheck_review,
    evaluate_kickoff_gap_task,
    evaluate_webcheck_task,
    evaluate_regular_customer_contact,
    select_relevant_sales_projects,
    _as_date,
)


@dataclass(frozen=True)
class AccountSearchResult:
    account_id: str
    account_name: str


@dataclass(frozen=True)
class AccountContactSnapshot:
    account_id: str
    account_name: str
    advisor_dsb: str | None
    advisor_isb: str | None
    deals: tuple[dict[str, Any], ...]
    meetings: tuple[dict[str, Any], ...]
    advisor_change_dsb_at: date | None = None
    advisor_change_isb_at: date | None = None
    lsi_seal_granted_at: date | None = None
    lsi_seal_valid_until: date | None = None
    customer_type: str | None = None
    facility_count: int | None = None
    measure_plan_dsb_file_count: int | None = None
    measure_plan_isb_file_count: int | None = None
    gap_compliance_file_count: int | None = None
    gap_protocol_file_count: int | None = None
    gap_notes_file_count: int | None = None
    word_document_file_count: int | None = None
    # #36346 Punkt 6: Word-Dateien getrennt nach Datenschutz/Informationssicherheit
    word_document_file_count_dsb: int | None = None
    word_document_file_count_isb: int | None = None
    word_document_files_dsb: tuple[str, ...] = ()
    word_document_files_isb: tuple[str, ...] = ()
    myactago_error: str | None = None
    calls: tuple[dict[str, Any], ...] = ()
    project_tasks: tuple[tuple[str, tuple[dict[str, Any], ...]], ...] = ()
    project_task_errors: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class ProjectContactEvaluation:
    account_id: str
    account_name: str
    advisor_name: str | None
    project: RelevantSalesProject
    check: ContactCheckResult
    notes: tuple[str, ...]
    criterion_id: str = "13"
    criterion_name: str = "Regelmäßiger Kundenkontakt"
    # Abgehakt-Status (Feedback A3); wird beim Anzeigen aus der gemeinsamen
    # Abhak-Datei gesetzt und nicht im Tagesstand gespeichert.
    acknowledged: bool = False
    acknowledged_by: str | None = None
    acknowledged_at: str | None = None
    acknowledged_comment: str | None = None


@dataclass(frozen=True)
class ActivePortfolioProject:
    """Ein laufendes DSB-/ISB-Verkaufsprojekt inklusive QM-Ergebnissen."""

    account_id: str
    account_name: str
    advisor_name: str | None
    project: RelevantSalesProject
    evaluations: tuple[ProjectContactEvaluation, ...]
    overall_traffic_light: TrafficLight | None

    @property
    def warning_status(self) -> str | None:
        return self.project.warning_status


@dataclass(frozen=True)
class ActivePortfolioSnapshot:
    projects: tuple[ActivePortfolioProject, ...]
    results: tuple[ProjectContactEvaluation, ...]
    source_deal_count: int
    loaded_account_count: int
    skipped_deal_count: int
    cancelled: bool
    loaded_at: datetime
    # Zuordnungen je Berater (Name, Accounts mit Berater_DSB, Accounts mit
    # Berater_ISB) aus dem CRM zum Zeitpunkt des Tageslaufs; leer bei alten
    # Tagesständen oder wenn die Abfrage nicht möglich war.
    advisor_assignments: tuple[tuple[str, int, int], ...] = ()
    advisor_assignments_source: str = ""
    # Bereichsleitung: Zuordnungen je Bereichsleiter (Name, Accounts mit
    # Berater_DSB, Accounts mit Berater_ISB) aus dem Account-Feld
    # "Bereichsleiter" sowie die Zuordnung Account-ID -> Bereichsleiter für
    # die laufenden Projekte. ``area_lead_field`` nennt das gefundene Feld.
    area_lead_assignments: tuple[tuple[str, int, int], ...] = ()
    area_leads_by_account: tuple[tuple[str, str], ...] = ()
    area_lead_field: str = ""


ProgressCallback = Callable[[int], None]
StatusCallback = Callable[[str], None]
CancelCallback = Callable[[], bool]


class QualitagoZohoReader:
    """Fuehrt nur COQL-Leseabfragen ueber den vorhandenen Zoho-Client aus."""

    # Kleinere Seiten antworten in Zoho deutlich zuverlässiger als die
    # maximale COQL-Seitengröße; die Fortsetzung erfolgt über die Deal-ID.
    DEAL_PAGE_SIZE = 500
    STAGE_DEAL_LIMIT = 2000
    EVENT_PAGE_SIZE = 2000
    EVENT_ACCOUNT_BATCH_SIZE = 100
    ACCOUNT_BATCH_SIZE = 100
    OFFBOARDING_MEETING_LOOKAHEAD_DAYS = 90
    FACILITY_RELEVANT_TYPES = frozenset({
        "entsorger/versorger", "klinikum", "kommunalunternehmen", "kommune",
        "landratsamt", "schulverband", "verband", "caritasverband",
        "kirchliche trägerschaft", "unternehmen",
    })

    def __init__(self, crm, parent, projects_reader=None, calls_cache=None, dracoon_client=None) -> None:
        self.crm = crm
        self.parent = parent
        self.projects_reader = projects_reader
        self.calls_cache = calls_cache or CallsCache.default()
        self.dracoon_client = dracoon_client

    def search_accounts(
        self,
        search_term: str,
        *,
        limit: int = 25,
    ) -> tuple[AccountSearchResult, ...]:
        """Sucht Accounts per ID oder Teilname, ohne CRM-Daten zu veraendern."""

        normalized_term = str(search_term or "").strip()
        if not normalized_term:
            raise ValueError("Bitte einen Mandantennamen oder eine Account-ID eingeben.")
        if len(normalized_term) > 100:
            raise ValueError("Der Suchbegriff darf hoechstens 100 Zeichen lang sein.")

        normalized_limit = max(1, min(int(limit), 25))
        if normalized_term.isdigit():
            condition = f"id = '{normalized_term}'"
        else:
            if len(normalized_term) < 2:
                raise ValueError("Fuer die Namenssuche bitte mindestens zwei Zeichen eingeben.")
            escaped_term = _escape_coql_text(normalized_term)
            condition = f"Account_Name like '%{escaped_term}%'"

        rows = self.crm.crm_coql(
            self.parent,
            "SELECT id, Account_Name FROM Accounts "
            f"WHERE {condition} ORDER BY Account_Name ASC LIMIT {normalized_limit}",
        )
        results = (
            AccountSearchResult(
                account_id=str(row.get("id") or "").strip(),
                account_name=str(row.get("Account_Name") or "").strip(),
            )
            for row in rows
        )
        return tuple(
            result
            for result in results
            if result.account_id.isdigit() and result.account_name
        )

    def load_account_contact_snapshot(
        self,
        account_id: str,
        *,
        as_of: datetime | None = None,
    ) -> AccountContactSnapshot:
        normalized_id = _validated_account_id(account_id)
        cutoff = (as_of or datetime.now().astimezone()).astimezone()
        meeting_cutoff_iso = (
            cutoff + timedelta(days=self.OFFBOARDING_MEETING_LOOKAHEAD_DAYS)
        ).isoformat(timespec="seconds")

        account_rows = self.crm.crm_coql(
            self.parent,
            "SELECT id, Account_Name, Berater_DSB, Berater_ISB FROM Accounts "
            f"WHERE id = '{normalized_id}'",
        )
        if not account_rows:
            raise LookupError(f"Zoho-Account {normalized_id} wurde nicht gefunden.")

        deals = self.crm.crm_coql(
            self.parent,
            "SELECT id, Deal_Name, Account_Name, Produkt, Stage, Closing_Date, "
            "gek_ndigt_zum, Vertragsende, projektid FROM Deals "
            f"WHERE Account_Name = '{normalized_id}'",
        )
        meetings = self.crm.crm_coql(
            self.parent,
            "SELECT id, Event_Title, Start_DateTime, End_DateTime, Owner, What_Id, Produkt FROM Events "
            "WHERE ((Start_DateTime between '1900-01-01T00:00:00+01:00' "
            f"and '{meeting_cutoff_iso}') and (What_Id = '{normalized_id}')) "
            "ORDER BY Start_DateTime DESC LIMIT 200",
        )
        calls = self._load_calls_for_accounts(
            (normalized_id,),
            cutoff=cutoff,
            business_date=cutoff.date(),
            cancel_flag=lambda: False,
            status_cb=lambda _text: None,
            progress_cb=lambda _value: None,
        ).get(normalized_id, [])

        project_tasks, project_task_errors = self._load_tasks_for_deals(tuple(deals))
        account = account_rows[0]
        advisor_change_dates = self._load_advisor_change_dates((normalized_id,))
        advisor_change_dsb_at, advisor_change_isb_at = advisor_change_dates.get(
            normalized_id, (None, None)
        )
        lsi_seal_dates = self._load_lsi_seal_dates((normalized_id,))
        lsi_seal_granted_at, lsi_seal_valid_until = lsi_seal_dates.get(
            normalized_id, (None, None)
        )
        customer_information = self._load_customer_information((normalized_id,))
        customer_type, facility_count = customer_information.get(normalized_id, (None, None))
        myactago_counts = self._load_myactago_file_counts({normalized_id: {"DSB", "ISB"}})
        measure_plan_dsb_counts = {
            normalized_id: myactago_counts.get(normalized_id, {}).get("DSB")
        }
        measure_plan_isb_counts = {
            normalized_id: myactago_counts.get(normalized_id, {}).get("ISB")
        }
        gap_document_counts = {
            normalized_id: myactago_counts.get(normalized_id, {}).get("GAP", (None, None, None))
        }
        return AccountContactSnapshot(
            account_id=normalized_id,
            account_name=str(account.get("Account_Name") or "").strip(),
            advisor_dsb=_extract_advisor_name(account.get("Berater_DSB")),
            advisor_isb=_extract_advisor_name(account.get("Berater_ISB")),
            deals=tuple(deals),
            meetings=tuple(meetings),
            advisor_change_dsb_at=advisor_change_dsb_at,
            advisor_change_isb_at=advisor_change_isb_at,
            lsi_seal_granted_at=lsi_seal_granted_at,
            lsi_seal_valid_until=lsi_seal_valid_until,
            customer_type=customer_type,
            facility_count=facility_count,
            measure_plan_dsb_file_count=measure_plan_dsb_counts.get(normalized_id),
            measure_plan_isb_file_count=measure_plan_isb_counts.get(normalized_id),
            gap_compliance_file_count=gap_document_counts.get(normalized_id, (None, None, None))[0],
            gap_protocol_file_count=gap_document_counts.get(normalized_id, (None, None, None))[1],
            gap_notes_file_count=gap_document_counts.get(normalized_id, (None, None, None))[2],
            word_document_file_count=myactago_counts.get(normalized_id, {}).get("WORD"),
            word_document_file_count_dsb=myactago_counts.get(normalized_id, {}).get("WORD_DSB"),
            word_document_file_count_isb=myactago_counts.get(normalized_id, {}).get("WORD_ISB"),
            word_document_files_dsb=tuple(myactago_counts.get(normalized_id, {}).get("WORD_FILES_DSB") or ()),
            word_document_files_isb=tuple(myactago_counts.get(normalized_id, {}).get("WORD_FILES_ISB") or ()),
            myactago_error=myactago_counts.get(normalized_id, {}).get("ERROR"),
            calls=tuple(calls),
            project_tasks=tuple((key, tuple(value)) for key, value in project_tasks.items()),
            project_task_errors=tuple(project_task_errors.items()),
        )

    def load_active_contract_portfolio(
        self,
        *,
        today: date | None = None,
        as_of: datetime | None = None,
        progress_cb: ProgressCallback | None = None,
        status_cb: StatusCallback | None = None,
        cancel_flag: CancelCallback | None = None,
    ) -> ActivePortfolioSnapshot:
        """Laedt das komplette aktive DSB-/ISB-Portfolio und wertet Regeln 2/13 aus.

        Die Abfrage ist ausschliesslich lesend. Verkaufsprojekte werden ueber
        COQL paginiert geladen. Account-Felder werden ueber den bestehenden
        ``Account_Name``-Lookup in derselben Deal-Abfrage gelesen. Meetings
        werden anschliessend fuer maximal 100 Accounts pro COQL-Kriterium
        paginiert geladen.
        """

        progress = progress_cb or (lambda _value: None)
        status = status_cb or (lambda _text: None)
        cancelled = cancel_flag or (lambda: False)
        reference_date = today or date.today()
        cutoff = (as_of or datetime.now().astimezone()).astimezone()

        timer = _PhaseTimer("Qualitago-Laden")
        timer.phase("CRM-Verkaufsprojekte")
        status("DSB-/ISB-Verkaufsprojekte werden aus Zoho CRM gelesen ...")
        progress(2)
        deal_rows = self._load_portfolio_deals(cancelled, status, progress)
        if not deal_rows and not cancelled():
            raise RuntimeError(
                "Keine DSB-/ISB-Verkaufsprojekte aus Zoho CRM erhalten. "
                + self._describe_empty_portfolio()
            )
        if cancelled():
            return ActivePortfolioSnapshot(
                projects=(),
                results=(),
                source_deal_count=len(deal_rows),
                loaded_account_count=0,
                skipped_deal_count=0,
                cancelled=True,
                loaded_at=datetime.now().astimezone(),
            )

        progress(25)
        grouped_deals: dict[str, list[dict[str, Any]]] = defaultdict(list)
        account_metadata: dict[str, tuple[str, str | None, str | None]] = {}
        skipped_deals = 0

        for row in deal_rows:
            account_id = _lookup_id(row.get("Account_Name"))
            if not account_id:
                skipped_deals += 1
                continue
            account_name = str(
                row.get("Account_Name.Account_Name")
                or _lookup_name(row.get("Account_Name"))
                or account_id
            ).strip()
            advisor_dsb = _extract_advisor_name(row.get("Account_Name.Berater_DSB"))
            advisor_isb = _extract_advisor_name(row.get("Account_Name.Berater_ISB"))
            grouped_deals[account_id].append(dict(row))
            account_metadata[account_id] = (account_name, advisor_dsb, advisor_isb)

        timer.phase("Account-Stammdaten")
        status("Account-Stammdaten werden gelesen ...")
        loaded_metadata = self._load_account_metadata(
            tuple(grouped_deals), status_cb=status
        )
        for account_id, metadata in loaded_metadata.items():
            old_name, old_dsb, old_isb = account_metadata.get(account_id, (account_id, None, None))
            account_metadata[account_id] = (
                metadata[0] or old_name,
                metadata[1] or old_dsb,
                metadata[2] or old_isb,
            )

        relevant_account_ids: list[str] = []
        for account_id, deals in grouped_deals.items():
            selection = select_relevant_sales_projects(deals, today=reference_date)
            if selection.eligible:
                relevant_account_ids.append(account_id)

        timer.phase("Beraterwechsel")
        status("Beraterwechsel werden gelesen ...")
        advisor_change_dates = self._load_advisor_change_dates(relevant_account_ids)
        timer.phase("LSI-Siegel")
        status("LSI-Siegeldaten werden gelesen ...")
        lsi_seal_dates = self._load_lsi_seal_dates(relevant_account_ids)
        timer.phase("Einrichtungen")
        status("Einrichtungen werden gelesen ...")
        customer_information = self._load_customer_information(relevant_account_ids)
        isb_account_ids = tuple(
            account_id for account_id, deals in grouped_deals.items()
            if account_id in relevant_account_ids
            and any(project.product == "ISB" for project in select_relevant_sales_projects(
                deals, today=reference_date
            ).projects)
        )
        dsb_account_ids = tuple(
            account_id for account_id, deals in grouped_deals.items()
            if account_id in relevant_account_ids
            and any(project.product == "DSB" for project in select_relevant_sales_projects(
                deals, today=reference_date
            ).projects)
        )
        account_products = {
            account_id: {
                product for product in ("DSB", "ISB")
                if account_id in (
                    dsb_account_ids if product == "DSB" else isb_account_ids
                )
            }
            for account_id in relevant_account_ids
        }
        timer.phase("my.actago")
        status("my.actago-Dokumente werden gelesen ...")

        def myactago_progress(done: int, total: int) -> None:
            status(f"my.actago-Dokumente werden gelesen ({done}/{total} Kunden) ...")
            progress(25 + round(done / total * 6))

        myactago_counts = self._load_myactago_file_counts(
            account_products,
            on_progress=myactago_progress,
            cancel_flag=cancelled,
        )
        measure_plan_dsb_counts = {
            account_id: data.get("DSB") for account_id, data in myactago_counts.items()
        }
        measure_plan_isb_counts = {
            account_id: data.get("ISB") for account_id, data in myactago_counts.items()
        }
        gap_document_counts = {
            account_id: data.get("GAP", (None, None, None))
            for account_id, data in myactago_counts.items()
        }

        timer.phase("CRM-Meetings")
        status(
            f"Meetings fuer {len(relevant_account_ids)} Accounts werden gelesen ..."
        )
        progress(32)
        meetings_by_account = self._load_meetings_for_accounts(
            relevant_account_ids,
            cutoff=cutoff,
            cancel_flag=cancelled,
            status_cb=status,
            progress_cb=progress,
        )
        timer.phase("CRM-Anrufe")
        status(
            f"Calls fuer {len(relevant_account_ids)} Accounts werden gelesen ..."
        )
        calls_by_account = self._load_calls_for_accounts(
            relevant_account_ids,
            cutoff=cutoff,
            business_date=reference_date,
            cancel_flag=cancelled,
            status_cb=status,
            progress_cb=progress,
        )

        timer.phase("Projects-Aufgaben")
        # Nur die Projects-Projekte der laufenden DSB-/ISB-Verkaufsprojekte werden
        # ausgewertet; Aufgaben anderer Projekte kosten nur API-Kontingent (#36346).
        relevant_project_ids = tuple(dict.fromkeys(
            project.projects_project_id
            for account_id in relevant_account_ids
            for project in select_relevant_sales_projects(
                grouped_deals[account_id], today=reference_date
            ).projects
            if project.projects_project_id
        ))
        all_project_tasks, all_project_task_errors = self._load_tasks_for_deals(
            tuple(deal for deals in grouped_deals.values() for deal in deals),
            only_project_ids=relevant_project_ids,
            cancel_flag=cancelled,
            status_cb=status,
            progress_cb=progress,
        )

        timer.phase("Auswertung der Prüfregeln")
        excluded_meetings = 0
        all_results: list[ProjectContactEvaluation] = []
        active_projects: list[ActivePortfolioProject] = []
        total_accounts = max(1, len(relevant_account_ids))

        for index, account_id in enumerate(relevant_account_ids, start=1):
            if cancelled():
                break
            account_name, advisor_dsb, advisor_isb = account_metadata[account_id]
            advisor_change_dsb_at, advisor_change_isb_at = advisor_change_dates.get(
                account_id, (None, None)
            )
            lsi_seal_granted_at, lsi_seal_valid_until = lsi_seal_dates.get(
                account_id, (None, None)
            )
            customer_type, facility_count = customer_information.get(account_id, (None, None))
            snapshot = AccountContactSnapshot(
                account_id=account_id,
                account_name=account_name,
                advisor_dsb=advisor_dsb,
                advisor_isb=advisor_isb,
                deals=tuple(grouped_deals[account_id]),
                meetings=tuple(meetings_by_account.get(account_id, ())),
                advisor_change_dsb_at=advisor_change_dsb_at,
                advisor_change_isb_at=advisor_change_isb_at,
                lsi_seal_granted_at=lsi_seal_granted_at,
                lsi_seal_valid_until=lsi_seal_valid_until,
                customer_type=customer_type,
                facility_count=facility_count,
                measure_plan_dsb_file_count=measure_plan_dsb_counts.get(account_id),
                measure_plan_isb_file_count=measure_plan_isb_counts.get(account_id),
                gap_compliance_file_count=gap_document_counts.get(account_id, (None, None, None))[0],
                gap_protocol_file_count=gap_document_counts.get(account_id, (None, None, None))[1],
                gap_notes_file_count=gap_document_counts.get(account_id, (None, None, None))[2],
                word_document_file_count=myactago_counts.get(account_id, {}).get("WORD"),
                word_document_file_count_dsb=myactago_counts.get(account_id, {}).get("WORD_DSB"),
                word_document_file_count_isb=myactago_counts.get(account_id, {}).get("WORD_ISB"),
                word_document_files_dsb=tuple(myactago_counts.get(account_id, {}).get("WORD_FILES_DSB") or ()),
                word_document_files_isb=tuple(myactago_counts.get(account_id, {}).get("WORD_FILES_ISB") or ()),
                myactago_error=myactago_counts.get(account_id, {}).get("ERROR"),
                calls=tuple(calls_by_account.get(account_id, ())),
                project_tasks=tuple((key, tuple(value)) for key, value in all_project_tasks.items()),
                project_task_errors=tuple(all_project_task_errors.items()),
            )
            account_results = evaluate_account_contact_snapshot(
                snapshot,
                today=reference_date,
            )
            all_results.extend(account_results)
            results_by_project: dict[str, list[ProjectContactEvaluation]] = defaultdict(list)
            for result in account_results:
                results_by_project[result.project.id].append(result)

            selection = select_relevant_sales_projects(
                snapshot.deals,
                today=reference_date,
            )
            for project in selection.projects:
                excluded_meetings += len(snapshot.meetings) - len(
                    _meetings_for_product(snapshot, project.product)
                )
                evaluations = tuple(results_by_project.get(project.id, ()))
                active_projects.append(
                    ActivePortfolioProject(
                        account_id=account_id,
                        account_name=account_name,
                        advisor_name=_advisor_for_product(snapshot, project.product),
                        project=project,
                        evaluations=evaluations,
                        overall_traffic_light=_highest_traffic_light(evaluations),
                    )
                )

            progress(70 + round(index / total_accounts * 30))

        active_projects.sort(
            key=lambda item: (
                item.account_name.casefold(),
                item.project.product,
                item.project.name.casefold(),
            )
        )
        LOGGER.info(
            "Produkttrennung: %s Termine des Beraters des anderen Produkts nicht gewertet",
            excluded_meetings,
        )
        timer.phase("Berater-Zuordnungen")
        status("Berater-Zuordnungen werden aus Zoho CRM gelesen ...")
        advisor_assignments: tuple[tuple[str, int, int], ...] = ()
        advisor_assignments_source = ""
        if not cancelled():
            try:
                advisor_assignments = self._load_advisor_assignment_counts()
            except Exception as exc:  # noqa: BLE001 - Zuordnungen sind ergänzend
                LOGGER.warning("Berater-Zuordnungen konnten nicht gelesen werden: %s", exc)
                advisor_assignments = ()
            if advisor_assignments:
                advisor_assignments_source = (
                    f"CRM-Accounts vom {datetime.now().astimezone().strftime('%d.%m.%Y')}"
                )
        if not advisor_assignments:
            advisor_assignments = advisor_assignments_from_projects(active_projects)
            advisor_assignments_source = "laufenden Verkaufsprojekten des Tagesstands"

        area_lead_assignments: tuple[tuple[str, int, int], ...] = ()
        area_leads_by_account: tuple[tuple[str, str], ...] = ()
        area_lead_field = ""
        if not cancelled():
            timer.phase("Bereichsleitungen")
            status("Bereichsleitungen werden aus Zoho CRM gelesen ...")
            try:
                area_lead_field, area_lead_assignments, area_leads_by_account = (
                    self._load_area_lead_assignments()
                )
            except Exception as exc:  # noqa: BLE001 - Bereichsleitung ist ergänzend
                LOGGER.warning("Bereichsleitungen konnten nicht gelesen werden: %s", exc)

        timer.finish()
        progress(100)
        return ActivePortfolioSnapshot(
            projects=tuple(active_projects),
            results=tuple(all_results),
            source_deal_count=len(deal_rows),
            loaded_account_count=len({project.account_id for project in active_projects}),
            skipped_deal_count=skipped_deals,
            cancelled=cancelled(),
            loaded_at=datetime.now().astimezone(),
            advisor_assignments=advisor_assignments,
            advisor_assignments_source=advisor_assignments_source,
            area_lead_assignments=area_lead_assignments,
            area_leads_by_account=area_leads_by_account,
            area_lead_field=area_lead_field,
        )

    def _load_portfolio_deals(
        self,
        cancel_flag: CancelCallback,
        status_cb: StatusCallback,
        progress_cb: ProgressCallback | None = None,
    ) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        seen: set[str] = set()
        # Die Phasen werden in der Schreibweise des CRM abgefragt (z. B.
        # "Gewonnen"), damit Groß-/Kleinschreibung keine leere Abfrage erzeugt.
        stages = self._load_portfolio_stage_values() or ("gewonnen", "Vertrag gekündigt")
        for stage in stages:
            for row in self._load_portfolio_deals_for_stage(
                cancel_flag, status_cb, stage, progress_cb, len(rows)
            ):
                key = str(row.get("id") or "")
                if key and key in seen:
                    continue
                if key:
                    seen.add(key)
                rows.append(row)
        return rows

    def _load_portfolio_deals_for_stage(
        self,
        cancel_flag: CancelCallback,
        status_cb: StatusCallback,
        stage: str,
        progress_cb: ProgressCallback | None = None,
        initial_count: int = 0,
    ) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        while not cancel_flag():
            status_cb(
                f"Verkaufsprojekte werden gelesen ({len(rows)} Datensätze) ..."
            )
            query = (
                "SELECT id, Deal_Name, Account_Name, "
                "Produkt, Stage, Closing_Date, gek_ndigt_zum, Vertragsende, projektid "
                f"FROM Deals WHERE ({product_filter_clause()} AND (Stage = '{stage}')) "
                f"LIMIT 0, {self.STAGE_DEAL_LIMIT}"
            )
            page = tuple(self.crm.crm_coql(self.parent, query))
            rows.extend(dict(row) for row in page)
            status_cb(
                f"Verkaufsprojekte insgesamt geladen ({initial_count + len(rows)} Datensätze) ..."
            )
            break
        return rows

    def _describe_empty_portfolio(self) -> str:
        """Erklärt eine leere Portfolio-Abfrage mit ein paar Kontrollabfragen.

        Bewusst ohne Aggregatfunktionen (count), weil nicht jede COQL-Version
        sie unterstützt. Unterscheidet, ob das angemeldete Konto gar keine
        Verkaufsprojekte sieht (Datenfreigabe/Profil), ob es DSB-/ISB-Projekte
        gibt, aber keines in den Phasen 'gewonnen' oder 'Vertrag gekündigt',
        oder ob die Produktwerte anders geschrieben sind als erwartet. Scheitert
        eine Kontrollabfrage, wird der Fehler mit ausgegeben.
        """
        errors: list[str] = []

        def values_of(field: str, where: str) -> tuple[str, ...] | None:
            try:
                rows = self.crm.crm_coql(
                    self.parent, f"SELECT {field} FROM Deals WHERE {where} LIMIT 0, 200"
                )
            except Exception as exc:  # noqa: BLE001 - Diagnose soll den Fehler zeigen
                errors.append(f"{field}: {_describe_exception(exc)}")
                return None
            found = {str(row.get(field) or "").strip() for row in rows}
            return tuple(sorted(value for value in found if value))

        def with_errors(text: str) -> str:
            if errors:
                return f"{text} Kontrollabfragen mit Fehler: {'; '.join(errors)}."
            return text

        any_deals = values_of("id", "Deal_Name is not null")
        if any_deals is not None and not any_deals:
            return with_errors(
                "Das angemeldete Zoho-Konto sieht überhaupt keine Verkaufsprojekte. "
                "Bitte Profil/Datenfreigabe für das Modul Verkaufsprojekte prüfen "
                "(der Tagesstand wurde nicht gespeichert)."
            )
        products = values_of("Produkt", "Produkt is not null")
        if products is not None and not any(normalize_product(value) for value in products):
            return with_errors(
                "Es sind Verkaufsprojekte sichtbar, aber keines mit Produkt 'DSB' oder 'ISB'. "
                + (f"Vorhandene Produktwerte: {', '.join(products[:15])}." if products else "Das Feld 'Produkt' ist überall leer.")
            )
        stages = values_of("Stage", product_filter_clause())
        if stages is not None and not stages:
            return with_errors(
                "Es sind Verkaufsprojekte sichtbar, aber die Abfrage auf Produkt 'DSB'/'ISB' "
                "liefert keine Datensätze. "
                + (f"Vorhandene Produktwerte: {', '.join(products[:15])}." if products else "")
            ).strip()
        return with_errors(
            "DSB-/ISB-Verkaufsprojekte sind sichtbar, aber keines in Phase 'gewonnen' "
            "oder 'Vertrag gekündigt'. "
            + (f"Vorhandene Phasen: {', '.join(stages[:15])}." if stages else "")
        ).strip()

    def _load_portfolio_stage_values(self) -> tuple[str, ...]:
        query = (
            f"SELECT Stage FROM Deals WHERE {product_filter_clause()} "
            "LIMIT 0, 2000"
        )
        try:
            rows = self.crm.crm_coql(self.parent, query)
        except Exception:
            return ()
        values: list[str] = []
        for row in rows:
            value = str(row.get("Stage") or "").strip()
            normalized = value.casefold()
            if (
                normalized == "gewonnen"
                or ("vertrag" in normalized and any(
                    token in normalized for token in ("gek", "künd", "kuend")
                ))
            ) and value and value not in values:
                values.append(value)
        return tuple(values)

    def _load_advisor_assignment_counts(self) -> tuple[tuple[str, int, int], ...]:
        """Zählt je Berater die Accounts mit ``Berater_DSB`` bzw. ``Berater_ISB``.

        Erster Weg ist eine gruppierte COQL-Abfrage (eine Anfrage je Feld).
        Unterstützt die API das nicht, werden die Accounts seitenweise über
        einen ID-Cursor gelesen und lokal gezählt. Ersetzt den früher fest
        im Code hinterlegten CRM-Snapshot der Beraterübersicht.
        """
        fields = ("Berater_DSB", "Berater_ISB")
        counts: dict[str, list[int]] = defaultdict(lambda: [0, 0])
        try:
            for index, field in enumerate(fields):
                query = (
                    f"SELECT {field}, COUNT(id) FROM Accounts "
                    f"WHERE {field} is not null GROUP BY {field}"
                )
                for row in self.crm.crm_coql(self.parent, query):
                    name = _extract_advisor_name(row.get(field))
                    count = _count_column_value(row)
                    if name and count:
                        counts[name][index] += count
        except Exception as exc:  # noqa: BLE001 - Fallback auf Einzelabfrage
            LOGGER.info(
                "Gruppierte Berater-Abfrage nicht möglich (%s); Accounts werden seitenweise gelesen.",
                exc,
            )
            counts.clear()

        if not counts:
            last_id = "0"
            while True:
                query = (
                    "SELECT id, Berater_DSB, Berater_ISB FROM Accounts "
                    "WHERE (((Berater_DSB is not null) or (Berater_ISB is not null)) "
                    f"and (id > '{last_id}')) ORDER BY id ASC LIMIT 0, {self.STAGE_DEAL_LIMIT}"
                )
                page = tuple(self.crm.crm_coql(self.parent, query))
                for row in page:
                    for index, field in enumerate(fields):
                        name = _extract_advisor_name(row.get(field))
                        if name:
                            counts[name][index] += 1
                if len(page) < self.STAGE_DEAL_LIMIT:
                    break
                next_id = str(page[-1].get("id") or "").strip()
                if not next_id or next_id == last_id:
                    break
                last_id = next_id

        return tuple(
            (name, values[0], values[1])
            for name, values in sorted(counts.items(), key=lambda item: item[0].casefold())
        )

    # Kandidaten für das Account-Feld der Bereichsleitung, falls die
    # Feld-Metadaten nicht gelesen werden können.
    AREA_LEAD_FIELD_CANDIDATES = (
        "Bereichsleiter", "Bereichsleitung", "Bereichsleiter_DSB", "Bereichsleiter_ISB",
        "Bereichsleiterin", "Bereichsleiter_in",
    )
    AREA_LEAD_FIELD_PATTERN = "bereichsleit"

    def _resolve_area_lead_fields(self) -> tuple[str, ...]:
        """Ermittelt die API-Namen der Account-Felder für die Bereichsleitung.

        Zuerst über die Feld-Metadaten (Beschriftung oder API-Name enthält
        "Bereichsleit"), ersatzweise durch Ausprobieren bekannter Namen.
        """
        found: list[str] = []
        get_fields = getattr(self.crm, "get_fields", None)
        if callable(get_fields):
            try:
                person_fields: list[str] = []
                for field in get_fields(self.parent, "Accounts") or ():
                    api_name = str(field.get("api_name") or "").strip()
                    label = str(field.get("field_label") or field.get("display_label") or "")
                    data_type = str(field.get("data_type") or "")
                    haystack = f"{api_name} {label}".casefold()
                    if api_name and self.AREA_LEAD_FIELD_PATTERN in haystack and api_name not in found:
                        found.append(api_name)
                    if data_type in {"userlookup", "lookup", "ownerlookup", "multiuserlookup", "picklist"} or "leit" in haystack:
                        person_fields.append(f"{api_name} („{label}“, {data_type})")
                if not found:
                    # Diagnose: Welche Personen-/Auswahlfelder gibt es an Accounts?
                    LOGGER.info(
                        "Bereichsleitung: kein Feld mit „%s“ an Accounts. Personen-/Auswahlfelder: %s",
                        self.AREA_LEAD_FIELD_PATTERN,
                        "; ".join(person_fields) or "-",
                    )
            except Exception as exc:  # noqa: BLE001 - Metadaten sind optional
                LOGGER.info("Feld-Metadaten der Accounts nicht lesbar (%s); Feldnamen werden probiert.", exc)
        if found:
            return tuple(found)
        for candidate in self.AREA_LEAD_FIELD_CANDIDATES:
            try:
                self.crm.crm_coql(
                    self.parent,
                    f"SELECT id, {candidate} FROM Accounts WHERE {candidate} is not null LIMIT 0, 1",
                )
            except Exception:  # noqa: BLE001 - Feld existiert nicht
                continue
            found.append(candidate)
        return tuple(found)

    def _load_area_lead_assignments(
        self,
    ) -> tuple[str, tuple[tuple[str, int, int], ...], tuple[tuple[str, str], ...]]:
        """Liest Bereichsleitungen aus den Accounts.

        Rückgabe: ``(feldnamen, zuordnungen, bereichsleiter_je_account)``.
        ``zuordnungen`` zählt je Bereichsleiter die Accounts, die einen
        Berater_DSB bzw. Berater_ISB haben (analog zu den Beraterzahlen);
        ``bereichsleiter_je_account`` ordnet jede Account-ID ihrem
        Bereichsleiter zu, damit Prüfergebnisse der Bereichsleitung zugerechnet
        werden können. Die Accounts werden seitenweise über einen ID-Cursor
        gelesen (wenige Anfragen, kein GROUP BY nötig).
        """
        fields = self._resolve_area_lead_fields()
        if not fields:
            LOGGER.info("Kein Account-Feld für die Bereichsleitung gefunden.")
            return "", (), ()
        counts: dict[str, list[int]] = defaultdict(lambda: [0, 0])
        by_account: dict[str, str] = {}
        condition = " or ".join(f"({field} is not null)" for field in fields)
        last_id = "0"
        while True:
            query = (
                f"SELECT id, Berater_DSB, Berater_ISB, {', '.join(fields)} FROM Accounts "
                f"WHERE (({condition}) and (id > '{last_id}')) "
                f"ORDER BY id ASC LIMIT 0, {self.STAGE_DEAL_LIMIT}"
            )
            page = tuple(self.crm.crm_coql(self.parent, query))
            for row in page:
                account_id = str(row.get("id") or "").strip()
                for field in fields:
                    name = _extract_advisor_name(row.get(field))
                    if not name:
                        continue
                    field_key = field.casefold()
                    has_dsb = row.get("Berater_DSB") is not None
                    has_isb = row.get("Berater_ISB") is not None
                    if "dsb" in field_key:
                        counts[name][0] += 1
                    elif "isb" in field_key:
                        counts[name][1] += 1
                    else:
                        if has_dsb or not has_isb:
                            counts[name][0] += 1
                        if has_isb:
                            counts[name][1] += 1
                    if account_id and account_id not in by_account:
                        by_account[account_id] = name
            if len(page) < self.STAGE_DEAL_LIMIT:
                break
            next_id = str(page[-1].get("id") or "").strip()
            if not next_id or next_id == last_id:
                break
            last_id = next_id
        assignments = tuple(
            (name, values[0], values[1])
            for name, values in sorted(counts.items(), key=lambda item: item[0].casefold())
        )
        LOGGER.info(
            "Bereichsleitung: Feld(er) %s, %s Bereichsleiter, %s Accounts zugeordnet.",
            ", ".join(fields), len(assignments), len(by_account),
        )
        return ", ".join(fields), assignments, tuple(sorted(by_account.items()))

    def _count_portfolio_deals(self) -> int | None:
        query = (
            "SELECT count(id) FROM Deals "
            f"WHERE {product_filter_clause()}"
        )
        try:
            rows = tuple(self.crm.crm_coql(self.parent, query))
        except Exception:
            return None
        if not rows:
            return None
        row = rows[0]
        for key, value in row.items():
            if str(key).casefold() in {"count", "count(id)", "count_id"}:
                try:
                    return int(value)
                except (TypeError, ValueError):
                    return None
        return None

    def _load_advisor_change_dates(
        self,
        account_ids: Iterable[str],
    ) -> dict[str, tuple[date | None, date | None]]:
        """Liest die zwei Wechsel-Datumsfelder getrennt wegen Zoho-DUPLICATE_ALIAS."""
        normalized_ids = tuple(dict.fromkeys(
            str(account_id).strip()
            for account_id in account_ids
            if str(account_id).strip().isdigit()
        ))
        values: dict[str, list[date | None]] = {
            account_id: [None, None] for account_id in normalized_ids
        }
        fields = ("DS_Beraterwechsel_zum", "ISEC_Beraterwechsel_zum")
        for field_index, field_name in enumerate(fields):
            for batch in _chunks(normalized_ids, self.ACCOUNT_BATCH_SIZE):
                quoted_ids = ",".join(f"'{account_id}'" for account_id in batch)
                query = (
                    f"SELECT id, {field_name} FROM Accounts "
                    f"WHERE id in ({quoted_ids})"
                )
                for row in self.crm.crm_coql(self.parent, query):
                    account_id = str(row.get("id") or "").strip()
                    if account_id in values:
                        values[account_id][field_index] = _as_date(row.get(field_name))
        return {
            account_id: (item[0], item[1])
            for account_id, item in values.items()
        }

    def _load_account_metadata(
        self,
        account_ids: Iterable[str],
        status_cb: StatusCallback | None = None,
    ) -> dict[str, tuple[str | None, str | None, str | None]]:
        """Lädt Account-Metadaten gebündelt statt als Deal-Unter-Lookups."""
        normalized_ids = tuple(dict.fromkeys(
            str(account_id).strip() for account_id in account_ids
            if str(account_id).strip().isdigit()
        ))
        values: dict[str, tuple[str | None, str | None, str | None]] = {}
        batches = tuple(_chunks(normalized_ids, 100))

        def load_batch(batch: tuple[str, ...]) -> list[dict[str, Any]]:
            quoted_ids = ",".join(f"'{account_id}'" for account_id in batch)
            query = (
                "SELECT id, Account_Name, Berater_DSB, Berater_ISB FROM Accounts "
                f"WHERE id in ({quoted_ids})"
            )
            try:
                return list(self.crm.crm_coql(self.parent, query))
            except Exception:
                # Metadaten sind ergänzend; die Portfolio-Projekte selbst
                # dürfen bei einem einzelnen CRM-Fehler nicht verschwinden.
                return []

        completed = 0
        with ThreadPoolExecutor(max_workers=6) as executor:
            for batch_rows in executor.map(load_batch, batches):
                completed += 1
                if status_cb is not None:
                    status_cb(
                        f"Account-Stammdaten werden gelesen ({min(completed * 100, len(normalized_ids))} von {len(normalized_ids)}) ..."
                    )
                for row in batch_rows:
                    account_id = str(row.get("id") or "").strip()
                    if account_id:
                        values[account_id] = (
                            str(row.get("Account_Name") or "").strip() or None,
                            _extract_advisor_name(row.get("Berater_DSB")),
                            _extract_advisor_name(row.get("Berater_ISB")),
                        )
        return values

    def _load_lsi_seal_dates(
        self,
        account_ids: Iterable[str],
    ) -> dict[str, tuple[date | None, date | None]]:
        normalized_ids = tuple(dict.fromkeys(
            str(account_id).strip()
            for account_id in account_ids
            if str(account_id).strip().isdigit()
        ))
        values: dict[str, tuple[date | None, date | None]] = {}
        for batch in _chunks(normalized_ids, self.ACCOUNT_BATCH_SIZE):
            quoted_ids = ",".join(f"'{account_id}'" for account_id in batch)
            query = (
                "SELECT id, LSI_Siegel_erteilt_am, LSI_Siegel_g_ltig_bis FROM Accounts "
                f"WHERE id in ({quoted_ids})"
            )
            for row in self.crm.crm_coql(self.parent, query):
                account_id = str(row.get("id") or "").strip()
                if account_id:
                    values[account_id] = (
                        _as_date(row.get("LSI_Siegel_erteilt_am")),
                        _as_date(row.get("LSI_Siegel_g_ltig_bis")),
                    )
        return values

    def _load_customer_information(
        self,
        account_ids: Iterable[str],
    ) -> dict[str, tuple[str | None, int | None]]:
        """Liest Kundentyp und Anzahl verknüpfter ``CustomModule9``-Datensätze."""
        normalized_ids = tuple(dict.fromkeys(
            str(account_id).strip() for account_id in account_ids
            if str(account_id).strip().isdigit()
        ))
        values: dict[str, list[Any]] = {
            account_id: [None, 0] for account_id in normalized_ids
        }
        for batch in _chunks(normalized_ids, self.ACCOUNT_BATCH_SIZE):
            quoted_ids = ",".join(f"'{account_id}'" for account_id in batch)
            query = f"SELECT id, Typ FROM Accounts WHERE id in ({quoted_ids})"
            for row in self.crm.crm_coql(self.parent, query):
                account_id = str(row.get("id") or "").strip()
                if account_id in values:
                    values[account_id][0] = str(row.get("Typ") or "").strip() or None

        try:
            fields = self.crm.get_fields(self.parent, "CustomModule9")
            account_lookup = _account_lookup_field(fields)
            if not account_lookup:
                raise ValueError("Account-Lookup in CustomModule9 nicht gefunden")
            for batch in _chunks(normalized_ids, self.ACCOUNT_BATCH_SIZE):
                quoted_ids = ",".join(f"'{account_id}'" for account_id in batch)
                query = (
                    f"SELECT id, {account_lookup} FROM CustomModule9 "
                    f"WHERE {account_lookup} in ({quoted_ids})"
                )
                for row in self.crm.crm_coql(self.parent, query):
                    account_id = _lookup_id(row.get(account_lookup))
                    if account_id in values:
                        values[account_id][1] += 1
        except Exception:
            # Ohne sichere Zählung darf eine technische Störung nicht zu einer
            # negativen Bewertung führen.
            for item in values.values():
                item[1] = None
        if any(item[1] is None for item in values.values()):
            for account_lookup in ("Account", "Account_Name"):
                try:
                    counts = {account_id: 0 for account_id in normalized_ids}
                    for batch in _chunks(normalized_ids, self.ACCOUNT_BATCH_SIZE):
                        quoted_ids = ",".join(f"'{account_id}'" for account_id in batch)
                        query = (
                            f"SELECT id, {account_lookup} FROM CustomModule9 "
                            f"WHERE {account_lookup} in ({quoted_ids})"
                        )
                        for row in self.crm.crm_coql(self.parent, query):
                            account_id = _lookup_id(row.get(account_lookup))
                            if account_id in counts:
                                counts[account_id] += 1
                    for account_id, count in counts.items():
                        values[account_id][1] = count
                    break
                except Exception:
                    continue
        related_ids = tuple(
            account_id for account_id, item in values.items()
            if item[1] is None
            and str(item[0] or "").strip().casefold() in self.FACILITY_RELEVANT_TYPES
        )
        if related_ids:
            try:
                # Erst ein einzelner, schneller Verbindungstest. Nur bei
                # erfolgreicher Related-List-Abfrage folgen die übrigen
                # Accounts; damit wird ein API-Fehler nicht hundertfach
                # nacheinander wiederholt.
                first_id, *remaining_ids = related_ids
                values[first_id][1] = len(self.crm.get_related_records(
                    "Einrichtungen_Kunde", "Accounts", first_id, fields=["id"]
                ))
                with ThreadPoolExecutor(max_workers=6) as executor:
                    futures = {
                        executor.submit(
                            self.crm.get_related_records,
                            "Einrichtungen_Kunde", "Accounts", account_id, ["id"],
                        ): account_id
                        for account_id in remaining_ids
                    }
                    for future in as_completed(futures):
                        account_id = futures[future]
                        try:
                            values[account_id][1] = len(future.result())
                        except Exception:
                            # Einzelne Accounts bleiben unbewertet; die übrige
                            # Portfolio-Aktualisierung läuft weiter.
                            continue
            except Exception:
                pass
        return {account_id: (item[0], item[1]) for account_id, item in values.items()}

    def _load_measure_plan_file_counts(
        self,
        account_ids: Iterable[str],
        product: str,
    ) -> dict[str, int | None]:
        """Zählt Excel-Dateien im produktbezogenen Maßnahmenplan-Ordner."""
        normalized_ids = tuple(dict.fromkeys(
            str(account_id).strip() for account_id in account_ids
            if str(account_id).strip().isdigit()
        ))
        values: dict[str, int | None] = {account_id: None for account_id in normalized_ids}
        if not normalized_ids or self.dracoon_client is None:
            return values

        node_ids: dict[str, int | None] = {account_id: None for account_id in normalized_ids}
        try:
            for batch in _chunks(normalized_ids, self.ACCOUNT_BATCH_SIZE):
                quoted_ids = ",".join(f"'{account_id}'" for account_id in batch)
                query = f"SELECT id, my_actago FROM Accounts WHERE id in ({quoted_ids})"
                for row in self.crm.crm_coql(self.parent, query):
                    account_id = str(row.get("id") or "").strip()
                    if account_id in node_ids:
                        node_ids[account_id] = _actago_node_id(row.get("my_actago"))
        except Exception:
            return values

        path_segments = (
            ["Datenschutz", "04. TOM", "4.1 Maßnahmenpläne"]
            if product == "DSB"
            else ["Informationssicherheit", "05. Maßnahmenplan"]
        )

        def count_files(account_id: str) -> tuple[str, int | None]:
            node_id = node_ids[account_id]
            if node_id is None:
                return account_id, 0
            try:
                folder_id = self.dracoon_client.resolve_path(node_id, path_segments)
                if folder_id is None:
                    return account_id, 0
                children = self.dracoon_client.list_children(folder_id)
                count = sum(
                    1 for item in children
                    if str(item.get("type") or "").casefold() == "file"
                    and str(item.get("name") or "").casefold().endswith(
                        (".xlsx", ".xlsm", ".xls")
                    )
                )
                return account_id, count
            except Exception:
                return account_id, None

        with ThreadPoolExecutor(max_workers=6) as executor:
            for account_id, count in executor.map(count_files, normalized_ids):
                values[account_id] = count
        return values

    def _load_gap_document_file_counts(
        self,
        account_ids: Iterable[str],
    ) -> dict[str, tuple[int | None, int | None, int | None]]:
        """Zählt Dateien in den drei Unterordnern der GAP-Analyse."""
        normalized_ids = tuple(dict.fromkeys(
            str(account_id).strip() for account_id in account_ids
            if str(account_id).strip().isdigit()
        ))
        empty = (None, None, None)
        values = {account_id: empty for account_id in normalized_ids}
        if not normalized_ids or self.dracoon_client is None:
            return values

        node_ids: dict[str, int | None] = {account_id: None for account_id in normalized_ids}
        try:
            for batch in _chunks(normalized_ids, self.ACCOUNT_BATCH_SIZE):
                quoted_ids = ",".join(f"'{account_id}'" for account_id in batch)
                query = f"SELECT id, my_actago FROM Accounts WHERE id in ({quoted_ids})"
                for row in self.crm.crm_coql(self.parent, query):
                    account_id = str(row.get("id") or "").strip()
                    if account_id in node_ids:
                        node_ids[account_id] = _actago_node_id(row.get("my_actago"))
        except Exception:
            return values

        folder_names = (
            "13-1_Compliance-Tool",
            "13-2_Begehungsprotokolle",
            "13-3_Mitschriften",
        )

        def count_files(account_id: str) -> tuple[str, tuple[int | None, int | None, int | None]]:
            node_id = node_ids[account_id]
            if node_id is None:
                return account_id, (0, 0, 0)
            try:
                base_folder_id = self._resolve_gap_document_folder(node_id, [
                    "Intern", "1_DS_ISEC", "13_GAP-Analyse_Begehungen",
                ])
                if base_folder_id is None:
                    return account_id, (0, 0, 0)
                child_folders = {
                    str(item.get("name") or "").strip().casefold(): item.get("id")
                    for item in self.dracoon_client.list_children(base_folder_id)
                    if str(item.get("type") or "").casefold() in {"folder", "room"}
                }
                subtree = self.dracoon_client.list_subtree(base_folder_id)
            except Exception:
                return account_id, (None, None, None)
            by_id = {
                str(item.get("id")): item
                for item in subtree
                if item.get("id") is not None
            }
            counts: list[int | None] = []
            for folder_name in folder_names:
                folder_id = str(child_folders.get(folder_name.casefold()) or "")
                if not folder_id.isdigit():
                    counts.append(0)
                    continue
                count = 0
                for item in subtree:
                    if str(item.get("type") or "").casefold() != "file":
                        continue
                    parent_id = str(item.get("parentId") or item.get("parent_id") or "")
                    visited: set[str] = set()
                    while parent_id and parent_id not in visited:
                        if parent_id == folder_id:
                            count += 1
                            break
                        visited.add(parent_id)
                        parent = by_id.get(parent_id) or {}
                        parent_id = str(parent.get("parentId") or parent.get("parent_id") or "")
                counts.append(count)
            return account_id, (counts[0], counts[1], counts[2])

        with ThreadPoolExecutor(max_workers=6) as executor:
            for account_id, counts in executor.map(count_files, normalized_ids):
                values[account_id] = counts
        return values

    MYACTAGO_SCAN_WORKERS = 8
    MYACTAGO_SCAN_ATTEMPTS = 3
    MYACTAGO_RETRY_DELAY_SECONDS = 2.0
    # Nach dieser Zeit wird für einen Kunden kein weiterer Versuch gestartet,
    # damit ein hängender Kundenraum nicht das ganze Laden aufhält (#36346).
    MYACTAGO_ACCOUNT_TIME_LIMIT_SECONDS = 180.0

    def _myactago_file_paths(
        self,
        dracoon: Any,
        node_id: int,
    ) -> list[tuple[tuple[str, ...], str, str]]:
        """Liefert alle Dateien unter dem Kundenraum als (Ordnerpfad, Dateiname, Anzeige).

        Bevorzugt die reine Dateisuche von DRACOON: Sie liefert zu jeder Datei den
        fertigen Ordnerpfad (``parentPath``) und keine Ordner-Einträge, das sind
        deutlich weniger Daten als der ganze Baum (#36346). Pfad und Name sind mit
        ``_fold_name`` normalisiert und beginnen unterhalb des Kundenraums; die
        Anzeige ist der lesbare Pfad ab dem Kundenraum, z. B. "Datenschutz/01_Vertrag/a.docx".

        Fehlt die Dateisuche oder liefert sie keinen ``parentPath``, wird wie
        bisher der ganze Baum gelesen und der Pfad aus den Ordnern zusammengesetzt.
        """
        search_files = getattr(dracoon, "search_files_below_node", None)
        get_node = getattr(dracoon, "get_node", None)
        if callable(search_files) and callable(get_node):
            files = search_files(node_id)
            if all(item.get("parentPath") for item in files):
                root = get_node(node_id) or {}
                root_parts = _fold_path_parts(
                    f"{str(root.get('parentPath') or '/').rstrip('/')}/{root.get('name') or ''}"
                )
                result: list[tuple[tuple[str, ...], str, str]] = []
                for item in files:
                    raw_parts = tuple(
                        part.strip()
                        for part in str(item.get("parentPath") or "").replace("\\", "/").split("/")
                        if part.strip()
                    )
                    parts = tuple(_fold_name(part) for part in raw_parts)
                    # Ebenen oberhalb des Kundenraums abschneiden, damit sie
                    # (z. B. ein Ordner "01_...") nicht mitgeprüft werden.
                    if root_parts and parts[:len(root_parts)] == root_parts:
                        parts = parts[len(root_parts):]
                        raw_parts = raw_parts[len(root_parts):]
                    name = str(item.get("name") or "")
                    result.append((parts, _fold_name(name), "/".join(raw_parts + (name,))))
                return result

        nodes = dracoon.list_subtree(node_id)
        by_id = {str(item.get("id")): item for item in nodes if item.get("id") is not None}

        def path_of(item: dict[str, Any]) -> tuple[str, ...]:
            names: list[str] = []
            seen: set[str] = set()
            current: dict[str, Any] | None = item
            while current and str(current.get("id")) not in seen:
                seen.add(str(current.get("id")))
                names.append(_fold_name(current.get("name")))
                current = by_id.get(
                    str(current.get("parentId") or current.get("parent_id") or "")
                )
            return tuple(reversed(names))

        def display_of(item: dict[str, Any]) -> str:
            names: list[str] = []
            seen: set[str] = set()
            current: dict[str, Any] | None = item
            while current and str(current.get("id")) not in seen:
                seen.add(str(current.get("id")))
                names.append(str(current.get("name") or ""))
                current = by_id.get(
                    str(current.get("parentId") or current.get("parent_id") or "")
                )
            return "/".join(reversed(names))

        return [
            (path_of(item)[:-1], _fold_name(item.get("name")), display_of(item))
            for item in nodes
            if str(item.get("type") or "").casefold() == "file"
        ]

    def _scan_myactago_tree(
        self,
        node_id: int,
        products: set[str],
        fallback: dict[str, Any],
        client: Any | None = None,
    ) -> dict[str, Any]:
        """Liest die Dateien im my.actago-Raum eines Accounts und zählt die relevanten.

        Die Dateien werden einmal per DRACOON-Suche geladen und lokal
        ausgewertet (Regel 8: Excel-Maßnahmenplan, Regel 9: GAP-Analyse-Ordner,
        Kriterium 27: Word-Dateien in den Kundenordnern). Vorübergehende Fehler
        (Timeout, Rate-Limit, Serverfehler) werden mehrfach wiederholt, solange
        das Zeitlimit je Kunde nicht überschritten ist; danach wird ``fallback``
        mit einer lesbaren Fehlerursache zurückgegeben.
        """
        dracoon = client or self.dracoon_client
        last_error: Exception | None = None
        started = time.monotonic()
        files: list[tuple[tuple[str, ...], str, str]] | None = None
        for attempt in range(1, self.MYACTAGO_SCAN_ATTEMPTS + 1):
            try:
                files = self._myactago_file_paths(dracoon, node_id)
                break
            except Exception as exc:  # noqa: BLE001 - Ursache wird protokolliert
                last_error = exc
                LOGGER.warning(
                    "my.actago-Dateien konnten nicht gelesen werden (Node %s, Versuch %s/%s): %s",
                    node_id, attempt, self.MYACTAGO_SCAN_ATTEMPTS, exc,
                )
                # Fehlende Berechtigung oder falscher Link: ein neuer Versuch
                # ändert daran nichts (#36346).
                status_code = getattr(getattr(exc, "response", None), "status_code", None)
                if status_code in (401, 403, 404):
                    break
                if time.monotonic() - started >= self.MYACTAGO_ACCOUNT_TIME_LIMIT_SECONDS:
                    LOGGER.warning(
                        "my.actago-Zeitlimit von %s s für Node %s erreicht, Kunde wird übersprungen",
                        self.MYACTAGO_ACCOUNT_TIME_LIMIT_SECONDS, node_id,
                    )
                    break
                if attempt < self.MYACTAGO_SCAN_ATTEMPTS:
                    time.sleep(self.MYACTAGO_RETRY_DELAY_SECONDS * attempt)

        if files is None:
            result = dict(fallback)
            result["ERROR"] = _describe_exception(last_error)
            return result

        result: dict[str, Any] = {
            "DSB": None, "ISB": None, "GAP": [0, 0, 0], "WORD": 0, "ERROR": None,
            "WORD_DSB": None, "WORD_ISB": None, "WORD_FILES_DSB": [], "WORD_FILES_ISB": [],
        }
        if "DSB" in products:
            result["DSB"] = 0
            result["WORD_DSB"] = 0
        if "ISB" in products:
            result["ISB"] = 0
            result["WORD_ISB"] = 0
        dsb_measure_plan_path = tuple(_fold_name(part) for part in MYACTAGO_DSB_MEASURE_PLAN_PATH)
        isb_measure_plan_path = tuple(_fold_name(part) for part in MYACTAGO_ISB_MEASURE_PLAN_PATH)
        gap_names = tuple(_fold_name(part) for part in MYACTAGO_GAP_FOLDER_NAMES)
        excel_suffixes = (".xlsx", ".xlsm", ".xls")
        word_suffixes = (".doc", ".docx", ".dotx")

        for path, filename, display in files:
            # Ordnerpfad ohne den Dateinamen selbst; Vergleich als Suffix,
            # damit zusätzliche Ebenen oberhalb (Raum, Kundenordner) egal sind.
            if "DSB" in products and path[-3:] == dsb_measure_plan_path and filename.endswith(excel_suffixes):
                result["DSB"] += 1
            if "ISB" in products and path[-2:] == isb_measure_plan_path and filename.endswith(excel_suffixes):
                result["ISB"] += 1
            for index, gap_name in enumerate(gap_names):
                if gap_name in path:
                    result["GAP"][index] += 1
            if filename.endswith(word_suffixes):
                # Kriterium 27 getrennt nach Produkt (#36346 Punkt 6)
                if "DSB" in products and _is_dsb_document_folder(path):
                    result["WORD_DSB"] += 1
                    result["WORD_FILES_DSB"].append(display)
                if "ISB" in products and _is_isb_document_folder(path):
                    result["WORD_ISB"] += 1
                    result["WORD_FILES_ISB"].append(display)
        result["WORD"] = (result["WORD_DSB"] or 0) + (result["WORD_ISB"] or 0)
        result["WORD_FILES_DSB"] = tuple(sorted(result["WORD_FILES_DSB"]))
        result["WORD_FILES_ISB"] = tuple(sorted(result["WORD_FILES_ISB"]))
        result["GAP"] = tuple(result["GAP"])
        return result

    def _load_myactago_file_counts(
        self,
        account_products: dict[str, set[str]],
        *,
        on_progress: Callable[[int, int], None] | None = None,
        cancel_flag: CancelCallback | None = None,
    ) -> dict[str, dict[str, Any]]:
        """Lädt die my.actago-Dateien einmal je Account und wertet sie lokal aus.

        Jeder Eintrag enthält zusätzlich ``ERROR``: ``None`` bei Erfolg, sonst
        eine lesbare Ursache (fehlende DRACOON-Anmeldung, fehlender my.actago-Link
        am Account, Lesefehler, Abbruch), damit die Prüfkriterien nicht nur
        "konnte nicht gelesen werden" melden.

        ``on_progress(fertig, gesamt)`` wird nach jedem Kunden aufgerufen.
        Liefert ``cancel_flag`` True, werden keine weiteren Kunden gestartet;
        noch offene Kunden erhalten den Hinweis "nicht geprüft" (#36346).
        """
        account_ids = tuple(account_products)
        values: dict[str, dict[str, Any]] = {
            account_id: {
                "DSB": None, "ISB": None, "GAP": (None, None, None), "WORD": None,
                "WORD_DSB": None, "WORD_ISB": None, "WORD_FILES_DSB": (), "WORD_FILES_ISB": (),
                "ERROR": None,
            }
            for account_id in account_ids
        }
        if not account_ids:
            return values
        if self.dracoon_client is None:
            for data in values.values():
                data["ERROR"] = "Keine DRACOON-Anmeldung; my.actago wurde nicht geprüft"
            return values

        node_ids: dict[str, int | None] = {account_id: None for account_id in account_ids}
        try:
            for batch in _chunks(account_ids, self.ACCOUNT_BATCH_SIZE):
                quoted_ids = ",".join(f"'{account_id}'" for account_id in batch)
                query = f"SELECT id, my_actago FROM Accounts WHERE id in ({quoted_ids})"
                for row in self.crm.crm_coql(self.parent, query):
                    account_id = str(row.get("id") or "").strip()
                    if account_id in node_ids:
                        node_ids[account_id] = _actago_node_id(row.get("my_actago"))
        except Exception as exc:  # noqa: BLE001 - Ursache wird weitergegeben
            LOGGER.warning("my.actago-Links konnten im CRM nicht gelesen werden: %s", exc)
            for data in values.values():
                data["ERROR"] = f"my.actago-Link konnte im CRM nicht gelesen werden ({_describe_exception(exc)})"
            return values

        # Jeder Worker nutzt eine eigene HTTP-Session, da requests.Session nicht
        # für parallele Nutzung aus mehreren Threads ausgelegt ist.
        thread_clients = threading.local()

        def client_for_thread() -> Any:
            client = getattr(thread_clients, "client", None)
            if client is None:
                clone = getattr(self.dracoon_client, "clone", None)
                client = clone() if callable(clone) else self.dracoon_client
                thread_clients.client = client
            return client

        def scan(account_id: str) -> tuple[str, dict[str, Any]]:
            node_id = node_ids[account_id]
            if node_id is None:
                data = dict(values[account_id])
                data["ERROR"] = "Kein my.actago-Link am Account hinterlegt"
                return account_id, data
            return account_id, self._scan_myactago_tree(
                node_id,
                account_products[account_id],
                values[account_id],
                client=client_for_thread(),
            )

        cancelled = cancel_flag or (lambda: False)
        total = len(account_ids)
        done_ids: set[str] = set()
        started = time.monotonic()
        executor = ThreadPoolExecutor(max_workers=self.MYACTAGO_SCAN_WORKERS)
        try:
            pending = {executor.submit(scan, account_id) for account_id in account_ids}
            while pending:
                if cancelled():
                    break
                finished, pending = wait(pending, timeout=0.2, return_when=FIRST_COMPLETED)
                for future in finished:
                    account_id, result = future.result()
                    values[account_id] = result
                    done_ids.add(account_id)
                    if on_progress:
                        on_progress(len(done_ids), total)
        finally:
            # Bei Abbruch starten noch nicht begonnene Kunden nicht mehr; bereits
            # laufende Anfragen enden im Hintergrund, ohne das Laden aufzuhalten.
            executor.shutdown(wait=False, cancel_futures=True)

        for account_id in account_ids:
            if account_id not in done_ids:
                data = dict(values[account_id])
                data["ERROR"] = "my.actago wurde nicht geprüft (Laden abgebrochen)"
                values[account_id] = data

        LOGGER.info(
            "my.actago: %s von %s Kunden in %.0f s gelesen",
            len(done_ids), total, time.monotonic() - started,
        )
        return values

    def _resolve_gap_document_folder(
        self,
        node_id: int,
        path_segments: list[str],
    ) -> int | None:
        """Löst den Standardpfad auf und toleriert ältere Zwischenstrukturen."""
        folder_id = self.dracoon_client.resolve_path(node_id, path_segments)
        if folder_id is not None:
            return folder_id
        target_name = path_segments[-1].casefold()
        try:
            items = self.dracoon_client.list_subtree(node_id)
        except Exception:
            return None
        for item in items:
            if (
                str(item.get("type") or "").casefold() in {"folder", "room"}
                and str(item.get("name") or "").strip().casefold() == target_name
            ):
                candidate_id = item.get("id")
                if str(candidate_id or "").isdigit():
                    return int(candidate_id)
        return None

    def _load_tasks_for_deals(
        self,
        deals: Iterable[dict[str, Any]],
        *,
        only_project_ids: Iterable[str] | None = None,
        cancel_flag: CancelCallback | None = None,
        status_cb: StatusCallback | None = None,
        progress_cb: ProgressCallback | None = None,
    ) -> tuple[dict[str, list[dict[str, Any]]], dict[str, str]]:
        """Lädt die Zoho-Projects-Aufgaben zu den Verkaufsprojekten.

        Mit ``only_project_ids`` werden nur diese Projects-Projekte gelesen, damit
        das Kontingent von 100 Anfragen je 2 Minuten nicht für Projekte verbraucht
        wird, die gar nicht ausgewertet werden (#36346).
        """
        tasks_by_project: dict[str, list[dict[str, Any]]] = defaultdict(list)
        errors: dict[str, str] = {}
        if self.projects_reader is None:
            for deal in deals:
                project_id = str(deal.get("projektid") or "").strip()
                if project_id:
                    errors[project_id] = "Zoho-Projects-Reader ist nicht konfiguriert"
            return tasks_by_project, errors

        project_ids = tuple(dict.fromkeys(
            str(deal.get("projektid") or "").strip()
            for deal in deals
            if str(deal.get("projektid") or "").strip().isdigit()
        ))
        if only_project_ids is not None:
            all_project_count = len(project_ids)
            project_ids = tuple(dict.fromkeys(
                str(project_id).strip()
                for project_id in only_project_ids
                if str(project_id or "").strip().isdigit()
            ))
            LOGGER.info(
                "Projects: %s von %s Projekten werden geladen (nur laufende DSB-/ISB-Projekte)",
                len(project_ids), all_project_count,
            )
        max_projects_text = str(__import__('os').getenv("QUALITAGO_PROJECTS_MAX_PROJECTS", "")).strip()
        if max_projects_text.isdigit() and int(max_projects_text) > 0:
            project_ids = project_ids[:int(max_projects_text)]

        cancelled = cancel_flag or (lambda: False)
        status = status_cb or (lambda _text: None)
        progress = progress_cb or (lambda _value: None)
        total = max(1, len(project_ids))
        for index, project_id in enumerate(project_ids, start=1):
            if cancelled():
                break
            status(f"Projects-Aufgaben werden gelesen ({index} von {len(project_ids)}) ...")
            try:
                tasks_by_project[project_id].extend(
                    self.projects_reader.load_project_tasks(
                        project_id, cancel_flag=cancelled
                    )
                )
            except Exception as exc:
                errors[project_id] = str(exc) or type(exc).__name__
            progress(min(99, 68 + round(index / total * 31)))
        return tasks_by_project, errors

    def _load_meetings_for_accounts(
        self,
        account_ids: Iterable[str],
        *,
        cutoff: datetime,
        cancel_flag: CancelCallback,
        status_cb: StatusCallback,
        progress_cb: ProgressCallback,
    ) -> dict[str, list[dict[str, Any]]]:
        normalized_ids = tuple(
            dict.fromkeys(
                account_id
                for account_id in account_ids
                if str(account_id).isdigit()
            )
        )
        meetings_by_account: dict[str, list[dict[str, Any]]] = defaultdict(list)
        batches = tuple(_chunks(normalized_ids, self.EVENT_ACCOUNT_BATCH_SIZE))
        meeting_cutoff_iso = (
            cutoff + timedelta(days=self.OFFBOARDING_MEETING_LOOKAHEAD_DAYS)
        ).isoformat(timespec="seconds")

        for batch_index, batch in enumerate(batches, start=1):
            if cancel_flag():
                break
            quoted_ids = ",".join(f"'{account_id}'" for account_id in batch)
            offset = 0
            while not cancel_flag():
                status_cb(
                    f"Meetings werden gelesen (Account-Gruppe {batch_index} von {len(batches)}) ..."
                )
                query = (
                    "SELECT id, Event_Title, Start_DateTime, End_DateTime, Owner, What_Id, Produkt FROM Events "
                    "WHERE ((Start_DateTime between '1900-01-01T00:00:00+01:00' "
                    f"and '{meeting_cutoff_iso}') and (What_Id in ({quoted_ids}))) "
                    f"ORDER BY id ASC LIMIT {offset}, {self.EVENT_PAGE_SIZE}"
                )
                page = tuple(self.crm.crm_coql(self.parent, query))
                for row in page:
                    account_id = _lookup_id(row.get("What_Id"))
                    if account_id:
                        meetings_by_account[account_id].append(dict(row))
                if len(page) < self.EVENT_PAGE_SIZE:
                    break
                offset += self.EVENT_PAGE_SIZE
            if batches:
                progress_cb(32 + round(batch_index / len(batches) * 36))
        return meetings_by_account

    def _load_calls_for_accounts(
        self,
        account_ids: Iterable[str],
        *,
        cutoff: datetime,
        business_date: date,
        cancel_flag: CancelCallback,
        status_cb: StatusCallback,
        progress_cb: ProgressCallback,
    ) -> dict[str, list[dict[str, Any]]]:
        normalized_ids = tuple(dict.fromkeys(
            account_id for account_id in account_ids if str(account_id).isdigit()
        ))
        calls_by_account: dict[str, list[dict[str, Any]]] = defaultdict(list)
        uncached_ids: list[str] = []
        for account_id in normalized_ids:
            try:
                cached = self.calls_cache.load(business_date, account_id)
            except (OSError, SQLiteError, ValueError):
                cached = None
            if cached is None:
                uncached_ids.append(account_id)
            else:
                calls_by_account[account_id].extend(cached.calls)

        batches = tuple(_chunks(tuple(uncached_ids), self.EVENT_ACCOUNT_BATCH_SIZE))
        cutoff_iso = cutoff.isoformat(timespec="seconds")

        for batch_index, batch in enumerate(batches, start=1):
            if cancel_flag():
                break
            quoted_ids = ",".join(f"'{account_id}'" for account_id in batch)
            offset = 0
            while not cancel_flag():
                status_cb(
                    f"Calls werden gelesen (Account-Gruppe {batch_index} von {len(batches)}) ..."
                )
                page = ()
                relation_field = ""
                last_error: Exception | None = None
                for candidate_relation_field in ("What_Id", "Related_To"):
                    query = (
                        "SELECT id, Call_Start_Time, Call_Duration, Owner, "
                        f"{candidate_relation_field} FROM Calls "
                        "WHERE ((Call_Start_Time between '1900-01-01T00:00:00+01:00' "
                        f"and '{cutoff_iso}') and ({candidate_relation_field} in ({quoted_ids}))) "
                        f"ORDER BY id ASC LIMIT {offset}, {self.EVENT_PAGE_SIZE}"
                    )
                    try:
                        page = tuple(self.crm.crm_coql(self.parent, query))
                        relation_field = candidate_relation_field
                        break
                    except Exception as exc:
                        last_error = exc
                if not relation_field:
                    assert last_error is not None
                    raise last_error
                for row in page:
                    account_id = _lookup_id(row.get(relation_field))
                    if account_id:
                        calls_by_account[account_id].append(dict(row))
                if len(page) < self.EVENT_PAGE_SIZE:
                    break
                offset += self.EVENT_PAGE_SIZE
            if batches:
                progress_cb(50 + round(batch_index / len(batches) * 18))
        if not cancel_flag():
            for account_id in uncached_ids:
                try:
                    self.calls_cache.save(
                        business_date, account_id, calls_by_account.get(account_id, ())
                    )
                except (OSError, SQLiteError):
                    # Ein nicht beschreibbarer Cache darf den CRM-Prüflauf nicht
                    # verhindern; die gelesenen Calls bleiben trotzdem nutzbar.
                    pass
        return calls_by_account


def evaluate_account_contact_snapshot(
    snapshot: AccountContactSnapshot,
    *,
    today: date | None = None,
) -> tuple[ProjectContactEvaluation, ...]:
    """Erzeugt Regeln 13 aus CRM sowie 2 und 4 aus Zoho Projects."""

    reference_date = today or date.today()
    selection = select_relevant_sales_projects(snapshot.deals, today=reference_date)
    results: list[ProjectContactEvaluation] = []

    for project in selection.projects:
        # Termine des Beraters des anderen Produkts zählen nicht (#36346).
        project_meetings = _meetings_for_product(snapshot, project.product)
        initial_phone_call_check = evaluate_initial_phone_call(
            snapshot.calls,
            closing_date=project.closing_date,
            today=reference_date,
            advisor_name=_advisor_for_product(snapshot, project.product),
        )
        results.append(ProjectContactEvaluation(
            account_id=snapshot.account_id,
            account_name=snapshot.account_name,
            advisor_name=_advisor_for_product(snapshot, project.product),
            project=project,
            check=initial_phone_call_check,
            notes=project.notes + initial_phone_call_check.notes,
            criterion_id="1",
            criterion_name="Ersttelefonat",
        ))

        initial_meeting_duration_check = evaluate_initial_meeting_duration(
            project_meetings,
            today=reference_date,
        )
        results.append(ProjectContactEvaluation(
            account_id=snapshot.account_id,
            account_name=snapshot.account_name,
            advisor_name=_advisor_for_product(snapshot, project.product),
            project=project,
            check=initial_meeting_duration_check,
            notes=project.notes + initial_meeting_duration_check.notes,
            criterion_id="3",
            criterion_name="Dauer Ersttermin",
        ))

        first_annual_meeting_check = evaluate_first_annual_meeting(
            project_meetings,
            today=reference_date,
        )
        results.append(ProjectContactEvaluation(
            account_id=snapshot.account_id,
            account_name=snapshot.account_name,
            advisor_name=_advisor_for_product(snapshot, project.product),
            project=project,
            check=first_annual_meeting_check,
            notes=project.notes + first_annual_meeting_check.notes,
            criterion_id="16",
            criterion_name="Terminvereinbarung erstes Jahresgespräch",
        ))

        regular_annual_meeting_check = evaluate_regular_annual_meeting(
            project_meetings,
            today=reference_date,
        )
        results.append(ProjectContactEvaluation(
            account_id=snapshot.account_id,
            account_name=snapshot.account_name,
            advisor_name=_advisor_for_product(snapshot, project.product),
            project=project,
            check=regular_annual_meeting_check,
            notes=project.notes + regular_annual_meeting_check.notes,
            criterion_id="17",
            criterion_name="Terminvereinbarung Jahresgespräch",
        ))

        annual_meeting_duration_check = evaluate_annual_meeting_duration(
            project_meetings,
            today=reference_date,
        )
        results.append(ProjectContactEvaluation(
            account_id=snapshot.account_id,
            account_name=snapshot.account_name,
            advisor_name=_advisor_for_product(snapshot, project.product),
            project=project,
            check=annual_meeting_duration_check,
            notes=project.notes + annual_meeting_duration_check.notes,
            criterion_id="18",
            criterion_name="Dauer Jahresgespräch",
        ))

        check = evaluate_regular_customer_contact(
            project_meetings,
            closing_date=project.closing_date,
            today=reference_date,
        )
        results.append(ProjectContactEvaluation(
            account_id=snapshot.account_id,
            account_name=snapshot.account_name,
            advisor_name=_advisor_for_product(snapshot, project.product),
            project=project,
            check=check,
            notes=project.notes + check.notes,
        ))

        advisor_change_check = evaluate_advisor_change_meeting(
            project_meetings,
            takeover_date=(
                snapshot.advisor_change_dsb_at if project.product == "DSB"
                else snapshot.advisor_change_isb_at
            ),
            today=reference_date,
        )
        results.append(ProjectContactEvaluation(
            account_id=snapshot.account_id,
            account_name=snapshot.account_name,
            advisor_name=_advisor_for_product(snapshot, project.product),
            project=project,
            check=advisor_change_check,
            notes=project.notes + advisor_change_check.notes,
            criterion_id="24",
            criterion_name="Vereinbarung Termin Beraterwechsel",
        ))

        offboarding_check = evaluate_customer_offboarding(
            project_meetings,
            project_end_date=project.effective_end_date or project.contract_end,
            today=reference_date,
        )
        results.append(ProjectContactEvaluation(
            account_id=snapshot.account_id,
            account_name=snapshot.account_name,
            advisor_name=_advisor_for_product(snapshot, project.product),
            project=project,
            check=offboarding_check,
            notes=project.notes + offboarding_check.notes,
            criterion_id="25",
            criterion_name="Vereinbarung Offboarding-Termin",
        ))

        lsi_seal_check = evaluate_lsi_seal(
            granted_at=snapshot.lsi_seal_granted_at,
            valid_until=snapshot.lsi_seal_valid_until,
            closing_date=project.closing_date,
            today=reference_date,
        )
        results.append(ProjectContactEvaluation(
            account_id=snapshot.account_id,
            account_name=snapshot.account_name,
            advisor_name=_advisor_for_product(snapshot, project.product),
            project=project,
            check=lsi_seal_check,
            notes=project.notes + lsi_seal_check.notes,
            criterion_id="28",
            criterion_name="LSI-Siegel im CRM",
        ))

        facilities_check = evaluate_customer_facilities(
            customer_type=snapshot.customer_type,
            facility_count=snapshot.facility_count,
            closing_date=project.closing_date,
            today=reference_date,
        )
        results.append(ProjectContactEvaluation(
            account_id=snapshot.account_id,
            account_name=snapshot.account_name,
            advisor_name=_advisor_for_product(snapshot, project.product),
            project=project,
            check=facilities_check,
            notes=project.notes + facilities_check.notes,
            criterion_id="29",
            criterion_name="Eintragung der Kundeninformationen bei Projektstart in CRM",
        ))

        if project.product in {"DSB", "ISB"}:
            measure_plan_check = evaluate_measure_plan_file(
                project_meetings,
                file_count=(
                    snapshot.measure_plan_dsb_file_count
                    if project.product == "DSB"
                    else snapshot.measure_plan_isb_file_count
                ),
                product=project.product,
                today=reference_date,
                read_error=snapshot.myactago_error,
            )
            results.append(ProjectContactEvaluation(
                account_id=snapshot.account_id,
                account_name=snapshot.account_name,
                advisor_name=_advisor_for_product(snapshot, project.product),
                project=project,
                check=measure_plan_check,
                notes=project.notes + measure_plan_check.notes,
                criterion_id="8",
                criterion_name="Ablage Maßnahmenplan",
            ))

        gap_documents_check = evaluate_gap_analysis_documents(
            project_meetings,
            file_counts={
                "Compliance Tool": snapshot.gap_compliance_file_count,
                "Begehungsprotokolle": snapshot.gap_protocol_file_count,
                "Mitschriften": snapshot.gap_notes_file_count,
            },
            today=reference_date,
            read_error=snapshot.myactago_error,
        )
        results.append(ProjectContactEvaluation(
            account_id=snapshot.account_id,
            account_name=snapshot.account_name,
            advisor_name=_advisor_for_product(snapshot, project.product),
            project=project,
            check=gap_documents_check,
            notes=project.notes + gap_documents_check.notes,
            criterion_id="9",
            criterion_name="Dokumente der GAP-Analyse",
        ))

        word_file_count, word_files = _word_files_for_product(snapshot, project.product)
        document_filing_check = evaluate_customer_document_filing(
            word_file_count=word_file_count,
            product=project.product,
            read_error=snapshot.myactago_error,
            word_files=word_files,
        )
        results.append(ProjectContactEvaluation(
            account_id=snapshot.account_id,
            account_name=snapshot.account_name,
            advisor_name=_advisor_for_product(snapshot, project.product),
            project=project,
            check=document_filing_check,
            notes=project.notes + document_filing_check.notes,
            criterion_id="27",
            criterion_name="Dokumentenübermittlung",
        ))

    tasks_by_project = dict(snapshot.project_tasks)
    task_errors = dict(snapshot.project_task_errors)
    for project in selection.projects:
        # Termine des Beraters des anderen Produkts zählen nicht (#36346).
        project_meetings = _meetings_for_product(snapshot, project.product)
        projects_project_id = project.projects_project_id or ""
        kickoff_check = evaluate_kickoff_gap_task(
            tasks_by_project.get(projects_project_id, ()),
            closing_date=project.closing_date,
            today=reference_date,
            project_id=projects_project_id,
            load_error=task_errors.get(projects_project_id),
        )
        results.append(ProjectContactEvaluation(
            account_id=snapshot.account_id,
            account_name=snapshot.account_name,
            advisor_name=_advisor_for_product(snapshot, project.product),
            project=project,
            check=kickoff_check,
            notes=project.notes + kickoff_check.notes,
            criterion_id="2",
            criterion_name="Nachvollziehbare Vereinbarung Ersttermin",
        ))

        flat_documents_check = evaluate_flat_documents(
            tasks_by_project.get(projects_project_id, ()),
            project_meetings,
            today=reference_date,
            load_error=task_errors.get(projects_project_id),
        )
        results.append(ProjectContactEvaluation(
            account_id=snapshot.account_id,
            account_name=snapshot.account_name,
            advisor_name=_advisor_for_product(snapshot, project.product),
            project=project,
            check=flat_documents_check,
            notes=project.notes + flat_documents_check.notes,
            criterion_id="12",
            criterion_name="Erstellung Flatdokumente",
        ))

        document_review_check = evaluate_regular_document_review(
            tasks_by_project.get(projects_project_id, ()),
            product=project.product,
            today=reference_date,
            project_id=projects_project_id,
            load_error=task_errors.get(projects_project_id),
        )
        results.append(ProjectContactEvaluation(
            account_id=snapshot.account_id,
            account_name=snapshot.account_name,
            advisor_name=_advisor_for_product(snapshot, project.product),
            project=project,
            check=document_review_check,
            notes=project.notes + document_review_check.notes,
            criterion_id="19",
            criterion_name=(
                "Review DSMS-Dokumente (bei Bedarf Aufgaben erstellen)"
                if project.product == "DSB"
                else "Review ISEC-Dokumente (bei Bedarf Aufgaben erstellen)"
            ),
        ))

        if project.product == "DSB":
            webcheck_review_check = evaluate_regular_webcheck_review(
                tasks_by_project.get(projects_project_id, ()),
                today=reference_date,
                project_id=projects_project_id,
                load_error=task_errors.get(projects_project_id),
            )
            results.append(ProjectContactEvaluation(
                account_id=snapshot.account_id,
                account_name=snapshot.account_name,
                advisor_name=_advisor_for_product(snapshot, project.product),
                project=project,
                check=webcheck_review_check,
                notes=project.notes + webcheck_review_check.notes,
                criterion_id="20",
                criterion_name="Review Web-Check und DSE",
            ))

        customer_inquiries_check = evaluate_customer_inquiries(
            tasks_by_project.get(projects_project_id, ()),
            project_id=projects_project_id,
            load_error=task_errors.get(projects_project_id),
        )
        results.append(ProjectContactEvaluation(
            account_id=snapshot.account_id,
            account_name=snapshot.account_name,
            advisor_name=_advisor_for_product(snapshot, project.product),
            project=project,
            check=customer_inquiries_check,
            notes=project.notes + customer_inquiries_check.notes,
            criterion_id="21",
            criterion_name="Abschluss Kundenanfragen",
        ))

        customer_follow_up_check = evaluate_customer_follow_up_status(
            tasks_by_project.get(projects_project_id, ()),
            today=reference_date,
            project_id=projects_project_id,
            load_error=task_errors.get(projects_project_id),
        )
        results.append(ProjectContactEvaluation(
            account_id=snapshot.account_id,
            account_name=snapshot.account_name,
            advisor_name=_advisor_for_product(snapshot, project.product),
            project=project,
            check=customer_follow_up_check,
            notes=project.notes + customer_follow_up_check.notes,
            criterion_id="22",
            criterion_name="Status Rückfrage an Kunde",
        ))

        initial_effort_check = evaluate_initial_effort_task(
            tasks_by_project.get(projects_project_id, ()),
            today=reference_date,
            project_id=projects_project_id,
            load_error=task_errors.get(projects_project_id),
        )
        results.append(ProjectContactEvaluation(
            account_id=snapshot.account_id,
            account_name=snapshot.account_name,
            advisor_name=_advisor_for_product(snapshot, project.product),
            project=project,
            check=initial_effort_check,
            notes=project.notes + initial_effort_check.notes,
            criterion_id="7",
            criterion_name="Abschluss Erstaufwand",
        ))

        result_presentation_check = evaluate_result_presentation_meeting(
            project_meetings,
            tasks_by_project.get(projects_project_id, ()),
            today=reference_date,
            project_id=projects_project_id,
            load_error=task_errors.get(projects_project_id),
        )
        results.append(ProjectContactEvaluation(
            account_id=snapshot.account_id,
            account_name=snapshot.account_name,
            advisor_name=_advisor_for_product(snapshot, project.product),
            project=project,
            check=result_presentation_check,
            notes=project.notes + result_presentation_check.notes,
            criterion_id="6",
            criterion_name="Vereinbarung Zielgespräch",
        ))

        if project.product == "DSB":
            webcheck_check = evaluate_webcheck_task(
                tasks_by_project.get(projects_project_id, ()),
                closing_date=project.closing_date,
                today=reference_date,
                project_id=projects_project_id,
                load_error=task_errors.get(projects_project_id),
            )
            results.append(ProjectContactEvaluation(
                account_id=snapshot.account_id,
                account_name=snapshot.account_name,
                advisor_name=_advisor_for_product(snapshot, project.product),
                project=project,
                check=webcheck_check,
                notes=project.notes + webcheck_check.notes,
                criterion_id="4",
                criterion_name="Anstoßen der Durchführung Webcheck",
            ))

            notification_check = evaluate_authority_notification_task(
                tasks_by_project.get(projects_project_id, ()),
                closing_date=project.closing_date,
                today=reference_date,
                project_id=projects_project_id,
                load_error=task_errors.get(projects_project_id),
            )
            results.append(ProjectContactEvaluation(
                account_id=snapshot.account_id,
                account_name=snapshot.account_name,
                advisor_name=_advisor_for_product(snapshot, project.product),
                project=project,
                check=notification_check,
                notes=project.notes + notification_check.notes,
                criterion_id="5",
                criterion_name="Meldung Aufsichtsbehörde",
            ))

    return tuple(results)


def _advisor_for_product(
    snapshot: AccountContactSnapshot,
    product: str,
) -> str | None:
    normalized_product = str(product or "").strip().upper()
    if normalized_product == "DSB":
        return snapshot.advisor_dsb
    if normalized_product == "ISB":
        return snapshot.advisor_isb
    return None


def _person_keys(value: Any) -> set[str]:
    """Vergleichsschlüssel (ID, E-Mail, Name) eines Zoho-Benutzers bzw. Lookups."""
    keys: set[str] = set()
    if value is None:
        return keys
    if isinstance(value, dict):
        for key in ("id", "email", "name", "full_name", "display_value"):
            text = str(value.get(key) or "").strip()
            if text:
                keys.add(_normalize_person_key(text))
    elif isinstance(value, (list, tuple)):
        for item in value:
            keys |= _person_keys(item)
    else:
        text = str(value).strip()
        if text:
            keys.add(_normalize_person_key(text))
    keys.discard("")
    return keys


def _normalize_person_key(value: str) -> str:
    return "".join(character for character in value.casefold() if character.isalnum())


_ADVISOR_DEAL_FIELDS = {
    "DSB": "Account_Name.Berater_DSB",
    "ISB": "Account_Name.Berater_ISB",
}


def _advisor_keys(snapshot: AccountContactSnapshot, product: str | None) -> set[str]:
    """Schlüssel des zuständigen Beraters für DSB bzw. ISB eines Accounts."""
    normalized_product = str(product or "").strip().upper()
    field = _ADVISOR_DEAL_FIELDS.get(normalized_product)
    if field is None:
        return set()
    keys = _person_keys(_advisor_for_product(snapshot, normalized_product))
    for deal in snapshot.deals:
        keys |= _person_keys(deal.get(field))
    return keys


def _meeting_products(meeting: dict[str, Any]) -> set[str]:
    """Produkte aus dem Mehrfachauswahlfeld „Produkt“ eines CRM-Meetings (DSB/ISB).

    Zoho liefert eine Liste („Informationssicherheit“, „Datenschutz“), ältere
    Daten teils einen Text mit Komma. Andere Werte (z. B. „KI-Beratung“) zählen nicht.
    """
    raw = meeting.get("Produkt") if isinstance(meeting, dict) else None
    values = raw if isinstance(raw, (list, tuple)) else re.split(r"[,;]", str(raw or ""))
    products = set()
    for value in values:
        product = normalize_product(str(value or "").strip())
        if product:
            products.add(product)
    return products


def _meetings_for_product(
    snapshot: AccountContactSnapshot,
    product: str | None,
) -> tuple[dict[str, Any], ...]:
    """Termine, die für ein Produkt gewertet werden (#36346 Punkt 5).

    Ein Termin zählt nicht für ein Produkt, wenn ihn der zuständige Berater des
    anderen Produkts eingetragen hat (Besitzer des CRM-Meetings), z. B. zählt ein
    Jahresgespräch des DSB nicht für ISEC. Ausnahme: Steht das Produkt im Feld
    „Produkt“ des Meetings (gemeinsame Termine wie „ISEC+DS Sensibilisierung“,
    Feld „Informationssicherheit, Datenschutz“), zählt der Termin für beide
    Produkte (Rückmeldung Tatjana 28.10.2026). Termine des eigenen Beraters und
    Termine Dritter (früherer Berater, Bereichsleitung, Backoffice) zählen
    weiterhin. Betreut dieselbe Person beide Produkte, zählen alle Termine.
    """
    meetings = tuple(snapshot.meetings)
    normalized_product = str(product or "").strip().upper()
    other_product = {"DSB": "ISB", "ISB": "DSB"}.get(normalized_product)
    if other_product is None:
        return meetings
    own_keys = _advisor_keys(snapshot, normalized_product)
    other_keys = _advisor_keys(snapshot, other_product)
    if not other_keys or own_keys & other_keys:
        return meetings
    return tuple(
        meeting for meeting in meetings
        if normalized_product in _meeting_products(meeting)
        or not (_person_keys(meeting.get("Owner") or meeting.get("owner")) & other_keys)
    )


def _highest_traffic_light(
    evaluations: Iterable[ProjectContactEvaluation],
) -> TrafficLight | None:
    severity = {
        TrafficLight.GREEN: 1,
        TrafficLight.ORANGE: 2,
        TrafficLight.RED: 3,
        TrafficLight.ESCALATION: 4,
    }
    values = tuple(
        evaluation.check.traffic_light
        for evaluation in evaluations
        if evaluation.check.traffic_light is not None
    )
    return max(values, key=severity.__getitem__) if values else None


def _count_column_value(row: dict[str, Any]) -> int | None:
    """Liest den Wert einer COUNT-Spalte unabhängig von der Schreibweise des Schlüssels."""
    for key, value in row.items():
        if "count" in str(key).casefold():
            try:
                return int(value)
            except (TypeError, ValueError):
                return None
    return None


def advisor_assignments_from_projects(
    projects: Iterable[Any],
) -> tuple[tuple[str, int, int], ...]:
    """Leitet Berater-Zuordnungen aus den laufenden Projekten eines Tagesstands ab.

    Je Berater wird gezählt, wie viele Accounts ein laufendes DSB- bzw.
    ISB-Projekt haben. Dient als Rückfall, wenn die CRM-Abfrage der
    Account-Zuordnungen nicht möglich ist oder ein alter Tagesstand geladen wird.
    """
    accounts: dict[str, tuple[set[str], set[str]]] = defaultdict(lambda: (set(), set()))
    for item in projects:
        advisor_name = str(getattr(item, "advisor_name", "") or "").strip()
        if not advisor_name:
            continue
        project = getattr(item, "project", None)
        product = str(getattr(project, "product", "") or "").strip().upper()
        account_id = str(getattr(item, "account_id", "") or "").strip()
        if not account_id:
            continue
        if product == "DSB":
            accounts[advisor_name][0].add(account_id)
        elif product == "ISB":
            accounts[advisor_name][1].add(account_id)
    return tuple(
        (name, len(values[0]), len(values[1]))
        for name, values in sorted(accounts.items(), key=lambda item: item[0].casefold())
    )


def _extract_advisor_name(value: Any) -> str | None:
    """Normalisiert Zoho-User-/Lookup-Werte ohne festen Antworttyp."""

    if value is None:
        return None
    if isinstance(value, dict):
        for key in ("name", "full_name", "display_value", "email"):
            normalized = str(value.get(key) or "").strip()
            if normalized:
                return normalized
        return None
    if isinstance(value, (list, tuple)):
        names = tuple(
            name
            for item in value
            if (name := _extract_advisor_name(item)) is not None
        )
        return " / ".join(dict.fromkeys(names)) if names else None
    normalized = str(value).strip()
    return normalized or None


def _lookup_id(value: Any) -> str | None:
    if isinstance(value, dict):
        normalized = str(value.get("id") or "").strip()
        return normalized or None
    normalized = str(value or "").strip()
    return normalized if normalized.isdigit() else None


def _lookup_name(value: Any) -> str | None:
    if isinstance(value, dict):
        normalized = str(value.get("name") or "").strip()
        return normalized or None
    return None


def _actago_node_id(value: Any) -> int | None:
    normalized = str(value or "").strip().rstrip("/")
    if not normalized:
        return None
    node_id = normalized.rsplit("/", 1)[-1]
    return int(node_id) if node_id.isdigit() else None


def _fold_name(value: Any) -> str:
    """Normalisiert Ordner-/Dateinamen für Vergleiche (Unicode-NFC, casefold)."""
    return unicodedata.normalize("NFC", str(value or "")).strip().casefold()


# Kriterium 27, Informationssicherheit: nur die Ordner 01, 02 und 03 direkt unter
# dem Raum, in neuer ("01_Leitlinie") und alter Schreibweise ("01. Bestellung ISB").
_ISB_DOCUMENT_TOP_FOLDER_RE = re.compile(r"^0?[1-3](?:[._]|\s)")
_DSB_EXCLUDED_FOLDER_PREFIXES = ("3.2", "3.3", "03.2", "03.3")


def _is_dsb_document_folder(path: tuple[str, ...]) -> bool:
    """Datenschutz: alle Ordner außer 03.2 und 03.3 (Kriterienkatalog Nr. 27)."""
    if "datenschutz" not in path:
        return False
    below_room = path[path.index("datenschutz") + 1:]
    return not any(part.startswith(_DSB_EXCLUDED_FOLDER_PREFIXES) for part in below_room)


def _is_isb_document_folder(path: tuple[str, ...]) -> bool:
    """Informationssicherheit: nur die Ordner 01, 02 und 03 (Kriterienkatalog Nr. 27)."""
    if "informationssicherheit" not in path:
        return False
    index = path.index("informationssicherheit")
    return len(path) > index + 1 and bool(_ISB_DOCUMENT_TOP_FOLDER_RE.match(path[index + 1]))


def _word_files_for_product(
    snapshot: "AccountContactSnapshot",
    product: str | None,
) -> tuple[int | None, tuple[str, ...]]:
    """Anzahl und Pfade der Word-Dateien für das Produkt eines Verkaufsprojekts."""
    normalized_product = str(product or "").strip().upper()
    if normalized_product == "DSB":
        count, files = snapshot.word_document_file_count_dsb, snapshot.word_document_files_dsb
    elif normalized_product == "ISB":
        count, files = snapshot.word_document_file_count_isb, snapshot.word_document_files_isb
    else:
        count, files = None, ()
    if count is None:
        # Ältere Aufrufer kennen nur die Gesamtzahl
        return snapshot.word_document_file_count, ()
    return count, tuple(files)


def _fold_path_parts(path: Any) -> tuple[str, ...]:
    """Zerlegt einen DRACOON-Pfad wie "/Raum/Ordner/" in normalisierte Ordnernamen."""
    return tuple(
        _fold_name(part) for part in str(path or "").replace("\\", "/").split("/") if part.strip()
    )


_HTTP_STATUS_REASONS = {
    401: "Anmeldung abgelaufen",
    403: "keine Berechtigung für den Kundenraum",
    404: "Kundenraum nicht gefunden, my.actago-Link prüfen",
    429: "zu viele Anfragen",
}


class _PhaseTimer:
    """Schreibt die Dauer jedes Ladeschritts ins Log, um langsame Schritte zu finden (#36346)."""

    def __init__(self, label: str) -> None:
        self.label = label
        self.started = time.monotonic()
        self.current: str | None = None
        self.current_started = self.started
        self.durations: list[tuple[str, float]] = []

    def phase(self, name: str | None) -> None:
        now = time.monotonic()
        if self.current is not None:
            duration = now - self.current_started
            self.durations.append((self.current, duration))
            LOGGER.info("%s: %s in %.1f s", self.label, self.current, duration)
        self.current = name
        self.current_started = now

    def finish(self) -> None:
        self.phase(None)
        LOGGER.info(
            "%s: gesamt %.1f s (%s)",
            self.label,
            time.monotonic() - self.started,
            ", ".join(f"{name} {duration:.0f} s" for name, duration in self.durations),
        )


def _describe_exception(exc: BaseException | None) -> str:
    """Kurze, lesbare Fehlerursache für Hinweise in den Prüfergebnissen."""
    if exc is None:
        return "unbekannter Fehler"
    response = getattr(exc, "response", None)
    status_code = getattr(response, "status_code", None)
    if status_code is not None:
        reason = _HTTP_STATUS_REASONS.get(status_code)
        return f"HTTP {status_code} ({reason})" if reason else f"HTTP {status_code}"
    text = str(exc).strip()
    name = type(exc).__name__
    if not text:
        return name
    return f"{name}: {text[:120]}"


def _account_lookup_field(fields: Iterable[dict[str, Any]]) -> str | None:
    """Ermittelt den Lookup auf Accounts aus den Feldmetadaten eines Moduls."""
    for field in fields:
        if str(field.get("data_type") or "").casefold() != "lookup":
            continue
        if "accounts" not in str(field).casefold():
            continue
        api_name = str(field.get("api_name") or "").strip()
        if api_name:
            return api_name
    return None


def _chunks(values: tuple[str, ...], size: int):
    for index in range(0, len(values), size):
        yield values[index:index + size]


def _validated_account_id(account_id: str) -> str:
    normalized = str(account_id or "").strip()
    if not normalized.isdigit():
        raise ValueError("Die Zoho-Account-ID darf nur Ziffern enthalten.")
    return normalized


def _escape_coql_text(value: str) -> str:
    return value.replace("\\", "\\\\").replace("'", "\\'")
