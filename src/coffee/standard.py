"""Standard Service stages of the English client: choose a stage, play it, claim its reward once."""
import difflib
import re

import cv2

from src.coffee import vision
from src.coffee.engine import CoffeeEngine
from src.coffee.peak import BAR_BOT, FT_BOX, TAMP_BOX, Peak, fill_top, letters, seen

STAGES = ("Beginner's Guide", "Small, Medium, or Large?", "A Marriage of Coffee and Milk", "Sweetness in the Bitter",
          "Bold Experimentation", "A Mild Challenge", "Theory & Practice")
# 2560x1440 pixels
STANDARD_TAB = (237, 167)
LIST_BOX = (90, 270, 620, 1250)
TITLE_BOX = (740, 290, 1500, 390)     # "Sweetness in the Bitter" and its Free Time cost
RESULT_BOX = (500, 1040, 2100, 1420)  # the buttons under a result
MAX_RETRIES = 2


def card(stage):
    return 307, round((248 + 106.67*stage)/.75)


def stage_index(text):
    """The stage whose name this is, or None."""
    names = [letters(n) for n in STAGES]
    found = difflib.get_close_matches(letters(text), names, n=1, cutoff=.85)
    return names.index(found[0]) if found else None


def read_stage_title(words):
    """(stage, Free Time cost) of the opened stage; None where unread."""
    stages = [i for i in (stage_index(t) for t, _, _ in words) if i is not None]
    costs = [int(t) for t in ("".join(t.split()) for t, _, _ in words) if re.fullmatch(r"\d{1,2}", t)]
    return stages[0] if len(stages) == 1 else None, costs[0] if len(costs) == 1 else None


def read_result(words):
    """Buttons and cost under a result: {'claim'|'again'|'exit'|'continue': point, 'cost': number}."""
    out, costs = {}, []
    for text, x, y in words:
        name, point = letters(text), (round(x), round(y))
        number = re.fullmatch(r"(?:cost)?[:：]?(\d{1,3})", "".join(text.lower().split()))
        if name == "claimrewards":
            out["claim"] = point
        elif name == "tryagain":
            out["again"] = point
        elif name in ("exit", "skipandexit"):
            out["exit"] = point
        elif "anywhere" in name:
            out["continue"] = point
        elif number:
            costs.append(int(number[1]))
    if len(costs) == 1:
        out["cost"] = costs[0]
    return out


class Standard(Peak):
    """Clears every open stage without coffee beans, in order. Stages with beans are left alone."""

    def __init__(self, session, floor, stages):
        super().__init__(session, floor, stages)
        self.stage = self.cost = self.free = None
        self.cleared = []
        self.claimed = self.failed = False
        self.claimed_at = 0
        self.retries = 0
        self.message = None

    def run(self):
        super().run()
        return self.message

    def finish(self, reason):
        self.runs = 0
        names = ", ".join(STAGES[i] for i in self.cleared)
        self.message = f"{reason} Cleared now: {names}." if names else reason

    def stop(self, f, reason):
        self.s.save(cv2.resize(f, (1920, 1080), interpolation=cv2.INTER_AREA), "standard_stopped")
        raise RuntimeError(reason)

    def number(self, f, box):
        """A lone number. OCR skips it in a wide picture, so it gets its own narrow one."""
        found = [int(t) for t in ("".join(t.split()) for t, _, _ in self.words(f, box)) if re.fullmatch(r"\d{1,3}", t)]
        return found[0] if len(found) == 1 else None

    def opened(self, f):
        """(stage, cost) shown on the right."""
        words = self.words(f, TITLE_BOX)
        stage, cost = read_stage_title(words)
        if stage is not None and cost is None:
            centre = next(x for t, x, _ in words if stage_index(t) == stage)
            right = round(2*centre) - 750   # the name starts at 750; the cost badge follows its end
            cost = self.number(f, (right + 55, 312, right + 175, 372))
        return stage, cost

    def buttons(self, f):
        found = read_result(self.words(f, RESULT_BOX))
        if "claim" in found and "cost" not in found:
            x = found["claim"][0]
            for box in ((x - 170, 1205, x + 190, 1300), (x + 25, 1215, x + 125, 1290)):
                cost = read_result(self.words(f, box)).get("cost")
                if cost is not None:
                    found["cost"] = cost
                    break
        return found

    # ---- stage list
    def menu(self, f, now):
        if now - self.last_menu < 6:   # the list stays visible for a moment after Start
            return
        self.arrived = -1000
        known = {stage_index(t) for t, _, _ in self.words(f, LIST_BOX)} - {None}
        if len(known) < 3:
            self.route("Standard Service tab")
            self.click(*STANDARD_TAB)
            self.s.sleep(1.2)
            return
        beans = vision.levels(cv2.resize(f, (1920, 1080), interpolation=cv2.INTER_AREA))
        self.s.log(f"Standard Service beans: {beans}")
        again = self.stage if self.failed else None
        if self.failed:
            self.stage, self.failed = None, False
        if self.stage is not None:
            # Beans on the card also count: the player may have claimed the reward and left.
            if not self.claimed and not any(beans[self.stage:self.stage+1]):
                self.stop(f, f"{STAGES[self.stage]} did not start or ended without a reward.")
            self.cleared.append(self.stage)
            self.stage = None
            self.runs -= 1
        stage = next((i for i, n in enumerate(beans) if n == 0), None)
        if not beans:
            self.stop(f, "The Standard Service stages could not be read.")
        if stage is None:
            return self.finish("Every open Standard Service stage is cleared.")
        if stage in self.cleared:
            self.stop(f, f"{STAGES[stage]} still shows no coffee beans.")
        if not self.runs:
            return self.finish("Maximum stages reached.")
        title, cost = self.opened(f)
        if title != stage:
            self.click(*card(stage))
            self.s.sleep(1)
            f = self.grab()
            title, cost = self.opened(f)
        start, free = seen(f, "start"), self.fraction(f, FT_BOX)
        if title != stage or not cost or not free or not start:
            self.stop(f, "The stage, its cost, Free Time or Start is unclear. Nothing was started.")
        if free[0] - cost < self.floor:
            return self.finish(f"{STAGES[stage]} needs {cost} Free Time above the reserve.")
        self.stage, self.cost, self.free = stage, cost, free[0]
        self.claimed, self.retries = False, self.retries + 1 if stage == again else 0
        self.settle = 1.5 if stage < 4 else .5   # early stages hand the cup over more slowly
        self.route_seen.clear()
        self.s.log(f"Standard Service: {STAGES[stage]}, costs {cost} of {free[0]} Free Time")
        self.click(*start)
        self.in_run = True
        self.s.sleep(3)
        self.last_menu = self.s.now()

    # ---- result
    def dispatch(self, f, now):
        # "Service Complete" stays above the buttons here, so the buttons are read before that title counts.
        if self.stage is not None and (seen(f, "complete") or seen(f, "claim") or seen(f, "exit2")):
            if not self.result(f):
                self.click(1280, 1100)
                self.s.sleep(1.5)
            return True
        return super().dispatch(f, now)

    def read_screen(self, f, now):
        if self.stage is None and not self.in_run:   # a started stage stays set until the list is back
            return super().read_screen(f, now)
        if now - self.last_read < 1:
            return False
        self.last_read = now
        return self.result(f)

    def rewards(self, f):
        self.result(f)

    after_claim = rewards

    def result(self, f):
        """One step on a result screen. False when it is not one."""
        if self.stage is None:
            if read_result(self.words(f, RESULT_BOX)).keys() & {"claim", "again"}:
                self.stop(f, "Finish this result yourself, then start on the stage list.")
            return False
        seen_now = read_result(self.words(f, RESULT_BOX))
        if "continue" in seen_now and not seen_now.keys() & {"claim", "again"}:
            self.click(1280, 1100)
            self.s.sleep(1.5)
            return True
        if not seen_now.keys() & {"claim", "again"}:
            return False
        self.s.sleep(1.2)   # buttons fade in one after another: decide on a settled picture only
        f = self.grab()
        now = self.buttons(f)
        free = self.fraction(f, FT_BOX)
        if "claim" not in now and free and free[0] == self.free - self.cost:
            self.claimed = True   # also when the player pressed Claim Rewards
        if "claim" in now:
            if self.claimed:
                if self.s.now() - self.claimed_at < 8:   # the page may react slowly; never click twice
                    return True
                self.stop(f, "The reward was already claimed once. Nothing more was clicked.")
            if now.get("cost") != self.cost:
                self.stop(f, f"The reward cost is unclear or not {self.cost}. Nothing was claimed.")
            self.claimed, self.claimed_at = True, self.s.now()
            self.s.save(cv2.resize(f, (1920, 1080), interpolation=cv2.INTER_AREA), "standard_reward")
            self.s.log(f"Standard Service: claiming {STAGES[self.stage]} for {self.cost} Free Time")
            self.click(*now["claim"])
            self.s.sleep(2)
        elif "again" in now and "exit" in now:   # leave with Exit; Try Again is never clicked
            if self.claimed:
                if free and free[0] != self.free - self.cost:
                    self.stop(f, "Free Time changed by another amount. Check the rewards.")
            elif not free or free[0] != self.free or seen(f, "complete"):
                self.stop(f, "It is unclear whether the reward was claimed. Nothing was clicked.")
            elif self.retries >= MAX_RETRIES:
                self.stop(f, f"{STAGES[self.stage]} failed {self.retries + 1} times.")
            else:
                self.failed = True
                self.s.log(f"Standard Service: {STAGES[self.stage]} failed")
            self.in_run = False
            self.click(*now["exit"])
            self.s.sleep(2)
            self.last_menu = -1000
        else:
            return False
        return True

    # ---- mini-games: the 1080p timing proven by the Coffee Workshop engine
    def tamp(self):
        label = seen(self.grab(), "adjust_label", 0.6)
        if not label:
            return self.s.sleep(.1)
        if fill_top(self.grab(TAMP_BOX)) < BAR_BOT - 10:  # already tamped; its result is still on screen
            return self.s.sleep(.1)
        CoffeeEngine(self.s).hold_heat(round(label[1]*.75))

    def froth(self):
        engine = CoffeeEngine(self.s)
        frame = self.s.screen()
        if vision.match(frame, "foam") > .56:
            engine._foam(frame)
        else:
            super().froth()
