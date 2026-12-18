"""Pure stamina-budget policy for focused Auto Training claims."""
from dataclasses import dataclass


class TrainingBudgetError(RuntimeError):
    pass


@dataclass(frozen=True)
class TrainingCharge:
    points: int
    runs: int
    doubled: bool = False


class TrainingBudget:
    """Plan one bill at a time; counters advance only after a matching receipt."""

    MODES = ("until_empty", "fixed")
    MULTIPLIERS = ("auto", "1x", "2x")

    def __init__(self, mode="until_empty", limit_runs=3, multiplier="auto", unit=30):
        if mode not in self.MODES or multiplier not in self.MULTIPLIERS:
            raise ValueError("Unknown training mode or multiplier")
        if isinstance(limit_runs, bool) or not isinstance(limit_runs, int) or not 1 <= limit_runs <= 99:
            raise ValueError("Training runs must be an integer from 1 to 99")
        if unit not in (30, 60):
            raise ValueError("Unsupported training unit stamina")
        self.mode = mode
        self.limit_runs = limit_runs
        self.multiplier = multiplier
        self.unit = unit
        self.confirmed_runs = 0
        self.confirmed_points = 0
        self.pending = None

    def next_charge(self, available):
        """Return the next intended charge, or None when the stop condition is met."""
        if self.pending is not None:
            raise TrainingBudgetError("A previous training charge is awaiting receipt verification")
        charge = self._plan(available)
        if charge is not None:
            self.pending = charge                 # in-memory until a matching receipt arrives
        return charge

    def observe_unit(self, unit):
        """Adopt the first verified bill's price for the legacy/current-selection mode."""
        if unit not in (30, 60):
            raise TrainingBudgetError("Unsupported training unit stamina")
        if unit == self.unit:
            return
        if self.confirmed_runs or self.confirmed_points or self.pending is not None:
            raise TrainingBudgetError("The training bill unit changed after a charge was planned")
        self.unit = unit

    def _plan(self, available):
        if isinstance(available, bool) or not isinstance(available, int) or not 0 <= available <= 240:
            raise TrainingBudgetError("Invalid stamina reading")
        remaining = None if self.mode == "until_empty" else self.limit_runs - self.confirmed_runs
        if remaining is not None and remaining <= 0:
            return None
        double_cost = self.unit * 2
        if self.multiplier == "auto":
            # A doubled claim is still one battle and one completed run.  Use
            # it whenever the current balance can pay the doubled bill; an
            # unaffordable doubled bill falls back to a single one.
            doubled = available >= double_cost
            points = double_cost if doubled else self.unit
        elif self.multiplier == "2x":
            # Explicit 2x never falls back to a single bill.
            doubled = True
            points = double_cost
        else:
            doubled = False
            points = self.unit
        if available < points:
            return None
        return TrainingCharge(points, 1, doubled)

    def can_afford_next(self, available):
        """Whether another bill is allowed and payable at this balance."""
        if self.pending is not None:
            raise TrainingBudgetError("A previous training charge is awaiting receipt verification")
        return self._plan(available) is not None

    def settle(self, receipt):
        """Accept only the exact planned stamina cost and number of runs."""
        if self.pending is None:
            raise TrainingBudgetError("No training charge is awaiting verification")
        if ((receipt.points, receipt.runs, receipt.doubled)
                != (self.pending.points, self.pending.runs, self.pending.doubled)):
            raise TrainingBudgetError("Training receipt does not match the planned charge")
        self.confirmed_runs += receipt.runs
        self.confirmed_points += receipt.points
        self.pending = None

    def abandon_unconfirmed(self):
        """Keep the pending plan failed; a caller must not book or retry it."""
        self.pending = None

    def finished(self, available_after):
        if self.mode == "fixed":
            return self.confirmed_runs >= self.limit_runs
        # Explicit 2x never falls back to a single bill.  In Auto mode the
        # minimum bill is one run, so a leftover 30 still gets claimed.
        minimum = self.unit * (2 if self.multiplier == "2x" else 1)
        return available_after < minimum
