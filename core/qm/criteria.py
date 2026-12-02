"""Maschinenlesbare Regeln für den lokalen, read-only Qualitago-Bereich."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from enum import Enum
from math import ceil
from typing import Any, Iterable, Mapping


RELEVANT_PRODUCTS = frozenset({"DSB", "ISB"})

# Schreibweisen des Auswahllistenfelds "Produkt" am Verkaufsprojekt, die auf
# die beiden intern verwendeten Kürzel abgebildet werden. Die Auswahlliste im
# CRM heißt inzwischen "Datenschutz" bzw. "Informationssicherheit"; ältere
# Tagesstände und Tests verwenden noch "DSB"/"ISB".
PRODUCT_ALIASES: dict[str, str] = {
    "DSB": "DSB",
    "DS": "DSB",
    "DATENSCHUTZ": "DSB",
    "ISB": "ISB",
    "IS": "ISB",
    "ISEC": "ISB",
    "INFORMATIONSSICHERHEIT": "ISB",
}

# Werte, nach denen im CRM gefiltert wird (alle bekannten Schreibweisen).
PRODUCT_QUERY_VALUES: tuple[str, ...] = (
    "DSB", "ISB", "Datenschutz", "Informationssicherheit",
)


def normalize_product(value: object) -> str | None:
    """Bildet den CRM-Wert von "Produkt" auf "DSB"/"ISB" ab, sonst None."""
    text = str(value or "").strip()
    if not text:
        return None
    return PRODUCT_ALIASES.get(text.upper())


def product_filter_clause() -> str:
    """COQL-Bedingung für alle bekannten DSB-/ISB-Schreibweisen von "Produkt"."""
    quoted = ",".join(f"'{value}'" for value in PRODUCT_QUERY_VALUES)
    return f"(Produkt in ({quoted}))"


class TrafficLight(str, Enum):
    GREEN = "Grün"
    ORANGE = "Orange"
    RED = "Rot"
    ESCALATION = "Eskalation"


@dataclass(frozen=True)
class QualityCriterion:
    id: str
    process: str
    name: str
    source: str
    orange_after_workdays: int
    red_after_workdays: int
    escalation_after_workdays: int


REGULAR_CUSTOMER_CONTACT = QualityCriterion(
    id="13",
    process="Flatrate",
    name="Regelmäßiger Kundenkontakt",
    source="CRM",
    orange_after_workdays=50,
    red_after_workdays=60,
    escalation_after_workdays=70,
)

INITIAL_PHONE_CALL = QualityCriterion(
    id="1",
    process="Projektstart",
    name="Ersttelefonat",
    source="CRM",
    orange_after_workdays=5,
    red_after_workdays=2,
    escalation_after_workdays=1,
)

KICKOFF_GAP_TASK = QualityCriterion(
    id="2",
    process="Projektstart",
    name="Nachvollziehbare Vereinbarung Ersttermin",
    source="Projects",
    orange_after_workdays=1,
    red_after_workdays=3,
    escalation_after_workdays=5,
)

WEBCHECK_TASK = QualityCriterion(
    id="4",
    process="Projektstart",
    name="Anstoßen der Durchführung Webcheck",
    source="Projects",
    orange_after_workdays=10,
    red_after_workdays=15,
    escalation_after_workdays=20,
)

AUTHORITY_NOTIFICATION_TASK = QualityCriterion(
    id="5",
    process="Projektstart",
    name="Meldung Aufsichtsbehörde",
    source="Projects",
    orange_after_workdays=10,
    red_after_workdays=15,
    escalation_after_workdays=20,
)

INITIAL_EFFORT_TASK = QualityCriterion(
    id="7",
    process="Projektstart",
    name="Abschluss Erstaufwand",
    source="Projects",
    orange_after_workdays=30,
    red_after_workdays=50,
    escalation_after_workdays=60,
)

RESULT_PRESENTATION_MEETING = QualityCriterion(
    id="6",
    process="Projektstart",
    name="Vereinbarung Zielgespräch",
    source="CRM",
    orange_after_workdays=30,
    red_after_workdays=50,
    escalation_after_workdays=60,
)

FIRST_ANNUAL_MEETING = QualityCriterion(
    id="16",
    process="Flatrate",
    name="Terminvereinbarung erstes Jahresgespräch",
    source="CRM",
    orange_after_workdays=200,
    red_after_workdays=250,
    escalation_after_workdays=260,
)

REGULAR_ANNUAL_MEETING = QualityCriterion(
    id="17",
    process="Flatrate",
    name="Terminvereinbarung Jahresgespräch",
    source="CRM",
    orange_after_workdays=200,
    red_after_workdays=250,
    escalation_after_workdays=260,
)

FLAT_DOCUMENTS = QualityCriterion(
    id="12",
    process="Flatrate",
    name="Erstellung Flatdokumente",
    source="Projects",
    orange_after_workdays=110,
    red_after_workdays=150,
    escalation_after_workdays=200,
)

REGULAR_DOCUMENT_REVIEW = QualityCriterion(
    id="19",
    process="Flatrate",
    name="Regelmäßiger Review",
    source="Projects",
    orange_after_workdays=500,
    red_after_workdays=500,
    escalation_after_workdays=500,
)

REGULAR_WEBCHECK_REVIEW = QualityCriterion(
    id="20",
    process="Flatrate",
    name="Regelmäßiger Webcheck",
    source="Projects",
    orange_after_workdays=250,
    red_after_workdays=250,
    escalation_after_workdays=250,
)

CUSTOMER_INQUIRIES = QualityCriterion(
    id="21",
    process="Flatrate",
    name="Abschluss Kundenanfragen",
    source="Projects",
    orange_after_workdays=25,
    red_after_workdays=48,
    escalation_after_workdays=96,
)

CUSTOMER_FOLLOW_UP = QualityCriterion(
    id="22",
    process="Flatrate",
    name="Status Rückfrage an Kunde",
    source="Projects",
    orange_after_workdays=10,
    red_after_workdays=14,
    escalation_after_workdays=16,
)

ADVISOR_CHANGE_MEETING = QualityCriterion(
    id="24",
    process="Beraterwechsel",
    name="Vereinbarung Termin Beraterwechsel",
    source="CRM",
    orange_after_workdays=10,
    red_after_workdays=15,
    escalation_after_workdays=20,
)

CUSTOMER_OFFBOARDING = QualityCriterion(
    id="25",
    process="Kunden-Offboarding",
    name="Vereinbarung Offboarding-Termin",
    source="CRM",
    orange_after_workdays=30,
    red_after_workdays=25,
    escalation_after_workdays=20,
)

LSI_SEAL = QualityCriterion(
    id="28",
    process="Allgemein",
    name="LSI-Siegel im CRM",
    source="CRM",
    orange_after_workdays=15,
    red_after_workdays=30,
    escalation_after_workdays=40,
)

CUSTOMER_FACILITIES = QualityCriterion(
    id="29",
    process="Allgemein",
    name="Eintragung der Kundeninformationen bei Projektstart in CRM",
    source="CRM",
    orange_after_workdays=5,
    red_after_workdays=15,
    escalation_after_workdays=25,
)

MEASURE_PLAN_FILE = QualityCriterion(
    id="8",
    process="Projektstart",
    name="Ablage Maßnahmenplan",
    source="my.actago",
    orange_after_workdays=5,
    red_after_workdays=10,
    escalation_after_workdays=14,
)

GAP_ANALYSIS_DOCUMENTS = QualityCriterion(
    id="9",
    process="Projektstart",
    name="Dokumente der GAP-Analyse",
    source="my.actago",
    orange_after_workdays=5,
    red_after_workdays=14,
    escalation_after_workdays=20,
)


@dataclass(frozen=True)
class SalesProjectSelection:
    """Ergebnis der ausschließlich lesenden Verkaufsprojekt-Auswahl."""

    eligible: bool
    products: tuple[str, ...]
    projects: tuple[RelevantSalesProject, ...]
    notes: tuple[str, ...]


@dataclass(frozen=True)
class RelevantSalesProject:
    id: str
    name: str
    product: str
    stage: str
    closing_date: date | None
    notes: tuple[str, ...]
    cancelled_at: date | None = None
    contract_end: date | None = None
    effective_end_date: date | None = None
    warning_status: str | None = None
    projects_project_id: str | None = None


@dataclass(frozen=True)
class ContactCheckResult:
    """Read-only Prüfergebnis für den regelmäßigen Kundenkontakt."""

    last_meeting_date: date | None
    reference_date: date | None
    reference_source: str | None
    workdays_since_contact: int | None
    traffic_light: TrafficLight | None
    notes: tuple[str, ...]
    # Strukturierter Messwert der Prüfung (z. B. Meetingdauer in Minuten),
    # damit Auswertungen nicht auf den Befundtext angewiesen sind. Für
    # fristbasierte Regeln steckt der Messwert in ``workdays_since_contact``.
    measured_value: int | None = None
    measured_unit: str | None = None

    def measurement(self) -> tuple[int, str] | None:
        """Liefert (Wert, Einheit) der Prüfung oder None.

        Explizite Messwerte (Minuten) haben Vorrang. Ansonsten gelten die
        Werktage als Messwert, wenn die Prüfung eine echte Referenz (Datum)
        hat; Platzhalter-Nullen ohne Referenzdatum werden ignoriert.
        """
        if self.measured_value is not None:
            return self.measured_value, self.measured_unit or ""
        if (
            self.workdays_since_contact is not None
            and self.reference_date is not None
            and self.reference_source not in {None, "my.actago"}
        ):
            return self.workdays_since_contact, "Werktage"
        return None


def format_measurement(value: int, unit: str) -> str:
    """Formatiert einen Messwert lesbar (Minuten als Std./Min.)."""
    if unit == "Min.":
        return _format_duration_minutes(int(value))
    return f"{value} {unit}".strip()


def evaluate_initial_phone_call(
    calls: Iterable[Mapping[str, Any]],
    *,
    closing_date: date | str | None = None,
    today: date | None = None,
    advisor_name: str | None = None,
) -> ContactCheckResult:
    """Prüft das Ersttelefonat inklusive Mindestdauer von 20 Minuten.

    Ein abgeschlossener CRM-Call zählt, wenn er mindestens 20 Minuten dauert
    und sein Owner dem für das Verkaufsprojekt zuständigen Berater entspricht.
    Sobald dieser Nachweis vorliegt, ist das Kriterium grün – auch wenn der
    Call erst nach Projektstart geführt wurde.
    """
    reference_date = today or date.today()
    project_start = _as_date(closing_date)
    if project_start is None:
        return ContactCheckResult(
            None, None, None, None, None,
            ("Kein Closing_Date vorhanden; Ersttelefonat kann nicht bewertet werden.",),
        )
    normalized_advisor = _normalize_person_name(advisor_name)
    if not normalized_advisor:
        return ContactCheckResult(
            None, None, None, None, None,
            ("Kein zuständiger Berater am Verkaufsprojekt hinterlegt; Ersttelefonat kann nicht zugeordnet werden.",),
        )

    matching_calls = tuple(
        call for call in calls
        if (call_date := _as_date(call.get("Call_Start_Time"))) is not None
        and call_date <= reference_date
        and _normalize_person_name(_call_owner_name(call)) == normalized_advisor
    )
    valid_calls = tuple(
        call for call in matching_calls
        if _call_is_completed(call) and (_call_duration_minutes(call) or 0) >= 20
    )

    if valid_calls:
        call = min(valid_calls, key=lambda item: _as_date(item.get("Call_Start_Time")) or project_start)
        call_date = _as_date(call.get("Call_Start_Time"))
        assert call_date is not None
        workdays_before_start = count_workdays(call_date, project_start)
        late_note = (
            f"Verspätet erfüllt: Call wurde am {call_date.isoformat()} geführt; "
            "der Solltermin lag mindestens fünf Werktage vor Projektstart."
            if workdays_before_start < INITIAL_PHONE_CALL.orange_after_workdays
            else ""
        )
        return ContactCheckResult(
            last_meeting_date=call_date,
            reference_date=call_date,
            reference_source="Call",
            workdays_since_contact=0,
            traffic_light=TrafficLight.GREEN,
            notes=(
                "Abgeschlossener Call des zuständigen Beraters mit mindestens "
                "20 Minuten Dauer gefunden."
                + (f" {late_note}" if late_note else ""),
            ),
        )

    workdays_until_start = count_workdays(reference_date, project_start)
    traffic_light = _initial_phone_call_traffic_light(workdays_until_start)
    if matching_calls:
        evidence_note = (
            "Ein Call des zuständigen Beraters wurde gefunden, erreicht aber nicht "
            "die erforderliche Dauer von 20 Minuten, enthält keine Dauerangabe "
            "oder ist noch nicht abgeschlossen."
        )
    else:
        evidence_note = "Kein Call mit mindestens 20 Minuten des zuständigen Beraters im CRM gefunden."
    return ContactCheckResult(
        last_meeting_date=None,
        reference_date=project_start,
        reference_source="Closing_Date",
        workdays_since_contact=workdays_until_start,
        traffic_light=traffic_light,
        notes=(
            f"{evidence_note} Projektstart in {workdays_until_start} Werktagen "
            "bzw. bereits erreicht.",
        ),
    )


def evaluate_initial_meeting_duration(
    meetings: Iterable[Mapping[str, Any]],
    *,
    today: date | None = None,
) -> ContactCheckResult:
    """Prüft die Mindestdauer von sechs Stunden für Kick-off und GAP-Analyse."""
    reference_date = today or date.today()
    matching_meetings = tuple(
        meeting for meeting in meetings
        if (meeting_date := _as_date(meeting.get("Start_DateTime"))) is not None
        and meeting_date <= reference_date
        and _is_kickoff_gap_meeting(meeting)
    )
    if not matching_meetings:
        return ContactCheckResult(
            None, None, None, None, TrafficLight.RED,
            ("Kein CRM-Meeting mit Kick-off- und GAP-Analyse-Bezug gefunden.",),
        )

    # Das längste passende Meeting entscheidet; die tatsächliche Dauer wird
    # im Befund genannt, damit sie ohne Blick ins CRM nachvollziehbar ist.
    meeting = max(
        matching_meetings,
        key=lambda item: (_meeting_duration_minutes(item) or -1),
    )
    meeting_date = _as_date(meeting.get("Start_DateTime"))
    duration = _meeting_duration_minutes(meeting)
    meeting_count = len(matching_meetings)
    count_hint = f" ({meeting_count} passende Meetings, längstes gewertet)" if meeting_count > 1 else ""
    if duration is not None and duration >= 360:
        return ContactCheckResult(
            meeting_date, meeting_date, "Meeting", 0, TrafficLight.GREEN,
            (
                f"Kick-off- und GAP-Analyse-Meeting am {meeting_date.isoformat()} "
                f"mit {_format_duration_minutes(duration)} Dauer (mindestens 6 Std. erfüllt){count_hint}.",
            ),
            measured_value=duration,
            measured_unit="Min.",
        )

    reason = (
        f"nur {_format_duration_minutes(duration)} statt mindestens 6 Std." if duration is not None
        else "kein auswertbares Enddatum"
    )
    return ContactCheckResult(
        meeting_date, meeting_date, "Meeting", 0, TrafficLight.RED,
        (f"Kick-off- und GAP-Analyse-Meeting am {meeting_date.isoformat()} hat {reason}{count_hint}.",),
        measured_value=duration,
        measured_unit="Min." if duration is not None else None,
    )


def evaluate_kickoff_gap_task(
    tasks: Iterable[Mapping[str, Any]],
    *,
    closing_date: date | str | None = None,
    today: date | None = None,
    project_id: str | None = None,
    load_error: str | None = None,
) -> ContactCheckResult:
    """Prüft Regel 2 anhand zweier erledigter Zoho-Projects-Aufgaben.

    Als vollständiger Nachweis müssen im über ``projektid`` verknüpften
    Projects-Projekt beide Aufgaben erledigt vorhanden sein:

    - ``Kick-Off durchführen``
    - ``GAP-Analyse durchführen``

    Der Titelvergleich ignoriert Groß-/Kleinschreibung, mehrfachen Leerraum
    und unterschiedliche Bindestrichzeichen. Für die grüne Bewertung reicht
    der Status "Erledigt" bei beiden Aufgaben aus. Ein Startdatum wird – sofern
    vorhanden – nur als zusätzliche Referenz angezeigt und ist keine Pflicht.
    """

    reference_date = today or date.today()
    normalized_project_id = str(project_id or "").strip()
    if not normalized_project_id:
        return ContactCheckResult(
            last_meeting_date=None,
            reference_date=None,
            reference_source=None,
            workdays_since_contact=None,
            traffic_light=None,
            notes=(
                "Keine Zoho-Projects-Projekt-ID im CRM-Feld 'projektid' hinterlegt.",
            ),
        )
    if not normalized_project_id.isdigit():
        return ContactCheckResult(
            last_meeting_date=None,
            reference_date=None,
            reference_source=None,
            workdays_since_contact=None,
            traffic_light=None,
            notes=(
                f"Die Projects-Projekt-ID '{normalized_project_id}' ist nicht numerisch.",
            ),
        )
    if load_error:
        return ContactCheckResult(
            last_meeting_date=None,
            reference_date=None,
            reference_source=None,
            workdays_since_contact=None,
            traffic_light=None,
            notes=(f"Zoho-Projects-Aufgaben konnten nicht gelesen werden: {load_error}",),
        )

    task_rows = tuple(tasks)
    completed_tasks = tuple(task for task in task_rows if _task_is_completed(task))

    kickoff_task = next(
        (task for task in completed_tasks if _is_kickoff_task(task)),
        None,
    )
    gap_task = next(
        (task for task in completed_tasks if _is_gap_analysis_task(task)),
        None,
    )

    if kickoff_task is not None and gap_task is not None:
        kickoff_start = _task_start_date(kickoff_task)
        gap_start = _task_start_date(gap_task)
        available_start_dates = tuple(
            value for value in (kickoff_start, gap_start) if value is not None
        )
        completed_reference = (
            max(available_start_dates) if available_start_dates else None
        )

        def completed_note(title: str, start_date: date | None) -> str:
            if start_date is None:
                return (
                    f"'{title}' ist erledigt "
                    "(kein Startdatum hinterlegt; für die Bewertung nicht erforderlich)."
                )
            return f"'{title}' ist erledigt (Startdatum {start_date.isoformat()})."

        return ContactCheckResult(
            last_meeting_date=completed_reference,
            reference_date=completed_reference,
            reference_source="Projects-Aufgaben",
            workdays_since_contact=0,
            traffic_light=TrafficLight.GREEN,
            notes=(
                completed_note("Kick-Off durchführen", kickoff_start),
                completed_note("GAP-Analyse durchführen", gap_start),
            ),
        )

    missing_tasks: list[str] = []
    if kickoff_task is None:
        missing_tasks.append("Kick-Off durchführen")
    if gap_task is None:
        missing_tasks.append("GAP-Analyse durchführen")

    project_start = _as_date(closing_date)
    inspected_titles = tuple(
        _task_title(task) for task in completed_tasks if _task_title(task)
    )
    title_note = (
        " Erledigte Aufgabentitel geprüft: " + "; ".join(inspected_titles[:10])
        if inspected_titles
        else " Es wurden keine erledigten Aufgaben gefunden."
    )
    missing_note = "Fehlender erledigter Nachweis: " + ", ".join(missing_tasks) + "."

    if project_start is None:
        return ContactCheckResult(
            last_meeting_date=None,
            reference_date=None,
            reference_source="Projects-Aufgaben",
            workdays_since_contact=None,
            traffic_light=None,
            notes=(missing_note + " Kein Closing_Date vorhanden." + title_note,),
        )

    elapsed_workdays = count_workdays(project_start, reference_date)
    if elapsed_workdays > KICKOFF_GAP_TASK.escalation_after_workdays:
        traffic_light = TrafficLight.ESCALATION
    elif elapsed_workdays > KICKOFF_GAP_TASK.red_after_workdays:
        traffic_light = TrafficLight.RED
    elif elapsed_workdays > KICKOFF_GAP_TASK.orange_after_workdays:
        traffic_light = TrafficLight.ORANGE
    else:
        traffic_light = TrafficLight.GREEN

    return ContactCheckResult(
        last_meeting_date=None,
        reference_date=project_start,
        reference_source="Closing_Date",
        workdays_since_contact=elapsed_workdays,
        traffic_light=traffic_light,
        notes=(missing_note + title_note,),
    )

def evaluate_kickoff_gap_meeting(
    meetings: Iterable[Mapping[str, Any]],
    *,
    closing_date: date | str | None = None,
    today: date | None = None,
) -> ContactCheckResult:
    """Kompatibilitätswrapper; Regel 2 wird nicht mehr aus CRM-Meetings bewertet."""
    return evaluate_kickoff_gap_task(
        (),
        closing_date=closing_date,
        today=today,
        project_id=None,
        load_error="Veralteter CRM-Meeting-Aufruf für Regel 2",
    )


def evaluate_webcheck_task(
    tasks: Iterable[Mapping[str, Any]],
    *,
    closing_date: date | str | None = None,
    today: date | None = None,
    project_id: str | None = None,
    load_error: str | None = None,
) -> ContactCheckResult:
    """Prüft Regel 4 anhand der erledigten Projects-Aufgabe Web-Check.

    Die Aufgabe ``Web-Check durchführen`` muss erledigt und einem der
    zulässigen Teams ``Backoffice`` oder ``Team Web-Check`` zugeordnet sein.
    """

    normalized_project_id = str(project_id or "").strip()
    if not normalized_project_id:
        return _missing_projects_result(
            "Keine Zoho-Projects-Projekt-ID im CRM-Feld 'projektid' hinterlegt."
        )
    if not normalized_project_id.isdigit():
        return _missing_projects_result(
            f"Die Projects-Projekt-ID '{normalized_project_id}' ist nicht numerisch."
        )
    if load_error:
        return _missing_projects_result(
            f"Zoho-Projects-Aufgaben konnten nicht gelesen werden: {load_error}"
        )

    webcheck_tasks = tuple(task for task in tasks if _is_webcheck_task(task))
    valid_task = next(
        (
            task for task in webcheck_tasks
            if _task_is_completed(task) and _task_has_allowed_webcheck_team(task)
        ),
        None,
    )
    if valid_task is not None:
        task_date = _task_completed_date(valid_task)
        teams = ", ".join(_task_team_names(valid_task))
        date_note = (
            f"Erledigt am {task_date.isoformat()}."
            if task_date else "Kein Erledigungsdatum hinterlegt."
        )
        return ContactCheckResult(
            last_meeting_date=task_date,
            reference_date=task_date,
            reference_source="Projects-Aufgaben",
            workdays_since_contact=0,
            traffic_light=TrafficLight.GREEN,
            notes=(
                "'Web-Check durchführen' ist erledigt und dem zulässigen Team "
                f"{teams} zugeordnet. {date_note}",
            ),
        )

    if not webcheck_tasks:
        evidence_note = "Die Aufgabe 'Web-Check durchführen' wurde nicht gefunden."
    else:
        completed = tuple(task for task in webcheck_tasks if _task_is_completed(task))
        if completed:
            assigned_teams = "; ".join(
                ", ".join(_task_team_names(task)) or "kein Team" for task in completed
            )
            evidence_note = (
                "'Web-Check durchführen' ist erledigt, aber keinem zulässigen Team "
                f"zugeordnet (gefunden: {assigned_teams})."
            )
        else:
            evidence_note = "'Web-Check durchführen' ist noch nicht erledigt."

    project_start = _as_date(closing_date)
    if project_start is None:
        return ContactCheckResult(
            last_meeting_date=None,
            reference_date=None,
            reference_source="Projects-Aufgaben",
            workdays_since_contact=None,
            traffic_light=None,
            notes=(evidence_note + " Kein Closing_Date vorhanden.",),
        )

    elapsed_workdays = count_workdays(project_start, today or date.today())
    traffic_light = _traffic_light_after_workdays(elapsed_workdays, WEBCHECK_TASK)
    return ContactCheckResult(
        last_meeting_date=None,
        reference_date=project_start,
        reference_source="Closing_Date",
        workdays_since_contact=elapsed_workdays,
        traffic_light=traffic_light,
        notes=(evidence_note,),
    )


def evaluate_authority_notification_task(
    tasks: Iterable[Mapping[str, Any]],
    *,
    closing_date: date | str | None = None,
    today: date | None = None,
    project_id: str | None = None,
    load_error: str | None = None,
) -> ContactCheckResult:
    """Prüft Regel 5 anhand der erledigten Projects-Aufgabe zur Neumeldung."""

    normalized_project_id = str(project_id or "").strip()
    if not normalized_project_id:
        return _missing_projects_result(
            "Keine Zoho-Projects-Projekt-ID im CRM-Feld 'projektid' hinterlegt."
        )
    if not normalized_project_id.isdigit():
        return _missing_projects_result(
            f"Die Projects-Projekt-ID '{normalized_project_id}' ist nicht numerisch."
        )
    if load_error:
        return _missing_projects_result(
            f"Zoho-Projects-Aufgaben konnten nicht gelesen werden: {load_error}"
        )

    notification_tasks = tuple(
        task for task in tasks if _is_authority_notification_task(task)
    )
    valid_task = next(
        (
            task for task in notification_tasks
            if _task_is_completed(task) and _task_team_names(task)
        ),
        None,
    )
    if valid_task is not None:
        task_date = _task_completed_date(valid_task)
        teams = ", ".join(_task_team_names(valid_task))
        date_note = (
            f"Erledigt am {task_date.isoformat()}."
            if task_date else "Kein Erledigungsdatum hinterlegt."
        )
        return ContactCheckResult(
            last_meeting_date=task_date,
            reference_date=task_date,
            reference_source="Projects-Aufgaben",
            workdays_since_contact=0,
            traffic_light=TrafficLight.GREEN,
            notes=(
                "'Neumeldung des DSB bei der Aufsichtsbehörde' ist erledigt und "
                f"dem Team {teams} zugeordnet. {date_note}",
            ),
        )

    if not notification_tasks:
        evidence_note = (
            "Die Aufgabe 'Neumeldung des DSB bei der Aufsichtsbehörde' wurde nicht gefunden."
        )
    elif any(_task_is_completed(task) for task in notification_tasks):
        evidence_note = (
            "'Neumeldung des DSB bei der Aufsichtsbehörde' ist erledigt, aber keinem Team zugeordnet."
        )
    else:
        evidence_note = "'Neumeldung des DSB bei der Aufsichtsbehörde' ist noch nicht erledigt."

    project_start = _as_date(closing_date)
    if project_start is None:
        return ContactCheckResult(
            last_meeting_date=None,
            reference_date=None,
            reference_source="Projects-Aufgaben",
            workdays_since_contact=None,
            traffic_light=None,
            notes=(evidence_note + " Kein Closing_Date vorhanden.",),
        )
    elapsed_workdays = count_workdays(project_start, today or date.today())
    return ContactCheckResult(
        last_meeting_date=None,
        reference_date=project_start,
        reference_source="Closing_Date",
        workdays_since_contact=elapsed_workdays,
        traffic_light=_traffic_light_after_workdays(
            elapsed_workdays, AUTHORITY_NOTIFICATION_TASK
        ),
        notes=(evidence_note,),
    )


def evaluate_initial_effort_task(
    tasks: Iterable[Mapping[str, Any]],
    *,
    today: date | None = None,
    project_id: str | None = None,
    load_error: str | None = None,
) -> ContactCheckResult:
    """Prüft Regel 7 ab dem Erledigungsdatum der GAP-Analyse."""

    normalized_project_id = str(project_id or "").strip()
    if not normalized_project_id:
        return _missing_projects_result(
            "Keine Zoho-Projects-Projekt-ID im CRM-Feld 'projektid' hinterlegt."
        )
    if not normalized_project_id.isdigit():
        return _missing_projects_result(
            f"Die Projects-Projekt-ID '{normalized_project_id}' ist nicht numerisch."
        )
    if load_error:
        return _missing_projects_result(
            f"Zoho-Projects-Aufgaben konnten nicht gelesen werden: {load_error}"
        )

    task_rows = tuple(tasks)
    completed_initial_effort = next(
        (
            task for task in task_rows
            if _is_initial_effort_task(task) and _task_is_completed(task)
        ),
        None,
    )
    if completed_initial_effort is not None:
        task_date = _task_completed_date(completed_initial_effort)
        date_note = (
            f"Erledigt am {task_date.isoformat()}." if task_date else "Erledigungsdatum nicht hinterlegt."
        )
        return ContactCheckResult(
            last_meeting_date=task_date,
            reference_date=task_date,
            reference_source="Projects-Aufgaben",
            workdays_since_contact=0,
            traffic_light=TrafficLight.GREEN,
            notes=(f"'Erstaufwand abgeschlossen' ist erledigt. {date_note}",),
        )

    gap_task = next(
        (
            task for task in task_rows
            if _is_gap_analysis_task(task) and _task_is_completed(task)
        ),
        None,
    )
    gap_completed_date = _task_completed_date(gap_task) if gap_task is not None else None
    if gap_completed_date is None:
        reason = (
            "Die GAP-Analyse ist nicht erledigt."
            if gap_task is None
            else "Für die erledigte GAP-Analyse fehlt das Erledigungsdatum."
        )
        return ContactCheckResult(
            last_meeting_date=None,
            reference_date=None,
            reference_source="Projects-Aufgaben",
            workdays_since_contact=None,
            traffic_light=None,
            notes=(
                "'Erstaufwand abgeschlossen' ist nicht erledigt. "
                f"{reason} Die Frist kann daher nicht berechnet werden.",
            ),
        )

    elapsed_workdays = count_workdays(gap_completed_date, today or date.today())
    return ContactCheckResult(
        last_meeting_date=None,
        reference_date=gap_completed_date,
        reference_source="Projects-Aufgaben",
        workdays_since_contact=elapsed_workdays,
        traffic_light=_traffic_light_after_workdays(
            elapsed_workdays, INITIAL_EFFORT_TASK
        ),
        notes=(
            "'Erstaufwand abgeschlossen' ist nicht erledigt. "
            f"Fristbeginn: erledigte GAP-Analyse am {gap_completed_date.isoformat()}.",
        ),
    )


def evaluate_result_presentation_meeting(
    meetings: Iterable[Mapping[str, Any]],
    tasks: Iterable[Mapping[str, Any]],
    *,
    today: date | None = None,
    project_id: str | None = None,
    load_error: str | None = None,
) -> ContactCheckResult:
    """Prüft Regel 6 anhand einer stattgefundenen Ergebnispräsentation."""

    reference_date = today or date.today()
    task_rows = tuple(tasks)
    matching_dates = tuple(
        meeting_date
        for meeting in meetings
        if (meeting_date := _as_date(meeting.get("Start_DateTime"))) is not None
        and meeting_date <= reference_date
        and _is_result_presentation_meeting(meeting)
    )
    if matching_dates:
        meeting_date = min(matching_dates)
        return ContactCheckResult(
            last_meeting_date=meeting_date,
            reference_date=meeting_date,
            reference_source="Meeting",
            workdays_since_contact=0,
            traffic_light=TrafficLight.GREEN,
            notes=("'Ergebnispräsentation' hat am " f"{meeting_date.isoformat()} stattgefunden.",),
        )

    normalized_project_id = str(project_id or "").strip()
    if not normalized_project_id:
        return _missing_projects_result(
            "Keine Zoho-Projects-Projekt-ID im CRM-Feld 'projektid' hinterlegt."
        )
    if not normalized_project_id.isdigit():
        return _missing_projects_result(
            f"Die Projects-Projekt-ID '{normalized_project_id}' ist nicht numerisch."
        )
    if load_error:
        return _missing_projects_result(
            f"Zoho-Projects-Aufgaben konnten nicht gelesen werden: {load_error}"
        )

    gap_task = next(
        (
            task for task in task_rows
            if _is_gap_analysis_task(task) and _task_is_completed(task)
        ),
        None,
    )
    gap_completed_date = _task_completed_date(gap_task)
    if gap_completed_date is None:
        return ContactCheckResult(
            last_meeting_date=None,
            reference_date=None,
            reference_source="Projects-Aufgaben",
            workdays_since_contact=None,
            traffic_light=None,
            notes=(
                "Keine stattgefundene 'Ergebnispräsentation' gefunden. "
                "Die Frist ist ohne erledigte GAP-Analyse mit Erledigungsdatum nicht berechenbar.",
            ),
        )

    elapsed_workdays = count_workdays(gap_completed_date, reference_date)
    return ContactCheckResult(
        last_meeting_date=None,
        reference_date=gap_completed_date,
        reference_source="Projects-Aufgaben",
        workdays_since_contact=elapsed_workdays,
        traffic_light=_traffic_light_after_workdays(
            elapsed_workdays, RESULT_PRESENTATION_MEETING
        ),
        notes=(
            "Keine stattgefundene 'Ergebnispräsentation' gefunden. "
            f"Fristbeginn: erledigte GAP-Analyse am {gap_completed_date.isoformat()}.",
        ),
    )


def evaluate_first_annual_meeting(
    meetings: Iterable[Mapping[str, Any]],
    *,
    today: date | None = None,
) -> ContactCheckResult:
    """Prüft das erste Jahresgespräch ab der Ergebnispräsentation."""
    reference_date = today or date.today()
    presentation_dates = tuple(
        meeting_date
        for meeting in meetings
        if (meeting_date := _as_date(meeting.get("Start_DateTime"))) is not None
        and meeting_date <= reference_date
        and _is_result_presentation_meeting(meeting)
    )
    if not presentation_dates:
        return ContactCheckResult(
            None, None, None, None, None,
            ("Ohne stattgefundene Ergebnispräsentation ist das erste Jahresgespräch nicht bewertbar.",),
        )

    presentation_date = min(presentation_dates)
    annual_meeting_dates = tuple(
        meeting_date
        for meeting in meetings
        if (meeting_date := _as_date(meeting.get("Start_DateTime"))) is not None
        and presentation_date <= meeting_date <= reference_date
        and _is_annual_meeting(meeting)
    )
    if annual_meeting_dates:
        meeting_date = min(annual_meeting_dates)
        workdays_until_meeting = count_workdays(presentation_date, meeting_date)
        late_note = (
            f"Verspätet erfüllt: Jahresgespräch fand erst {workdays_until_meeting} "
            "Werktage nach der Ergebnispräsentation statt."
            if workdays_until_meeting > FIRST_ANNUAL_MEETING.orange_after_workdays
            else None
        )
        return ContactCheckResult(
            meeting_date, meeting_date, "Meeting", 0, TrafficLight.GREEN,
            tuple(note for note in (
                f"Erstes Jahresgespräch hat am {meeting_date.isoformat()} stattgefunden.",
                late_note,
            ) if note),
        )

    elapsed_workdays = count_workdays(presentation_date, reference_date)
    return ContactCheckResult(
        None, presentation_date, "Meeting", elapsed_workdays,
        _traffic_light_after_workdays(elapsed_workdays, FIRST_ANNUAL_MEETING),
        (
            "Kein Jahresgespräch nach der Ergebnispräsentation gefunden. "
            f"Fristbeginn: Ergebnispräsentation am {presentation_date.isoformat()}.",
        ),
    )


def evaluate_regular_annual_meeting(
    meetings: Iterable[Mapping[str, Any]],
    *,
    today: date | None = None,
) -> ContactCheckResult:
    """Prüft die regelmäßige Terminierung des Jahresgesprächs."""
    reference_date = today or date.today()
    annual_meeting_dates = tuple(
        meeting_date
        for meeting in meetings
        if (meeting_date := _as_date(meeting.get("Start_DateTime"))) is not None
        and meeting_date <= reference_date
        and _is_annual_meeting(meeting)
    )
    if not annual_meeting_dates:
        return ContactCheckResult(
            None, None, None, None, None,
            ("Ohne bisheriges Jahresgespräch ist die regelmäßige Folgeprüfung nicht bewertbar.",),
        )

    ordered_meeting_dates = tuple(sorted(annual_meeting_dates))
    last_meeting_date = ordered_meeting_dates[-1]
    elapsed_workdays = count_workdays(last_meeting_date, reference_date)
    late_note = None
    if len(ordered_meeting_dates) >= 2:
        previous_meeting_date = ordered_meeting_dates[-2]
        workdays_between_meetings = count_workdays(previous_meeting_date, last_meeting_date)
        if workdays_between_meetings > REGULAR_ANNUAL_MEETING.orange_after_workdays:
            late_note = (
                f"Verspätet erfüllt: Zwischen dem vorletzten und letzten Jahresgespräch "
                f"lagen {workdays_between_meetings} Werktage."
            )
    return ContactCheckResult(
        last_meeting_date, last_meeting_date, "Meeting", elapsed_workdays,
        _traffic_light_after_workdays(elapsed_workdays, REGULAR_ANNUAL_MEETING),
        tuple(note for note in (
            f"Letztes Jahresgespräch am {last_meeting_date.isoformat()}.",
            late_note,
        ) if note),
    )


def evaluate_flat_documents(
    tasks: Iterable[Mapping[str, Any]],
    meetings: Iterable[Mapping[str, Any]],
    *,
    today: date | None = None,
    load_error: str | None = None,
) -> ContactCheckResult:
    """Prüft die erledigten Projects-Aufgaben mit dem Zusatz ``(Flat)``."""
    if load_error:
        return _missing_projects_result(
            f"Zoho-Projects-Aufgaben konnten nicht gelesen werden: {load_error}"
        )
    flat_tasks = tuple(task for task in tasks if "(flat)" in _task_title(task).casefold())
    if not flat_tasks:
        return ContactCheckResult(
            None, None, None, None, None,
            ("Keine Projects-Aufgaben mit dem Zusatz '(Flat)' vorhanden; Kriterium nicht anwendbar.",),
        )

    open_tasks = tuple(task for task in flat_tasks if not _task_is_completed(task))
    if not open_tasks:
        return ContactCheckResult(
            None, None, "Projects-Aufgaben", 0, TrafficLight.GREEN,
            (f"Alle {len(flat_tasks)} Projects-Aufgaben mit '(Flat)' sind erledigt.",),
        )

    reference_date = today or date.today()
    presentation_dates = tuple(
        meeting_date
        for meeting in meetings
        if (meeting_date := _as_date(meeting.get("Start_DateTime"))) is not None
        and meeting_date <= reference_date
        and _is_result_presentation_meeting(meeting)
    )
    open_titles = ", ".join(_task_title(task) for task in open_tasks)
    if not presentation_dates:
        return ContactCheckResult(
            None, None, None, None, None,
            (f"Offene Flat-Aufgaben: {open_titles}. Ohne Ergebnispräsentation ist die Frist nicht berechenbar.",),
        )

    presentation_date = min(presentation_dates)
    elapsed_workdays = count_workdays(presentation_date, reference_date)
    return ContactCheckResult(
        None, presentation_date, "Meeting", elapsed_workdays,
        _traffic_light_after_workdays(elapsed_workdays, FLAT_DOCUMENTS),
        (f"Offene Flat-Aufgaben: {open_titles}. Fristbeginn: Ergebnispräsentation am {presentation_date.isoformat()}.",),
    )


def evaluate_regular_document_review(
    tasks: Iterable[Mapping[str, Any]],
    *,
    product: str | None = None,
    today: date | None = None,
    project_id: str | None = None,
    load_error: str | None = None,
) -> ContactCheckResult:
    """Prüft Regel 19 anhand des letzten erledigten Backoffice-Reviews."""
    normalized_project_id = str(project_id or "").strip()
    if not normalized_project_id:
        return _missing_projects_result(
            "Keine Zoho-Projects-Projekt-ID im CRM-Feld 'projektid' hinterlegt."
        )
    if not normalized_project_id.isdigit():
        return _missing_projects_result(
            f"Die Projects-Projekt-ID '{normalized_project_id}' ist nicht numerisch."
        )
    if load_error:
        return _missing_projects_result(
            f"Zoho-Projects-Aufgaben konnten nicht gelesen werden: {load_error}"
        )

    normalized_product = str(product or "").strip().upper()
    if normalized_product not in RELEVANT_PRODUCTS:
        return ContactCheckResult(
            None, None, "Projects-Aufgaben", None, None,
            ("Regelmäßiger Dokumenten-Review ist nur für DSB- und ISB-Projekte anwendbar.",),
        )
    review_title = (
        "Review DSMS-Dokumente (bei Bedarf Aufgaben erstellen)"
        if normalized_product == "DSB"
        else "Review ISEC-Dokumente (bei Bedarf Aufgaben erstellen)"
    )
    review_tasks = tuple(
        task for task in tasks
        if _is_document_review_task(task, product=normalized_product)
    )
    valid_reviews = tuple(
        task for task in review_tasks
        if _task_is_completed(task) and _task_has_backoffice_team(task)
        and _task_completed_date(task) is not None
    )
    if valid_reviews:
        latest_review = max(
            valid_reviews,
            key=lambda task: _task_completed_date(task) or date.min,
        )
        review_date = _task_completed_date(latest_review)
        assert review_date is not None
        elapsed_workdays = count_workdays(review_date, today or date.today())
        return ContactCheckResult(
            review_date,
            review_date,
            "Projects-Aufgaben",
            elapsed_workdays,
            TrafficLight.RED if elapsed_workdays > 500 else TrafficLight.GREEN,
            (f"Letzter erledigter Backoffice-Review '{review_title}' am {review_date.isoformat()}.",),
        )

    if not review_tasks:
        reason = f"Keine Aufgabe '{review_title}' gefunden."
    elif not any(_task_is_completed(task) for task in review_tasks):
        reason = "Die gefundene Review-Aufgabe ist noch nicht erledigt."
    elif not any(_task_has_backoffice_team(task) for task in review_tasks):
        reason = "Die erledigte Review-Aufgabe ist nicht dem Team Backoffice zugeordnet."
    else:
        reason = "Für den erledigten Backoffice-Review fehlt das Erledigungsdatum."
    return ContactCheckResult(
        None,
        None,
        "Projects-Aufgaben",
        None,
        None,
        (reason + " Ohne datierten letzten Review ist die Zweijahresfrist nicht berechenbar.",),
    )


def evaluate_regular_webcheck_review(
    tasks: Iterable[Mapping[str, Any]],
    *,
    today: date | None = None,
    project_id: str | None = None,
    load_error: str | None = None,
) -> ContactCheckResult:
    """Prüft Regel 20 anhand des letzten erledigten Backoffice-Webcheck-Reviews."""
    normalized_project_id = str(project_id or "").strip()
    if not normalized_project_id:
        return _missing_projects_result(
            "Keine Zoho-Projects-Projekt-ID im CRM-Feld 'projektid' hinterlegt."
        )
    if not normalized_project_id.isdigit():
        return _missing_projects_result(
            f"Die Projects-Projekt-ID '{normalized_project_id}' ist nicht numerisch."
        )
    if load_error:
        return _missing_projects_result(
            f"Zoho-Projects-Aufgaben konnten nicht gelesen werden: {load_error}"
        )

    review_tasks = tuple(task for task in tasks if _is_webcheck_review_task(task))
    valid_reviews = tuple(
        task for task in review_tasks
        if _task_is_completed(task) and _task_has_backoffice_team(task)
        and _task_completed_date(task) is not None
    )
    if valid_reviews:
        latest_review = max(
            valid_reviews,
            key=lambda task: _task_completed_date(task) or date.min,
        )
        review_date = _task_completed_date(latest_review)
        assert review_date is not None
        elapsed_workdays = count_workdays(review_date, today or date.today())
        return ContactCheckResult(
            review_date,
            review_date,
            "Projects-Aufgaben",
            elapsed_workdays,
            TrafficLight.RED if elapsed_workdays > 250 else TrafficLight.GREEN,
            (f"Letzter erledigter Backoffice-Review 'Review Web-Check und DSE' am {review_date.isoformat()}.",),
        )

    if not review_tasks:
        reason = "Keine Aufgabe 'Review Web-Check und DSE' gefunden."
    elif not any(_task_is_completed(task) for task in review_tasks):
        reason = "Die gefundene Webcheck-Review-Aufgabe ist noch nicht erledigt."
    elif not any(_task_has_backoffice_team(task) for task in review_tasks):
        reason = "Die erledigte Webcheck-Review-Aufgabe ist nicht dem Team Backoffice zugeordnet."
    else:
        reason = "Für den erledigten Backoffice-Webcheck-Review fehlt das Erledigungsdatum."
    return ContactCheckResult(
        None,
        None,
        "Projects-Aufgaben",
        None,
        None,
        (reason + " Ohne datierten letzten Review ist die Jahresfrist nicht berechenbar.",),
    )


def evaluate_customer_inquiries(
    tasks: Iterable[Mapping[str, Any]],
    *,
    now: datetime | None = None,
    project_id: str | None = None,
    load_error: str | None = None,
) -> ContactCheckResult:
    """Prüft Regel 21 anhand offener, nicht zugeordneter Kundenanfragen.

    Relevant sind Aufgaben ohne Teamzuordnung, deren Status „in Arbeit“ oder
    „Zur Überprüfung Berater“ ist. Die Reaktionszeit beginnt mit der Anlage
    der Aufgabe und wird bewusst in Stunden statt Werktagen bewertet.
    """
    normalized_project_id = str(project_id or "").strip()
    if not normalized_project_id:
        return _missing_projects_result(
            "Keine Zoho-Projects-Projekt-ID im CRM-Feld 'projektid' hinterlegt."
        )
    if not normalized_project_id.isdigit():
        return _missing_projects_result(
            f"Die Projects-Projekt-ID '{normalized_project_id}' ist nicht numerisch."
        )
    if load_error:
        return _missing_projects_result(
            f"Zoho-Projects-Aufgaben konnten nicht gelesen werden: {load_error}"
        )

    open_inquiries = tuple(task for task in tasks if _is_open_customer_inquiry(task))
    if not open_inquiries:
        return ContactCheckResult(
            None, None, "Projects-Aufgaben", 0, TrafficLight.GREEN,
            ("Keine offenen Kundenanfragen in Projects gefunden.",),
        )

    reference_time = now or datetime.now().astimezone()
    dated_inquiries = tuple(
        (task, created_at)
        for task in open_inquiries
        if (created_at := _task_created_datetime(task)) is not None
    )
    if not dated_inquiries:
        return ContactCheckResult(
            None, None, "Projects-Aufgaben", None, None,
            ("Offene Kundenanfragen gefunden, aber kein Anlagezeitpunkt ist verfügbar.",),
        )

    def _normalized(created: datetime) -> datetime:
        return created.replace(tzinfo=reference_time.tzinfo) if created.tzinfo is None else created

    def _elapsed_hours(created: datetime) -> int:
        return max(0, ceil((reference_time - _normalized(created)).total_seconds() / 3600))

    def _traffic_light_for(hours: int) -> TrafficLight:
        if hours > CUSTOMER_INQUIRIES.escalation_after_workdays:
            return TrafficLight.ESCALATION
        if hours > CUSTOMER_INQUIRIES.red_after_workdays:
            return TrafficLight.RED
        if hours > CUSTOMER_INQUIRIES.orange_after_workdays:
            return TrafficLight.ORANGE
        return TrafficLight.GREEN

    # Alle offenen Anfragen, älteste zuerst; die älteste bestimmt die Ampel,
    # die übrigen werden mit Alter und eigener Ampel aufgeführt, damit die
    # Gesamtlast je Mandant sichtbar ist (Feedback B1).
    ordered = sorted(dated_inquiries, key=lambda item: item[1])
    oldest_task, created_at = ordered[0]
    created_at = _normalized(created_at)
    elapsed_hours = _elapsed_hours(created_at)
    traffic_light = _traffic_light_for(elapsed_hours)
    overdue_count = sum(
        1 for _task, created in ordered
        if _elapsed_hours(created) > CUSTOMER_INQUIRIES.orange_after_workdays
    )
    undated_count = len(open_inquiries) - len(dated_inquiries)

    summary = (
        f"{len(open_inquiries)} offene Kundenanfrage(n), davon {overdue_count} überfällig "
        f"(älter als {CUSTOMER_INQUIRIES.orange_after_workdays} Std.)."
        + (f" {undated_count} ohne Anlagezeitpunkt." if undated_count else "")
    )
    detail_lines = [
        f"• '{_task_title(task)}' – seit {_format_hours(_elapsed_hours(created))} offen "
        f"({_traffic_light_for(_elapsed_hours(created)).value}), angelegt "
        f"{_normalized(created).isoformat(timespec='minutes')}"
        for task, created in ordered[:MAX_LISTED_INQUIRIES]
    ]
    if len(ordered) > MAX_LISTED_INQUIRIES:
        detail_lines.append(f"• … und {len(ordered) - MAX_LISTED_INQUIRIES} weitere.")
    return ContactCheckResult(
        created_at.date(),
        created_at.date(),
        "Projects-Aufgaben",
        elapsed_hours,
        traffic_light,
        (
            f"Älteste offene Kundenanfrage '{_task_title(oldest_task)}' wurde am "
            f"{created_at.isoformat(timespec='minutes')} angelegt ({_format_hours(elapsed_hours)}). "
            + summary,
            *detail_lines,
        ),
        measured_value=len(open_inquiries),
        measured_unit="offene Anfragen",
    )


def evaluate_customer_follow_up_status(
    tasks: Iterable[Mapping[str, Any]],
    *,
    today: date | None = None,
    project_id: str | None = None,
    load_error: str | None = None,
) -> ContactCheckResult:
    """Prüft Regel 22 für Aufgaben im Status „Rückfrage an Kunde“."""
    normalized_project_id = str(project_id or "").strip()
    if not normalized_project_id:
        return _missing_projects_result(
            "Keine Zoho-Projects-Projekt-ID im CRM-Feld 'projektid' hinterlegt."
        )
    if not normalized_project_id.isdigit():
        return _missing_projects_result(
            f"Die Projects-Projekt-ID '{normalized_project_id}' ist nicht numerisch."
        )
    if load_error:
        return _missing_projects_result(
            f"Zoho-Projects-Aufgaben konnten nicht gelesen werden: {load_error}"
        )

    follow_up_tasks = tuple(task for task in tasks if _is_customer_follow_up_task(task))
    if not follow_up_tasks:
        return ContactCheckResult(
            None, None, "Projects-Aufgaben", 0, TrafficLight.GREEN,
            ("Keine Aufgabe im Status 'Rückfrage an Kunde' gefunden.",),
        )

    dated_tasks = tuple(
        (task, timestamp)
        for task in follow_up_tasks
        if (timestamp := _customer_follow_up_timestamp(task)) is not None
    )
    if not dated_tasks:
        return ContactCheckResult(
            None, None, "Projects-Aufgaben", None, None,
            ("Aufgaben im Status 'Rückfrage an Kunde' gefunden, aber weder Statuswechsel- noch Kommentarzeitpunkt ist verfügbar.",),
        )

    task, reference_timestamp = min(dated_tasks, key=lambda item: item[1])
    reference_date = reference_timestamp.date()
    elapsed_workdays = count_workdays(reference_date, today or date.today())
    return ContactCheckResult(
        reference_date,
        reference_date,
        "Projects-Aufgaben",
        elapsed_workdays,
        _traffic_light_after_workdays(elapsed_workdays, CUSTOMER_FOLLOW_UP),
        (
            f"Aufgabe '{_task_title(task)}' steht seit {reference_date.isoformat()} im Status "
            "'Rückfrage an Kunde' bzw. hat seitdem keinen neueren Kommentar.",
        ),
    )


def evaluate_advisor_change_meeting(
    meetings: Iterable[Mapping[str, Any]],
    *,
    takeover_date: date | str | None = None,
    today: date | None = None,
) -> ContactCheckResult:
    """Prüft Regel 24 ab dem produktspezifischen Beraterwechsel-Datum."""
    reference_date = today or date.today()
    normalized_takeover_date = _as_date(takeover_date)
    if normalized_takeover_date is None:
        return ContactCheckResult(
            None, None, "CRM", None, None,
            ("Kein Datum für den Beraterwechsel hinterlegt; die Frist kann nicht berechnet werden.",),
        )

    matching_dates = tuple(
        meeting_date
        for meeting in meetings
        if (meeting_date := _as_date(meeting.get("Start_DateTime"))) is not None
        and normalized_takeover_date <= meeting_date <= reference_date
        and _is_advisor_change_meeting(meeting)
    )
    if matching_dates:
        meeting_date = min(matching_dates)
        return ContactCheckResult(
            meeting_date, meeting_date, "Meeting", 0, TrafficLight.GREEN,
            (f"Beraterwechsel-/Kennenlerntermin hat am {meeting_date.isoformat()} stattgefunden.",),
        )

    elapsed_workdays = count_workdays(normalized_takeover_date, reference_date)
    return ContactCheckResult(
        None,
        normalized_takeover_date,
        "Beraterwechsel-Datum",
        elapsed_workdays,
        _traffic_light_after_workdays(elapsed_workdays, ADVISOR_CHANGE_MEETING),
        (
            "Kein Beraterwechsel- oder Kennenlerntermin nach der Kundenübernahme gefunden. "
            f"Fristbeginn: {normalized_takeover_date.isoformat()}.",
        ),
    )


def evaluate_customer_offboarding(
    meetings: Iterable[Mapping[str, Any]],
    *,
    project_end_date: date | str | None = None,
    today: date | None = None,
) -> ContactCheckResult:
    """Prüft Regel 25 anhand eines vereinbarten Offboarding-Termins."""
    reference_date = today or date.today()
    end_date = _as_date(project_end_date)
    if end_date is None:
        return ContactCheckResult(
            None, None, "CRM", None, None,
            ("Kein Projektende hinterlegt; ein Offboarding-Termin kann nicht fristgerecht bewertet werden.",),
        )
    matching_dates = tuple(
        meeting_date
        for meeting in meetings
        if (meeting_date := _as_date(meeting.get("Start_DateTime"))) is not None
        and meeting_date <= end_date
        and _is_offboarding_meeting(meeting)
    )
    if matching_dates:
        meeting_date = min(matching_dates)
        return ContactCheckResult(
            meeting_date, meeting_date, "Meeting", 0, TrafficLight.GREEN,
            (f"Offboarding-Termin ist für den {meeting_date.isoformat()} vereinbart.",),
        )

    remaining_workdays = count_workdays(reference_date, end_date)
    if remaining_workdays < CUSTOMER_OFFBOARDING.escalation_after_workdays:
        traffic_light = TrafficLight.ESCALATION
    elif remaining_workdays < CUSTOMER_OFFBOARDING.red_after_workdays:
        traffic_light = TrafficLight.RED
    elif remaining_workdays < CUSTOMER_OFFBOARDING.orange_after_workdays:
        traffic_light = TrafficLight.ORANGE
    else:
        traffic_light = TrafficLight.GREEN
    return ContactCheckResult(
        None, end_date, "Projektende", remaining_workdays, traffic_light,
        (f"Kein Offboarding-Termin im CRM gefunden. Projektende: {end_date.isoformat()}.",),
    )


def evaluate_lsi_seal(
    *,
    granted_at: date | str | None = None,
    valid_until: date | str | None = None,
    closing_date: date | str | None = None,
    today: date | None = None,
) -> ContactCheckResult:
    """Prüft Regel 28 anhand der beiden LSI-Siegel-Felder im CRM."""
    granted_date = _as_date(granted_at)
    valid_until_date = _as_date(valid_until)
    if granted_date is not None and valid_until_date is not None:
        return ContactCheckResult(
            granted_date, granted_date, "CRM", 0, TrafficLight.GREEN,
            (
                f"LSI-Siegel ist gepflegt: erteilt am {granted_date.isoformat()}, "
                f"gültig bis {valid_until_date.isoformat()}.",
            ),
        )

    project_closing_date = _as_date(closing_date)
    missing_fields = ", ".join(
        field for field, value in (
            ("LSI_Siegel_erteilt_am", granted_date),
            ("LSI_Siegel_gültig_bis", valid_until_date),
        ) if value is None
    )
    if project_closing_date is None:
        return ContactCheckResult(
            None, None, "CRM", None, None,
            (f"{missing_fields} ist nicht gepflegt; ohne Closing_Date ist die Frist nicht berechenbar.",),
        )
    elapsed_workdays = count_workdays(project_closing_date, today or date.today())
    return ContactCheckResult(
        None,
        project_closing_date,
        "Closing_Date",
        elapsed_workdays,
        _traffic_light_after_workdays(elapsed_workdays, LSI_SEAL),
        (
            f"{missing_fields} ist nicht gepflegt. Fristbeginn: Closing_Date "
            f"am {project_closing_date.isoformat()}.",
        ),
    )


def evaluate_customer_facilities(
    *,
    customer_type: str | None,
    facility_count: int | None,
    closing_date: date | str | None = None,
    today: date | None = None,
) -> ContactCheckResult:
    """Prüft Regel 29 anhand von Kundentyp und CRM-Einrichtungen."""
    normalized_type = str(customer_type or "").strip()
    communal_or_church = {
        "entsorger/versorger", "klinikum", "kommunalunternehmen", "kommune",
        "landratsamt", "schulverband", "verband", "caritasverband",
        "kirchliche trägerschaft",
    }
    private_sector = {"unternehmen"}
    normalized_key = normalized_type.casefold()
    if normalized_key in communal_or_church:
        required_count, group_name = 3, "kommunale/kirchliche"
    elif normalized_key in private_sector:
        required_count, group_name = 1, "privatwirtschaftliche"
    else:
        label = normalized_type or "nicht gepflegt"
        return ContactCheckResult(
            None, None, "CRM", None, None,
            (f"Kundentyp '{label}' ist für Kriterium 29 nicht klassifiziert; keine Bewertung.",),
        )

    if facility_count is None:
        return ContactCheckResult(
            None, None, "CRM", None, None,
            ("Einrichtungen konnten im CRM nicht gelesen werden; keine Bewertung.",),
        )
    if facility_count >= required_count:
        return ContactCheckResult(
            None, None, "CRM", 0, TrafficLight.GREEN,
            (f"{facility_count} Einrichtungen gepflegt; für {group_name} Kunden sind mindestens {required_count} erforderlich.",),
        )

    project_start = _as_date(closing_date)
    if project_start is None:
        return ContactCheckResult(
            None, None, "CRM", None, None,
            (f"Nur {facility_count} von mindestens {required_count} Einrichtungen gepflegt; ohne Closing_Date ist die Frist nicht berechenbar.",),
        )
    elapsed_workdays = count_workdays(project_start, today or date.today())
    return ContactCheckResult(
        None, project_start, "Closing_Date", elapsed_workdays,
        _traffic_light_after_workdays(elapsed_workdays, CUSTOMER_FACILITIES),
        (
            f"Nur {facility_count} von mindestens {required_count} Einrichtungen gepflegt. "
            f"Fristbeginn: Closing_Date am {project_start.isoformat()}.",
        ),
    )


def evaluate_measure_plan_file(
    meetings: Iterable[Mapping[str, Any]],
    *,
    file_count: int | None,
    product: str = "ISB",
    today: date | None = None,
    read_error: str | None = None,
) -> ContactCheckResult:
    """Prüft Regel 8 anhand eines Excel-Maßnahmenplans in my.actago."""
    folder_path = (
        "Datenschutz/04. TOM/4.1 Maßnahmenpläne"
        if str(product or "").strip().upper() == "DSB"
        else "Informationssicherheit/05. Maßnahmenplan"
    )
    if file_count is None:
        return ContactCheckResult(
            None, None, "my.actago", None, None,
            (_myactago_unreadable_note("Maßnahmenplan konnte in my.actago nicht gelesen werden", read_error),),
        )
    if file_count:
        return ContactCheckResult(
            None, None, "my.actago", 0, TrafficLight.GREEN,
            (f"{file_count} Excel-Maßnahmenplan/-pläne unter {folder_path} gefunden.",),
        )

    reference_date = today or date.today()
    presentation_dates = tuple(
        meeting_date for meeting in meetings
        if (meeting_date := _as_date(meeting.get("Start_DateTime"))) is not None
        and meeting_date <= reference_date
        and _is_result_presentation_meeting(meeting)
    )
    if not presentation_dates:
        return ContactCheckResult(
            None, None, "my.actago", None, None,
            ("Kein Excel-Maßnahmenplan gefunden. Ohne Ergebnispräsentation ist die Frist nicht berechenbar.",),
        )
    presentation_date = min(presentation_dates)
    elapsed_workdays = count_workdays(presentation_date, reference_date)
    return ContactCheckResult(
        None, presentation_date, "Ergebnispräsentation", elapsed_workdays,
        _traffic_light_after_workdays(elapsed_workdays, MEASURE_PLAN_FILE),
        (
            f"Kein Excel-Maßnahmenplan unter {folder_path} gefunden. "
            f"Fristbeginn: Ergebnispräsentation am {presentation_date.isoformat()}.",
        ),
    )


def evaluate_gap_analysis_documents(
    meetings: Iterable[Mapping[str, Any]],
    *,
    file_counts: Mapping[str, int | None],
    today: date | None = None,
    read_error: str | None = None,
) -> ContactCheckResult:
    """Prüft Regel 9 anhand der drei GAP-Analyse-Unterordner in my.actago."""
    expected = ("Compliance Tool", "Begehungsprotokolle", "Mitschriften")
    unreadable = tuple(name for name in expected if file_counts.get(name) is None)
    if unreadable:
        return ContactCheckResult(
            None, None, "my.actago", None, None,
            (_myactago_unreadable_note(
                f"GAP-Analyse-Ordner konnten nicht gelesen werden: {', '.join(unreadable)}",
                read_error,
            ),),
        )
    missing = tuple(name for name in expected if not file_counts.get(name, 0))
    if not missing:
        return ContactCheckResult(
            None, None, "my.actago", 0, TrafficLight.GREEN,
            ("Dateien in Compliance Tool, Begehungsprotokolle und Mitschriften gefunden.",),
        )

    reference_date = today or date.today()
    presentation_dates = tuple(
        meeting_date for meeting in meetings
        if (meeting_date := _as_date(meeting.get("Start_DateTime"))) is not None
        and meeting_date <= reference_date
        and _is_result_presentation_meeting(meeting)
    )
    missing_text = ", ".join(missing)
    if not presentation_dates:
        return ContactCheckResult(
            None, None, "my.actago", None, None,
            (f"Keine Dateien in: {missing_text}. Ohne Ergebnispräsentation ist die Frist nicht berechenbar.",),
        )
    presentation_date = min(presentation_dates)
    elapsed_workdays = count_workdays(presentation_date, reference_date)
    return ContactCheckResult(
        None, presentation_date, "Ergebnispräsentation", elapsed_workdays,
        _traffic_light_after_workdays(elapsed_workdays, GAP_ANALYSIS_DOCUMENTS),
        (
            f"Keine Dateien in: {missing_text}. Fristbeginn: Ergebnispräsentation "
            f"am {presentation_date.isoformat()}.",
        ),
    )


CUSTOMER_DOCUMENT_FOLDER_SCOPES = {
    "DSB": "Datenschutz-Ordnern (ohne 03.2 und 03.3)",
    "ISB": "Informationssicherheit-Ordnern 01 bis 03",
}
CUSTOMER_DOCUMENT_FILES_SHOWN = 5


def _customer_document_scope(product: str) -> str:
    return CUSTOMER_DOCUMENT_FOLDER_SCOPES.get(str(product or "").upper(), "definierten Kundenordnern")


def _customer_document_file_list(word_files: Iterable[str]) -> str:
    files = [str(path) for path in word_files if str(path or "").strip()]
    if not files:
        return ""
    shown = files[:CUSTOMER_DOCUMENT_FILES_SHOWN]
    text = ", ".join(shown)
    remaining = len(files) - len(shown)
    if remaining > 0:
        text += f" und {remaining} weitere"
    return text


def evaluate_customer_document_filing(
    *,
    word_file_count: int | None,
    product: str,
    read_error: str | None = None,
    word_files: Iterable[str] = (),
) -> ContactCheckResult:
    """Prüft Kriterium 27 auf Word-Dateien in den Kundenordnern des jeweiligen Produkts.

    DSB zählt nur Dateien im Raum Datenschutz (ohne 03.2 und 03.3), ISB nur Dateien
    in den Informationssicherheit-Ordnern 01 bis 03. Die gefundenen Dateien werden
    im Hinweis genannt, damit der Berater sie direkt findet.
    """
    if word_file_count is None:
        return ContactCheckResult(
            None, None, "my.actago", None, None,
            (_myactago_unreadable_note("Kundenordner konnten in my.actago nicht gelesen werden", read_error),),
        )
    scope = _customer_document_scope(product)
    if word_file_count == 0:
        return ContactCheckResult(
            None, None, "my.actago", 0, TrafficLight.GREEN,
            (f"Keine Word-Dateien in den {scope} gefunden.",),
        )
    note = f"{word_file_count} Word-Datei(en) in den {scope} gefunden."
    file_list = _customer_document_file_list(word_files)
    if file_list:
        note += f" Dateien: {file_list}."
    return ContactCheckResult(
        None, None, "my.actago", 0, TrafficLight.RED,
        (note,),
    )


def evaluate_annual_meeting_duration(
    meetings: Iterable[Mapping[str, Any]],
    *,
    today: date | None = None,
) -> ContactCheckResult:
    """Prüft die Mindestdauer von zwei Stunden für das Jahresgespräch."""
    reference_date = today or date.today()
    matching_meetings = tuple(
        meeting for meeting in meetings
        if (meeting_date := _as_date(meeting.get("Start_DateTime"))) is not None
        and meeting_date <= reference_date
        and _is_annual_meeting(meeting)
    )
    if not matching_meetings:
        return ContactCheckResult(
            None, None, None, None, None,
            ("Ohne bisheriges Jahresgespräch ist dessen Dauer nicht bewertbar.",),
        )

    meeting = max(
        matching_meetings,
        key=lambda item: _as_date(item.get("Start_DateTime")) or date.min,
    )
    meeting_date = _as_date(meeting.get("Start_DateTime"))
    duration = _meeting_duration_minutes(meeting)
    if duration is None:
        return ContactCheckResult(
            meeting_date, meeting_date, "Meeting", 0, None,
            ("Für das letzte Jahresgespräch fehlt ein auswertbares Enddatum.",),
        )
    if duration >= 120:
        return ContactCheckResult(
            meeting_date, meeting_date, "Meeting", 0, TrafficLight.GREEN,
            (f"Letztes Jahresgespräch am {meeting_date.isoformat()} dauerte {_format_duration_minutes(duration)}.",),
            measured_value=duration,
            measured_unit="Min.",
        )
    return ContactCheckResult(
        meeting_date, meeting_date, "Meeting", 0, TrafficLight.RED,
        (
            f"Letztes Jahresgespräch am {meeting_date.isoformat()} dauerte nur "
            f"{_format_duration_minutes(duration)} statt mindestens 2 Std.",
        ),
        measured_value=duration,
        measured_unit="Min.",
    )

def select_relevant_sales_projects(
    deals: Iterable[Mapping[str, Any]],
    *,
    today: date | None = None,
) -> SalesProjectSelection:
    """Bestimmt die laufenden DSB-/ISB-Verkaufsprojekte eines Accounts.

    Berücksichtigt werden Projekte mit ``Stage == gewonnen`` sowie gekündigte
    Projekte, deren Vertrag am Auswertungstag noch läuft. Bei gekündigten
    Projekten hat ``gek_ndigt_zum`` immer Vorrang. Nur wenn dieses Feld leer
    ist, wird ``Vertragsende`` verwendet. Ab dem Enddatum gilt der Vertrag
    nicht mehr als laufend. Ist ``gek_ndigt_zum`` gefüllt, aber nicht lesbar,
    und ``Vertragsende`` lesbar, gilt ``Vertragsende`` (mit Hinweis in den
    Notizen). Fehlen beide Enddaten oder ist das einzig verfügbare Datum
    ungültig, bleibt das Projekt mit einem sichtbaren Warnstatus enthalten.
    """

    reference_date = today or date.today()
    products: set[str] = set()
    projects: list[RelevantSalesProject] = []
    notes: list[str] = []

    for deal in deals:
        product = normalize_product(deal.get("Produkt"))
        if product is None:
            continue

        stage_text = str(deal.get("Stage") or "").strip()
        stage = stage_text.casefold()
        project_notes: list[str] = []
        warning_status: str | None = None

        raw_cancelled = deal.get("gek_ndigt_zum")
        raw_contract_end = deal.get("Vertragsende")
        cancelled_at = _as_date(raw_cancelled)
        contract_end = _as_date(raw_contract_end)
        effective_end_date: date | None = None

        if stage == "gewonnen":
            is_relevant = True
        elif stage == "vertrag gekündigt":
            if _has_value(raw_cancelled) and cancelled_at is None and contract_end is not None:
                # 'gekündigt zum' ist gefüllt, aber nicht lesbar: Statt eines
                # Warnstatus wird das lesbare 'Vertragsende' verwendet, der
                # Hinweis bleibt in den Notizen sichtbar.
                effective_end_date = contract_end
                is_relevant = effective_end_date > reference_date
                project_notes.append(
                    f"Das Feld 'gekündigt zum' mit dem Wert '{raw_cancelled}' konnte "
                    f"nicht ausgewertet werden; es gilt das 'Vertragsende' "
                    f"{contract_end.isoformat()}."
                )
            elif _has_value(raw_cancelled):
                effective_end_date = cancelled_at
                if effective_end_date is None:
                    is_relevant = True
                    warning_status = "Gekündigt-zum-Datum ungültig"
                    project_notes.append(
                        f"Das priorisierte Feld 'gekündigt zum' mit dem Wert "
                        f"'{raw_cancelled}' konnte nicht ausgewertet werden."
                    )
                else:
                    is_relevant = effective_end_date > reference_date
            elif _has_value(raw_contract_end):
                effective_end_date = contract_end
                if effective_end_date is None:
                    is_relevant = True
                    warning_status = "Vertragsende ungültig"
                    project_notes.append(
                        f"Das Feld 'Vertragsende' mit dem Wert "
                        f"'{raw_contract_end}' konnte nicht ausgewertet werden."
                    )
                else:
                    is_relevant = effective_end_date > reference_date
            else:
                is_relevant = True
                warning_status = "Vertragsende fehlt"
                project_notes.append(
                    "'gekündigt zum' und 'Vertragsende' sind leer; das Projekt wird "
                    "weiterhin berücksichtigt, der laufende Vertragsstatus muss fachlich "
                    "geklärt werden."
                )
        else:
            is_relevant = False

        if not is_relevant:
            continue

        project = RelevantSalesProject(
            id=str(deal.get("id") or "").strip(),
            name=str(deal.get("Deal_Name") or "").strip(),
            product=product,
            stage=stage_text,
            closing_date=_as_date(deal.get("Closing_Date")),
            notes=tuple(project_notes),
            cancelled_at=cancelled_at,
            contract_end=contract_end,
            effective_end_date=effective_end_date,
            warning_status=warning_status,
            projects_project_id=_numeric_text(deal.get("projektid")),
        )
        projects.append(project)
        products.add(product)
        notes.extend(f"{_deal_label(deal, product)}: {note}" for note in project_notes)

    ordered_products = tuple(product for product in ("DSB", "ISB") if product in products)
    return SalesProjectSelection(
        eligible=bool(projects),
        products=ordered_products,
        projects=tuple(projects),
        notes=tuple(notes),
    )


def evaluate_regular_customer_contact(
    meetings: Iterable[Mapping[str, Any]],
    *,
    closing_date: date | str | None = None,
    today: date | None = None,
) -> ContactCheckResult:
    """Bewertet das letzte vergangene Meeting anhand von Montag bis Freitag.

    Jedes mit dem Account verknüpfte Meeting zählt. Titel, Produkt, Ort und
    zuständiger Berater werden absichtlich nicht gefiltert. Ein vorhandenes
    ``Start_DateTime`` am heutigen Tag oder in der Vergangenheit genügt.
    """

    return _evaluate_meeting_contact_rule(
        meetings,
        closing_date=closing_date,
        today=today,
        criterion=REGULAR_CUSTOMER_CONTACT,
        missing_note="Kein Meeting vorhanden; Bewertung ab Closing_Date.",
        no_reference_note="Kein Meeting und kein Closing_Date vorhanden",
    )


def _evaluate_meeting_contact_rule(
    meetings: Iterable[Mapping[str, Any]],
    *,
    closing_date: date | str | None,
    today: date | None,
    criterion: QualityCriterion,
    missing_note: str,
    no_reference_note: str,
) -> ContactCheckResult:
    reference_date = today or date.today()
    contact_dates = [
        meeting_date
        for meeting in meetings
        if (meeting_date := _as_date(meeting.get("Start_DateTime"))) is not None
        and meeting_date <= reference_date
    ]

    last_meeting = max(contact_dates) if contact_dates else None
    project_start = _as_date(closing_date)

    if last_meeting is not None:
        evaluation_start = last_meeting
        reference_source = "Meeting"
        notes: tuple[str, ...] = ()
    elif project_start is not None:
        evaluation_start = project_start
        reference_source = "Closing_Date"
        notes = (missing_note,)
    else:
        return ContactCheckResult(
            last_meeting_date=None,
            reference_date=None,
            reference_source=None,
            workdays_since_contact=None,
            traffic_light=None,
            notes=(no_reference_note,),
        )

    elapsed_workdays = count_workdays(evaluation_start, reference_date)
    if elapsed_workdays > criterion.escalation_after_workdays:
        traffic_light = TrafficLight.ESCALATION
    elif elapsed_workdays > criterion.red_after_workdays:
        traffic_light = TrafficLight.RED
    elif elapsed_workdays > criterion.orange_after_workdays:
        traffic_light = TrafficLight.ORANGE
    else:
        traffic_light = TrafficLight.GREEN

    return ContactCheckResult(
        last_meeting_date=last_meeting,
        reference_date=evaluation_start,
        reference_source=reference_source,
        workdays_since_contact=elapsed_workdays,
        traffic_light=traffic_light,
        notes=notes,
    )


def count_workdays(start_date: date, end_date: date) -> int:
    """Zählt Montag bis Freitag nach dem Starttag bis einschließlich Endtag."""

    if end_date <= start_date:
        return 0

    current = start_date + timedelta(days=1)
    workdays = 0
    while current <= end_date:
        if current.weekday() < 5:
            workdays += 1
        current += timedelta(days=1)
    return workdays


def _has_value(value: Any) -> bool:
    return value is not None and str(value).strip() != ""


def _myactago_unreadable_note(message: str, read_error: str | None) -> str:
    """Ergänzt einen my.actago-Lesefehler um die konkrete Ursache, falls bekannt."""
    reason = str(read_error or "").strip()
    if reason:
        return f"{message} ({reason}); keine Bewertung."
    return f"{message}; keine Bewertung."


_TEXT_DATE_FORMATS = ("%d.%m.%Y", "%d.%m.%y", "%d/%m/%Y", "%Y/%m/%d")


def _as_date(value: Any) -> date | None:
    """Liest ein Datum aus Zoho-Werten.

    Zoho liefert Datumsfelder als ISO-Text (``2026-12-31``) und Datum-Zeit-Felder
    als ISO-Zeitstempel. Zusätzlich werden deutsche Schreibweisen
    (``31.12.2026``) toleriert, damit Textfelder und manuell gepflegte Werte
    nicht als ungültig gemeldet werden.
    """
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value

    text = str(value or "").strip()
    if not text:
        return None
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        pass
    for date_format in _TEXT_DATE_FORMATS:
        try:
            return datetime.strptime(text, date_format).date()
        except ValueError:
            continue
    return None


def _as_datetime(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value
    text = str(value or "").strip()
    if not text:
        return None
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None


def _deal_label(deal: Mapping[str, Any], product: str) -> str:
    identifier = str(deal.get("Deal_Name") or deal.get("id") or "").strip()
    return f"Verkaufsprojekt {identifier} ({product})" if identifier else f"Verkaufsprojekt ({product})"


def _numeric_text(value: Any) -> str | None:
    text = str(value or "").strip()
    return text if text.isdigit() else (text or None)


def _task_title(task: Mapping[str, Any]) -> str:
    return str(task.get("name") or task.get("task_name") or "").strip()


def _task_is_completed(task: Mapping[str, Any]) -> bool:
    if bool(task.get("completed")):
        return True
    percent = str(task.get("percent_complete") or "").strip()
    if percent == "100":
        return True
    status = task.get("status")
    if isinstance(status, Mapping):
        status_name = str(status.get("name") or "").strip().casefold()
        status_type = str(status.get("type") or "").strip().casefold()
    else:
        status_name = str(status or "").strip().casefold()
        status_type = ""
    return status_name in {"erledigt", "geschlossen", "completed", "closed"} or status_type == "closed"


def _task_start_date(task: Mapping[str, Any]) -> date | None:
    value = task.get("start_date") or task.get("start_date_format")
    parsed = _as_date(value)
    if parsed is None and value:
        text = str(value).strip().split()[0]
        for format_string in ("%m-%d-%Y", "%d-%m-%Y", "%m/%d/%Y", "%d.%m.%Y"):
            try:
                parsed = datetime.strptime(text, format_string).date()
                break
            except ValueError:
                continue
    if parsed is not None:
        return parsed
    raw_long = task.get("start_date_long")
    try:
        if raw_long not in (None, ""):
            return datetime.fromtimestamp(int(raw_long) / 1000).date()
    except (TypeError, ValueError, OSError):
        pass
    return None


def _normalize_task_title(value: Any) -> str:
    text = str(value or "").strip().casefold()
    for character in ("–", "—", "−", "‑"):
        text = text.replace(character, "-")
    return " ".join(text.split())


def _is_kickoff_task(task: Mapping[str, Any]) -> bool:
    return _normalize_task_title(_task_title(task)) == "kick-off durchführen"


def _is_gap_analysis_task(task: Mapping[str, Any]) -> bool:
    return _normalize_task_title(_task_title(task)) == "gap-analyse durchführen"


def _is_webcheck_task(task: Mapping[str, Any]) -> bool:
    return _normalize_task_title(_task_title(task)) == "web-check durchführen"


def _is_authority_notification_task(task: Mapping[str, Any]) -> bool:
    return (
        _normalize_task_title(_task_title(task))
        == "neumeldung des dsb bei der aufsichtsbehörde"
    )


def _is_initial_effort_task(task: Mapping[str, Any]) -> bool:
    return _normalize_task_title(_task_title(task)) == "erstaufwand abgeschlossen"


def _is_document_review_task(task: Mapping[str, Any], *, product: str) -> bool:
    expected_title = (
        "review dsms-dokumente (bei bedarf aufgaben erstellen)"
        if product == "DSB"
        else "review isec-dokumente (bei bedarf aufgaben erstellen)"
    )
    return _normalize_task_title(_task_title(task)) == expected_title


def _is_webcheck_review_task(task: Mapping[str, Any]) -> bool:
    return _normalize_task_title(_task_title(task)) in {
        "review web-check und dse",
        "review web-check und dse (bei bedarf aufgaben erstellen)",
    }


# Vorlage-Aufgaben in den Projects-Projekten, die keine echten Kundenanfragen
# sind und bei Regel 21 nicht mitzählen dürfen (#36346). Vergleich auf
# normalisierten Titelbestandteil, damit Varianten wie "Hier sollten deine
# Kundenanfragen stehen" / "... Mandantenanfragen ..." erkannt werden.
CUSTOMER_INQUIRY_TEMPLATE_TITLES = (
    "musteraufgabe",
    "hier sollten deine",
    "hier sollten ihre",
)


def _compact_task_title(value: Any) -> str:
    """Titel ohne Leer- und Satzzeichen: "Muster-Aufgabe" = "Muster Aufgabe" = "Musteraufgabe"."""
    return "".join(character for character in _normalize_task_title(value) if character.isalnum())


def _is_customer_inquiry_template(task: Mapping[str, Any]) -> bool:
    """Erkennt Muster-/Platzhalteraufgaben aus der Projects-Vorlage.

    Verglichen wird ohne Leer- und Satzzeichen, damit auch Schreibweisen wie
    "Muster-Aufgabe MS365 DSFA" erkannt werden (Kontrolle #36346, 28.10.2026).
    """
    title = _compact_task_title(_task_title(task))
    return any(
        _compact_task_title(template) in title
        for template in CUSTOMER_INQUIRY_TEMPLATE_TITLES
    )


def _is_open_customer_inquiry(task: Mapping[str, Any]) -> bool:
    if _task_team_names(task):
        return False
    if _is_customer_inquiry_template(task):
        return False
    status = task.get("status")
    status_name = (
        str(status.get("name") or "").strip().casefold()
        if isinstance(status, Mapping)
        else str(status or "").strip().casefold()
    )
    return status_name in {"in arbeit", "zur überprüfung berater", "zur uberprufung berater"}


def _is_customer_follow_up_task(task: Mapping[str, Any]) -> bool:
    status = task.get("status")
    status_name = (
        str(status.get("name") or "").strip().casefold()
        if isinstance(status, Mapping)
        else str(status or "").strip().casefold()
    )
    return status_name == "rückfrage an kunde"


def _is_advisor_change_meeting(meeting: Mapping[str, Any]) -> bool:
    title = " ".join(
        str(meeting.get(field) or "")
        for field in ("Event_Title", "Subject", "Meeting_Title")
    ).casefold()
    return "beraterwechsel" in title or "kennenlern" in title


def _is_offboarding_meeting(meeting: Mapping[str, Any]) -> bool:
    title = " ".join(
        str(meeting.get(field) or "")
        for field in ("Event_Title", "Subject", "Meeting_Title")
    ).casefold()
    return "offboarding" in title


def _call_owner_name(call: Mapping[str, Any]) -> str | None:
    owner = call.get("Owner") or call.get("owner")
    if isinstance(owner, Mapping):
        for field in ("name", "full_name", "display_value", "email"):
            value = str(owner.get(field) or "").strip()
            if value:
                return value
        return None
    value = str(owner or "").strip()
    return value or None


def _normalize_person_name(value: Any) -> str:
    return "".join(character for character in str(value or "").casefold() if character.isalnum())


def _call_duration_minutes(call: Mapping[str, Any]) -> int | None:
    value = str(call.get("Call_Duration") or "").strip()
    if not value:
        return None
    if value.isdigit():
        return int(value)
    parts = value.split(":")
    if len(parts) != 2 or not all(part.isdigit() for part in parts):
        return None
    return int(parts[0]) * 60 + int(parts[1])


def _call_is_completed(call: Mapping[str, Any]) -> bool:
    status = str(
        call.get("Outbound_Call_Status") or call.get("Call_Status") or ""
    ).strip().casefold()
    if status:
        return status in {"completed", "abgeschlossen", "erledigt", "geschlossen"}
    # Bei eingehenden Calls wird kein Outbound-Status geliefert. Eine gepflegte
    # Dauer ist dort der belastbare Abschlussnachweis.
    return _call_duration_minutes(call) is not None


def _is_kickoff_gap_meeting(meeting: Mapping[str, Any]) -> bool:
    title = " ".join(
        str(meeting.get(field) or "")
        for field in ("Event_Title", "Subject", "Meeting_Title")
    ).casefold()
    return "kick" in title and "gap" in title


def _meeting_duration_minutes(meeting: Mapping[str, Any]) -> int | None:
    start = _as_datetime(meeting.get("Start_DateTime"))
    end = _as_datetime(meeting.get("End_DateTime"))
    if start is None or end is None or end < start:
        return None
    return round((end - start).total_seconds() / 60)


MAX_LISTED_INQUIRIES = 10


def _format_hours(hours: int) -> str:
    days, remaining_hours = divmod(int(hours), 24)
    if days and remaining_hours:
        return f"{days} Tag(e) {remaining_hours} Std."
    if days:
        return f"{days} Tag(e)"
    return f"{remaining_hours} Std."


def _format_duration_minutes(minutes: int) -> str:
    hours, remaining_minutes = divmod(minutes, 60)
    return (
        f"{hours} Std." if remaining_minutes == 0
        else f"{hours} Std. {remaining_minutes} Min."
    )


def _is_result_presentation_meeting(meeting: Mapping[str, Any]) -> bool:
    title = " ".join(
        str(meeting.get(field) or "")
        for field in ("Event_Title", "Subject", "Meeting_Title")
    ).casefold()
    return "ergebnispräsentation" in title


def _is_annual_meeting(meeting: Mapping[str, Any]) -> bool:
    title = " ".join(
        str(meeting.get(field) or "")
        for field in ("Event_Title", "Subject", "Meeting_Title")
    ).casefold()
    return "jahresgespräch" in title


def _task_completed_date(task: Mapping[str, Any] | None) -> date | None:
    if task is None:
        return None
    for field in (
        "completed_time",
        "completed_time_format",
        "completed_date",
        "completed_date_format",
        "closed_time",
        "closed_date",
    ):
        value = task.get(field)
        parsed = _as_date(value)
        if parsed is not None:
            return parsed
        if value:
            text = str(value).strip().split()[0]
            for format_string in ("%m-%d-%Y", "%d-%m-%Y", "%m/%d/%Y", "%d.%m.%Y"):
                try:
                    return datetime.strptime(text, format_string).date()
                except ValueError:
                    continue
    for field in ("completed_time_long", "completed_date_long", "closed_time_long"):
        raw_long = task.get(field)
        try:
            if raw_long not in (None, ""):
                return datetime.fromtimestamp(int(raw_long) / 1000).date()
        except (TypeError, ValueError, OSError):
            pass
    return None


def _task_created_datetime(task: Mapping[str, Any]) -> datetime | None:
    for field in ("created_time", "created_time_format", "created_date"):
        value = task.get(field)
        parsed = _as_datetime(value)
        if parsed is not None:
            return parsed
        if value:
            text = str(value).strip()
            for format_string in (
                "%m-%d-%Y %I:%M %p",
                "%m-%d-%Y %H:%M",
                "%d-%m-%Y %H:%M",
                "%d.%m.%Y %H:%M",
            ):
                try:
                    return datetime.strptime(text, format_string)
                except ValueError:
                    continue
    for field in ("created_time_long", "created_date_long"):
        value = task.get(field)
        try:
            if value not in (None, ""):
                return datetime.fromtimestamp(int(value) / 1000).astimezone()
        except (TypeError, ValueError, OSError):
            pass
    return None


def _customer_follow_up_timestamp(task: Mapping[str, Any]) -> datetime | None:
    """Liefert den letzten belastbaren Zeitpunkt für „Rückfrage an Kunde“.

    Zoho Projects liefert im Aufgaben-Listenendpunkt nicht immer einen
    separaten Statuswechselzeitpunkt. In diesem Fall ist last_modified_time der
    verfügbare Änderungszeitpunkt der Aufgabe und damit der bestmögliche
    Fristbeginn.
    """
    timestamps = tuple(
        timestamp
        for timestamp in (
            _task_timestamp(task, "status_changed_time"),
            _task_timestamp(task, "status_change_time"),
            _task_timestamp(task, "last_comment_time"),
            _task_timestamp(task, "last_modified_time"),
        )
        if timestamp is not None
    )
    return max(timestamps) if timestamps else None


def _task_timestamp(task: Mapping[str, Any], field_name: str) -> datetime | None:
    for field in (field_name, f"{field_name}_format"):
        value = task.get(field)
        parsed = _as_datetime(value)
        if parsed is not None:
            return parsed
    value = task.get(f"{field_name}_long")
    try:
        if value not in (None, ""):
            return datetime.fromtimestamp(int(value) / 1000).astimezone()
    except (TypeError, ValueError, OSError):
        pass
    return None


def _task_team_names(task: Mapping[str, Any]) -> tuple[str, ...]:
    group = task.get("GROUP_NAME")
    if not isinstance(group, Mapping):
        return ()
    if bool(group.get("IS_TEAM_UNASSIGNED")):
        return ()
    teams = group.get("ASSOCIATED_TEAMS")
    if isinstance(teams, Mapping):
        values = (str(name).strip() for name in teams.values())
        return tuple(name for name in values if name and not _is_unassigned_team_name(name))
    if isinstance(teams, Iterable) and not isinstance(teams, (str, bytes)):
        return tuple(
            str(item.get("name") or item.get("team_name") or "").strip()
            for item in teams
            if isinstance(item, Mapping)
            and str(item.get("name") or item.get("team_name") or "").strip()
            and not _is_unassigned_team_name(
                str(item.get("name") or item.get("team_name") or "").strip()
            )
        )
    return ()


def _is_unassigned_team_name(name: str) -> bool:
    normalized = "".join(character for character in name.casefold() if character.isalnum())
    return normalized in {"notassociated", "unassigned", "nichtzugeordnet"}


def _task_has_allowed_webcheck_team(task: Mapping[str, Any]) -> bool:
    allowed = {"backoffice", "teambackoffice", "teamwebcheck"}
    return any(
        "".join(character for character in name.casefold() if character.isalnum()) in allowed
        for name in _task_team_names(task)
    )


def _task_has_backoffice_team(task: Mapping[str, Any]) -> bool:
    return any(
        "".join(character for character in name.casefold() if character.isalnum())
        in {"backoffice", "teambackoffice"}
        for name in _task_team_names(task)
    )


def _missing_projects_result(note: str) -> ContactCheckResult:
    return ContactCheckResult(None, None, None, None, None, (note,))


def _traffic_light_after_workdays(
    elapsed_workdays: int,
    criterion: QualityCriterion,
) -> TrafficLight:
    if elapsed_workdays > criterion.escalation_after_workdays:
        return TrafficLight.ESCALATION
    if elapsed_workdays > criterion.red_after_workdays:
        return TrafficLight.RED
    if elapsed_workdays > criterion.orange_after_workdays:
        return TrafficLight.ORANGE
    return TrafficLight.GREEN


def _initial_phone_call_traffic_light(workdays_before_start: int) -> TrafficLight:
    """Ampel für den Abstand eines Ersttelefonats zum Projektstart."""
    if workdays_before_start <= INITIAL_PHONE_CALL.escalation_after_workdays:
        return TrafficLight.ESCALATION
    if workdays_before_start <= INITIAL_PHONE_CALL.red_after_workdays:
        return TrafficLight.RED
    if workdays_before_start <= INITIAL_PHONE_CALL.orange_after_workdays:
        return TrafficLight.ORANGE
    return TrafficLight.GREEN
