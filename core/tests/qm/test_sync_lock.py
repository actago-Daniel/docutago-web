from __future__ import annotations

import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from core.qm.sync_lock import FileSyncLock


class FileSyncLockTests(unittest.TestCase):
    def _path(self) -> Path:
        return Path(__file__).parent / f".sync_lock_{uuid4().hex}.lock"

    def test_removes_lock_of_finished_process_immediately(self):
        path = self._path()
        try:
            path.write_text("pid=999999\ncreated=0\n", encoding="utf-8")
            with patch("core.qm.sync_lock._process_is_running", return_value=False):
                with FileSyncLock(path, wait_seconds=0):
                    self.assertTrue(path.exists())
            self.assertFalse(path.exists())
        finally:
            path.unlink(missing_ok=True)

    def test_keeps_lock_of_running_process(self):
        path = self._path()
        try:
            path.write_text("pid=42\ncreated=0\n", encoding="utf-8")
            with patch("core.qm.sync_lock._process_is_running", return_value=True):
                lock = FileSyncLock(path, wait_seconds=0)
                lock._remove_if_stale()
            self.assertTrue(path.exists())
        finally:
            path.unlink(missing_ok=True)


if __name__ == "__main__":
    unittest.main()
