"""On-demand English activities using OK-SPA capture and input only."""
import cv2
from ok import Logger

from src.coffee.adapter import CoffeeSession
from src.coffee.engine import CoffeeExit
from src.diagnostic_log import record_diagnostic
from src.foreground_session import redact_uid
from src.hotel.entry import DIFFICULTIES, LEVELS, MANUAL
from src.hotel.session import HotelExit, HotelSession, ocr_rows
from src.task_icons import task_icon
from src.tasks.foreground import ForegroundGuard
from src.tasks.MyBaseTask import MyBaseTask
from src.task_control import is_task_cancel

logger = Logger.get_logger(__name__)


class BureauTask(ForegroundGuard, MyBaseTask):
    def run(self):
        session = self.open_session()
        try:
            if self._uses_background_input():
                raise RuntimeError("Select foreground input for this activity.")
            message = self.play(session) or "Finished"
        except Exception as exc:
            if is_task_cancel(exc):
                raise
            message = redact_uid(str(exc))
            if not isinstance(exc, (RuntimeError, CoffeeExit, HotelExit)):
                logger.exception(exc)
                message = (f"{self.name} stopped after {type(exc).__name__}; "
                           "check the game screen before retrying.")
            self.info_set("Task Result", message)
            self.log_warning(message, notify=True)
            record_diagnostic(self, "task_outcome", outcome="stopped", result=False, error=message)
            return False
        finally:
            close = getattr(session, "close", None)
            if callable(close):
                close()
        self.info_set("Task Result", message)
        self.log_info(message, notify=True)
        record_diagnostic(self, "task_outcome", outcome="finished", result=True)
        return True

    def open_session(self):
        return CoffeeSession(self)


class AutoPeakTask(BureauTask):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = "Coffeehouse - Peak Service (EN)"
        self.icon = task_icon("coffee")
        self.description = ("Start in the world or Coffeehouse menu. Plays Peak Service and claims "
                            "chests at 2 Free Time each, respecting the reserve. English 16:9.")
        self.default_config.update({"Free Time Reserve": 0, "Maximum Shifts": 1})

    def play(self, session):
        from src.coffee.peak import Peak
        reserve = int(self.config.get("Free Time Reserve", 0))
        shifts = int(self.config.get("Maximum Shifts", 1))
        if not 0 <= reserve <= 300 or not 1 <= shifts <= 50:
            raise RuntimeError("Set reserve to 0-300 and maximum shifts to 1-50.")
        runner = Peak(session, reserve, shifts)
        runner.run()
        if not runner.claims:
            return "Peak Service: not enough Free Time above the reserve, nothing was played."
        return f"Peak Service: rewards of {runner.claims} shift(s) claimed."


class AutoStandardTask(BureauTask):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = "Coffeehouse - Standard Service (EN)"
        self.icon = task_icon("coffee")
        self.description = ("Start in the world or Coffeehouse menu. Plays the open stages that have no coffee "
                            "beans yet and claims each reward once for the Free Time shown on the stage. "
                            "Free Time is never refilled. English 16:9.")
        self.default_config.update({"Free Time Reserve": 0, "Maximum Stages": 7})

    def play(self, session):
        from src.coffee.standard import STAGES, Standard
        reserve = int(self.config.get("Free Time Reserve", 0))
        stages = int(self.config.get("Maximum Stages", 7))
        if not 0 <= reserve <= 300 or not 1 <= stages <= len(STAGES):
            raise RuntimeError("Set reserve to 0-300 and maximum stages to 1-7.")
        return Standard(session, reserve, stages).run()


class AutoHotelTask(BureauTask):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = "Hilbert's Hotel (EN)"
        self.icon = task_icon("estate")
        self.description = (
            "Turn on Auto Battle and start inside a room, or choose a level under Check In and start in the "
            "world, the menu or the hotel lobby. Fights, picks reward cards, "
            "answers random events and walks to the next door, up to the last room. English 16:9. "
            "With the options off it never buys, spends Vitality, checks out or ends a lost stay.")
        self.default_config.update({
            "Check In": MANUAL,
            "Difficulty": "Current",
            "Avoid Elite Rooms": True,
            "Buy in Shops": False,
            "Claim Incentives with Vitality": False,
            "Check Out at the End": False,
            "Retries After a Lost Fight": 0,
            "Claim Free Weekly Rewards": False,
        })
        self.config_type.update({
            "Check In": {"type": "drop_down", "options": [MANUAL, *LEVELS]},
            "Difficulty": {"type": "drop_down", "options": list(DIFFICULTIES)},
        })
        self.config_description.update({
            "Check In": "Level to check in to through City Events. Stops when a stay is unfinished "
                        "or the hotel has no team.",
            "Difficulty": "Used when the task checks in. Current keeps the difficulty selected in the game.",
            "Avoid Elite Rooms": "Choose an elite door only when there is no other door.",
            "Buy in Shops": "Spend this stay's Hospitality Vouchers. Off: shops are only closed with Esc.",
            "Claim Incentives with Vitality": "Claim the Check-In Incentives in the last room (2x, else 1x). "
                                              "Vitality is never refilled.",
            "Check Out at the End": "Finish the stay. Off: the task stops in the last room.",
            "Retries After a Lost Fight": "0-3. Ends the lost stay and checks in again. Needs a level under Check In.",
            "Claim Free Weekly Rewards": "Weekly Earnings and Points Exchange, in the lobby after checking out. "
                                         "Needs Check Out at the End.",
        })

    def open_session(self):
        return HotelSession(self)

    def play(self, session):
        from src.daily_rewards_reader import HEIGHT, WIDTH, RewardsReader, gray
        from src.hotel.entry import EntryOptions
        from src.hotel.runner import HotelOptions
        from src.hotel.stay import MAX_RETRIES, play_stay
        from src.hotel.vision import HotelVision
        level = self.config.get("Check In", MANUAL)
        difficulty = self.config.get("Difficulty", "Current")
        if level != MANUAL and (level not in LEVELS or difficulty not in DIFFICULTIES):
            raise RuntimeError("Choose a level and a difficulty for the hotel from the lists.")
        retries = int(self.config.get("Retries After a Lost Fight", 0))
        if not 0 <= retries <= MAX_RETRIES:
            raise RuntimeError(f"Set Retries After a Lost Fight to 0-{MAX_RETRIES}.")
        if retries and level == MANUAL:
            raise RuntimeError("Retries After a Lost Fight needs a level under Check In.")
        claim_free = self.config.get("Claim Free Weekly Rewards") is True
        check_out = self.config.get("Check Out at the End") is True
        if claim_free and not check_out:
            raise RuntimeError("Claim Free Weekly Rewards needs Check Out at the End.")
        options = HotelOptions(
            avoid_elite=bool(self.config.get("Avoid Elite Rooms", True)),
            buy_in_shops=self.config.get("Buy in Shops") is True,
            claim_with_vitality=self.config.get("Claim Incentives with Vitality") is True,
            check_out=check_out,
            end_lost_stay=retries > 0,
        )
        entry = None
        if level != MANUAL:
            session.combat_tasks()  # Without Auto Battle the stay must not even start.
            entry = EntryOptions(level, difficulty)
        reader = RewardsReader(self)

        def in_world(frame):
            return reader.world(gray(cv2.resize(frame, (WIDTH, HEIGHT), interpolation=cv2.INTER_AREA)))

        return play_stay(session, HotelVision(lambda crop: ocr_rows(self, crop)), options, in_world,
                         entry, retries=retries, claim_free=claim_free)
