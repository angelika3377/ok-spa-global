"""Pure state and verification rules for the City Estate ordinary-income flow.

The controller never holds a mouse or a keyboard. It reads immutable snapshots
and returns one small action at a time; the task is responsible for confirming
that fresh frame and performing that action.
"""
from dataclasses import dataclass, field

HOME = "HOME"
MENU = "MENU"
CITY = "CITY"
ESTATE = "ESTATE"
REPORT = "ASSIST_REPORT"
UNKNOWN = "UNKNOWN"

ESC = "Esc"
INCOME = "当前可领取"
ASSIST = "协助完成，可领取奖励"  # English client: "Assistance complete. You may claim rewards."
ONE_KEY = "一键协助"  # English client: "Quick Assist"

ASSIST_CLICK_ATTEMPTS = 3
ASSIST_RETRY_DELAY = 1.5

EMPTY = (None, None)


def pair(values):
    return " / ".join("?" if value is None else f"{value:,}" for value in values)


def clock(seconds):
    return f"{seconds // 60:02d}:{seconds % 60:02d}"


def delta(before, after):
    """Per-column balance change, or EMPTY when either reading is incomplete."""
    if None in before.balance + after.balance:
        return EMPTY
    return tuple(b - a for a, b in zip(before.balance, after.balance))


@dataclass(frozen=True)
class EstateView:
    """One page snapshot. Missing values stay None and are never guessed."""

    page: str = UNKNOWN
    amount: tuple = EMPTY
    rate: tuple = EMPTY
    balance: tuple = EMPTY
    available: bool = False
    cooldown: int | None = None
    conflict: bool = False

    @property
    def ready(self):
        return (self.available and self.cooldown is None and not self.conflict
                and None not in self.amount + self.rate
                and any(self.amount) and any(self.rate))

    def describe(self):
        return (f"ordinary income {pair(self.amount)}"
                f" ({pair(self.rate)}/min), balance {pair(self.balance)}")


@dataclass(frozen=True)
class EstateReading:
    """A page snapshot plus click points proven unique on that same frame."""

    view: EstateView
    buttons: dict = field(default_factory=dict)
    reason: str = ""


@dataclass(frozen=True)
class EstateAction:
    """An action whose target must be revalidated on a fresh frame before input."""

    kind: str  # "key" or "click"
    target: str
    point: tuple | None = None
    source: str = UNKNOWN

    @property
    def recovery(self):
        """A blind back key sent while no page could be recognized at the start."""
        return self.kind == "key" and self.source == UNKNOWN


class EstateSession:
    """Only accept two compatible frames (with a sane cooldown) as a stable view.

    Ordinary income keeps accruing and the wallet can tick while we look at it,
    so ``amount`` and ``balance`` values are deliberately not part of the
    stability key.  Their completeness, the rate and the claim state are:
    a transient OCR miss or a changed saving plan still invalidates the frame.
    """

    def __init__(self):
        self.last = None
        self.last_time = None

    def reset(self):
        self.last = None
        self.last_time = None

    @staticmethod
    def _identity(view):
        return (view.page, view.rate,
                tuple(value is not None for value in view.amount),
                any(value is not None and value > 0 for value in view.amount),
                tuple(value is not None for value in view.balance),
                view.available, view.cooldown is None, view.conflict)

    def feed(self, view, now):
        prev = self.last
        elapsed = now - self.last_time if self.last_time is not None else 0.0
        self.last = view
        self.last_time = now
        if view.page == UNKNOWN or prev is None or prev.page != view.page:
            return False
        if self._identity(prev) != self._identity(view):
            return False
        if prev.cooldown is not None and view.cooldown is not None:
            change = prev.cooldown - view.cooldown
            if change < 0 or change > elapsed + 1.5:
                return False
        return True


class EstateRun:
    """Single-pass ordinary-income controller.

    There is no retry: after the income click the only accepted results are an
    exact receipt or an explicit stop. Every action invalidates the stability
    session so only frames captured after that action can drive the next step.

    A finished assistance is collected on the way out of the estate page: open
    its report, press Quick Assist and wait until the prompt is gone. Both
    clicks are free, so a lost one is repeated a few times, but only while the
    page it was made on still shows the same target.
    """

    def __init__(self, now, *, navigate_timeout=30.0, step_timeout=10.0,
                 loading_timeout=60.0, read_only=False, accept_one_extra=False,
                 recover_after=3.0):
        self.session = EstateSession()
        self.navigate_timeout = float(navigate_timeout)
        self.step_timeout = float(step_timeout)
        self.loading_timeout = float(loading_timeout)
        self.recover_after = float(recover_after)
        self.read_only = read_only
        self.accept_one_extra = accept_one_extra
        self.expected = HOME
        self.deadline = float(now) + self.navigate_timeout
        self.loading_deadline = float(now) + self.loading_timeout
        self._last_tick = None
        self._unreadable_since = None
        self.returning = False
        self.finished = False
        self.home = False
        self.pending = None
        self.before = None
        self.after = None
        self.confirmed = False
        self.outcome = None
        self.notes = []
        self.menu_retry = None
        self.income_rechecks = 0
        self.claimed_at = None
        self._receipt_window = None
        self.assist_ready = None
        self.assist_pending = None
        self.assist_done = False
        self.assist_attempts = 0
        self.assist_retry_at = 0.0
        self.assist_escaped = False

    def _send(self, action):
        self.session.reset()
        return action

    def resample_before_click(self, now):
        """Discard an unsent proposal and require a new stable pair of frames."""
        if (self.expected != ESTATE or self.pending != INCOME or self.before is None
                or self.income_rechecks >= 2 or self.returning or self.finished):
            return False
        self.income_rechecks += 1
        self.pending = self.before = None
        self.session.reset()
        self.deadline = now + self.step_timeout
        self.notes.append("Income reading changed before input. Checking again without clicking.")
        return True

    def accept_fresh_claim(self, view):
        """Revalidate a claim on a brand-new frame and adopt it as the preview.

        The amount may have ticked up and the wallet may have changed since the
        stable reading.  The claim must still be ready with the same rate and a
        complete balance; the fresh snapshot is what the receipt uses.
        """
        old = self.before
        if (old is None or old.page != ESTATE or view.page != ESTATE
                or not old.ready or not view.ready or view.rate != old.rate
                or None in view.balance):
            return False
        self.before = view
        if view != old:
            self.notes.append("Preview refreshed immediately before the claim: "
                              f"{old.describe()} -> {view.describe()}.")
        return True

    def _leave(self, now):
        if (self.assist_ready is not None and not self.read_only and not self.assist_done
                and self.outcome != "unconfirmed"):
            self.notes.append("Assistance is complete; opening its report.")
            return self._assist_click(ASSIST, self.assist_ready, now)
        self.returning = True
        self.expected = CITY
        self.deadline = float(now) + self.step_timeout
        return self._send(EstateAction("key", ESC, source=ESTATE))

    def _assist_click(self, label, point, now):
        if self.assist_pending != label:
            self.assist_pending = label
            self.assist_attempts = 0
        self.assist_attempts += 1
        self.assist_retry_at = float(now) + ASSIST_RETRY_DELAY
        self.expected = REPORT if label == ASSIST else ESTATE
        self.deadline = float(now) + self.step_timeout
        return self._send(EstateAction("click", label, point,
                                       ESTATE if label == ASSIST else REPORT))

    def _assist_tick(self, reading, stable, now):
        """Drive the assistance report; its problems never touch the income claim."""
        page, label = reading.view.page, self.assist_pending
        self.loading_deadline = float(now) + self.loading_timeout
        source = ESTATE if label == ASSIST else REPORT
        if stable and page == self.expected:
            if label == ASSIST:
                point = reading.buttons.get(ONE_KEY)
                if point is not None:
                    return self._assist_click(ONE_KEY, point, now)
            elif reading.buttons.get(ASSIST) is None:
                self.assist_pending = None
                self.assist_done = True
                self.notes.append("Assistance rewards collected and Quick Assist pressed.")
                return self._leave(now)
        elif stable and page == source and now >= self.assist_retry_at:
            point = reading.buttons.get(label)
            if point is not None:
                if self.assist_attempts >= ASSIST_CLICK_ATTEMPTS:
                    return self._abandon_assist(page, now)
                return self._assist_click(label, point, now)
        # Give a page that has only just appeared time for its second frame.
        grace = 2.0 if page == self.expected and not stable else 0.0
        if now < self.deadline + grace:
            return None
        if label == ONE_KEY and page == UNKNOWN and not self.assist_escaped:
            # Probably a reward popup: close it once and look at the estate page again.
            self.assist_escaped = True
            self.deadline = float(now) + self.step_timeout
            return self._send(EstateAction("key", ESC, source=UNKNOWN))
        return self._abandon_assist(page, now)

    def _abandon_assist(self, page, now):
        """Report the assistance as unconfirmed and go back to the main screen."""
        self.assist_done = True
        self.outcome = "assist_unconfirmed"
        self.notes.append("Assistance rewards were not confirmed "
                          f"({'report not opened' if self.assist_pending == ASSIST else 'Quick Assist'}"
                          f"; page {page}). Check them in the game.")
        self.assist_pending = None
        self.returning = True
        if page == ESTATE:
            return self._leave(now)
        self.deadline = float(now) + self.step_timeout
        if page in (CITY, MENU, HOME):
            self.expected = page
            return None
        if page == UNKNOWN and self.assist_escaped:
            self.finished = True
            return None
        self.assist_escaped = True
        self.expected = ESTATE
        return self._send(EstateAction("key", ESC, source=page))

    def _finish(self, outcome, note=None):
        self.finished = True
        self.outcome = outcome
        if note:
            self.notes.append(note)
        return None

    def _finish_leave(self, outcome, note, now):
        self.outcome = outcome
        if note:
            self.notes.append(note)
        return self._leave(now)

    def abort(self, outcome="aborted", note=None):
        """Task-side pre-input check failed; no input was sent."""
        self.pending = None
        return self._finish(outcome, note)

    def _click_or_stop(self, reading, label, expected, now):
        point = reading.buttons.get(label)
        if point is None:
            return self._finish("no_button", f"'{label}' was not a unique target on the "
                                 f"{reading.view.page} page; no click was sent.")
        self.expected = expected
        if reading.view.page == MENU and expected == CITY:
            self.menu_retry = (label, point, float(now))
        self.deadline = float(now) + self.step_timeout
        return self._send(EstateAction("click", label, point, reading.view.page))

    def _failure_view(self, view, now):
        if view.conflict:
            return self._finish("state_conflict",
                                "The estate page showed conflicting claim labels; no click was sent.")
        if view.cooldown is not None:
            if self.read_only:
                return self._finish_leave(
                    "read_only", "Read-only preview: ordinary income is on cooldown "
                    f"{clock(view.cooldown)}; {view.describe()}.", now)
            outcome = "skipped"
            note = f"Ordinary income is on cooldown {clock(view.cooldown)}; skipped without claiming."
        elif not view.ready:
            outcome = "not_ready"
            note = "Ordinary income is not ready or its income/rate reading is incomplete; no claim."
        elif None in view.balance:
            outcome = "incomplete"
            note = "The pre-claim balance was incomplete; no claim."
        else:
            return None
        return self._finish_leave(outcome, note + " " + view.describe() + ".", now)

    def tick(self, reading, now):
        """Consume one fresh reading and return at most one action to perform."""
        if self.finished:
            return None
        view = reading.view
        prev = self.session.last
        stable = self.session.feed(view, now)
        elapsed = 0.0 if self._last_tick is None else max(0.0, float(now) - self._last_tick)
        self._last_tick = float(now)

        # Freeze the possible accrual interval at the first cooldown frame.
        # Waiting for additional OCR samples must never widen the allowance.
        if (self.pending == INCOME and view.page == ESTATE and view.cooldown is not None
                and self._receipt_window is None):
            self._receipt_window = min(10., max(0., float(now) - self.claimed_at))
        self.assist_ready = reading.buttons.get(ASSIST)
        if self.assist_pending:
            return self._assist_tick(reading, stable, now)

        # Leaving the assistance report may close more than one page.
        if stable and self.returning and self.expected == ESTATE and view.page in (CITY, MENU, HOME):
            self.expected = view.page

        # A run may start while the main menu is already open.
        if stable and self.expected == HOME and not self.returning and view.page == MENU:
            self.expected = MENU

        if view.page != self.expected:
            # Loading screens, cutscenes and page transitions are not a stuck
            # step: they pause the step clock and are bounded by the separate
            # loading budget, which restarts whenever the expected page is read.
            self.deadline += elapsed
            if (stable and self.menu_retry and self.expected == CITY and view.page == MENU
                    and not self.returning and not self.pending
                    and now - self.menu_retry[2] >= self.step_timeout * 0.4):
                label, point, _ = self.menu_retry
                if reading.buttons.get(label) == point:
                    self.menu_retry = None
                    self.deadline = now + self.step_timeout
                    self.notes.append("Menu still visible. Retrying City Affairs once.")
                    return self._send(EstateAction("click", label, point, MENU))
            if now >= self.loading_deadline:
                return self._finish_loading()
            return self._recover(reading, now)

        self.loading_deadline = float(now) + self.loading_timeout
        self._unreadable_since = None

        if now >= self.deadline:
            if self.pending:
                return self._leave_unconfirmed(
                    "Receipt not confirmed before the timeout. Stopped; no retry was made.", view, now)
            if self.returning:
                text = ("Ordinary-income receipt was verified, but returning to the main screen "
                        "was not confirmed." if self.confirmed
                        else "Could not confirm return to the main screen.")
                self.finished = True
                self.notes.append(text)
                return None
            return self._finish("timeout", f"Timed out before confirming the {self.expected} page; stopped.")

        if not stable:
            return None

        if self.returning:
            if view.page == HOME:
                self.home = True
                self.finished = True
                if self.outcome is None:
                    self.outcome = "returned"
                return None
            if view.page == ESTATE:
                return self._leave(now)
            if view.page == CITY:
                self.expected = MENU
                self.deadline = float(now) + self.step_timeout
                return self._send(EstateAction("key", ESC, source=CITY))
            if view.page == MENU:
                self.expected = HOME
                self.deadline = float(now) + self.step_timeout
                return self._send(EstateAction("key", ESC, source=MENU))
            return None

        if view.page == HOME:
            self.expected = MENU
            self.deadline = float(now) + self.step_timeout
            return self._send(EstateAction("key", ESC, source=HOME))
        if view.page == MENU:
            return self._click_or_stop(reading, "城中动向", CITY, now)
        if view.page == CITY:
            return self._click_or_stop(reading, "地产", ESTATE, now)

        if self.pending == INCOME:
            return self._verify(reading, prev, now)

        if reading.reason == "claim_labels_unreadable":
            return self._finish_leave("skipped", "City Property confirmed, but the income label "
                                      "was unreadable. Skipped without claiming.", now)

        failure = self._failure_view(view, now)
        if failure is not None:
            return failure
        if self.finished:
            return None
        if self.read_only:
            return self._finish_leave(
                "read_only", "Read-only preview: ordinary income is claimable; "
                f"{view.describe()}. Nothing was submitted.", now)

        point = reading.buttons.get(INCOME)
        if point is None:
            return self._finish("no_button", "'当前可领取' was not a unique target inside its button "
                                "region; no click was sent.")
        self.before = view
        self.pending = INCOME
        self.claimed_at = float(now)
        self._receipt_window = None
        self.expected = ESTATE
        self.deadline = float(now) + self.step_timeout
        return self._send(EstateAction("click", INCOME, point, ESTATE))

    def _leave_unconfirmed(self, note, view, now):
        """Give up on the receipt, but back out so that the next step can start.

        Only the back key is sent from here on; the claim is never clicked again.
        """
        self.pending = None
        self.notes.append(f"Before the claim: {self.before.describe()}. Last reading: {view.describe()}.")
        return self._finish_leave("unconfirmed", note, now)

    def _cleared(self, view, now):
        """The counters restarted: at most what the rates produce since the click."""
        seconds = max(0.0, float(now) - self.claimed_at)
        return all(
            value is not None and (value == 0 or (rate or 0) > 0 and value <= rate * seconds / 60 + 1)
            for value, rate in zip(view.amount, view.rate))

    def _finish_loading(self):
        """Stop after the loading/transition budget ran out without the expected page."""
        self.notes.append(f"No readable {self.expected} page for {self.loading_timeout:g}s "
                          "while waiting for loading or a page transition.")
        if self.pending:
            return self._finish("unconfirmed",
                                "Receipt not confirmed before the timeout. Stopped; no retry was made.")
        if self.returning:
            text = ("Ordinary-income receipt was verified, but returning to the main screen "
                    "was not confirmed." if self.confirmed
                    else "Could not confirm return to the main screen.")
            self.finished = True
            self.notes.append(text)
            return None
        return self._finish("timeout", f"Timed out before confirming the {self.expected} page; stopped.")

    def _recover(self, reading, now):
        """Back out of a screen that never becomes readable, at the start only.

        The game may be left on an unknown popup or page when the task starts.
        A blind Esc is sent after ``recover_after`` seconds without a readable
        expected page; it repeats until the screen becomes recognizable or the
        loading budget runs out.
        """
        if self.returning or self.expected != HOME:
            self._unreadable_since = None
            return None
        if self._unreadable_since is None:
            self._unreadable_since = float(now)
            return None
        if now - self._unreadable_since < self.recover_after:
            return None
        self._unreadable_since = float(now)
        return self._send(EstateAction("key", ESC, source=UNKNOWN))

    def _verify(self, reading, prev, now):
        view = reading.view
        old = self.before
        change = delta(old, view)
        cd = view.cooldown
        cleared = self._cleared(view, now)
        exact = (cleared and not view.available and not view.conflict
                 and cd is not None and cd > 0 and view.rate == old.rate
                 and change == old.amount)
        if exact:
            self.notes.append(
                f"Ordinary income {pair(old.amount)} cleared; balance {pair(old.balance)} -> "
                f"{pair(view.balance)}, matching the preview; cooldown {clock(cd)}.")
            self.pending = None
            self.after = view
            self.confirmed = True
            self.outcome = "verified"
            return self._leave(now)

        # Slow foreground OCR can span multiple production ticks. Require a
        # matching second currency, two equal wallet readings and a running timer.
        if (cleared and not view.available and not view.conflict and cd and cd > 0
                and prev is not None and prev.cooldown is not None and cd < prev.cooldown
                and prev.balance == view.balance and view.rate == old.rate
                and None not in change and all(v > 0 for v in old.amount)):
            extra = tuple(d - a for d, a in zip(change, old.amount))
            if (extra.count(0) == 1 and max(extra) > 1 and self._receipt_window
                    and all(0 <= n <= rate * self._receipt_window / 60 + 1
                        for n, rate in zip(extra, view.rate))):
                self.notes.append(f"Income verified with production during OCR: {pair(change)} "
                                  f"vs {pair(old.amount)} at {pair(view.rate)}/min; cooldown {clock(cd)}.")
                self.pending = None
                self.after = view
                self.confirmed = True
                self.outcome = "verified"
                return self._leave(now)

        one_extra = (all(value and value > 0 for value in old.amount)
                     and None not in change
                     and cleared and not view.available and not view.conflict
                     and view.rate == old.rate
                     and cd is not None and cd > 0
                     and prev is not None and prev.cooldown is not None and cd < prev.cooldown
                     and sum(change) == sum(old.amount) + 1
                     and all(d == a or (d == a + 1 and r > 0)
                             for d, a, r in zip(change, old.amount, old.rate)))
        if one_extra and self.accept_one_extra:
            self.notes.append(
                f"Ordinary income {pair(old.amount)} cleared; balance {pair(old.balance)} -> "
                f"{pair(view.balance)} (change {pair(change)}): one column is +1, accepted by config; "
                f"cooldown {clock(cd)}.")
            self.pending = None
            self.after = view
            self.confirmed = True
            self.outcome = "verified"
            return self._leave(now)
        if one_extra:
            return self._leave_unconfirmed(
                f"Receipt differs from the preview by one extra in one column ({pair(change)}). "
                "It was not accepted as verified; stopped and no retry was made.", view, now)
        return None

    def report(self, scope="foreground game window"):
        lines = ["City Estate · " + scope, *self.notes]
        if self.home:
            lines.append("Returned to the main screen.")
        elif self.confirmed:
            lines.append("Receipt verified; main screen return was not confirmed.")
        else:
            lines.append("Main screen return was not confirmed.")
        return "\n".join(lines)

    @property
    def succeeded(self):
        return self.outcome in ("verified", "read_only", "skipped", "not_ready")
