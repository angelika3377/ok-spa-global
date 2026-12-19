"""Expected card-game exits shared by the runner and its controllers."""
from __future__ import annotations


class CardGameExit(Exception):
    """Expected abort with a message suitable for showing to the user."""


class _Stop(CardGameExit):
    """A terminal campaign safety stop; the retry loop must not swallow it."""
