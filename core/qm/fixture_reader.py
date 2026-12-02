"""Liest reproduzierbare Qualitago-Testdaten ohne CRM-Zugriff."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from core.qm.snapshot_repository import snapshot_from_dict
from core.qm.zoho_reader import ActivePortfolioSnapshot


class FixturePortfolioReader:
    def __init__(self, fixture_path: str | os.PathLike[str]) -> None:
        self.fixture_path = Path(fixture_path)

    @classmethod
    def default(cls) -> "FixturePortfolioReader":
        configured = os.getenv("QUALITAGO_FIXTURE_PATH", "").strip()
        if configured:
            return cls(configured)
        return cls(Path("tests") / "fixtures" / "qualitago_portfolio_snapshot.json")

    @classmethod
    def published_snapshot(cls) -> "FixturePortfolioReader | None":
        """Liefert einen mit der Anwendung ausgelieferten Tagesstand."""
        base_path = Path(getattr(sys, "_MEIPASS", Path.cwd()))
        if not getattr(sys, "frozen", False):
            base_path = Path(__file__).resolve().parents[2]
        snapshot_path = base_path / "resources" / "qualitago_tagesstand.json"
        return cls(snapshot_path) if snapshot_path.is_file() else None

    def load(self) -> ActivePortfolioSnapshot:
        if not self.fixture_path.exists():
            raise FileNotFoundError(
                f"Qualitago-Testdatei wurde nicht gefunden: {self.fixture_path}"
            )
        with self.fixture_path.open("r", encoding="utf-8") as handle:
            return snapshot_from_dict(json.load(handle))
