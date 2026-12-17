"""Conservative OCR readings for optional daily sign-in and mail pages.

Unlike the reward-page reader in :mod:`src.daily_rewards_reader`, this module
does not depend on upstream-private layout templates.  It reads visible
Simplified Chinese labels from one already-normalized 1280x720 frame and only
offers a click target when the page and its single actionable control are
unambiguous.  The runner still captures fresh frames and requires agreement
before sending any input.
"""
from dataclasses import dataclass

from src.daily_rewards_reader import HEIGHT, RewardsReader, WIDTH, gray

SIGNIN_TITLE = "开幕签到"
SIGNIN_EVENT_TAB = "十四日推演"
SIGNIN_STATES = ("待领取", "已领取", "待签到")
SIGNIN_ACTIONS = ("领取", "立即领取")
MAIL_TITLE = "邮件"
MAIL_ACTIONS = ("领取全部", "一键领取")
MAIL_DONE = ("已领取", "已领取全部")
@dataclass(frozen=True)
class SignInSnapshot:
    """A stable-looking sign-in page reading; ``unknown`` never authorizes input."""

    kind: str
    point: tuple[int, int] | None = None
    ready_x: int | None = None
    states: tuple[tuple[str, int], ...] = ()


@dataclass(frozen=True)
class MailSnapshot:
    """Mailbox state.  ``ready`` is the only value that offers a click target."""

    kind: str
    point: tuple[int, int] | None = None
    label: str = ""


class DailyExtrasReader(RewardsReader):
    """OCR-only extra page reader, sharing frame/receipt helpers with rewards."""

    def full_rows(self, image):
        return self.words(image, 0, 0, WIDTH, HEIGHT, .76, 1.0)

    def signin(self, image):
        """Return a sign-in snapshot, or ``None`` when this is not that page.

        Seven ordered card states are required.  Exactly one ``待领取`` card
        must have one matching claim button in its own column; otherwise the
        snapshot is ``unknown`` and the runner sends no input.
        """
        rows = self.full_rows(image)
        if not any(text == SIGNIN_TITLE for text, _, _ in rows):
            return None
        states = [
            (text, x, y) for text, x, y in rows
            if text in SIGNIN_STATES and 250 <= x <= 1250 and 320 <= y <= 690
        ]
        ordered = sorted(states, key=lambda item: item[1])
        states_key = tuple((text, x) for text, x, _ in ordered)
        if len(ordered) != 7:
            return SignInSnapshot("unknown", states=states_key)
        if any(b[1] - a[1] < 35 for a, b in zip(ordered, ordered[1:])):
            return SignInSnapshot("unknown", states=states_key)
        ready = [item for item in ordered if item[0] == "待领取"]
        if not ready:
            kind = "waiting" if any(text == "待签到" for text, _, _ in ordered) else "done"
            return SignInSnapshot(kind, states=states_key)
        if len(ready) != 1:
            return SignInSnapshot("unknown", states=states_key)
        _, ready_x, ready_y = ready[0]
        actions = [
            (x, y) for text, x, y in rows
            if text in SIGNIN_ACTIONS and abs(x - ready_x) <= 65
            and abs(y - ready_y) <= 170
        ]
        if len(actions) != 1:
            return SignInSnapshot("unknown", ready_x=ready_x, states=states_key)
        return SignInSnapshot("ready", point=actions[0], ready_x=ready_x, states=states_key)

    def mail(self, image):
        """Return a mailbox snapshot, or ``None`` when this is not the mailbox."""
        rows = self.full_rows(image)
        title = [(x, y) for text, x, y in rows if text == MAIL_TITLE and 20 <= y <= 170]
        if not title:
            return None
        actions = [(text, x, y) for text, x, y in rows if text in MAIL_ACTIONS]
        if len(actions) > 1:
            return MailSnapshot("unknown")
        if len(actions) == 1:
            label, x, y = actions[0]
            return MailSnapshot("ready", point=(x, y), label=label)
        if any(text in MAIL_DONE for text, _, _ in rows):
            return MailSnapshot("done")
        return MailSnapshot("idle")

    def menu_entry(self, image, kind):
        """Locate an unambiguous monthly-events or mailbox entry in the Esc menu."""
        if kind not in ("signin", "mail") or not self.is_menu(gray(image)):
            return None
        rows = self.full_rows(image)
        if kind == "signin":
            labels = ("活动", "活动中心")
            candidates = [
                (x, y) for text, x, y in rows
                if text in labels and 90 <= x <= 470 and 310 <= y <= 510
            ]
        else:
            labels = ("邮件", "邮箱")
            candidates = [
                (x, y) for text, x, y in rows
                if text in labels and 560 <= x <= 1190 and 210 <= y <= 450
            ]
        return candidates[0] if len(candidates) == 1 else None

    def signin_tab(self, image):
        """Locate the 开幕签到 tab on the events hub, never from a random HUD word."""
        rows = self.full_rows(image)
        if not any(text == SIGNIN_EVENT_TAB for text, _, _ in rows):
            return None
        candidates = [
            (x, y) for text, x, y in rows
            if text == SIGNIN_TITLE and 20 <= x <= 400 and 120 <= y <= 370
        ]
        return candidates[0] if len(candidates) == 1 else None
