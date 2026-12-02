"""Berechnung persoenlicher, projektuebergreifender Wochenfokusse."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Iterable


# Kriterium-ID -> Werktage relativ zum Projektstart (Closing_Date).
# Nur Kriterien mit eindeutig berechenbarer Frist werden als Wochenfokus angeboten.
WEEKLY_FOCUS_RULES: dict[str, int] = {
    "1": -5,   # Ersttelefonat: spätestens fünf Werktage vor Projektstart
    "4": 10,   # Webcheck
    "5": 10,   # Meldung Aufsichtsbehörde
    "28": 14,  # LSI-Siegel
    "29": 4,   # Kundeninformationen im CRM
}


@dataclass(frozen=True)
class WeeklyFocusItem:
    result: object
    due_date: date
    status: str


def add_workdays(start: date, workdays: int) -> date:
    """Addiert Werktage (Montag bis Freitag; Feiertage sind nicht enthalten)."""
    direction = 1 if workdays >= 0 else -1
    remaining = abs(workdays)
    current = start
    while remaining:
        current += timedelta(days=direction)
        if current.weekday() < 5:
            remaining -= 1
    return current


def weekly_focus_items(
    results: Iterable[object],
    criterion_ids: Iterable[str],
    *,
    today: date | None = None,
) -> tuple[WeeklyFocusItem, ...]:
    """Liefert diese Woche fällige und weiterhin offene überfällige Kriterien."""
    reference_day = today or date.today()
    week_start = reference_day - timedelta(days=reference_day.weekday())
    week_end = week_start + timedelta(days=6)
    selected = {str(value) for value in criterion_ids}
    items: list[WeeklyFocusItem] = []

    for result in results:
        criterion_id = str(getattr(result, "criterion_id", ""))
        offset = WEEKLY_FOCUS_RULES.get(criterion_id)
        project = getattr(result, "project", None)
        project_start = getattr(project, "closing_date", None)
        if criterion_id not in selected or offset is None or project_start is None:
            continue
        due_date = add_workdays(project_start, offset)
        signal = getattr(getattr(result, "check", None), "traffic_light", None)
        signal_value = getattr(signal, "value", "Ohne Bewertung") if signal else "Ohne Bewertung"
        completed = signal_value == "Grün"
        if due_date < reference_day and not completed:
            status = f"Überfällig · {signal_value}"
        elif week_start <= due_date <= week_end:
            status = "Erledigt" if completed else f"Diese Woche fällig · {signal_value}"
        else:
            continue
        items.append(WeeklyFocusItem(result=result, due_date=due_date, status=status))

    return tuple(sorted(items, key=lambda item: (item.due_date, item.status != "Erledigt")))
