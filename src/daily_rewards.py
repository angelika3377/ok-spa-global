"""Fail-closed claim runner for the daily reward pages ported from ok-sp.

The runner only touches confirmed, free rewards that are visible on the live
page:

* 城中漫游 (F2 → 城中漫游 tab): completed task rows whose 领取 button and points
  badge are visible, then activity tiers 20–100 whose gift icon carries a red
  dot.  The 100-point tick ends the scan even above 100 activity.
* 侦探行令 (Esc menu → 侦探行令): 纪事 / 行录 one-click reward, and only while the
  tab shows its red dot.  Level-up overlays are dismissed; nothing is bought.
* 阶段计划 (Esc menu → 阶段计划): a stage reward whose claim button carries a
  red dot.

Each section can be enabled or disabled independently; disabled sections are
never opened or touched.  It never buys levels, unlocks passes, confirms a
purchase/choice dialog, runs dungeons, coffee shifts or consumables.  Any
reading that cannot be confirmed twice in a row stops the remaining enabled
sections and the runner still tries to return to the world HUD.  Every click
re-checks stop/foreground first.
"""
from dataclasses import dataclass, field
from pathlib import Path
import time

import cv2

from src.action_gateway import ActionDenied, ActionGateway
from src.daily_rewards_reader import (GAUNTLET_CATEGORY, HEIGHT, PASS, WIDTH, RewardsReader,
                                      gray, normalize_frame)
from src.estate import HOME
from src import gauntlet
from src.runtime_clock import active_monotonic, wait_while_paused

DEFAULT_DAILY_GUARD_PATH = Path("configs/daily-guard.json")


class RewardsError(RuntimeError):
    """A confirmed-input safety stop; ``code`` classifies the report outcome."""

    def __init__(self, message, code="unconfirmed"):
        super().__init__(message)
        self.code = code


@dataclass
class RewardsReport:
    outcome: str = "unknown"          # completed | partial | failed | stopped
    reason: str = ""
    returned_home: bool = False
    claim_confirmed: bool = False
    guard_pending: bool = False
    notes: list[str] = field(default_factory=list)
    sections: dict[str, str] = field(default_factory=dict)


class TaskRewardsSession:
    """Adapt a BaseTask (AutoDailyTask) to the small session surface the runner needs.

    Required task methods: ``next_frame``, ``click_relative``, ``send_key``,
    ``sleep``, ``exit_is_set``, ``_is_foreground`` and optionally ``log_info``.
    """

    def __init__(self, task):
        self.task = task
        self._paused = 0.0

    def active_time(self):
        """Monotonic time without the periods when the game was not in front.

        ok-spa's focus pause freezes ``active_monotonic`` by itself; only the
        waits it did not cover are subtracted here.
        """
        return active_monotonic(self.task) - self._paused

    def _resumed(self, seconds):
        self._paused += seconds
        self.log(f"Waited {seconds:.0f}s for the game window to return to the front; continuing.")

    def capture(self):
        # ok-script blocks next_frame() while another window is in front, then
        # returns None because its own 6 s limit passed meanwhile. Ask again.
        retried = False
        while True:
            started = active_monotonic(self.task)
            frame = self.task.next_frame()
            spent = active_monotonic(self.task) - started
            if spent > 8:
                self._resumed(spent)
            elif frame is None and not retried:
                retried = True
            else:
                return frame
            if frame is not None:
                return frame
            if self.stopped():
                return None

    def click(self, x, y):
        self.task.click_relative(x / WIDTH, y / HEIGHT, after_sleep=0.35)

    def press(self, key):
        self.task.send_key(key, after_sleep=0.35)

    def step_forward(self):
        self.task.send_key("w", down_time=.22, after_sleep=.3)

    def step_to_reward(self, seconds):
        self.task.send_key("w", down_time=seconds, after_sleep=.03)

    def turn(self, counts):
        """Turn by mouse counts (1920 px wide client, right is positive) or a named step."""
        from src.training_flow import _TURN_STEPS, TrainingFlow
        if isinstance(counts, str):
            counts = _TURN_STEPS[counts]
        flow = TrainingFlow(self.task, self, None, lambda: None)
        try:
            while counts:
                # One jump must fit inside the game window.
                part = max(-1800, min(1800, counts))
                flow._turn(part)
                counts -= part
                self.sleep(.04)
        except RuntimeError as exc:
            self.log(str(exc))
            return False
        self.sleep(.08)  # The next screen must show the finished turn.
        return True

    def save_frame(self, name):
        """Keep the last screens of unexpected stops locally, with the UID covered."""
        try:
            frame = self.task.next_frame()
            if frame is None:
                return
            image = frame[:, :, :3].copy()
            height, width = image.shape[:2]
            image[int(height * .94):, :int(width * .13)] = 0
            folder = Path("logs") / "gauntlet"
            folder.mkdir(parents=True, exist_ok=True)
            cv2.imwrite(str(folder / f"{time.strftime('%Y%m%d-%H%M%S')}-{name}.png"), image)
            for old in sorted(folder.glob("*.png"))[:-12]:
                old.unlink()
        except Exception as exc:
            self.log(f"Could not save a diagnostic screen ({type(exc).__name__}).")

    def combat_tasks(self):
        names = ("AutoResolveTask", "AutoDodgeTask", "AutoBattleTask")
        enabled = {type(t).__name__: t for t in self.task.executor.trigger_tasks
                   if type(t).__name__ in names and t.enabled}
        if "AutoBattleTask" not in enabled:
            raise RewardsError("Enable Auto Battle before starting a gauntlet.")
        return [enabled[name] for name in names if name in enabled]

    def scroll(self, x, y, count):
        self.task.scroll_relative(x / WIDTH, y / HEIGHT, count)

    def sleep(self, seconds):
        started = active_monotonic(self.task)
        self.task.sleep(seconds)
        extra = active_monotonic(self.task) - started - seconds
        if extra > 1:
            self._resumed(extra)

    def stopped(self):
        return bool(self.task.exit_is_set())

    def foreground(self):
        # A focus pause is temporary.  Do not turn it into a terminal claim
        # error: wait until the controller resumes (or the task is stopped).
        if not wait_while_paused(self.task):
            return False
        return bool(self.task._is_foreground())

    def input_ready(self, *, owned_controls=()):
        """Ask the task's shared input guard (stop / foreground / keys held)."""
        probe = getattr(type(self.task), "_input_guard_check", None)
        if probe is None:
            return True, "", ""
        if owned_controls:
            decision = probe(self.task, owned_controls=owned_controls)
        else:
            decision = probe(self.task)
        return decision.ok, decision.code, decision.detail

    def world_hint(self, frame):
        """Let the calibrated estate OCR confirm the world HUD when keycaps differ."""
        reader = getattr(self.task, "_reader", None)
        if reader is None:
            return False
        try:
            return reader.read(frame=frame).view.page == HOME
        except Exception:
            return False

    def log(self, text):
        try:
            self.task.log_info(text)
        except Exception:
            pass


#: Time for walking to the reward before the player is asked to do it.
REWARD_WALK_SECONDS = 90


class RewardWalk:
    """Choose the next move towards the reward from the crest's screen position.

    A move is (turn, hold): mouse counts to turn the camera by (right is
    positive), then seconds to hold W. (0, 0) means look again without moving.
    """

    ALIGNED = 64        # A wider tolerance walks diagonally past the reward.
    STEER = 220         # Up to here one move turns and walks.
    FIRST_TURN = 1800   # Counts per turn until this client's camera is measured.
    MAX_TURN = 5400
    LOST_WAIT = 1.0     # The crest blinks, and hides just before the F prompt.
    CIRCLE = 14         # Search turns before one step to another spot.

    def __init__(self, since):
        self.since = since
        self.stopped = False
        self.failed_turns = 0
        self.lost = 0           # Times a followed crest disappeared.
        self._pixels = .083     # Screen pixels per mouse count.
        self._measured = False
        self._turned = None     # (offset before, counts) of the last pure turn.
        self._last = None       # Last trusted (offset, metres).
        self._doubt = None      # Reading far from the last one, to be confirmed.
        self.missing = None     # Since when the crest is not visible.
        self._nudged = False
        self._side = 1
        self._searches = 0

    def next(self, marker, now):
        if marker is None:
            return self._search(now)
        offset, metres = marker
        if (self._last is not None and self.missing is None and self._turned is None
                and abs(offset - self._last[0]) > 450):
            if self._doubt is None or abs(offset - self._doubt) > 120:
                self._doubt = offset
                return 0, 0
        self._doubt = None
        self.missing = None
        self._nudged = False
        self._searches = 0
        self._learn(offset)
        self._last = marker
        self._side = 1 if offset >= 0 else -1
        if abs(offset) <= self.ALIGNED:
            return 0, self._hold(metres)
        limit = self.MAX_TURN if self._measured else self.FIRST_TURN
        counts = int(max(-limit, min(limit, offset * .95 / self._pixels)))
        if self._measured and abs(offset) <= self.STEER:
            return counts, self._hold(metres)
        self._turned = offset, counts
        return counts, 0

    def _learn(self, offset):
        if self._turned is not None:
            before, counts = self._turned
            pixels = (before - offset) / counts
            if .02 <= pixels <= 1:
                self._pixels = pixels
                self._measured = True
        self._turned = None

    @staticmethod
    def _hold(metres):
        """Long steps far away, short ones near the reward, so it is not passed."""
        if metres is None:
            return .25
        return round(max(.18, min(.8, .12 * (metres - 2))), 2)

    def _search(self, now):
        self._turned = self._doubt = None
        if self.missing is None:
            self.missing = now
            if self._last is not None:
                self.lost += 1
        if now - self.missing < self.LOST_WAIT:
            return 0, 0
        if self._last is not None and not self._nudged:
            offset, metres = self._last
            self._nudged = True
            if abs(offset) <= self.ALIGNED and (metres is None or metres <= 4):
                # Straight ahead and almost there: one short step, then wait again.
                self.missing = now
                return 0, .18
        self._last = None
        self._searches += 1
        if self._searches % self.CIRCLE == 0:
            return 0, .4
        # Turn one way only, starting with the side where the crest was last seen.
        return self._side * int(min(self.MAX_TURN if self._measured else 3600, 500 / self._pixels)), 0


class DailyRewardsRunner:
    """Drive 城中漫游 → 侦探行令 → 阶段计划 on a foreground 16:9 game window."""

    SECTIONS = ("roam", "pass", "plan")
    SECTION_LABELS = {"roam": "城中漫游", "pass": "侦探行令", "plan": "阶段计划"}

    def __init__(self, session, reader=None, stability_timeout=7.0, poll=0.13, sections=None,
                 gateway=None, report_unselected=True, clock=None):
        self.session = session
        self.reader = reader if reader is not None else RewardsReader(
            task=getattr(session, "task", None))
        self.timeout = float(stability_timeout)
        self.poll = float(poll)
        if sections is None:
            chosen = self.SECTIONS
        else:
            requested = tuple(sections)
            unknown = set(requested).difference(self.SECTIONS)
            if unknown:
                raise ValueError("Unknown reward sections: " + ", ".join(sorted(unknown)))
            duplicates = sorted({name for name in requested if requested.count(name) > 1})
            if duplicates:
                raise ValueError("Duplicate reward sections: " + ", ".join(duplicates))
            # Keep the caller's order: the daily plan decides which page to
            # open first, rather than silently restoring the old fixed order.
            chosen = requested
        #: Sections this runner is allowed to open, in requested execution order.
        self.enabled_sections = chosen
        self.vitality_target = "Off"
        self.vitality_mode = "Preview"
        self.vitality_goal = 150
        #: Optional limit of completed rounds; a doubled claim counts as two.
        self.vitality_runs = None
        self.loading_timeout = 180
        self.battle_timeout = 300
        self.minimum_wait = 0
        # A multi-pass daily plan can call the same runner more than once.  In
        # that case a section outside this call is not "disabled"; the caller
        # only needs the results for the steps in this pass.
        self.report_unselected = bool(report_unselected)
        self.report = RewardsReport()
        #: Optional ActionGateway; when present every claim is armed before its
        #: click and only a proven receipt opens the gate again.
        self.gateway = gateway
        self._active_claim = None
        #: Last captured frame at full resolution, for the small reward crest.
        self._raw = None
        if clock is not None:
            self._clock = clock

    # ---- primitives -------------------------------------------------
    def _note(self, text):
        self.report.notes.append(text)
        self.session.log(text)

    def _check(self, *, owned_controls=()):
        if self.session.stopped():
            raise RewardsError("The task was stopped; no further input was sent.", code="stopped")
        if not self.session.foreground():
            raise RewardsError("The game window is not in the foreground; stopped without input.",
                               code="foreground")
        ready = getattr(self.session, "input_ready", None)
        if ready is not None:
            try:
                if owned_controls:
                    ok, code, detail = ready(owned_controls=owned_controls)
                else:
                    ok, code, detail = ready()
            except Exception as exc:
                raise RewardsError(
                    f"The input guard check failed ({type(exc).__name__}); no input was sent.",
                    code="input_guard")
            if not ok:
                raise RewardsError(detail or "The input guard refused input.",
                                   code=code or "input_guard")

    def _capture(self):
        self._raw = self.session.capture()
        image = normalize_frame(self._raw)
        if image is None:
            raise RewardsError("No usable 16:9 game frame; stopped without input.", code="capture")
        return image

    def _clock(self):
        """Time used for timeouts; it stands still while the game is not in front."""
        active = getattr(type(self.session), "active_time", None)
        if active is not None:
            return active(self.session)
        return active_monotonic(getattr(self.session, "task", None))

    def _held(self):
        """Why input must wait for the player to release a key or button, or ""."""
        ready = getattr(self.session, "input_ready", None)
        if ready is None:
            return ""
        ok, code, detail = ready()
        return detail if not ok and code == "user_busy" else ""

    def _free_capture(self):
        """Capture only once the player holds nothing, so the next click is not stale."""
        deadline = self._clock() + max(self.minimum_wait, self.timeout)
        while held := self._held():
            if self.session.stopped():
                raise RewardsError("The task was stopped; no further input was sent.", code="stopped")
            if self._clock() >= deadline:
                raise RewardsError(held, code="user_busy")
            self._wait(self.poll)
        return self._capture()

    def _click(self, x, y):
        self._check()
        self.session.click(int(x), int(y))

    def _claim(self, section, label, x, y):
        """Arm the durable claim guard, send exactly one click, remember the claim."""
        self._check()
        if self.gateway is not None:
            try:
                self.gateway.arm(section, label)
            except ActionDenied as denied:
                raise RewardsError(denied.message, code=denied.code)
        self._active_claim = {"section": section, "label": label}
        try:
            self.session.click(int(x), int(y))
        except Exception as exc:
            self._uncertain(f"claim click raised {type(exc).__name__}")
            raise RewardsError(
                f"The claim click raised {type(exc).__name__}; stopped without retrying. "
                "The claim guard is left in place.", code="send_error")

    def _verified(self, evidence, note=""):
        """Open the claim gate after the screen showed the expected settlement."""
        gateway = self.gateway
        if gateway is None or not self._active_claim:
            return
        result = gateway.confirm(evidence, note)
        if isinstance(result, str):
            self._note(result)
        self.report.claim_confirmed = True
        self._active_claim = None

    def _uncertain(self, note=""):
        """Keep the claim gate closed and record why the outcome is unproven."""
        gateway = self.gateway
        if gateway is not None:
            gateway.uncertain(note or "claim outcome not confirmed")
        self._active_claim = None

    def _press(self, key):
        self._check()
        self.session.press(key)

    def _wait(self, seconds):
        self.session.sleep(seconds)

    def _stable(self, read, reason, timeout=None):
        """Return the first non-None reading that two consecutive fresh frames agree on."""
        deadline = self._clock() + max(self.minimum_wait, self.timeout if timeout is None else timeout)
        previous = None
        held = ""
        while self._clock() < deadline:
            if self.session.stopped():
                raise RewardsError("The task was stopped; no further input was sent.", code="stopped")
            held = self._held()
            if held:  # The player may be changing the page: read it again after release.
                previous = None
                self._wait(self.poll)
                continue
            value = read(self._capture())
            if value is not None and value == previous and self.session.foreground():
                return value
            previous = value
            self._wait(self.poll)
        if held:
            raise RewardsError(held, code="user_busy")
        if not self.session.foreground():
            raise RewardsError("The game window is not in the foreground; stopped without input.",
                               code="foreground")
        raise RewardsError(reason)

    def _page(self, *names, timeout=9.0):
        def read(image):
            state = self.reader.scene(image)
            return state if state in names else None
        return self._stable(read, "Expected page was not confirmed; stopped without input.", timeout)

    def _is_world(self, image):
        if self.reader.world(gray(image)):
            return True
        hint = getattr(self.session, "world_hint", None)
        if hint is None:
            return False
        try:
            return bool(hint(image))
        except Exception:
            return False

    # ---- shared transitions ----------------------------------------
    def _home(self):
        """Close overlays/pages and confirm the world HUD, never repeating an unconfirmed click."""
        left_menu = False
        for _ in range(10):
            image = self._free_capture()
            g = gray(image)
            if self._is_world(image):
                return True
            scene = self.reader.scene(image)
            menu = self.reader.is_menu(g)
            if left_menu and not menu and not scene:
                # Closing the main menu leads to the world. Another Esc would only
                # open the menu again, and so on.
                return True
            if scene == "got":
                self._click(640, 661)
                self._wait(.35)
                continue
            if self.reader.tpl.visible(g, "home"):
                self._click(1182, 41)
                self._wait(.6)
                continue
            self._press("esc")
            left_menu = menu
            self._wait(.5)
        if self._is_world(self._capture()):
            return True
        self._save_frame("world-not-recognized")
        return False

    def _ensure_home(self):
        if not self._home():
            raise RewardsError("Could not confirm the world HUD after this section.", code="home")

    def _dismiss_got(self):
        # The 已获得 overlay closes by clicking the empty area below it.
        self._click(640, 661)
        self._wait(.35)

    def _received(self, source):
        """Wait for the 已获得 receipt, dismiss it, and confirm the source page returned."""
        self._page("got", timeout=23.0)
        self._click(640, 661)
        self._page(source)
        self.report.claim_confirmed = True

    def _menu(self, key):
        """Open Esc menu if needed and click the confirmed 侦探行令 / 阶段计划 entry."""
        requested = False
        for _ in range(10):
            image = self._free_capture()
            g = gray(image)
            point = self.reader.menu_point(g, key)
            if point:
                self._click(*point)
                self._wait(.45)
                return
            # A second Esc during the opening animation closes the menu.
            if requested or self.reader.is_menu(g):
                self._wait(.25)
                continue
            if self._is_world(image):
                self._press("esc")
                requested = True
                self._wait(.6)
                if self.minimum_wait:
                    point = self._stable(lambda frame: self.reader.menu_point(gray(frame), key),
                                         f"Menu entry {key} not confirmed.")
                    self._click(*point)
                    self._wait(.45)
                    return
                continue
            if self.reader.scene(image) == "got":
                self._dismiss_got()
                continue
            self._wait(.25)
        raise RewardsError("The game menu did not show the target entry.", code="menu")

    # ---- 城中漫游 ---------------------------------------------------
    def _open_roam(self):
        requested = False
        for _ in range(6):
            image = self._free_capture()
            state = self.reader.scene(image)
            if state == "roam":
                return
            if state == "todo":
                self._click(244, 160)
                self._wait(.45)
                if self.minimum_wait:
                    self._page("roam")
                    return
                continue
            if state == "got":
                self._dismiss_got()
                continue
            if state in (*PASS, "pass_up", "plan") or self.reader.is_menu(gray(image)):
                self._press("esc")
                self._wait(.55)
                continue
            if requested:
                self._wait(.4)
                continue
            self._press("f2")
            requested = True
            self._wait(.6)
            if self.minimum_wait:
                self._page("todo", "roam", "got")
        raise RewardsError("Could not open 城中漫游 in the 待办事项 panel; stopped without claiming.",
                           code="roam_page")

    def _recheck_claim(self, pending):
        """Settle an interrupted City Roaming claim by reading the page, without a click on it.

        Rewards and Vitality progress are shown on this page, so a claim that
        went through is never sent twice: the run continues from what is shown
        now. An unreadable page raises and leaves the guard closed.
        """
        kind, label = pending["kind"], str(pending.get("label", ""))
        self._note(f"Checking in the game whether the interrupted claim went through: {label}.")
        self._open_roam()
        if kind == "vitality":
            read = lambda img: self.reader.vitality_row(img, include_progress=True)
        elif label.startswith("task "):
            read = self.reader.finished_task
        else:
            read = self.reader.activity_step
        shown = self._stable(read, f"Could not check the interrupted claim ({label}); the guard "
                             "stays closed.")
        if kind == "vitality":
            note = (f"Vitality progress now {shown[2]}/150" if shown
                    else "Vitality goal already complete")
        elif label.startswith("task "):
            ready = bool(shown) and label == f"task {shown[0]}"
            note = "still claimable, claiming it now" if ready else "already collected"
        else:
            ready = isinstance(shown, tuple) and shown and label == f"activity tier {shown[0]}"
            note = "still claimable, claiming it now" if ready else "already collected"
        self.gateway.journal.confirm(kind, before=pending.get("before"),
                                     after={"evidence": "roam_page_reread", "label": label},
                                     note=note, label=label)
        self._note(f"Interrupted claim checked · {label}: {note}.")

    def _roam_row(self, image, done):
        if self.reader.scene(image) == "got":
            return "got"
        task = self.reader.finished_task(image)
        if task and task[0] in done:
            return None
        return task

    def _collect_roam_rows(self):
        done = set()
        clicked = 0
        for _ in range(12):
            row = self._stable(lambda image: self._roam_row(image, done),
                               "城中漫游 task progress was not confirmed; not clicking again.", timeout=8.0)
            if row == "got":
                if self._active_claim is not None:
                    self._verified("got_overlay", f"已获得 shown after claiming {self._active_claim['label']}")
                self._dismiss_got()
                continue
            if self._active_claim is not None:
                # The previous claim's 领取 button is gone (or the next row is shown).
                self._verified("claim_button_gone",
                               f"claim button gone after claiming {self._active_claim['label']}")
            if not row:
                break
            name, x, y = row
            done.add(name)
            self._note(f"城中漫游 · claim finished task reward · {name}")
            self._claim("roam", f"task {name}", x, y)
            self._wait(.38)
            clicked += 1
        return clicked

    def _collect_tiers(self):
        seen = set()
        claimed = 0
        for _ in range(5):
            step = self._stable(self.reader.activity_step, "Activity reward state was not confirmed.")
            if step == "complete":
                return True, claimed
            if not step:
                return False, claimed
            level, x, y = step
            if level in seen:
                raise RewardsError("Activity reward state did not refresh; stopped.", code="roam_tier")
            seen.add(level)
            self._note(f"城中漫游 · claim {level}-point activity reward")
            self._claim("roam", f"activity tier {level}", x, y)
            self._received("roam")
            self._stable(lambda image: True if self.reader.collected(image, level) else None,
                         "The activity tier did not show its claimed mark; stopped.")
            self._verified("tier_collected_mark", f"activity tier {level} shows its claimed mark")
            claimed += 1
            if level == 100:
                return True, claimed
        return False, claimed

    def _open_gauntlet_category(self, target):
        """City Roaming opens Daily Routine; switch tab and bring the card into view."""
        category = GAUNTLET_CATEGORY[target]
        tab = self._stable(lambda img: self.reader.gauntlet_tab(img, target),
                           f"Could not verify the {category} tab.", timeout=12)
        self._click(*tab)
        for _ in range(3):
            card = self._stable(lambda img: self.reader.gauntlet_card(img, target),
                                f"Could not verify the {target} card.", timeout=12)
            if card != "scroll":
                return
            self._check()
            self.session.scroll(773, 448, -1)
            self._wait(.6)
        raise RewardsError(f"The {target} card did not scroll into view.")

    def _open_vitality_map(self):
        target = self.vitality_target
        auto = self.vitality_mode in ("Auto", "x1", "x2")
        read = (lambda img: self.reader.vitality_row(img, include_progress=True)) if auto else self.reader.vitality_row
        point = self._stable(read, "Could not verify the Vitality row.")
        if not point:
            return
        if auto:
            x, y, progress = point
            self.remaining = gauntlet.budget(progress, self.vitality_goal, None)
            if self.vitality_runs:
                self.remaining = min(self.remaining, 30 * self.vitality_runs)
            if self.vitality_mode == "x2":
                self.remaining -= self.remaining % 60
            self._note(f"Vitality progress {progress}/150. Remaining budget: {self.remaining}.")
            if not self.remaining:
                return
            point = (x, y)
        self._click(*point)
        if GAUNTLET_CATEGORY.get(target, "Daily Routine") != "Daily Routine":
            self._open_gauntlet_category(target)
        card = self._stable(lambda img: self.reader.vitality_card(img, target),
                            f"Could not verify {target} Go.", timeout=12)
        self._leave_map_open = True
        self._click(*card)
        def travel_button(img):
            point = self.reader.fast_travel_point(img, target)
            if point:
                return "fast", point
            point = self.reader.nearby_travel_point(img, target)
            return ("nearby", point) if point else None
        kind, travel = self._stable(travel_button,
                                    f"Could not confirm Fast Travel or Go for {target}.", timeout=12)
        self._click(*travel)
        if kind == "nearby":
            self._await_player_at_gauntlet(target)
        self._approach_gauntlet(target)
        if auto:
            self._train(target)

    def _fight(self, tasks):
        """Fight and reach the reward; return the page the player already opened, if any."""
        battle = tasks[-1]
        deadline = self._clock() + self.loading_timeout
        started = False
        prompt_seen = False
        next_scan = 0
        hud_at = None
        walk = None
        try:
            while self._clock() < deadline:
                if self.session.stopped() or not battle.enabled:
                    raise RewardsError("Gauntlet interrupted. Check the game.", code="stopped")
                if not self.session.foreground():
                    battle._release_inputs("gauntlet_background")
                    self._wait(.5)  # Blocks until the game is in front again.
                    continue
                frame = self._capture()
                now = self._clock()
                if now >= next_scan:
                    next_scan = now + .55
                    if gauntlet.reward_prompt(self.reader, frame):
                        battle._release_inputs("gauntlet_reward")
                        if prompt_seen:
                            return None
                        prompt_seen = True
                    else:
                        prompt_seen = False
                        if hud_at is not None and now - hud_at >= 1 and (
                                walk is None or walk.stopped or walk.missing is not None):
                            # The player may press F, and even claim, first.
                            opened = self._opened_by_player(frame)
                            if opened:
                                return opened
                if not prompt_seen:
                    hud = battle._detect_combat_hud(frame) is not None
                    if hud:
                        hud_at = now
                        walk = None
                        if not started:
                            started = True
                            deadline = now + self.battle_timeout
                    # The HUD also hides for up to about 4 s between waves. Only a
                    # visible reward crest may end the fight earlier than that.
                    gone = now - hud_at if started and not hud else 0
                    if walk is not None or gone >= 7 or (
                            gone >= 2 and gauntlet.reward_marker(self.reader, self._raw) is not None):
                        # The fight is over: go to the reward, looking for the
                        # F prompt before every single step.
                        if walk is None:
                            battle._release_inputs("gauntlet_walk")
                            walk = RewardWalk(now)
                            self._note("Fight finished. Walking to the reward.")
                            deadline = max(deadline, now + 2 * REWARD_WALK_SECONDS)
                        self._step_to_reward(walk, now)
                        next_scan = 0
                    elif started:
                        for task in tasks:
                            if task.enabled and task.run():
                                break
                self._wait(.10)
        finally:
            battle._release_inputs("gauntlet_end")
        raise RewardsError("Timed out waiting for combat or F Claim Rewards.")

    def _opened_by_player(self, img):
        if gauntlet.dialog(self.reader, img) is not None:
            return "dialog"
        return "receipt" if gauntlet.receipt(self.reader, img) is not None else None

    def _step_to_reward(self, walk, now):
        """One turn and/or one step; never moves while the player does."""
        if walk.stopped or self._held():
            return
        marker = gauntlet.reward_marker(self.reader, self._raw)
        lost = walk.lost
        turn, hold = walk.next(marker, now)
        if walk.lost == 1 and not lost:
            self._save_frame("reward-crest-lost")
        if turn or hold:
            self.session.log(f"Reward walk: crest {marker}, turn {turn}, W {hold} s")
        if turn:
            self._check()
            # The cursor can be outside the game for a moment: try again later.
            walk.failed_turns = 0 if self.session.turn(turn) else walk.failed_turns + 1
        if hold and not walk.failed_turns:
            self._check()
            self.session.step_to_reward(hold)
        if walk.failed_turns >= 12 or now - walk.since >= REWARD_WALK_SECONDS:
            walk.stopped = True
            self._save_frame("reward-not-reached")
            self._note("Could not reach the reward. Walk to it until F Claim Rewards appears; "
                       "the rest continues by itself.")

    def _save_frame(self, name):
        save = getattr(self.session, "save_frame", None)
        if save is not None:
            save(name)

    def _choose_multiplier(self, read, mult):
        """Select x1/x2 and prove it; a click the game ignored is repeated once."""
        def chosen(img):
            result = read(img)
            if result and result[1] == mult and result[0] >= 30 * mult:
                return result[0]
        for last in (False, True):
            self._click(875, 408 if mult == 2 else 318)
            try:
                return self._stable(chosen, "Selected multiplier not confirmed.")
            except RewardsError as exc:
                if last or exc.code in ("stopped", "foreground", "user_busy"):
                    raise
                # Only a page that still shows the other choice may be clicked again.
                self._stable(read, "Selected multiplier not confirmed.")

    def _train(self, target):
        tasks = self.session.combat_tasks()
        balance = self._stable(lambda img: gauntlet.entry(self.reader, img, target),
                               "Could not verify the activity cost or Vitality.")
        left = gauntlet.budget(0, self.remaining, balance)
        if self.vitality_mode == "x2":
            left -= left % 60
        if left < 30:
            # A normal end of the day: leave the entry page so later steps can run.
            self._note(f"{target}: not enough Vitality ({balance}). Nothing spent, no refill.")
            self.report.sections["roam"] = "not_enough_vitality"
            self._leave_map_open = False
            return
        self._click(1114, 660)
        while left >= 30:
            opened = self._fight(tasks)
            mult = 2 if self.vitality_mode != "x1" and left >= 60 else 1
            if opened != "receipt":
                if opened is None:
                    self._press("f")
                read = lambda img: gauntlet.dialog(self.reader, img)
                current, selected = self._stable(read, "Reward options not confirmed.")
                spent = balance - current
                if spent > 0:
                    # The player claimed a round: it counts towards today's budget.
                    if spent % 30:
                        raise RewardsError("Unexpected Vitality change. No claim sent.")
                    left -= spent
                    if self.vitality_mode == "x2":
                        left -= left % 60
                    self._note(f"You spent {spent} Vitality yourself. "
                               f"Remaining budget: {max(0, left)}.")
                    if left < 30:
                        raise RewardsError("Today's Vitality budget is used up. "
                                           "This reward was left for you to claim.")
                    mult = 2 if self.vitality_mode != "x1" and left >= 60 else 1
                if current < 30:
                    raise RewardsError("Unexpected Vitality change. No claim sent.")
                if selected != mult:
                    current = self._choose_multiplier(read, mult)
                elif current < 30 * mult:
                    raise RewardsError("Not enough Vitality for the selected multiplier.")
                balance = current
                self._claim("vitality", f"{target} x{mult} ({30 * mult} Vitality)", 754, 509)
            result = self._stable(lambda img: gauntlet.receipt(self.reader, img),
                                  "Gauntlet receipt not confirmed.", timeout=self.loading_timeout)
            cost = 30 * mult
            if opened == "receipt":
                # Its price is not shown here; the next dialog corrects the balance.
                self._note(f"You claimed this reward yourself; counted as x{mult}.")
            else:
                self._verified("gauntlet_complete", f"Obtained after x{mult} claim")
            left -= cost
            balance -= cost
            self._note(f"{target} x{mult} completed. Remaining budget: {left}.")
            if left and result == "repeat":
                self._click(809, 662)
                continue
            self._click(472, 659)
            break
        self._stable(lambda img: True if self._is_world(img) else None,
                     "World not confirmed after Exit Gauntlet.", timeout=self.loading_timeout)
        self._leave_map_open = False
        self._open_roam()
        self._collect_roam_rows()
        self._collect_tiers()
        self.report.sections["roam"] = "training_complete" if not left else "training_incomplete"

    def _await_player_at_gauntlet(self, target):
        """Go only leads near the entrance: the player walks, then the run resumes."""
        self._note(f"{target} has no Fast Travel. Clicked Go; walk to the entrance until "
                   "F Start Gauntlet appears, then release the keys.")

        def arrived(img):
            if self.reader.gauntlet_state(img, target) != "interact":
                return None
            # Movement keys still held would make the input guard stop the run.
            return True if self.session.input_ready()[0] else None
        self._stable(arrived, f"F Start Gauntlet for {target} was not reached after Go.",
                     timeout=max(300, self.loading_timeout))

    def _approach_gauntlet(self, target):
        for step in range(7):
            state = self._stable(lambda img: self.reader.gauntlet_state(img, target),
                                 f"Waiting for {target} or Start Gauntlet timed out.",
                                 timeout=self.loading_timeout if step == 0 else 8)
            if state == "interact":
                self._press("f")
                self._stable(lambda img: self.reader.gauntlet_menu(img, target),
                             "F sent once. Could not confirm Enter Gauntlet.", timeout=12)
                self.report.sections["roam"] = "gauntlet_menu"
                self._note(f"{target} opened.")
                return
            if state != "approach" or step == 6:
                raise RewardsError("Start Gauntlet not confirmed. Stopped moving.")
            self._check()
            self.session.step_forward()

    def _roam(self):
        self._note("Daily rewards · 城中漫游 (roam activity)")
        self._open_roam()
        rows = self._collect_roam_rows()
        full, tiers = self._collect_tiers()
        if full:
            outcome = "complete"
        elif tiers:
            outcome = "claimed"
        elif rows:
            outcome = "rows_clicked"
        else:
            outcome = "nothing_ready"
        self.report.sections["roam"] = outcome
        if self.vitality_target != "Off" and (not full or self.vitality_mode != "Preview"):
            self._open_vitality_map()
            if self._leave_map_open:
                return
        self._note(f"城中漫游 · task rows clicked: {rows}; activity tiers confirmed: {tiers}"
                   + ("; 100-point tier already claimed" if full else ""))
        self._ensure_home()

    # ---- 侦探行令 ---------------------------------------------------
    def _pass_page(self, tab):
        # Page artwork can appear while tab switching is still disabled.
        for _ in range(2):
            if self._stable(lambda image: self.reader.scene(image) if self.reader.scene(image) in PASS else None,
                            "侦探行令 page was not confirmed.") == tab:
                break
            self._click(593 if tab == "pass_tasks" else 532, 43)
            self._wait(.40)
        self._page(tab)
        return self._stable(lambda image: self.reader.pass_reward(image, tab),
                            "侦探行令 shows a red dot but 一键收取 was not confirmed; check it manually.")

    def _pass_finish(self, tab):
        # 纪事 can grant experience directly or show a level-up overlay.
        # 行录 can show 已获得.  Never confirm a purchase or a choice dialog.
        for _ in range(3):
            state = self._page(*PASS, "pass_up", "got", timeout=11.0)
            if state == "got":
                self._dismiss_got()
            elif state == "pass_up":
                self._wait(1.2)
                if self._page(*PASS, "pass_up", "got") == "pass_up":
                    self._click(640, 555)
            else:
                if state == tab:
                    self._stable(lambda image: True if self.reader.pass_reward(image, tab) == () else None,
                                 "侦探行令 reward state did not refresh; not clicking again.", timeout=5.0)
                elif tab != "pass_tasks":
                    raise RewardsError("行录 page changed unexpectedly; check it manually.", code="pass")
                self.report.claim_confirmed = True
                return
        raise RewardsError("侦探行令 settlement did not finish.", code="pass")

    def _pass(self):
        self._note("Daily rewards · 侦探行令 (battle pass)")
        self._menu("pass")
        self._page(*PASS, timeout=10.0)
        claimed = False
        for tab in PASS:
            point = self._pass_page(tab)
            if point:
                self._note("侦探行令 · one-click collect · " + ("纪事" if tab == "pass_tasks" else "行录"))
                self._claim("pass", "one-click collect " + ("纪事" if tab == "pass_tasks" else "行录"), *point)
                self._pass_finish(tab)
                self._verified("pass_settlement", f"{tab} reward state refreshed after the claim")
                claimed = True
        self.report.sections["pass"] = "claimed" if claimed else "nothing_ready"
        self._ensure_home()

    # ---- 阶段计划 ---------------------------------------------------
    def _plan(self):
        self._note("Daily rewards · 阶段计划 (stage plan)")
        self._menu("plan")
        self._page("plan")
        seen = set()
        claimed = 0
        for _ in range(6):
            point = self._stable(self.reader.stage_reward, "阶段计划 reward state was not confirmed.")
            if not point or point in seen:
                break
            seen.add(point)
            self._note("阶段计划 · claim stage reward")
            self._claim("plan", "stage reward", *point)
            self._received("plan")
            self._verified("receipt_overlay", "已获得 shown after claiming the stage reward")
            claimed += 1
        self.report.sections["plan"] = "claimed" if claimed else "nothing_ready"
        self._ensure_home()

    # ---- entry point ------------------------------------------------
    def run(self):
        self._leave_map_open = False
        self.report = RewardsReport()
        error = None
        pending = self.gateway.pending() if self.gateway is not None else None
        recheck = bool(isinstance(pending, dict) and pending.get("kind") in ("roam", "vitality")
                       and "roam" in self.enabled_sections)
        if pending and not recheck:
            self.report.outcome = "blocked"
            self.report.guard_pending = True
            self.report.reason = (
                "A previous reward claim has not been verified. No input was sent. "
                f"Check the rewards in game, then delete {self.gateway.journal.path} to unlock.")
            for name in self.enabled_sections:
                self.report.sections[name] = "blocked"
            if self.report_unselected:
                for name in self.SECTIONS:
                    if name not in self.enabled_sections:
                        self.report.sections[name] = "disabled"
            self.report.notes.append(self.report.reason)
            return self.report
        try:
            if recheck:
                self._recheck_claim(pending)
            for name in self.enabled_sections:
                getattr(self, f"_{name}")()
                if self._leave_map_open:
                    break
        except RewardsError as exc:
            error = exc
            if self._leave_map_open and exc.code not in ("stopped", "foreground"):
                self._save_frame("stopped")
        except Exception as exc:  # unexpected -> fail closed, never retry
            error = RewardsError(f"Unexpected {type(exc).__name__}: {exc}", code="error")
        finally:
            try:
                # A failed return is not tried again: more Esc presses would only
                # keep opening and closing the menu.
                self.report.returned_home = (not self._leave_map_open
                                             and getattr(error, "code", "") != "home"
                                             and bool(self._home()))
            except Exception:
                self.report.returned_home = False
            if error is not None and self._active_claim is not None:
                self._uncertain(str(error))
            # An unconfirmed click in this run leaves the same durable guard as
            # a guard inherited from an earlier run.  Surface it to callers so
            # the daily summary cannot look like an ordinary partial result.
            if self.gateway is not None and self.gateway.pending():
                self.report.guard_pending = True
        if error is None:
            if self._leave_map_open:
                self.report.outcome = "partial"
                self.report.reason = f"{self.vitality_target} ready. Continue manually at Enter Gauntlet."
            elif self.report.returned_home:
                self.report.outcome = "completed"
            else:
                self.report.outcome = "partial"
                self.report.reason = "Could not confirm the world HUD after the rewards."
        else:
            self.report.reason = str(error)
            if getattr(error, "code", "") == "stopped":
                self.report.outcome = "stopped"
            elif self.report.claim_confirmed or self.report.sections:
                self.report.outcome = "partial"
            else:
                self.report.outcome = "failed"
        # Record the switches that were off only after the outcome is decided,
        # so a run that failed before its first enabled section still says failed.
        ordered = {}
        for name in self.enabled_sections:
            if name in self.report.sections:
                ordered[name] = self.report.sections[name]
        if self.report_unselected:
            for name in self.SECTIONS:
                if name not in self.enabled_sections:
                    ordered[name] = "disabled"
        self.report.sections = ordered
        return self.report


def report_text(report):
    """Human-readable summary used in the daily report and task message."""
    sections = ", ".join(f"{name}={value}" for name, value in report.sections.items()) or "none"
    lines = [
        f"Daily rewards: {report.outcome}.",
        f"Sections: {sections}.",
        f"Receipt confirmed: {'yes' if report.claim_confirmed else 'no'}; "
        f"returned to world HUD: {'yes' if report.returned_home else 'no'}.",
    ]
    if report.reason:
        lines.append(f"Stopped: {report.reason}")
    lines.extend(report.notes)
    return "\n".join(lines)
