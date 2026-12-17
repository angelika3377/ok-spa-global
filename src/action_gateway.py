"""One gateway for claim clicks that must be armed before input and verified after.

The gateway wraps an :class:`ActionJournal` and a read-only runtime check (see
``src.input_guard``).  Each claim follows the same lifecycle:

1. ``arm(section, label)`` refuses to proceed when a previous claim is pending
   or the runtime check denies input, then durably records the intent;
2. the caller sends exactly one click;
3. ``confirm(evidence)`` opens the gate only when the screen shows the expected
   settlement/receipt; ``uncertain(note)`` keeps the gate closed for the run.

Any failure raises :class:`ActionDenied`; the caller turns it into a task error
and stops.  Nothing in this module sends input.
"""
from src.input_guard import GuardDecision


class ActionDenied(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


class ActionGateway:
    def __init__(self, journal, runtime_check=None):
        self.journal = journal
        self.runtime_check = runtime_check or (lambda: GuardDecision.allow())
        self.active = None

    def pending(self):
        return self.journal.pending()

    def authorize(self):
        """Run the runtime safety check; raise ActionDenied when it refuses."""
        decision = self.runtime_check()
        if not decision.ok:
            raise ActionDenied(decision.code or "input_guard",
                               decision.detail or "The input guard refused input.")
        return decision

    def arm(self, section, label="", **detail):
        """Close the gate before the click; raises ActionDenied on any failure."""
        self.active = None  # a refused arm must never confirm an earlier claim
        self.authorize()
        if self.journal.pending():
            raise ActionDenied(
                "guard", "A previous reward claim has not been verified; no input was sent. "
                f"Check the game, then delete {self.journal.path} to unlock.")
        try:
            self.journal.arm(section, None, label=label, **detail)
        except (OSError, RuntimeError) as error:
            raise ActionDenied(
                "guard_failed", f"Could not store the claim guard ({type(error).__name__}); "
                "nothing was submitted.")
        self.active = {"section": section, "label": label}

    def confirm(self, evidence, note=""):
        """Open the gate only after the expected screen evidence was observed."""
        if not self.active:
            return False
        pending = self.journal.pending() or {}
        section = self.active["section"]
        label = self.active.get("label", "")
        try:
            self.journal.confirm(section, before=pending.get("before"),
                                 after={"evidence": evidence, "label": label},
                                 note=note or evidence, label=label)
        except OSError as error:
            return f"Claim verified, but the guard file could not be updated ({type(error).__name__}); delete {self.journal.path} after checking."
        self.active = None
        return True

    def uncertain(self, note=""):
        """Outcome could not be proven: keep the gate closed and record why."""
        try:
            self.journal.annotate(note)
        except OSError:
            pass
        self.active = None
