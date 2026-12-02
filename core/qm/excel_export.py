"""Excel-Export fuer die lokal erzeugten Qualitago-Pruefergebnisse."""

from __future__ import annotations

from pathlib import Path
from typing import Iterable, Mapping, Sequence
from datetime import datetime

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.worksheet.table import Table, TableStyleInfo
from openpyxl.utils import get_column_letter


SIGNAL_FILLS = {
    "Grün": "E8F7EE",
    "Orange": "FFF4E5",
    "Rot": "FEECEC",
    "Eskalation": "F3E8FF",
}


def write_qualitago_export(
    path: str | Path,
    columns: Sequence[tuple[str, str]],
    rows: Iterable[Mapping[str, object]],
) -> None:
    """Schreibt die ausgewaehlten Spalten in eine lesbare Arbeitsmappe."""

    export_rows = list(rows)
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Prüfergebnisse"
    sheet.sheet_view.showGridLines = False
    sheet.sheet_properties.pageSetUpPr.fitToPage = True
    sheet.page_setup.orientation = "landscape"
    sheet.page_setup.fitToWidth = 1
    sheet.page_margins.left = 0.3
    sheet.page_margins.right = 0.3
    sheet.page_margins.top = 0.55
    sheet.page_margins.bottom = 0.55

    last_column = get_column_letter(len(columns))
    sheet.merge_cells(f"A1:{last_column}1")
    title = sheet["A1"]
    title.value = "Qualitago | Prüfbericht"
    title.font = Font(name="Aptos Display", size=18, bold=True, color="FFFFFF")
    title.fill = PatternFill("solid", fgColor="172033")
    title.alignment = Alignment(vertical="center")
    sheet.row_dimensions[1].height = 33

    sheet.merge_cells(f"A2:{last_column}2")
    subtitle = sheet["A2"]
    subtitle.value = (
        f"Exportiert am {datetime.now():%d.%m.%Y, %H:%M} Uhr  |  "
        f"{len(export_rows)} Prüfanforderungen"
    )
    subtitle.font = Font(name="Aptos", size=10, color="475467")
    subtitle.fill = PatternFill("solid", fgColor="F8FAFC")
    subtitle.alignment = Alignment(vertical="center")
    sheet.row_dimensions[2].height = 23

    signal_counts = {
        signal: sum(1 for row in export_rows if row.get("ampel") == signal)
        for signal in ("Grün", "Orange", "Rot", "Eskalation")
    }
    summary_labels = ("Grün", "Orange", "Rot", "Eskalation")
    if len(columns) >= len(summary_labels):
        for index, signal in enumerate(summary_labels, start=1):
            cell = sheet.cell(3, index)
            cell.value = f"{signal}: {signal_counts[signal]}"
            cell.font = Font(name="Aptos", size=10, bold=True, color="172033")
            cell.fill = PatternFill("solid", fgColor=SIGNAL_FILLS[signal])
            cell.alignment = Alignment(horizontal="center", vertical="center")
    else:
        sheet.merge_cells(f"A3:{last_column}3")
        cell = sheet["A3"]
        cell.value = "  |  ".join(
            f"{signal}: {signal_counts[signal]}" for signal in summary_labels
        )
        cell.font = Font(name="Aptos", size=10, bold=True, color="172033")
        cell.fill = PatternFill("solid", fgColor="F2F4F7")
        cell.alignment = Alignment(horizontal="center", vertical="center")
    sheet.row_dimensions[3].height = 22

    header_row = 5
    first_data_row = header_row + 1
    sheet.freeze_panes = f"A{first_data_row}"
    header_fill = PatternFill("solid", fgColor="F97316")
    for column_index, (_key, label) in enumerate(columns, start=1):
        cell = sheet.cell(header_row, column_index, label)
        cell.font = Font(name="Aptos", bold=True, color="FFFFFF")
        cell.fill = header_fill
        cell.alignment = Alignment(vertical="center", wrap_text=True)

    thin_bottom = Side(style="thin", color="E4E7EC")
    row_count = header_row
    for row_count, row in enumerate(export_rows, start=first_data_row):
        for column_index, (key, _label) in enumerate(columns, start=1):
            value = row.get(key, "")
            cell = sheet.cell(row_count, column_index, value if value is not None else "")
            cell.font = Font(name="Aptos", size=10, color="172033")
            cell.alignment = Alignment(vertical="top", wrap_text=True)
            cell.border = Border(bottom=thin_bottom)
            if key == "ampel" and str(value) in SIGNAL_FILLS:
                cell.fill = PatternFill("solid", fgColor=SIGNAL_FILLS[str(value)])
                cell.font = Font(bold=True)

    if export_rows:
        table = Table(displayName="QualitagoPruefergebnisse", ref=f"A{header_row}:{last_column}{row_count}")
        table.tableStyleInfo = TableStyleInfo(
            name="TableStyleLight9", showFirstColumn=False, showLastColumn=False,
            showRowStripes=True, showColumnStripes=False,
        )
        sheet.add_table(table)
    for column_index, (key, label) in enumerate(columns, start=1):
        width = min(max(len(label) + 2, 13), 26)
        if key in {"befund", "naechste_aktion", "hinweise"}:
            width = 42
        elif key in {"verkaufsprojekt", "kriterium"}:
            width = 28
        sheet.column_dimensions[get_column_letter(column_index)].width = width
    sheet.row_dimensions[header_row].height = 30
    workbook.save(Path(path))
