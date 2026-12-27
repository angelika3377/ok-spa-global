"""Free Reputation (Vestigia) and achievement rewards of the English Esc menu.

The order of the steps follows ok-sp's menu rewards (AGPL-3.0); the page texts and
positions were read from published guide screenshots of the English client.  Nothing
here buys anything: only "Claim" and "Claim All" are clicked, once per reading.
"""
import re

import numpy as np

from src.daily_extras import DailyExtrasRunner
from src.daily_extras_reader import DailyExtrasReader
from src.daily_rewards import RewardsError
from src.daily_rewards_reader import gray

_MONEY_WORDS = ("purchase", "buy", "topup", "spend", "philosophersstone")
MAX_LEVELS = 12


def _letters(text):
    return re.sub("[^a-z]", "", text.casefold())


class MenuRewardsReader(DailyExtrasReader):
    def _line(self, image, *rect):
        words = self.words(image, *rect, .7, 2)
        return _letters("".join(s for s, _, _ in sorted(words, key=lambda w: w[1])))

    def reputation_entry(self, image):
        """The level number in the Esc menu; the word below it proves the place."""
        if self._line(image, 580, 172, 700, 197).startswith("reputatio"):
            return 640, 140
        return None

    def second_page_arrow(self, image):
        """Only on the first page of the menu, whose tiles were already confirmed."""
        return (1120, 344) if self._english_menu(gray(image)) else None

    def achievement_entry(self, image):
        found = [(x, y) for s, x, y in self.words(image, 180, 290, 1110, 430, .75, 3)
                 if _letters(s) == "achievements"]
        return found[0] if len(found) == 1 else None

    @staticmethod
    def _lit(image, x, y, reach=70):
        """A button that can be pressed is bright on both sides of its text."""
        sides = [float(np.mean(gray(image)[y - 6:y + 7, a:a + 12])) for a in (x - reach, x + reach - 12)]
        return min(sides) > 150

    def vestigia(self, image):
        """``(state, claim point, next level with a red dot)`` or ``None``."""
        if self._line(image, 60, 25, 220, 68) != "vestigia":
            return None
        label = self._line(image, 860, 600, 1190, 690)
        if label == "claim":
            rows = [(x, y) for s, x, y in self.words(image, 940, 640, 1115, 685, .75, 2)
                    if _letters(s) == "claim"]
            if len(rows) != 1 or not self._lit(image, *rows[0]):
                return None
            return "ready", rows[0], None
        if label not in ("claimed", "requiredlevelnotreached"):
            return None
        # Dots of the smaller levels, right above their number in the list.
        for y in range(436, 600, 6):
            if self.tpl.red(image, 1217, y, 8):
                return label, None, (1198, min(y + 18, 600))
        return label, None, None

    def achievements(self, image):
        """``("ready", point)``, ``("none", None)`` or ``None`` for another page."""
        if not self._line(image, 60, 5, 220, 62).startswith("achievements"):
            return None
        words = self.words(image, 0, 60, 1280, 701, .75, 1.5)
        if any(word in _letters(s) for s, x, y in words if x > 640 and y > 560 for word in _MONEY_WORDS):
            return None
        found = [(x, y) for s, x, y in words if _letters(s) == "claimall" and x > 640 and y > 480]
        if len(found) > 1:
            return None
        if found and self._lit(image, *found[0]):
            return "ready", found[0]
        return "none", None


class MenuRewardsRunner(DailyExtrasRunner):
    """Claim every reached Reputation level, then all finished achievements."""

    SECTIONS = ("reputation", "achievements")
    SECTION_LABELS = {"reputation": "Vestigia", "achievements": "Achievements"}

    def __init__(self, session, reader=None, **kwargs):
        if reader is None:
            reader = MenuRewardsReader(task=getattr(session, "task", None))
        super().__init__(session, reader=reader, **kwargs)

    def _menu_page(self):
        """Open the first page of the English Esc menu."""
        for _ in range(8):
            image = self._free_capture()
            if self.reader.is_menu(gray(image)):
                if not self.reader.second_page_arrow(image):
                    raise RewardsError("This step reads the English menu only.", code="menu")
                return
            if self.reader.scene(image) == "got":
                self._dismiss_got()
            elif self._is_world(image):
                self._open_main_menu()
            else:
                self._press("esc")
                self._wait(.6)
        raise RewardsError("The game menu was not confirmed; stopped without claiming.", code="menu")

    def _page_or_picture(self, read, reason, timeout=12):
        try:
            return self._stable(read, reason, timeout=timeout)
        except RewardsError as exc:
            if exc.code not in ("stopped", "foreground", "user_busy"):
                self._save_frame("menu-rewards-unknown")
            raise

    # ---- Reputation -------------------------------------------------
    def _reputation(self):
        self._note("Daily rewards · Reputation (Vestigia)")
        self._menu_page()
        self._click(*self._page_or_picture(self.reader.reputation_entry, "The Reputation level was not confirmed."))
        self._wait(.8)
        claimed = 0
        visited = set()
        view = self._page_or_picture(self.reader.vestigia, "The Vestigia page was not confirmed.")
        while claimed < MAX_LEVELS and len(visited) < 2 * MAX_LEVELS:
            state, claim, level = view
            if state == "ready":
                self._claim("reputation", "Reputation level", *claim)
                self._page("got", timeout=12)
                self._dismiss_got()
                view = self._page_or_picture(
                    lambda image: (v if (v := self.reader.vestigia(image)) and v[0] != "ready" else None),
                    "The claimed Reputation level did not change; not clicking again.")
                self._verified("receipt_overlay")
                claimed += 1
                visited.clear()
            elif level and level not in visited:
                visited.add(level)
                self._click(*level)
                self._wait(.9)
                view = self._page_or_picture(self.reader.vestigia, "The selected level was not confirmed.")
            else:
                break
        self._note(f"Vestigia: {claimed} level reward(s) claimed.")
        self.report.sections["reputation"] = "claimed" if claimed else "nothing_ready"
        self._ensure_home()

    # ---- Achievements -----------------------------------------------
    def _achievements(self):
        self._note("Daily rewards · Achievements (Claim All)")
        self._menu_page()
        self._click(*self._page_or_picture(self.reader.second_page_arrow, "The menu was not confirmed."))
        self._wait(.8)
        self._click(*self._page_or_picture(self.reader.achievement_entry,
                                           "Achievements was not found on the second menu page."))
        self._wait(.8)
        state, point = self._page_or_picture(self.reader.achievements, "The Achievements page was not confirmed.")
        if state == "ready":
            self._claim("achievements", "Claim All", *point)
            self._page("got", timeout=12)
            self._dismiss_got()
            self._page_or_picture(
                lambda image: True if (self.reader.achievements(image) or ("",))[0] == "none" else None,
                "Claim All did not change; not clicking again.")
            self._verified("receipt_overlay")
        self.report.sections["achievements"] = "claimed" if state == "ready" else "nothing_ready"
        self._leave_achievements()
        self._ensure_home()

    def _leave_achievements(self):
        """Esc leads back to the second menu page, which the usual way home does not know."""
        for _ in range(4):
            image = self._free_capture()
            if not (self.reader.achievements(image) or self.reader.achievement_entry(image)):
                return
            self._press("esc")
            self._wait(.8)
