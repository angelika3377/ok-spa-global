from src.hotel.session import GlobalSession, ocr_rows
from src.riding import COURSES, run_race
from src.task_icons import task_icon
from src.tasks.BureauTasks import BureauTask


class AutoRidingTask(BureauTask):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = "Royal Equestrian Tournament (EN)"
        self.icon = task_icon("battle")
        self.description = ("Open Recreational Pursuits or Activity Location. "
                            "Face the organizer after travel. The task presses F for the tournament and Take part. It confirms the course twice and selects Ready with your current rider and mount. "
                            "Steering begins on the race HUD. One race, English 16:9. Reward collection costs 25 energy and is on by default.")
        self.default_config.update({"Course": COURSES[0], "Loading Timeout (s)": 180,
                                    "Claim Rewards (25 Energy)": True})
        self.config_type["Course"] = {"options": list(COURSES)}

    def open_session(self):
        return GlobalSession(self)

    def play(self, session):
        course = self.config["Course"]
        timeout = int(self.config["Loading Timeout (s)"])
        if course not in COURSES or not 30 <= timeout <= 600:
            raise RuntimeError("Select a course and set the timeout to 30-600 seconds.")
        return run_race(session, lambda crop: ocr_rows(self, crop), course, timeout,
                        claim=self.config["Claim Rewards (25 Energy)"] is True)
