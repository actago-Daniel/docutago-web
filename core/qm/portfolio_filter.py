"""Reine Hilfsfunktionen für den Kriterium-Filter im CRM-Portfolio und Beratervergleich.

Die Funktionen arbeiten nur auf den Snapshot-Objekten (``ActivePortfolioProject``
mit ``evaluations``) und enthalten keine Qt-Abhängigkeit, damit sie ohne GUI
getestet werden können.
"""

from __future__ import annotations

from typing import Any, Collection, Iterable, Sequence

ALL_CRITERIA = "Alle Kriterien"
NO_RATING = "Ohne Bewertung"
ACKNOWLEDGED = "Abgehakt"
NOT_APPLICABLE = "–"


def criterion_filter_options(projects: Iterable[Any]) -> list[str]:
    """Alle Kriteriennamen des Tagesstands, alphabetisch sortiert.

    Kriterien mit derselben ID, aber produktabhängigem Namen (z. B. Review
    DSMS-/ISEC-Dokumente) erscheinen jeweils einzeln. Sortiert wird ohne
    Berücksichtigung von Groß-/Kleinschreibung, Umlaute werden wie ihre
    Grundbuchstaben einsortiert (Ä bei A).
    """
    names: set[str] = set()
    for project in projects:
        for evaluation in getattr(project, "evaluations", ()):
            name = str(getattr(evaluation, "criterion_name", "") or "").strip()
            if name:
                names.add(name)
    return sorted(names, key=criterion_sort_key)


def criterion_sort_key(name: str) -> tuple[str, str]:
    """Alphabetischer Sortierschlüssel für Kriteriennamen (Ä→A, ß→ss)."""
    folded = str(name or "").casefold()
    for umlaut, plain in (("ä", "a"), ("ö", "o"), ("ü", "u"), ("ß", "ss")):
        folded = folded.replace(umlaut, plain)
    return folded, str(name or "")


def criterion_evaluation(project: Any, criterion_name: str) -> Any | None:
    """Liefert das Prüfergebnis eines Projekts zum gewählten Kriterium."""
    for evaluation in getattr(project, "evaluations", ()):
        if getattr(evaluation, "criterion_name", None) == criterion_name:
            return evaluation
    return None


def criterion_cell_values(project: Any, criterion_name: str) -> tuple[str, str, str]:
    """Ampel, Kurztext und Tooltip für die Tabellenspalten bei gewähltem Kriterium.

    Rückgabe: ``(ampel, kurztext, tooltip)``. Ohne passendes Kriterium wird
    ``–`` als Ampel zurückgegeben, damit die Zeile im Ampel-Filter nicht
    fälschlich als bewertet erscheint.
    """
    evaluation = criterion_evaluation(project, criterion_name)
    if evaluation is None:
        return NOT_APPLICABLE, "Kriterium für dieses Projekt nicht vorhanden", ""
    if getattr(evaluation, "acknowledged", False):
        who = getattr(evaluation, "acknowledged_by", None) or "–"
        when = getattr(evaluation, "acknowledged_at", None) or ""
        comment = getattr(evaluation, "acknowledged_comment", None) or ""
        summary = f"Abgehakt von {who}" + (f" am {when[:10]}" if when else "")
        tooltip = summary + (f"\nKommentar: {comment}" if comment else "")
        notes = tuple(str(note) for note in (getattr(evaluation.check, "notes", ()) or ()))
        if notes:
            tooltip += "\nUrsprünglicher Befund: " + notes[0]
        return ACKNOWLEDGED, summary, tooltip
    check = evaluation.check
    traffic_light = getattr(check, "traffic_light", None)
    signal = traffic_light.value if traffic_light is not None else NO_RATING
    notes = tuple(str(note) for note in (getattr(check, "notes", ()) or ()) if str(note).strip())
    summary = notes[0] if notes else NOT_APPLICABLE
    return signal, summary, "\n".join(notes)


def has_any_criterion(project: Any, criteria: Sequence[str]) -> bool:
    """Mehrfachauswahl Kriterium: Projekt hat mindestens eines der gewählten Kriterien.

    Ohne Auswahl passt jedes Projekt.
    """
    return not criteria or any(
        criterion_evaluation(project, criterion) is not None for criterion in criteria
    )


def signal_filter_matches(
    project: Any,
    *,
    criteria: Sequence[str],
    signals: Collection[str],
    overall_signal: str,
) -> bool:
    """Mehrfachauswahl Ampel, abhängig vom Kriterium-Filter (#36346 Punkt 4a).

    Ohne Kriterium zählt die Gesamtampel. Mit Kriterium passt das Projekt, wenn
    mindestens eines der gewählten Kriterien eine der gewählten Ampeln hat.
    """
    if not signals:
        return True
    if not criteria:
        return overall_signal in signals
    return any(
        criterion_cell_values(project, criterion)[0] in signals
        for criterion in criteria
        if criterion_evaluation(project, criterion) is not None
    )


def evaluation_signal(evaluation: Any) -> str:
    """Ampeltext eines einzelnen Prüfergebnisses („Abgehakt“ hat Vorrang)."""
    if getattr(evaluation, "acknowledged", False):
        return ACKNOWLEDGED
    traffic_light = getattr(getattr(evaluation, "check", None), "traffic_light", None)
    return traffic_light.value if traffic_light is not None else NO_RATING


def matching_results(
    projects: Iterable[Any],
    *,
    criteria: Sequence[str] = (),
    signals: Collection[str] = (),
) -> tuple[Any, ...]:
    """Prüfergebnisse der gefilterten Projekte für das gesammelte Abhaken (#36346 Punkt 4c).

    Mit Kriterium-Filter nur diese Kriterien, und bei zusätzlichem Ampel-Filter
    nur Ergebnisse mit einer der gewählten Ampeln. Ohne Kriterium-Filter alle
    Ergebnisse der Projekte (die Ampel bezieht sich dann auf die Gesamtampel
    und hat die Projekte bereits ausgewählt).
    """
    wanted = set(criteria)
    selected = []
    for project in projects:
        for evaluation in getattr(project, "evaluations", ()):
            if wanted and getattr(evaluation, "criterion_name", None) not in wanted:
                continue
            if wanted and signals and evaluation_signal(evaluation) not in signals:
                continue
            selected.append(evaluation)
    return tuple(selected)


def warning_filter_matches(has_warning: bool, choices: Collection[str]) -> bool:
    """Filter Vertragsdaten: „Nur Warnungen“ und/oder „Ohne Warnungen“; leer = alle."""
    if not choices:
        return True
    return (has_warning and "Nur Warnungen" in choices) or (
        not has_warning and "Ohne Warnungen" in choices
    )
