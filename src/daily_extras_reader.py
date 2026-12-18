"""Conservative OCR readings for optional daily sign-in and mail pages.

Unlike the reward-page reader in :mod:`src.daily_rewards_reader`, this module
does not depend on upstream-private layout templates.  It reads visible
Simplified Chinese labels from one already-normalized 1280x720 frame and only
offers a click target when the page and its single actionable control are
unambiguous.  The runner still captures fresh frames and requires agreement
before sending any input.
"""
import re
from dataclasses import dataclass

from src.daily_rewards_reader import HEIGHT, RewardsReader, WIDTH, gray

SIGNIN_TITLE = "开幕签到"
SIGNIN_EVENT_TAB = "十四日推演"
SIGNIN_STATES = ("待领取", "已领取", "待签到")
SIGNIN_ACTIONS = ("领取", "立即领取")
MAIL_TITLE = "邮件"
MAIL_ACTIONS = ("领取全部", "一键领取")
MAIL_DONE = ("已领取", "已领取全部")

# English City Events pages: title word, its area and the footer of each day card.
ENGLISH_SIGNIN = {
    "opening": ("openingsignin", (1000, 105, 1260, 150),
                ((340, 612, 1260, 650),),
                tuple((411 + round(129.5 * i), 630) for i in range(7))),
    "fortnight": ("fortnightofdeduction", (940, 140, 1230, 182),
                  ((655, 370, 1180, 400), (655, 551, 1180, 582)),
                  ((718, 385), (851, 385), (1050, 385),
                   (718, 566), (850, 566), (982, 566), (1114, 566))),
}
ENGLISH_ENVELOPE = (943, 218)


def _letters(text):
    return re.sub("[^a-z]", "", text.casefold())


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

    #: Which English City Events page ``signin`` and ``signin_tab`` look for.
    signin_page = "opening"

    def english_events(self, image):
        """True on the English City Events hub, whichever event is selected."""
        words = self.words(image, 60, 25, 220, 62, .76, 2)
        return _letters("".join(s for s, _, _ in sorted(words, key=lambda w: w[1]))) == "cityevents"

    def _english_signin(self, image):
        title, area, bands, cards = ENGLISH_SIGNIN[self.signin_page]
        shown = self.words(image, *area, .7, 2)
        if title not in _letters("".join(s for s, _, _ in sorted(shown, key=lambda w: w[1]))):
            return None
        words = [word for band in bands for word in self.words(image, *band, .7, 2)]
        states = []
        for x, y in cards:
            label = "".join(s for s, cx, cy in sorted(words, key=lambda w: w[1])
                            if abs(cx - x) <= 55 and abs(cy - y) <= 12)
            states.append((_letters(label), x))
        names = [name for name, _ in states]
        ready = [i for i, name in enumerate(names) if name not in ("claimed", "signin")]
        key = tuple(states)
        if not ready:
            # "Sign In" is the label of days that have not come yet.
            return SignInSnapshot("waiting" if "signin" in names else "done", states=key)
        day = ready[0]
        # Exactly one claimable card, with only claimed days before it.
        if (len(ready) != 1 or not names[day].startswith("claim")
                or any(name != "claimed" for name in names[:day])):
            return SignInSnapshot("unknown", states=key)
        return SignInSnapshot("ready", point=cards[day], ready_x=cards[day][0], states=key)

    def _english_mail(self, image):
        """Claim All counts only while it is lit and a mail shows its red dot."""
        dots = any(self.tpl.red(image, 365, y, 9) for y in range(80, 600, 9))
        label = self.words(image, 180, 640, 330, 670, .76, 2)
        if "".join(_letters(s) for s, _, _ in label) != "claimall":
            return MailSnapshot("idle")
        lit = float(gray(image)[640:670, 195:310].mean()) > 120
        if dots and lit:
            return MailSnapshot("ready", point=(253, 655), label="Claim All")
        return MailSnapshot("idle")

    def full_rows(self, image):
        return self.words(image, 0, 0, WIDTH, HEIGHT, .76, 1.0)

    def signin(self, image):
        """Return a sign-in snapshot, or ``None`` when this is not that page.

        Seven ordered card states are required.  Exactly one ``待领取`` card
        must have one matching claim button in its own column; otherwise the
        snapshot is ``unknown`` and the runner sends no input.
        """
        if self.english_events(image):
            return self._english_signin(image)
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
        if any(_letters(text) == "mail" and 60 <= x <= 110 and 30 <= y <= 56
               for text, x, y in rows) and any(
                   _letters(text) == "deleteread" and y > 630 for text, x, y in rows):
            return self._english_mail(image)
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
        if self._english_menu(gray(image)):
            if kind == "mail":
                # The envelope has no label; the tiles read above fix its place.
                x, y = ENGLISH_ENVELOPE
                icon = gray(image)[y - 12:y + 12, x - 15:x + 15]
                return (x, y) if int((icon > 140).sum()) >= 60 else None
            found = [(x, y) for text, x, y in rows
                     if _letters(text) == "cityevents" and 260 <= x <= 335 and 305 <= y <= 338]
            return found[0] if len(found) == 1 else None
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
        if self.english_events(image):
            title = ENGLISH_SIGNIN[self.signin_page][0]
            found = [(x, y) for text, x, y in self.words(image, 40, 90, 215, 660, .7, 2)
                     if title in _letters(text)]
            return found[0] if len(found) == 1 else None
        rows = self.full_rows(image)
        if not any(text == SIGNIN_EVENT_TAB for text, _, _ in rows):
            return None
        candidates = [
            (x, y) for text, x, y in rows
            if text == SIGNIN_TITLE and 20 <= x <= 400 and 120 <= y <= 370
        ]
        return candidates[0] if len(candidates) == 1 else None
