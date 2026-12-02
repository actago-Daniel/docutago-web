"""Prozessuebergreifende Sperre fuer den taeglichen CRM-Snapshot."""

from __future__ import annotations

import os
import time
from contextlib import AbstractContextManager
from pathlib import Path


class SyncAlreadyRunning(RuntimeError):
    pass


class FileSyncLock(AbstractContextManager["FileSyncLock"]):
    def __init__(
        self,
        path: str | os.PathLike[str],
        *,
        wait_seconds: float = 3.0,
        stale_after_seconds: float = 6 * 60 * 60,
    ) -> None:
        self.path = Path(path)
        self.wait_seconds = max(0.0, float(wait_seconds))
        self.stale_after_seconds = max(60.0, float(stale_after_seconds))
        self._acquired = False

    def __enter__(self) -> "FileSyncLock":
        self.path.parent.mkdir(parents=True, exist_ok=True)
        deadline = time.monotonic() + self.wait_seconds
        while True:
            try:
                descriptor = os.open(
                    self.path,
                    os.O_CREAT | os.O_EXCL | os.O_WRONLY,
                )
            except FileExistsError:
                self._remove_if_stale()
                if not self.path.exists():
                    continue
                if time.monotonic() >= deadline:
                    raise SyncAlreadyRunning(
                        "Ein anderer Qualitago-Prozess aktualisiert den Tagesstand bereits."
                    )
                time.sleep(0.25)
                continue

            with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                handle.write(f"pid={os.getpid()}\ncreated={time.time()}\n")
            self._acquired = True
            return self

    def __exit__(self, exc_type, exc, traceback) -> None:
        if self._acquired:
            try:
                self.path.unlink(missing_ok=True)
            finally:
                self._acquired = False
        return None

    def _remove_if_stale(self) -> None:
        try:
            age = time.time() - self.path.stat().st_mtime
        except FileNotFoundError:
            return
        owner_pid = _lock_owner_pid(self.path)
        # Ein beendeter Prozess hinterlässt die Datei gelegentlich, etwa wenn
        # ein Hintergrundjob abgebrochen wird. Diese Sperre muss nicht erst
        # nach sechs Stunden auslaufen.
        if owner_pid is not None and not _process_is_running(owner_pid):
            self.path.unlink(missing_ok=True)
            return
        if owner_pid is None and age > self.stale_after_seconds:
            self.path.unlink(missing_ok=True)


def _lock_owner_pid(path: Path) -> int | None:
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.startswith("pid="):
                pid = int(line.partition("=")[2])
                return pid if pid > 0 else None
    except (FileNotFoundError, OSError, ValueError):
        return None
    return None


def _process_is_running(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True
