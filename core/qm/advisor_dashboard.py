"""Aggregation der Qualitago-Pruefergebnisse fuer die Berateruebersicht.

Die Funktionen arbeiten ausschliesslich auf bereits gelesenen Daten. Sie fuehren
keine CRM-Schreibzugriffe aus und kennen keine PySide-Komponenten.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Mapping, Sequence


@dataclass(frozen=True)
class AdvisorRunSummary:
    advisor_name: str
    ds_assignments: int
    is_assignments: int
    portfolio_total: int
    checked_projects: int
    result_count: int
    green: int
    orange: int
    red: int
    escalation: int
    # True fuer Bereichsleitungen: Zuordnungen und Ergebnisse stammen aus dem
    # Account-Feld "Bereichsleiter", nicht aus Berater_DSB/ISB. Die Zeile
    # fasst damit die Berater ihres Bereichs zusammen und wird in Summen
    # nicht noch einmal mitgezaehlt.
    area_lead: bool = False
    # True fuer die Zeile "Gesamtportfolio": Summe aller Beraterzeilen der
    # Uebersicht. Wird immer angezeigt und geht nicht in Kennzahlen ein.
    is_total: bool = False

    def as_table_row(self) -> tuple[object, ...]:
        return (
            self.advisor_name,
            self.ds_assignments,
            self.is_assignments,
            self.portfolio_total,
            self.checked_projects,
            self.result_count,
            self.green,
            self.orange,
            self.red,
            self.escalation,
        )


def build_advisor_run_summaries(
    results: Iterable[object],
    portfolio_rows: Sequence[tuple[str, int, int]],
    area_lead_rows: Sequence[tuple[str, int, int]] = (),
    area_leads_by_account: Mapping[str, str] | None = None,
) -> tuple[AdvisorRunSummary, ...]:
    """Aggregiert einen aktuellen Qualitago-Prueflauf je Berater.

    ``portfolio_rows`` enthaelt weiterhin den vorhandenen CRM-Snapshot. Die
    Ampel- und Pruefwerte stammen ausschliesslich aus ``results``. Ein Projekt
    wird je Berater nur einmal als geprueft gezaehlt, auch wenn mehrere Regeln
    fuer dieses Projekt ausgewertet wurden.

    ``area_lead_rows`` (Name, DS-Accounts, IS-Accounts) und
    ``area_leads_by_account`` (Account-ID -> Bereichsleiter) ergaenzen je
    Bereichsleitung eine eigene Zeile: Ihre Ergebnisse sind die Ergebnisse
    aller Accounts ihres Bereichs. Diese Zeilen sind mit ``area_lead=True``
    markiert, damit Gesamtsummen sie nicht doppelt zaehlen.
    """

    results = tuple(results)
    portfolio = {
        name: (int(ds_count), int(is_count))
        for name, ds_count, is_count in portfolio_rows
    }
    alias_map = _build_alias_map(portfolio)

    aggregates: dict[str, dict[str, object]] = {
        name: _empty_aggregate(ds_count, is_count)
        for name, (ds_count, is_count) in portfolio.items()
    }

    for result in results:
        advisor_name = _advisor_name_for_result_with_aliases(result, alias_map)
        _add_result(aggregates.setdefault(advisor_name, _empty_aggregate(0, 0)), result)

    ordered_names = list(portfolio)
    ordered_names.extend(
        sorted(
            (name for name in aggregates if name not in portfolio),
            key=lambda value: (value == UNASSIGNED_NAME, value.casefold()),
        )
    )

    summaries: list[AdvisorRunSummary] = [
        _summary_from_aggregate(name, aggregates[name]) for name in ordered_names
    ]

    # Bereichsleitungen: eigene Zeilen aus dem Account-Feld "Bereichsleiter".
    area_portfolio = {
        name: (int(ds_count), int(is_count))
        for name, ds_count, is_count in area_lead_rows
    }
    if area_portfolio or area_leads_by_account:
        area_alias_map = _build_alias_map(area_portfolio)
        area_aggregates: dict[str, dict[str, object]] = {
            name: _empty_aggregate(ds_count, is_count)
            for name, (ds_count, is_count) in area_portfolio.items()
        }
        for result in results:
            lead_name = area_lead_for_result(result, area_leads_by_account or {})
            if not lead_name:
                continue
            lead_name = _canonical_name(lead_name, area_alias_map)
            _add_result(area_aggregates.setdefault(lead_name, _empty_aggregate(0, 0)), result)
        existing = {summary.advisor_name for summary in summaries}
        for name in sorted(area_aggregates, key=str.casefold):
            summary = _summary_from_aggregate(name, area_aggregates[name], area_lead=True)
            if name in existing:
                # Person ist zugleich Berater: Beraterzeile bleibt, die
                # Bereichsleitungs-Zahlen erscheinen als eigene Zeile.
                summary = _with_name(summary, f"{name} (Bereichsleitung)")
            summaries.append(summary)
    return tuple(summaries)


TOTAL_NAME = "Gesamtportfolio"


def total_summary(summaries: Iterable[AdvisorRunSummary]) -> AdvisorRunSummary:
    """Summenzeile "Gesamtportfolio" ueber alle Berater-Zeilen.

    Bereichsleitungs- und Gesamtzeilen werden uebersprungen, damit nichts
    doppelt gezaehlt wird. "Nicht zugeordnet" zaehlt mit, weil diese
    Ergebnisse zum Gesamtportfolio gehoeren.
    """
    ds = is_ = projects = results_count = green = orange = red = escalation = 0
    for summary in summaries:
        if summary.area_lead or summary.is_total:
            continue
        ds += summary.ds_assignments
        is_ += summary.is_assignments
        projects += summary.checked_projects
        results_count += summary.result_count
        green += summary.green
        orange += summary.orange
        red += summary.red
        escalation += summary.escalation
    return AdvisorRunSummary(
        advisor_name=TOTAL_NAME,
        ds_assignments=ds,
        is_assignments=is_,
        portfolio_total=ds + is_,
        checked_projects=projects,
        result_count=results_count,
        green=green,
        orange=orange,
        red=red,
        escalation=escalation,
        is_total=True,
    )


def area_lead_for_result(result: object, area_leads_by_account: Mapping[str, str]) -> str:
    """Bereichsleiter zum Account eines Pruefergebnisses (leer, wenn keiner gepflegt)."""
    if not area_leads_by_account:
        return ""
    account_id = str(getattr(result, "account_id", "") or "").strip()
    return _clean_name(area_leads_by_account.get(account_id, "")) if account_id else ""


def _add_result(aggregate: dict[str, object], result: object) -> None:
    project = getattr(result, "project", None)
    project_id = str(getattr(project, "id", "") or "").strip()
    if not project_id:
        project_id = "|".join(
            (
                str(getattr(result, "account_id", "") or ""),
                str(getattr(project, "product", "") or ""),
                str(getattr(project, "name", "") or ""),
            )
        )
    if project_id.strip("|"):
        projects = aggregate["projects"]
        assert isinstance(projects, set)
        projects.add(project_id)

    aggregate["result_count"] = int(aggregate["result_count"]) + 1
    status = _status_text(result)
    if status == "Gruen":
        aggregate["green"] = int(aggregate["green"]) + 1
    elif status == "Orange":
        aggregate["orange"] = int(aggregate["orange"]) + 1
    elif status == "Rot":
        aggregate["red"] = int(aggregate["red"]) + 1
    elif status == "Eskalation":
        aggregate["escalation"] = int(aggregate["escalation"]) + 1


def _summary_from_aggregate(
    name: str, aggregate: dict[str, object], *, area_lead: bool = False
) -> AdvisorRunSummary:
    projects = aggregate["projects"]
    assert isinstance(projects, set)
    ds_count = int(aggregate["ds_assignments"])
    is_count = int(aggregate["is_assignments"])
    return AdvisorRunSummary(
        advisor_name=name,
        ds_assignments=ds_count,
        is_assignments=is_count,
        portfolio_total=ds_count + is_count,
        checked_projects=len(projects),
        result_count=int(aggregate["result_count"]),
        green=int(aggregate["green"]),
        orange=int(aggregate["orange"]),
        red=int(aggregate["red"]),
        escalation=int(aggregate["escalation"]),
        area_lead=area_lead,
    )


def _with_name(summary: AdvisorRunSummary, name: str) -> AdvisorRunSummary:
    return replace(summary, advisor_name=name)



def advisor_name_for_result(
    result: object,
    portfolio_rows: Sequence[tuple[str, int, int]],
) -> str:
    """Liefert den in der Berateruebersicht verwendeten kanonischen Namen."""

    portfolio = {
        name: (int(ds_count), int(is_count))
        for name, ds_count, is_count in portfolio_rows
    }
    alias_map = _build_alias_map(portfolio)
    return _advisor_name_for_result_with_aliases(result, alias_map)


def _advisor_name_for_result_with_aliases(
    result: object,
    alias_map: dict[str, str],
) -> str:
    raw_name = _clean_name(getattr(result, "advisor_name", None))
    return _canonical_name(raw_name, alias_map) if raw_name else "Nicht zugeordnet"


def filter_results_for_advisor(
    results: Iterable[object],
    advisor_name: str,
    portfolio_rows: Sequence[tuple[str, int, int]],
    *,
    area_lead: bool = False,
    area_lead_rows: Sequence[tuple[str, int, int]] = (),
    area_leads_by_account: Mapping[str, str] | None = None,
) -> tuple[object, ...]:
    """Filtert einen Prueflauf nach derselben Namenslogik wie die Aggregation.

    Fuer eine Bereichsleitung (``area_lead=True``) werden die Ergebnisse aller
    Accounts geliefert, bei denen die Person als Bereichsleiter gepflegt ist.
    """

    target = str(advisor_name or "").strip()
    if not target:
        return ()
    if area_lead:
        target = target.removesuffix(" (Bereichsleitung)").strip()
        area_portfolio = {
            name: (int(ds_count), int(is_count))
            for name, ds_count, is_count in area_lead_rows
        }
        area_alias_map = _build_alias_map(area_portfolio)
        matches = []
        for result in results:
            lead_name = area_lead_for_result(result, area_leads_by_account or {})
            if lead_name and _canonical_name(lead_name, area_alias_map) == target:
                matches.append(result)
        return tuple(matches)
    return tuple(
        result
        for result in results
        if advisor_name_for_result(result, portfolio_rows) == target
    )

UNASSIGNED_NAME = "Nicht zugeordnet"
# Zoho-CRM-Rollen, deren Benutzer im Beratervergleich als Berater gelten.
ADVISOR_ROLES: tuple[str, ...] = ("Beratung", "Bereichsleitung")
# Rueckwaertskompatibler Name.
DEFAULT_ADVISOR_ROLES = ADVISOR_ROLES


def parse_role_list(value: object) -> tuple[str, ...]:
    """Liest eine kommagetrennte Rollenliste aus den Einstellungen."""
    if isinstance(value, (list, tuple)):
        parts = [str(item) for item in value]
    else:
        parts = str(value or "").replace(";", ",").split(",")
    seen: list[str] = []
    for part in parts:
        cleaned = _clean_name(part)
        if cleaned and cleaned.casefold() not in {item.casefold() for item in seen}:
            seen.append(cleaned)
    return tuple(seen)


def advisor_role_for_name(name: str, advisor_roles: dict[str, str]) -> str | None:
    """Ermittelt die Zoho-Rolle zu einem Anzeigenamen der Berateruebersicht.

    ``advisor_roles`` ist nach Nachnamen-Schluessel (``_name_key``) abgelegt,
    so wie die Vornamen-Ergaenzung aus dem Benutzerverzeichnis.
    """
    cleaned = _clean_name(name)
    if not cleaned:
        return None
    direct = advisor_roles.get(_name_key(cleaned))
    if direct:
        return direct
    last_part = _last_name_part(cleaned)
    return advisor_roles.get(_name_key(last_part)) if last_part else None


def filter_summaries_by_role(
    summaries: Iterable[AdvisorRunSummary],
    advisor_roles: dict[str, str],
    allowed_roles: Iterable[str],
) -> tuple[tuple[AdvisorRunSummary, ...], tuple[AdvisorRunSummary, ...]]:
    """Trennt die Berateruebersicht in sichtbare und ausgeblendete Zeilen.

    Sichtbar bleiben "Nicht zugeordnet" sowie alle Personen, deren aktiver
    Zoho-Benutzer eine der erlaubten Rollen hat. Personen ohne aktiven
    Zoho-Benutzer (ausgeschieden) oder mit anderer Rolle (IT, Vertrieb,
    Verwaltung ...) werden ausgeblendet. Ohne Rolleninformation (leeres
    ``advisor_roles``) wird nichts ausgeblendet, damit ein fehlendes Recht auf
    das Benutzerverzeichnis die Uebersicht nicht leert.
    """
    allowed = tuple(
        _name_key(str(role)) for role in allowed_roles if _name_key(str(role))
    )
    summaries = tuple(summaries)
    if not advisor_roles or not allowed:
        return summaries, ()
    visible: list[AdvisorRunSummary] = []
    hidden: list[AdvisorRunSummary] = []
    for summary in summaries:
        if summary.advisor_name == UNASSIGNED_NAME or summary.is_total:
            visible.append(summary)
            continue
        role = advisor_role_for_name(summary.advisor_name, advisor_roles)
        if role is not None and role_is_allowed(role, allowed):
            visible.append(summary)
        else:
            hidden.append(summary)
    return tuple(visible), tuple(hidden)


def complete_rows_with_advisor_users(
    rows: Iterable[tuple[str, int, int]],
    advisor_names: dict[str, str],
    advisor_roles: dict[str, str],
    allowed_roles: Iterable[str] = ADVISOR_ROLES,
    exclude_names: Iterable[str] = (),
) -> tuple[tuple[str, int, int], ...]:
    """Ergaenzt die Portfolio-Zeilen um Zoho-Benutzer mit Berater-Rolle ohne Zuordnung.

    Eine Bereichsleitung oder ein neu gestarteter Berater hat im CRM unter
    Umstaenden (noch) keinen Account in ``Berater_DSB``/``Berater_ISB``. Ohne
    diese Ergaenzung wuerde die Person im Beratervergleich komplett fehlen;
    mit ihr erscheint sie mit 0 Zuordnungen und kann trotzdem Pruefergebnisse
    (z. B. aus Deals, bei denen sie als Berater eingetragen ist) erhalten.

    ``advisor_names`` und ``advisor_roles`` sind nach Nachnamen-Schluessel
    (``_name_key``) abgelegt. Die Rueckgabe ist alphabetisch nach Anzeigename
    sortiert.
    """
    allowed = tuple(
        _name_key(str(role)) for role in allowed_roles if _name_key(str(role))
    )
    completed = list(rows)
    if not advisor_roles or not allowed:
        return tuple(sorted(completed, key=lambda row: row[0].casefold()))
    known_keys: set[str] = set()
    known_names = [name for name, _ds, _is in completed]
    # Bereichsleitungen mit eigener Zeile brauchen keine Null-Zeile.
    known_names.extend(str(name) for name in exclude_names)
    for name in known_names:
        known_keys.add(_name_key(name))
        last_part = _last_name_part(name)
        if last_part:
            known_keys.add(_name_key(last_part))
    for key, role in advisor_roles.items():
        normalized_key = _name_key(str(key))
        if not normalized_key or normalized_key in known_keys:
            continue
        if not role_is_allowed(str(role), allowed):
            continue
        display_name = _clean_name(advisor_names.get(key) or advisor_names.get(normalized_key))
        if not display_name:
            display_name = str(key).strip().title()
        completed.append((display_name, 0, 0))
        known_keys.add(normalized_key)
    return tuple(sorted(completed, key=lambda row: row[0].casefold()))


def role_is_allowed(role: str, allowed_keys: Iterable[str]) -> bool:
    """Vergleicht Rollen tolerant: ohne Gross-/Kleinschreibung, Sonderzeichen
    und Leerzeichen; eine erlaubte Rolle darf auch als Bestandteil vorkommen
    (``Beratung`` trifft ``Beratung Senior``)."""
    role_key = _name_key(str(role))
    if not role_key:
        return False
    return any(key and (key == role_key or key in role_key) for key in allowed_keys)


def _empty_aggregate(ds_count: int, is_count: int) -> dict[str, object]:
    return {
        "ds_assignments": ds_count,
        "is_assignments": is_count,
        "projects": set(),
        "result_count": 0,
        "green": 0,
        "orange": 0,
        "red": 0,
        "escalation": 0,
    }


def _build_alias_map(portfolio: dict[str, tuple[int, int]]) -> dict[str, str]:
    aliases: dict[str, str] = {}
    for display_name in portfolio:
        aliases[_name_key(display_name)] = display_name
        last_part = _last_name_part(display_name)
        if last_part:
            aliases.setdefault(_name_key(last_part), display_name)
    return aliases


def _canonical_name(raw_name: str, aliases: dict[str, str]) -> str:
    direct = aliases.get(_name_key(raw_name))
    if direct:
        return direct
    last_part = _last_name_part(raw_name)
    return aliases.get(_name_key(last_part), raw_name) if last_part else raw_name


def _clean_name(value: object) -> str:
    return " ".join(str(value or "").strip().split())


def _last_name_part(value: str) -> str:
    normalized = value.replace(",", " ").strip()
    parts = [part for part in normalized.split() if part]
    return parts[-1] if parts else ""


def _name_key(value: str) -> str:
    return "".join(character for character in value.casefold() if character.isalnum())


def _status_text(result: object) -> str:
    check = getattr(result, "check", None)
    traffic_light = getattr(check, "traffic_light", None)
    value = getattr(traffic_light, "value", traffic_light)
    text = str(value or "").strip()
    # Interne ASCII-Normalisierung, damit der Service auch in eingeschraenkten
    # Testumgebungen robust bleibt.
    return text.replace("ü", "ue").replace("Ü", "Ue")
