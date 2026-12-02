from __future__ import annotations

import unittest

from core.qm.criteria import (
    evaluate_customer_document_filing,
    evaluate_measure_plan_file,
)
from core.qm.zoho_reader import (
    AccountContactSnapshot,
    QualitagoZohoReader,
    _word_files_for_product,
)


def _node(node_id: int, name: str, parent_id: int | None, node_type: str = "folder") -> dict:
    return {"id": node_id, "name": name, "parentId": parent_id, "type": node_type}


class FakeDracoon:
    """Liefert einen festen my.actago-Baum, optional mit vorübergehenden Fehlern."""

    def __init__(self, nodes: list[dict], fail_times: int = 0) -> None:
        self.nodes = nodes
        self.fail_times = fail_times
        self.calls = 0

    def clone(self) -> "FakeDracoon":
        return self

    def list_subtree(self, parent_id: int) -> list[dict]:
        self.calls += 1
        if self.fail_times > 0:
            self.fail_times -= 1
            raise TimeoutError("DRACOON antwortet nicht")
        return self.nodes


class FakeCrm:
    def __init__(self, link: str | None) -> None:
        self.link = link

    def crm_coql(self, parent, query):
        return [{"id": "1001", "my_actago": self.link}]


CUSTOMER_TREE = [
    _node(10, "Datenschutz", None),
    _node(11, "04. TOM", 10),
    _node(12, "4.1 Maßnahmenpläne", 11),
    _node(13, "Massnahmenplan_2026.xlsx", 12, "file"),
    _node(14, "01_Vertrag", 10),
    _node(15, "Vereinbarung.docx", 14, "file"),
    _node(16, "3.2 Vorlagen", 10),
    _node(17, "Vorlage.docx", 16, "file"),
    _node(20, "Informationssicherheit", None),
    _node(21, "05. Maßnahmenplan", 20),
    _node(22, "ISMS_Plan.xlsx", 21, "file"),
    _node(23, "02_Richtlinien", 20),
    _node(24, "Richtlinie.docx", 23, "file"),
    _node(30, "Intern", None),
    _node(31, "1_DS_ISEC", 30),
    _node(32, "13_GAP-Analyse_Begehungen", 31),
    _node(33, "13-1_Compliance-Tool", 32),
    _node(34, "tool.pdf", 33, "file"),
    _node(35, "13-2_Begehungsprotokolle", 32),
    _node(36, "13-3_Mitschriften", 32),
]


class MyActagoScanTests(unittest.TestCase):
    def _reader(self, dracoon: FakeDracoon | None, link: str | None = "https://my.actago.de/#/node/4711") -> QualitagoZohoReader:
        reader = QualitagoZohoReader(FakeCrm(link), parent=object())
        reader.dracoon_client = dracoon
        reader.MYACTAGO_RETRY_DELAY_SECONDS = 0.0
        return reader

    def test_measure_plans_with_umlaut_folders_are_counted(self):
        reader = self._reader(FakeDracoon(CUSTOMER_TREE))
        counts = reader._load_myactago_file_counts({"1001": {"DSB", "ISB"}})["1001"]
        self.assertEqual(counts["DSB"], 1)
        self.assertEqual(counts["ISB"], 1)
        self.assertEqual(counts["GAP"], (1, 0, 0))
        # Datenschutz: 01_Vertrag zählt, 3.2 Vorlagen nicht; ISB: 02_Richtlinien zählt
        self.assertEqual(counts["WORD"], 2)
        self.assertIsNone(counts["ERROR"])

    def test_decomposed_unicode_folder_names_still_match(self):
        tree = [dict(node) for node in CUSTOMER_TREE]
        tree[2] = _node(12, "4.1 Maßnahmenpläne", 11)  # ä als a + Kombinationszeichen
        reader = self._reader(FakeDracoon(tree))
        counts = reader._load_myactago_file_counts({"1001": {"DSB"}})["1001"]
        self.assertEqual(counts["DSB"], 1)

    def test_transient_errors_are_retried(self):
        dracoon = FakeDracoon(CUSTOMER_TREE, fail_times=2)
        reader = self._reader(dracoon)
        counts = reader._load_myactago_file_counts({"1001": {"DSB"}})["1001"]
        self.assertEqual(dracoon.calls, 3)
        self.assertEqual(counts["WORD"], 1)
        self.assertIsNone(counts["ERROR"])

    def test_persistent_error_is_reported_with_reason(self):
        dracoon = FakeDracoon(CUSTOMER_TREE, fail_times=10)
        reader = self._reader(dracoon)
        counts = reader._load_myactago_file_counts({"1001": {"DSB"}})["1001"]
        self.assertIsNone(counts["WORD"])
        self.assertIn("TimeoutError", counts["ERROR"])
        note = evaluate_customer_document_filing(
            word_file_count=counts["WORD"], product="DSB", read_error=counts["ERROR"]
        ).notes[0]
        self.assertIn("TimeoutError", note)

    def test_missing_link_is_named_explicitly(self):
        reader = self._reader(FakeDracoon(CUSTOMER_TREE), link=None)
        counts = reader._load_myactago_file_counts({"1001": {"DSB"}})["1001"]
        self.assertIsNone(counts["WORD"])
        self.assertEqual(counts["ERROR"], "Kein my.actago-Link am Account hinterlegt")
        note = evaluate_measure_plan_file(
            (), file_count=None, product="DSB", read_error=counts["ERROR"]
        ).notes[0]
        self.assertIn("Kein my.actago-Link", note)

    def test_missing_dracoon_login_is_named_explicitly(self):
        reader = self._reader(None)
        counts = reader._load_myactago_file_counts({"1001": {"DSB"}})["1001"]
        self.assertIn("DRACOON-Anmeldung", counts["ERROR"])


def _search_items(tree: list[dict], root_path: str) -> list[dict]:
    """Baut aus einem Baum die Antwort der DRACOON-Dateisuche (nur Dateien mit parentPath)."""
    by_id = {node["id"]: node for node in tree}

    def parent_path(node: dict) -> str:
        names = []
        current = by_id.get(node["parentId"])
        while current:
            names.append(current["name"])
            current = by_id.get(current["parentId"])
        return root_path.rstrip("/") + "/" + "".join(f"{name}/" for name in reversed(names))

    return [
        {"id": node["id"], "name": node["name"], "type": "file", "parentPath": parent_path(node)}
        for node in tree if node["type"] == "file"
    ]


class FakeDracoonSearch(FakeDracoon):
    """Wie FakeDracoon, zusätzlich mit Dateisuche und Node-Abfrage wie DRACOON."""

    def __init__(self, nodes, root_parent_path="/Mandanten/01_Kunden/", root_name="Gilching", **kwargs):
        super().__init__(nodes, **kwargs)
        self.root_parent_path = root_parent_path
        self.root_name = root_name
        self.search_calls = 0
        self.subtree_calls = 0

    def list_subtree(self, parent_id):
        self.subtree_calls += 1
        return super().list_subtree(parent_id)

    def search_files_below_node(self, parent_id):
        self.search_calls += 1
        if self.fail_times > 0:
            self.fail_times -= 1
            raise TimeoutError("DRACOON antwortet nicht")
        return _search_items(self.nodes, self.root_parent_path + self.root_name + "/")

    def get_node(self, node_id):
        return {"id": node_id, "name": self.root_name, "parentPath": self.root_parent_path, "type": "room"}


class MyActagoFileSearchTests(unittest.TestCase):
    """#36346: Dateisuche statt ganzer Baum liefert dieselben Zahlen."""

    def _reader(self, dracoon, link="https://my.actago.de/#/node/4711"):
        reader = QualitagoZohoReader(FakeCrm(link), parent=object())
        reader.dracoon_client = dracoon
        reader.MYACTAGO_RETRY_DELAY_SECONDS = 0.0
        return reader

    def test_file_search_gives_same_counts_as_tree(self):
        tree_counts = self._reader(FakeDracoon(CUSTOMER_TREE))._load_myactago_file_counts(
            {"1001": {"DSB", "ISB"}}
        )["1001"]
        dracoon = FakeDracoonSearch(CUSTOMER_TREE)
        search_counts = self._reader(dracoon)._load_myactago_file_counts(
            {"1001": {"DSB", "ISB"}}
        )["1001"]

        self.assertEqual(search_counts, tree_counts)
        self.assertEqual(dracoon.search_calls, 1)
        self.assertEqual(dracoon.subtree_calls, 0)

    def test_folders_above_customer_room_are_ignored(self):
        # Der Ordner "01_Kunden" liegt oberhalb des Kundenraums und darf Notiz.docx nicht zu einem ISB-Treffer machen
        tree = CUSTOMER_TREE + [_node(40, "Informationssicherheit", None), _node(41, "Notiz.docx", 40, "file")]
        counts = self._reader(FakeDracoonSearch(tree))._load_myactago_file_counts({"1001": {"ISB"}})["1001"]
        self.assertEqual(counts["WORD"], 1)  # nur 02_Richtlinien/Richtlinie.docx

    def test_decomposed_unicode_in_parent_path(self):
        tree = [dict(node) for node in CUSTOMER_TREE]
        tree[2] = _node(12, "4.1 Maßnahmenpläne", 11)  # ä als a + Kombinationszeichen
        counts = self._reader(FakeDracoonSearch(tree))._load_myactago_file_counts({"1001": {"DSB"}})["1001"]
        self.assertEqual(counts["DSB"], 1)

    def test_missing_parent_path_falls_back_to_tree(self):
        dracoon = FakeDracoonSearch(CUSTOMER_TREE)
        dracoon.search_files_below_node = lambda parent_id: [{"id": 13, "name": "x.xlsx", "type": "file"}]
        counts = self._reader(dracoon)._load_myactago_file_counts({"1001": {"DSB"}})["1001"]
        self.assertEqual(counts["DSB"], 1)
        self.assertEqual(dracoon.subtree_calls, 1)

    def test_retry_with_file_search(self):
        dracoon = FakeDracoonSearch(CUSTOMER_TREE, fail_times=2)
        counts = self._reader(dracoon)._load_myactago_file_counts({"1001": {"DSB"}})["1001"]
        self.assertEqual(dracoon.search_calls, 3)
        self.assertIsNone(counts["ERROR"])

    def test_time_limit_stops_retries(self):
        dracoon = FakeDracoonSearch(CUSTOMER_TREE, fail_times=10)
        reader = self._reader(dracoon)
        reader.MYACTAGO_ACCOUNT_TIME_LIMIT_SECONDS = 0.0
        counts = reader._load_myactago_file_counts({"1001": {"DSB"}})["1001"]
        self.assertEqual(dracoon.search_calls, 1)
        self.assertIn("TimeoutError", counts["ERROR"])

    def test_progress_is_reported(self):
        calls = []
        self._reader(FakeDracoonSearch(CUSTOMER_TREE))._load_myactago_file_counts(
            {"1001": {"DSB"}}, on_progress=lambda done, total: calls.append((done, total))
        )
        self.assertEqual(calls, [(1, 1)])

    def test_cancel_marks_accounts_as_not_checked(self):
        counts = self._reader(FakeDracoonSearch(CUSTOMER_TREE))._load_myactago_file_counts(
            {"1001": {"DSB"}}, cancel_flag=lambda: True
        )["1001"]
        self.assertIsNone(counts["WORD"])
        self.assertIn("nicht geprüft", counts["ERROR"])


class _HttpError(Exception):
    def __init__(self, status_code: int) -> None:
        super().__init__(f"{status_code} Client Error")
        self.response = type("Response", (), {"status_code": status_code})()


class MyActagoPermissionTests(unittest.TestCase):
    """#36346: Bei fehlender Berechtigung wird nicht wiederholt, die Ursache ist lesbar."""

    def _reader(self, dracoon):
        reader = QualitagoZohoReader(FakeCrm("https://my.actago.de/#/node/1318274"), parent=object())
        reader.dracoon_client = dracoon
        reader.MYACTAGO_RETRY_DELAY_SECONDS = 0.0
        return reader

    def _failing(self, status_code):
        dracoon = FakeDracoonSearch(CUSTOMER_TREE)

        def search(parent_id):
            dracoon.search_calls += 1
            raise _HttpError(status_code)

        dracoon.search_files_below_node = search
        return dracoon

    def test_forbidden_is_not_retried(self):
        dracoon = self._failing(403)
        counts = self._reader(dracoon)._load_myactago_file_counts({"1001": {"DSB"}})["1001"]
        self.assertEqual(dracoon.search_calls, 1)
        self.assertEqual(counts["ERROR"], "HTTP 403 (keine Berechtigung für den Kundenraum)")

    def test_not_found_is_not_retried(self):
        dracoon = self._failing(404)
        counts = self._reader(dracoon)._load_myactago_file_counts({"1001": {"DSB"}})["1001"]
        self.assertEqual(dracoon.search_calls, 1)
        self.assertIn("my.actago-Link prüfen", counts["ERROR"])

    def test_server_error_is_still_retried(self):
        dracoon = self._failing(503)
        counts = self._reader(dracoon)._load_myactago_file_counts({"1001": {"DSB"}})["1001"]
        self.assertEqual(dracoon.search_calls, 3)
        self.assertEqual(counts["ERROR"], "HTTP 503")


ISEC_OLD_STYLE_TREE = [
    _node(20, "Informationssicherheit", None),
    _node(21, "01. Bestellung ISB und IST", 20),
    _node(22, "Bestellung.docx", 21, "file"),
    _node(23, "03. Richtlinien", 20),
    _node(24, "Passwortrichtlinie.dotx", 23, "file"),
    _node(25, "05. Maßnahmenplan", 20),
    _node(26, "01_Entwurf", 25),
    _node(27, "Entwurf.docx", 26, "file"),
    _node(28, "10_Archiv", 20),
    _node(29, "Alt.docx", 28, "file"),
    _node(30, "02_Richtlinien", 20),
    _node(31, "Richtlinie.pdf", 30, "file"),
]


class WordFilesByProductTests(unittest.TestCase):
    """#36346 Punkt 6: Word-Dateien werden getrennt nach Datenschutz und Informationssicherheit gezählt."""

    def _reader(self, dracoon, link="https://my.actago.de/#/node/4711"):
        reader = QualitagoZohoReader(FakeCrm(link), parent=object())
        reader.dracoon_client = dracoon
        reader.MYACTAGO_RETRY_DELAY_SECONDS = 0.0
        return reader

    def test_counts_are_split_by_product(self):
        counts = self._reader(FakeDracoonSearch(CUSTOMER_TREE))._load_myactago_file_counts(
            {"1001": {"DSB", "ISB"}}
        )["1001"]
        self.assertEqual(counts["WORD_DSB"], 1)
        self.assertEqual(counts["WORD_ISB"], 1)
        self.assertEqual(counts["WORD"], 2)
        self.assertEqual(counts["WORD_FILES_DSB"], ("Datenschutz/01_Vertrag/Vereinbarung.docx",))
        self.assertEqual(counts["WORD_FILES_ISB"], ("Informationssicherheit/02_Richtlinien/Richtlinie.docx",))

    def test_tree_fallback_gives_same_paths(self):
        counts = self._reader(FakeDracoon(CUSTOMER_TREE))._load_myactago_file_counts(
            {"1001": {"DSB", "ISB"}}
        )["1001"]
        self.assertEqual(counts["WORD_FILES_DSB"], ("Datenschutz/01_Vertrag/Vereinbarung.docx",))
        self.assertEqual(counts["WORD_FILES_ISB"], ("Informationssicherheit/02_Richtlinien/Richtlinie.docx",))

    def test_only_booked_product_is_counted(self):
        counts = self._reader(FakeDracoonSearch(CUSTOMER_TREE))._load_myactago_file_counts(
            {"1001": {"ISB"}}
        )["1001"]
        self.assertEqual(counts["WORD_ISB"], 1)
        self.assertFalse(counts["WORD_DSB"])
        self.assertEqual(counts["WORD_FILES_DSB"], ())

    def test_old_and_new_isec_folder_names(self):
        counts = self._reader(FakeDracoonSearch(ISEC_OLD_STYLE_TREE))._load_myactago_file_counts(
            {"1001": {"ISB"}}
        )["1001"]
        # 01. Bestellung und 03. Richtlinien zählen; 05. Maßnahmenplan/01_Entwurf, 10_Archiv und PDF nicht
        self.assertEqual(counts["WORD_ISB"], 2)
        self.assertEqual(
            counts["WORD_FILES_ISB"],
            (
                "Informationssicherheit/01. Bestellung ISB und IST/Bestellung.docx",
                "Informationssicherheit/03. Richtlinien/Passwortrichtlinie.dotx",
            ),
        )

    def _snapshot(self, **kwargs):
        return AccountContactSnapshot(
            account_id="1001", account_name="Gilching", advisor_dsb=None, advisor_isb=None,
            deals=(), meetings=(), **kwargs,
        )

    def test_word_files_for_product(self):
        snapshot = self._snapshot(
            word_document_file_count=3,
            word_document_file_count_dsb=1,
            word_document_file_count_isb=2,
            word_document_files_dsb=("Datenschutz/a.docx",),
            word_document_files_isb=("Informationssicherheit/01_Leitlinie/b.docx", "Informationssicherheit/02_Richtlinien/c.docx"),
        )
        self.assertEqual(_word_files_for_product(snapshot, "DSB"), (1, ("Datenschutz/a.docx",)))
        self.assertEqual(_word_files_for_product(snapshot, "isb")[0], 2)

    def test_old_snapshot_without_split_uses_total(self):
        snapshot = self._snapshot(word_document_file_count=4)
        self.assertEqual(_word_files_for_product(snapshot, "DSB"), (4, ()))

    def test_note_names_product_folder_and_files(self):
        files = tuple(f"Datenschutz/01_Vertrag/Datei{i}.docx" for i in range(7))
        result = evaluate_customer_document_filing(word_file_count=7, product="DSB", word_files=files)
        note = result.notes[0]
        self.assertIn("7 Word-Datei(en) in den Datenschutz-Ordnern (ohne 03.2 und 03.3) gefunden.", note)
        self.assertIn("Datei0.docx", note)
        self.assertIn("Datei4.docx", note)
        self.assertNotIn("Datei5.docx", note)
        self.assertIn("und 2 weitere", note)

    def test_green_note_names_isec_folders(self):
        result = evaluate_customer_document_filing(word_file_count=0, product="ISB")
        self.assertEqual(result.notes[0], "Keine Word-Dateien in den Informationssicherheit-Ordnern 01 bis 03 gefunden.")


class PhaseTimerTests(unittest.TestCase):
    def test_durations_are_logged(self):
        from core.qm.zoho_reader import _PhaseTimer

        with self.assertLogs("core.qm.zoho_reader", level="INFO") as logs:
            timer = _PhaseTimer("Qualitago-Laden")
            timer.phase("CRM-Verkaufsprojekte")
            timer.phase("my.actago")
            timer.finish()

        text = "\n".join(logs.output)
        self.assertIn("Qualitago-Laden: CRM-Verkaufsprojekte in", text)
        self.assertIn("Qualitago-Laden: my.actago in", text)
        self.assertIn("Qualitago-Laden: gesamt", text)
        self.assertEqual([name for name, _ in timer.durations], ["CRM-Verkaufsprojekte", "my.actago"])


if __name__ == "__main__":
    unittest.main()
