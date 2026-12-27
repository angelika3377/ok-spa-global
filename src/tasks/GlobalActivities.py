"""Experimental English agenda helpers. No purchases or refills."""
from src.tasks.BureauTasks import BureauTask
from src.task_icons import task_icon
from src.daily_rewards import DailyRewardsRunner, TaskRewardsSession, RewardsError
from src.daily_rewards_reader import VITALITY_TARGETS
from src.global_activities import missing_target, weekly_card, weekly_chances, button
from src import gauntlet


class AgendaTask(BureauTask):
    def open_session(self):
        return TaskRewardsSession(self)

    def read(self, runner, fn, reason, seconds=18):
        return runner._stable(lambda img: fn(runner.reader.words(img, 0, 0, 1280, 701, .75, 1.5)),
                              reason, timeout=seconds)


class TrainingTargetTask(AgendaTask):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = "Training Target (EN)"
        self.icon = task_icon("daily")
        self.description = ("Open Training Target with a missing amount and activity in the same row. "
                            "Preview by default. Optional single run costs 30 Vitality.")
        self.default_config.update({"Run once for 30 Vitality": False})

    def play(self, session):
        r = DailyRewardsRunner(session)
        for page in range(4):
            name = self.read(r, lambda rows: missing_target(rows, VITALITY_TARGETS),
                             "Open Training Target first.")
            if name != "scroll":
                break
            if page == 3:
                return "No supported missing item confirmed on the visible pages."
            r._check()
            session.scroll(773, 448, -1)
            r._wait(.8)
        if not self.config.get("Run once for 30 Vitality", False):
            return f"Missing material source: {name}. Preview only."
        session.combat_tasks()
        r.vitality_target, r.vitality_mode, r.remaining = name, "x1", 30
        r._press("esc")
        r._run_gauntlet_card(name, True, from_target=True)
        return r.report.notes[-1] if r.report.notes else name


class WeeklyBossTask(AgendaTask):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = "Weekly Boss - Case Review (EN)"
        self.icon = task_icon("battle")
        self.description = ("Open Detective's Gauntlets. Verify the course, travel and approach. "
                            "Starting with your current party and claiming the reward are off by default.")
        self.default_config.update({"Boss": "The Eternal and the Ephemeral", "Auto Battle": False,
                                    "Start with Current Party": False,
                                    "Claim Weekly Reward for 60 Vitality": False})
        self.config_description.update({
            "Start with Current Party": "Press Start Battle on the Partners page.",
            "Claim Weekly Reward for 60 Vitality": "Claims once per run. Never refills.",
        })

    def play(self, session):
        r = DailyRewardsRunner(session)
        name = self.config.get("Boss", "").strip()
        if name not in ("The Eternal and the Ephemeral", "Farewells and Cinders"):
            raise RewardsError("Choose The Eternal and the Ephemeral or Farewells and Cinders.")
        r._click(*self.read(r, lambda rows: button(rows, "Detectives Gauntlets", 0, 0, 350, 90)
                            and button(rows, "Case Review", 160, 190, 368, 570),
                            "Open Detective’s Gauntlets first."))
        r._click(*self.read(r, lambda rows: weekly_card(rows, name), "Boss and cost 60 not confirmed."))
        r._click(*self.read(r, lambda rows: button(rows, name, 880, 0, 1279, 100)
                            and button(rows, "Fast Travel", 914, 610, 1279, 700),
                            "Check the selected boss on the map."))
        def approach(rows):
            if not button(rows, name, 330, 75, 800, 310):
                return None
            if button(rows, "F", 602, 340, 650, 410):
                return "enter" if button(rows, "Start Gauntlet", 660, 340, 860, 410) else None
            if button(rows, "Case Review", 420, 110, 746, 320):
                return "walk"
        for step in range(7):
            if self.read(r, approach, "Move to the weekly boss marker.", 180 if not step else 10) == "enter":
                r._press("f")
                break
            if step == 6:
                raise RewardsError("No matching interaction prompt.")
            r._check()
            session.step_forward()
        entry = self.read(r, lambda rows: button(rows, name, 0, 0, 460, 90)
                          and button(rows, "Cost 60", 980, 560, 1240, 640)
                          and button(rows, "Enter Gauntlet", 935, 625, 1260, 700),
                          "Check boss entry and cost manually.")
        if not self.config.get("Auto Battle", False):
            return "Boss ready. Start manually."
        claim = bool(self.config.get("Claim Weekly Reward for 60 Vitality", False))
        if claim:
            chances = self.read(r, lambda rows: (n,) if (n := weekly_chances(rows)) is not None else None,
                                "Weekly Reward Chances Left could not be read.")[0]
            if not chances:
                return "No weekly rewards left. Nothing started."
            balance = r._stable(lambda img: gauntlet.wallet(r.reader, img, (1060, 15, 1180, 64)),
                                "Vitality could not be read.")
            if balance < 60:
                return f"Not enough Vitality ({balance}). Nothing started, no refill."
        tasks = session.combat_tasks()
        r._click(*entry)
        if self.config.get("Start with Current Party", False):
            r._click(*self.read(r, lambda rows: button(rows, "Partners", 40, 20, 220, 70)
                                and button(rows, "Start Battle", 1000, 620, 1260, 680),
                                "The Partners page was not confirmed.", 60))
        else:
            r._note("Choose your party and start the fight within three minutes.")
        r.in_gauntlet = r.weekly = True
        opened = r._fight(tasks)
        if not claim:
            return "Check weekly rewards manually. No automatic claim."
        return self.claim(r, name, opened)

    def claim(self, r, name, opened):
        """Spend 60 Vitality once, on the dialog that shows this price."""
        if opened != "receipt":
            if opened is None:
                r._press("f")
            balance, point = r._stable(lambda img: gauntlet.weekly_dialog(r.reader, img),
                                       "The 60 Vitality claim was not confirmed. Nothing spent.", timeout=20)
            if balance < 60:
                raise RewardsError("Not enough Vitality. Nothing spent, no refill.")
            r._claim("weekly", f"{name} (60 Vitality)", *point)
        confirm = r._stable(lambda img: gauntlet.weekly_receipt(r.reader, img),
                            "The weekly reward receipt was not confirmed. Not claiming again.", timeout=60)
        r._verified("gauntlet_complete")
        r._click(*confirm)
        try:
            r._stable(lambda img: True if r._is_world(img) else None, "", timeout=60)
        except RewardsError as exc:
            if exc.code in ("stopped", "foreground"):
                raise
            r._save_frame("weekly-after-confirm")
            return "Weekly reward claimed. Leave the gauntlet yourself."
        return "Weekly reward claimed."
