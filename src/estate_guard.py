"""Durable gate for a City Estate income click whose receipt is not yet verified.

The pending record is written before the click and removed only after the
screen proves the exact income receipt. Any crash, timeout, ambiguous text or
unexpected balance leaves the gate closed across runs. Clearing is deliberately
a manual file operation, not a task config switch.
"""
from pathlib import Path

from src.action_journal import ActionJournal

DEFAULT_PATH = Path("configs/estate-guard.json")


class EstateGuard(ActionJournal):
    def __init__(self, path=None):
        super().__init__(Path(path) if path is not None else DEFAULT_PATH)

    def arm(self, before):
        """Close the gate before a click; raises if the state cannot be stored."""
        data = self.load()
        if data.get("pending"):
            raise RuntimeError("A pending estate submission already exists.")
        super().arm("ordinary_income", before)

    def confirm(self, before, after, note):
        """Open the gate and keep a compact last-verified record."""
        super().confirm("ordinary_income", before, after, note)
