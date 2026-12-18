"""Optional sign-in and mailbox modules for Daily Automation.

Sign-in uses visible Chinese labels and its existing OCR flow.  The mailbox
uses calibrated visual evidence for its icon-only envelope shortcut and for
the enabled/disabled claim-all control, because OCR cannot distinguish the
greyed button from a bright one.  Both modules require repeated fresh readings,
leave a durable guard before clicking, and verify the result before closing it.
"""
from src.daily_extras_reader import DailyExtrasReader
from src.daily_rewards import DailyRewardsRunner, RewardsError
from src.daily_rewards_reader import gray


class DailyExtrasRunner(DailyRewardsRunner):
    """Claim one ready sign-in card, then an explicit mailbox claim-all action."""

    SECTIONS = ("signin", "mail")
    SECTION_LABELS = {"signin": "开幕签到", "mail": "邮件"}

    def __init__(self, session, reader=None, stability_timeout=8.0, poll=.35,
                 sections=None, gateway=None, report_unselected=True):
        if reader is None:
            reader = DailyExtrasReader(task=getattr(session, "task", None))
        super().__init__(
            session, reader=reader, stability_timeout=stability_timeout, poll=poll,
            sections=sections, gateway=gateway, report_unselected=report_unselected,
        )

    # ---- navigation -------------------------------------------------
    def _confirmed_extra(self, read, reason):
        """Wait for a known page state to repeat; unknown is not a state."""
        deadline = self._clock() + self.timeout
        previous = None
        while self._clock() < deadline:
            self._check()
            value = read(self._capture())
            if value is not None and value.kind != "unknown":
                if value == previous:
                    return value
                previous = value
            else:
                previous = None
            self._wait(self.poll)
        self._save_frame("extras-unknown")
        raise RewardsError(reason, code="extras_unknown")

    def _open_main_menu(self):
        """Press Esc once in the world; a second Esc during the animation closes it."""
        self._press("esc")
        for _ in range(8):
            self._wait(.35)
            if self.reader.is_menu(gray(self._capture())):
                return

    def _open_extra(self, kind):
        """Reach a recognized sign-in or mailbox page without blind coordinates."""
        detect = self.reader.signin if kind == "signin" else self.reader.mail
        missing = unknown = 0
        for _ in range(20):
            image = self._free_capture()
            if detect(image) is not None:
                return
            if self.reader.scene(image) == "got":
                self._dismiss_got()
                continue
            # Prefer the hub tab before testing the world HUD: newer clients can
            # keep the world keycaps visible underneath a full-screen hub.
            if kind == "signin":
                tab = self.reader.signin_tab(image)
                if tab is not None:
                    self._click(*tab)
                    self._wait(.6)
                    continue
                if self.reader.english_events(image):
                    missing += 1
                    if missing >= 4:
                        raise RewardsError("This sign-in event is not in City Events.",
                                           code="signin_absent")
                    self._wait(.5)
                    continue
            if self.reader.is_menu(gray(image)):
                point = self.reader.menu_entry(image, kind)
                if point is None:
                    raise RewardsError(
                        f"The game menu is open but the {'activity' if kind == 'signin' else 'mail'} "
                        "entry was not unambiguous; stopped without input.",
                        code="extras_menu",
                    )
                self._click(*point)
                self._wait(.6)
                continue
            if self._is_world(image):
                self._open_main_menu()
                continue
            # A page that is still opening looks unknown: look twice before closing it.
            unknown += 1
            if unknown % 3:
                self._wait(.5)
                continue
            # Other full-screen panels: close one layer and re-observe.
            self._press("esc")
            self._wait(.55)
        raise RewardsError(
            f"Could not open the {'开幕签到' if kind == 'signin' else '邮件'} page; "
            "stopped without claiming.",
            code=f"{kind}_page",
        )

    # ---- 开幕签到 ---------------------------------------------------
    def _signin(self):
        self._note("Daily extras · 开幕签到 (daily sign-in)")
        self.reader.signin_page = "opening"
        outcome = self._claim_signin()
        if self.reader.english_events(self._capture()):
            # The English hub has a second daily sign-in of its own.
            self.reader.signin_page = "fortnight"
            second = self._claim_signin()
            self._note(f"Opening Sign In: {outcome}; Fortnight of Deduction: {second}")
            if second == "claimed" or outcome == "not_available":
                outcome = second
        self.report.sections["signin"] = outcome
        self._ensure_home()

    def _claim_signin(self):
        try:
            self._open_extra("signin")
        except RewardsError as exc:
            if exc.code == "signin_absent":
                return "not_available"
            raise
        before = self._confirmed_extra(
            self.reader.signin,
            "开幕签到 page was not confirmed twice; stopped without claiming.",
        )
        if before.kind == "ready":
            self._note("开幕签到 · claim the single 待领取 daily reward")
            self._claim("signin", "开幕签到 daily reward", *before.point)
            return self._finish_signin(before)
        return "already_done" if before.kind == "done" else "waiting"

    def _finish_signin(self, before):
        deadline = self._clock() + max(self.timeout, 10.0)
        receipt = False
        while self._clock() < deadline:
            self._check()
            image = self._capture()
            if self.reader.scene(image) == "got":
                if not receipt:
                    self._verified("receipt_overlay", "已获得 shown after claiming 开幕签到")
                    receipt = True
                self._dismiss_got()
                continue
            after = self.reader.signin(image)
            if after is not None and after.kind in ("done", "waiting"):
                self._verified("signin_state_changed", "the ready 开幕签到 card changed state")
                self._note(f"开幕签到 · {before.kind} → {after.kind}")
                return "claimed"
            self._wait(self.poll)
        if receipt:
            # The receipt is stronger evidence than a small footer OCR read.
            return "claimed"
        raise RewardsError(
            "开幕签到 claim was not confirmed by a receipt or a changed card state; "
            "check it manually before the next run.",
            code="signin_unconfirmed",
        )

    # ---- 邮件 -------------------------------------------------------
    def _mail(self):
        self._note("Daily extras · 邮件 (mailbox claim-all only)")
        self._open_extra("mail")
        before = self._confirmed_extra(
            self.reader.mail,
            "Mailbox state was not confirmed twice; stopped without claiming.",
        )
        if before.kind == "ready":
            self._note("邮件 · " + before.label)
            self._claim("mail", before.label, *before.point)
            outcome = self._finish_mail()
        else:
            outcome = "already_done" if before.kind == "done" else "nothing_confirmed"
        self.report.sections["mail"] = outcome
        self._ensure_home()

    def _finish_mail(self):
        """Require a receipt or two unchanged frames with the claim action gone."""
        deadline = self._clock() + max(self.timeout, 10.0)
        previous = after = None
        while self._clock() < deadline:
            self._check()
            image = self._capture()
            if self.reader.scene(image) == "got":
                self._verified("receipt_overlay", "已获得 shown after mailbox claim-all")
                self._dismiss_got()
                return "claimed"
            after = self.reader.mail(image)
            if after is not None and after.kind in ("done", "idle"):
                if after == previous:
                    self._verified("claim_control_changed",
                                   f"mailbox claim control disappeared or became {after.kind}")
                    return "claimed"
                previous = after
            else:
                previous = None
            self._wait(self.poll)
        if after is not None and after.label == "Claim All":
            # Unread mail without attachments keeps its red dot. Claim All is free
            # and harmless to repeat, so this must not block later runs.
            self._verified("claim_all_no_effect", "the mailbox stayed open without a receipt")
            return "nothing_to_claim"
        raise RewardsError(
            "邮件 claim-all was not confirmed by a receipt or a vanished claim control; "
            "the guard stays closed until you check it manually.",
            code="mail_unconfirmed",
        )
