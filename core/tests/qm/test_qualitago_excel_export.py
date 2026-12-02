from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from openpyxl import load_workbook

from core.qm.excel_export import write_qualitago_export


class QualitagoExcelExportTests(unittest.TestCase):
    def test_writes_selected_columns_and_colors_red_signal(self):
        columns = (
            ("mandant", "Mandant"),
            ("kriterium", "Kriterium"),
            ("ampel", "Ampel"),
        )
        with TemporaryDirectory() as directory:
            path = Path(directory) / "qualitago.xlsx"
            write_qualitago_export(
                path,
                columns,
                ({"mandant": "Testmandant", "kriterium": "Prüfung", "ampel": "Rot"},),
            )
            sheet = load_workbook(path).active

        self.assertEqual(sheet["A1"].value, "Qualitago | Prüfbericht")
        self.assertEqual([cell.value for cell in sheet[5]][:3], ["Mandant", "Kriterium", "Ampel"])
        self.assertEqual([cell.value for cell in sheet[6]][:3], ["Testmandant", "Prüfung", "Rot"])
        self.assertTrue(sheet.cell(6, 3).fill.fgColor.rgb.endswith("FEECEC"))
        self.assertEqual(sheet.freeze_panes, "A6")


if __name__ == "__main__":
    unittest.main()
