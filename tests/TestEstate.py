import unittest
from dataclasses import replace

from src.estate import (ASSIST, CITY, ESC, ESTATE, HOME, INCOME, MENU, ONE_KEY, REPORT,
                        UNKNOWN, EstateAction,
                        EstateReading, EstateRun, EstateSession, EstateView, delta)


def read(page, buttons=None, **values):
    return EstateReading(EstateView(page=page, **values), buttons or {})


READY = read(ESTATE, {INCOME: (370, 116)}, amount=(33, 0), rate=(1, 0),
             balance=(90, 40), available=True)
RECEIPT = read(ESTATE, amount=(0, 0), rate=(1, 0), balance=(123, 40), cooldown=298)


class Driver:
    def __init__(self, test, **options):
        self.test = test
        self.run = EstateRun(0.0, **options)
        self.now = 0.0
        self.actions = []

    def tick(self, reading, step=0.1):
        self.now += step
        action = self.run.tick(reading, self.now)
        if action is not None:
            self.actions.append(action)
        return action

    def stable(self, reading):
        self.tick(reading)
        return self.tick(reading)

    def go_to_estate(self, estate=READY):
        self.assert_action(self.stable(read(HOME)), "key", ESC, HOME)
        self.assert_action(self.stable(read(MENU, {"城中动向": (400, 587)})),
                           "click", "城中动向", MENU)
        self.assert_action(self.stable(read(CITY, {"地产": (500, 580)})),
                           "click", "地产", CITY)
        return self.stable(estate)

    def return_main(self):
        self.assert_action(self.stable(read(CITY)), "key", ESC, CITY)
        self.assert_action(self.stable(read(MENU)), "key", ESC, MENU)
        self.test.assertIsNone(self.stable(read(HOME)))
        self.test.assertTrue(self.run.home)

    def assert_action(self, action, kind, target, source):
        self.test.assertIsNotNone(action)
        self.test.assertEqual((action.kind, action.target, action.source), (kind, target, source))
        return action


PROMPT = {ASSIST: (1838, 170)}
COOLDOWN = read(ESTATE, amount=(5, 0), rate=(1, 0), balance=(90, 40), cooldown=125)
COOLDOWN_PROMPT = read(ESTATE, PROMPT, amount=(5, 0), rate=(1, 0), balance=(90, 40), cooldown=125)
ASSIST_REPORT = read(REPORT, {ONE_KEY: (1214, 991)})


class TestEstateAssist(unittest.TestCase):
    def open_report(self, driver):
        driver.assert_action(driver.go_to_estate(COOLDOWN_PROMPT), "click", ASSIST, ESTATE)

    def test_slow_property_ocr_does_not_block_assistance(self):
        driver = Driver(self, read_only=False, step_timeout=90)
        ready = read(ESTATE, {INCOME: (370, 116)}, amount=(90071, 3400), rate=(53, 2),
                     balance=(469217, 170932), available=True)
        driver.go_to_estate(ready)
        paid = read(ESTATE, PROMPT, amount=(1, 0), rate=(53, 2),
                    balance=(559294, 174332), cooldown=298)
        driver.tick(paid, step=7)
        later = replace(paid, view=replace(paid.view, cooldown=296))
        driver.assert_action(driver.tick(later, step=2), "click", ASSIST, ESTATE)
        self.assertTrue(driver.run.confirmed)
        driver.assert_action(driver.stable(ASSIST_REPORT), "click", ONE_KEY, REPORT)
        driver.assert_action(driver.stable(COOLDOWN), "key", ESC, ESTATE)
        driver.return_main()
        self.assertEqual(sum(a.target == INCOME for a in driver.actions), 1)

    def test_waiting_cannot_turn_an_unexplained_credit_into_a_receipt(self):
        driver = Driver(self, read_only=False, step_timeout=90)
        driver.go_to_estate(read(ESTATE, {INCOME: (370, 116)}, amount=(100, 40),
                                 rate=(53, 2), balance=(1000, 1000), available=True))
        for t in (1, 2, 15, 30):
            paid = read(ESTATE, PROMPT, amount=(0, 0), rate=(53, 2),
                        balance=(1106, 1040), cooldown=300-t)
            self.assertIsNone(driver.tick(paid, step=t))
        self.assertFalse(driver.run.confirmed)

    def test_assist_is_claimed_while_income_is_on_cooldown(self):
        driver = Driver(self, read_only=False)
        self.open_report(driver)
        driver.assert_action(driver.stable(ASSIST_REPORT), "click", ONE_KEY, REPORT)
        driver.assert_action(driver.stable(COOLDOWN), "key", ESC, ESTATE)
        driver.return_main()
        self.assertEqual(driver.run.outcome, "skipped")
        self.assertTrue(driver.run.assist_done)
        self.assertFalse(any(a.target == INCOME for a in driver.actions))

    def test_assist_follows_a_verified_income_claim(self):
        driver = Driver(self, read_only=False)
        prompting = EstateReading(READY.view, {**READY.buttons, **PROMPT})
        driver.assert_action(driver.go_to_estate(prompting), "click", INCOME, ESTATE)
        receipt = EstateReading(RECEIPT.view, PROMPT)
        driver.assert_action(driver.stable(receipt), "click", ASSIST, ESTATE)
        driver.assert_action(driver.stable(ASSIST_REPORT), "click", ONE_KEY, REPORT)
        driver.assert_action(driver.stable(RECEIPT), "key", ESC, ESTATE)
        driver.return_main()
        self.assertEqual(driver.run.outcome, "verified")
        self.assertTrue(driver.run.succeeded)

    def test_read_only_never_opens_the_assist_report(self):
        driver = Driver(self, read_only=True)
        driver.assert_action(driver.go_to_estate(COOLDOWN_PROMPT), "key", ESC, ESTATE)

    def test_unconfirmed_income_does_not_open_the_assist_report(self):
        driver = Driver(self, read_only=False)
        driver.go_to_estate()
        odd = read(ESTATE, PROMPT, amount=(0, 0), rate=(1, 0), balance=(99, 40), cooldown=298)
        driver.stable(odd)
        driver.assert_action(driver.tick(odd, step=11), "key", ESC, ESTATE)
        self.assertEqual(driver.run.outcome, "unconfirmed")

    def test_lost_clicks_are_repeated_only_on_the_same_page_then_left(self):
        driver = Driver(self, read_only=False)
        self.open_report(driver)
        self.assertIsNone(driver.stable(COOLDOWN_PROMPT))
        for _ in range(2):
            driver.assert_action(driver.tick(COOLDOWN_PROMPT, step=2), "click", ASSIST, ESTATE)
            driver.tick(COOLDOWN_PROMPT)
        driver.assert_action(driver.tick(COOLDOWN_PROMPT, step=2), "key", ESC, ESTATE)
        driver.return_main()
        self.assertEqual(driver.run.outcome, "assist_unconfirmed")
        self.assertFalse(driver.run.succeeded)

    def test_report_without_a_unique_button_is_closed_without_a_click(self):
        driver = Driver(self, read_only=False)
        self.open_report(driver)
        blank = read(REPORT, {ONE_KEY: None})
        self.assertIsNone(driver.stable(blank))
        driver.assert_action(driver.tick(blank, step=11), "key", ESC, REPORT)
        driver.assert_action(driver.stable(COOLDOWN), "key", ESC, ESTATE)
        driver.return_main()
        self.assertEqual(driver.run.outcome, "assist_unconfirmed")

    def test_unknown_reward_screen_gets_one_escape_and_then_counts_as_claimed(self):
        driver = Driver(self, read_only=False)
        self.open_report(driver)
        driver.stable(ASSIST_REPORT)
        self.assertIsNone(driver.stable(read(UNKNOWN)))
        driver.assert_action(driver.tick(read(UNKNOWN), step=11), "key", ESC, UNKNOWN)
        driver.assert_action(driver.stable(COOLDOWN), "key", ESC, ESTATE)
        driver.return_main()
        self.assertEqual(driver.run.outcome, "skipped")

    def test_screen_that_stays_unknown_stops_after_that_one_escape(self):
        driver = Driver(self, read_only=False)
        self.open_report(driver)
        driver.stable(ASSIST_REPORT)
        for _ in range(12):
            driver.tick(read(UNKNOWN), step=6)
        self.assertTrue(driver.run.finished)
        self.assertEqual(driver.run.outcome, "assist_unconfirmed")
        self.assertEqual(sum(a.source == UNKNOWN for a in driver.actions), 1)

    def test_prompt_still_shown_after_quick_assist_is_not_a_success(self):
        driver = Driver(self, read_only=False)
        self.open_report(driver)
        driver.stable(ASSIST_REPORT)
        self.assertIsNone(driver.stable(COOLDOWN_PROMPT))
        driver.assert_action(driver.tick(COOLDOWN_PROMPT, step=11), "key", ESC, ESTATE)
        self.assertEqual(driver.run.outcome, "assist_unconfirmed")


class TestEstateRun(unittest.TestCase):
    def test_unreadable_income_leaves_without_click_and_returns_home(self):
        driver = Driver(self)
        unknown = EstateReading(EstateView(ESTATE), reason="claim_labels_unreadable")
        action = driver.go_to_estate(unknown)
        self.assertEqual((action.kind, action.target), ("key", ESC))
        driver.return_main()
        self.assertEqual(driver.run.outcome, "skipped")
        self.assertFalse(any(a.target == INCOME for a in driver.actions))

    def test_unreadable_income_cannot_clear_a_pending_claim(self):
        driver = Driver(self)
        driver.go_to_estate()
        unknown = EstateReading(EstateView(ESTATE), reason="claim_labels_unreadable")
        self.assertIsNone(driver.stable(unknown))
        self.assertEqual(driver.run.pending, INCOME)
        self.assertFalse(driver.run.confirmed)
    def test_stalled_menu_retries_once_only_on_same_target(self):
        driver = Driver(self)
        menu = read(MENU, {"城中动向": (448, 596)})
        first = driver.stable(menu)
        self.assertEqual(first.kind, "click")
        self.assertIsNone(driver.stable(menu))
        self.assertIsNone(driver.tick(read(MENU), step=4.5))
        self.assertEqual(driver.tick(menu), first)
        self.assertIsNone(driver.tick(menu, step=5))
        self.assertIsNone(driver.tick(menu, step=1))
        self.assertEqual(len(driver.actions), 2)

    def test_delta_never_guesses_missing_values(self):
        old = EstateView(ESTATE, balance=(90, None))
        new = EstateView(ESTATE, balance=(123, 42))
        self.assertEqual(delta(old, new), (None, None))

    def test_full_exact_claim_is_verified_and_returns_home(self):
        driver = Driver(self, read_only=False)

        claim = driver.go_to_estate()
        self.assertIsNotNone(claim)
        self.assertEqual((claim.kind, claim.target, claim.point, claim.source),
                         ("click", INCOME, (370, 116), ESTATE))
        self.assertEqual(driver.run.before, READY.view)
        self.assertEqual(driver.run.pending, INCOME)

        # The action reset the stability session: the first frame after it is not enough.
        self.assertIsNone(driver.tick(RECEIPT))
        self.assertEqual(driver.run.pending, INCOME)
        self.assertFalse(driver.run.confirmed)
        self.assertEqual(driver.tick(RECEIPT).target, ESC)
        self.assertIsNone(driver.run.pending)
        self.assertTrue(driver.run.confirmed)
        self.assertEqual(driver.run.outcome, "verified")
        self.assertEqual(driver.run.after, RECEIPT.view)
        self.assertEqual(sum(action.target == INCOME for action in driver.actions), 1)

        driver.return_main()
        self.assertTrue(driver.run.finished)
        self.assertTrue(driver.run.succeeded)
        self.assertIn("matching the preview", driver.run.report())
        self.assertTrue(driver.run.report().endswith("Returned to the main screen."))

    def test_stable_feed_requires_unchanged_frames_and_sane_cooldown(self):
        driver = Driver(self, read_only=False, step_timeout=30.0)
        driver.stable(read(HOME))
        self.assertIsNone(driver.tick(read(MENU, {"城中动向": (400, 587)})))
        self.assertEqual(driver.tick(read(MENU, {"城中动向": (400, 587)})).target, "城中动向")
        driver.tick(read(CITY, {"地产": (500, 580)}))
        self.assertEqual(driver.tick(read(CITY, {"地产": (500, 580)})).target, "地产")
        driver.tick(READY)
        self.assertIsNotNone(driver.tick(READY))

    def test_stable_ready_tolerates_ticking_numbers_but_not_incomplete_frames(self):
        session = EstateSession()
        view = READY.view
        self.assertFalse(session.feed(view, 0.0))
        ticking = replace(view, amount=(35, 0), balance=(91, 40))
        self.assertTrue(session.feed(ticking, 1.0))

        partial = replace(view, amount=(None, 0))
        self.assertFalse(session.feed(partial, 2.0))
        self.assertFalse(session.feed(replace(view, amount=(36, 0)), 3.0))
        self.assertTrue(session.feed(replace(view, amount=(37, 0)), 4.0))

        changed_rate = replace(view, rate=(2, 0))
        self.assertFalse(session.feed(changed_rate, 5.0))
        self.assertFalse(session.feed(view, 6.0))
        self.assertTrue(session.feed(ticking, 7.0))

    def test_tick_accepts_ready_income_whose_amount_ticked_up(self):
        driver = Driver(self, read_only=False)
        driver.assert_action(driver.stable(read(HOME)), "key", ESC, HOME)
        driver.assert_action(driver.stable(read(MENU, {"城中动向": (400, 587)})),
                             "click", "城中动向", MENU)
        driver.assert_action(driver.stable(read(CITY, {"地产": (500, 580)})),
                             "click", "地产", CITY)

        self.assertIsNone(driver.tick(READY))
        newer = replace(READY, view=replace(READY.view, amount=(34, 0), balance=(91, 40)))
        action = driver.tick(newer)
        self.assertEqual((action.kind, action.target, action.point), ("click", INCOME, (370, 116)))
        self.assertEqual(driver.run.before, newer.view)

    def test_incomplete_ready_frame_does_not_end_the_run(self):
        driver = Driver(self, read_only=False)
        driver.assert_action(driver.stable(read(HOME)), "key", ESC, HOME)
        driver.assert_action(driver.stable(read(MENU, {"城中动向": (400, 587)})),
                             "click", "城中动向", MENU)
        driver.assert_action(driver.stable(read(CITY, {"地产": (500, 580)})),
                             "click", "地产", CITY)
        self.assertIsNone(driver.tick(READY))

        partial = replace(READY, view=replace(READY.view, amount=(None, 0)))
        self.assertIsNone(driver.tick(partial))
        self.assertFalse(driver.run.finished)
        self.assertIsNone(driver.tick(replace(READY, view=replace(READY.view, amount=(35, 0)))))
        action = driver.tick(replace(READY, view=replace(READY.view, amount=(36, 0))))
        self.assertEqual((action.kind, action.target), ("click", INCOME))
        self.assertEqual(driver.run.outcome, None)

    def test_skip_on_cooldown_leaves_without_claim_and_returns(self):
        driver = Driver(self, read_only=False)
        waiting = read(ESTATE, amount=(0, 0), rate=(1, 0), balance=(90, 40), cooldown=298)
        action = driver.go_to_estate(waiting)
        self.assertEqual((action.kind, action.target), ("key", ESC))
        self.assertEqual(driver.run.outcome, "skipped")
        self.assertFalse(any(a.target == INCOME for a in driver.actions))
        driver.return_main()
        self.assertTrue(driver.run.succeeded)
        self.assertIn("cooldown 04:58; skipped", driver.run.report())

    def test_read_only_previews_ready_income_without_claim(self):
        driver = Driver(self, read_only=True)
        action = driver.go_to_estate()
        self.assertEqual((action.kind, action.target), ("key", ESC))
        self.assertEqual(driver.run.outcome, "read_only")
        self.assertFalse(any(a.target == INCOME for a in driver.actions))
        self.assertIn("Nothing was submitted", driver.run.report())
        driver.return_main()
        self.assertTrue(driver.run.succeeded)

    def test_incomplete_rate_is_not_a_claim_and_returns(self):
        driver = Driver(self, read_only=False)
        incomplete = read(ESTATE, {INCOME: (370, 116)}, amount=(33, 0),
                          rate=(1, None), balance=(90, 40), available=True)
        action = driver.go_to_estate(incomplete)
        self.assertEqual((action.kind, action.target), ("key", ESC))
        self.assertEqual(driver.run.outcome, "not_ready")
        self.assertFalse(any(a.target == INCOME for a in driver.actions))
        driver.return_main()

    def test_conflicting_labels_stop_without_input(self):
        driver = Driver(self, read_only=False)
        conflict = read(ESTATE, {INCOME: (370, 116)}, amount=(33, 0), rate=(1, 0),
                        balance=(90, 40), available=True, cooldown=20, conflict=True)
        action = driver.go_to_estate(conflict)
        self.assertIsNone(action)
        self.assertTrue(driver.run.finished)
        self.assertEqual(driver.run.outcome, "state_conflict")
        self.assertFalse(any(a.target == INCOME for a in driver.actions))
        self.assertFalse(driver.run.succeeded)

    def test_unconfirmed_receipt_stops_and_never_retries_the_claim(self):
        driver = Driver(self, read_only=False, step_timeout=10.0)
        driver.go_to_estate()
        # Balance never changes: the click receipt is unproven.
        for _ in range(130):
            driver.tick(READY)
            if driver.run.returning:
                break
        self.assertTrue(driver.run.returning)
        self.assertEqual(driver.run.outcome, "unconfirmed")
        self.assertFalse(driver.run.succeeded)
        self.assertEqual(sum(a.target == INCOME for a in driver.actions), 1)
        self.assertFalse(driver.run.home)
        self.assertIn("no retry was made", driver.run.report())

    def test_unconfirmed_receipt_still_returns_home_as_a_failure(self):
        driver = Driver(self, read_only=False, step_timeout=10.0)
        driver.go_to_estate()
        wrong = replace(RECEIPT, view=replace(RECEIPT.view, balance=(500, 40)))
        driver.tick(wrong)
        action = driver.tick(wrong, step=11)
        self.assertEqual((action.kind, action.target), ("key", ESC))
        driver.return_main()
        self.assertTrue(driver.run.finished)
        self.assertFalse(driver.run.succeeded)
        self.assertEqual(driver.run.outcome, "unconfirmed")
        self.assertIn("Last reading: ordinary income", driver.run.report())
        self.assertEqual(sum(a.target == INCOME for a in driver.actions), 1)

    def _claim_at_a_high_rate(self, amount, seconds):
        driver = Driver(self, read_only=False, step_timeout=30.0)
        ready = read(ESTATE, {INCOME: (370, 116)}, amount=(145, 10), rate=(29, 2),
                     balance=(1000, 500), available=True)
        self.assertEqual(driver.go_to_estate(ready).target, INCOME)
        after = read(ESTATE, amount=amount, rate=(29, 2), balance=(1145, 510), cooldown=295)
        driver.tick(after, step=seconds)
        return driver, driver.tick(after)

    def test_income_that_accrued_again_after_the_claim_is_accepted(self):
        for amount, seconds in (((2, 0), 5), ((5, 0), 10)):
            with self.subTest(amount=amount):
                driver, action = self._claim_at_a_high_rate(amount, seconds)
                self.assertEqual((action.kind, action.target), ("key", ESC))
                self.assertEqual(driver.run.outcome, "verified")

    def test_more_income_than_the_rate_allows_is_not_a_receipt(self):
        for amount in ((20, 0), (2, 9), (None, 0)):
            with self.subTest(amount=amount):
                driver, action = self._claim_at_a_high_rate(amount, 5)
                self.assertIsNone(action)
                self.assertFalse(driver.run.confirmed)

    def test_exact_receipt_needs_zeroed_amount_and_cooldown(self):
        driver = Driver(self, read_only=False, step_timeout=10.0)
        driver.go_to_estate()
        no_cooldown = read(ESTATE, amount=(0, 0), rate=(1, 0), balance=(123, 40),
                           cooldown=None, available=False)
        for _ in range(130):
            driver.tick(no_cooldown)
            if driver.run.finished:
                break
        self.assertEqual(driver.run.outcome, "unconfirmed")
        self.assertEqual(sum(a.target == INCOME for a in driver.actions), 1)

    def _run_one_extra(self, accept):
        driver = Driver(self, read_only=False, accept_one_extra=accept)
        ready = read(ESTATE, {INCOME: (370, 116)}, amount=(33, 5), rate=(1, 1),
                     balance=(90, 40), available=True)
        driver.go_to_estate(ready)
        more = replace(RECEIPT, view=replace(RECEIPT.view, amount=(0, 0), rate=(1, 1),
                                              balance=(124, 45), cooldown=297))
        driver.tick(more)  # first frame after the action; the stability session was reset
        self.assertFalse(driver.run.finished)
        more = replace(more, view=replace(more.view, cooldown=296))
        return driver, driver.tick(more)

    def test_one_extra_column_is_rejected_by_default(self):
        driver, action = self._run_one_extra(False)
        self.assertEqual((action.kind, action.target), ("key", ESC))
        self.assertEqual(driver.run.outcome, "unconfirmed")
        self.assertFalse(driver.run.confirmed)
        self.assertFalse(driver.run.succeeded)
        self.assertIn("one extra", driver.run.report())
        self.assertEqual(sum(a.target == INCOME for a in driver.actions), 1)

    def test_one_extra_column_requires_explicit_opt_in(self):
        driver, action = self._run_one_extra(True)
        self.assertEqual((action.kind, action.target), ("key", ESC))
        self.assertEqual(driver.run.outcome, "verified")
        self.assertTrue(driver.run.confirmed)
        self.assertIn("accepted by config", driver.run.report())

    def test_slow_loading_and_cutscenes_pause_the_navigation_and_step_clocks(self):
        driver = Driver(self, read_only=False, navigate_timeout=3.0, step_timeout=2.0,
                        loading_timeout=60.0)
        driver.assert_action(driver.stable(read(HOME)), "key", ESC, HOME)
        # Far longer than both the 3 s navigation and the 2 s step timeout:
        # unreadable loading/cutscene frames must not end the run or send input.
        for _ in range(300):
            self.assertIsNone(driver.tick(read(UNKNOWN)))
        self.assertFalse(driver.run.finished)
        driver.assert_action(driver.stable(read(MENU, {"城中动向": (400, 587)})),
                             "click", "城中动向", MENU)
        for _ in range(300):
            self.assertIsNone(driver.tick(read(UNKNOWN)))
        self.assertFalse(driver.run.finished)
        driver.assert_action(driver.stable(read(CITY, {"地产": (500, 580)})),
                             "click", "地产", CITY)
        for _ in range(300):
            self.assertIsNone(driver.tick(read(UNKNOWN)))
        self.assertFalse(driver.run.finished)
        action = driver.stable(READY)
        self.assertEqual((action.kind, action.target), ("click", INCOME))
        # The receipt wait is paused as well while a cutscene covers the page.
        for _ in range(300):
            self.assertIsNone(driver.tick(read(UNKNOWN)))
        self.assertFalse(driver.run.finished)
        self.assertIsNone(driver.tick(RECEIPT))
        action = driver.tick(RECEIPT)
        self.assertEqual((action.kind, action.target), ("key", ESC))
        self.assertEqual(driver.run.outcome, "verified")
        self.assertTrue(driver.run.confirmed)
        self.assertEqual(sum(a.target == INCOME for a in driver.actions), 1)
        self.assertEqual(driver.run.report().count("Timed out"), 0)

    def test_loading_budget_ends_a_run_that_never_becomes_readable(self):
        driver = Driver(self, read_only=False, navigate_timeout=3.0, step_timeout=2.0,
                        loading_timeout=20.0)
        driver.stable(read(HOME))
        for _ in range(190):
            driver.tick(read(UNKNOWN))
        self.assertFalse(driver.run.finished)  # 19 s of loading is still allowed
        for _ in range(15):
            driver.tick(read(UNKNOWN))
            if driver.run.finished:
                break
        self.assertTrue(driver.run.finished)
        self.assertEqual(driver.run.outcome, "timeout")
        self.assertIn("No readable MENU page for 20s", driver.run.report())
        self.assertFalse(any(a.target == INCOME for a in driver.actions))
        self.assertEqual(sum(a.kind == "key" for a in driver.actions), 1)  # only the HOME Esc

    def test_unreadable_start_screen_gets_a_recovery_escape_after_the_grace(self):
        driver = Driver(self, read_only=False, recover_after=3.0, loading_timeout=60.0)

        def next_recovery(limit):
            for _ in range(limit):
                action = driver.tick(read(UNKNOWN))
                if action is not None:
                    return action
            return None

        action = next_recovery(40)
        self.assertEqual((action.kind, action.target, action.source), ("key", ESC, UNKNOWN))
        self.assertTrue(action.recovery)
        self.assertEqual(len(driver.actions), 1)
        # Another full grace period passes before any further recovery input.
        for _ in range(25):
            self.assertIsNone(driver.tick(read(UNKNOWN)))
        self.assertEqual(len(driver.actions), 1)
        action = next_recovery(10)
        self.assertEqual((action.kind, action.target), ("key", ESC))
        self.assertEqual(len(driver.actions), 2)
        # Once the main screen is readable the normal flow resumes.
        driver.assert_action(driver.stable(read(HOME)), "key", ESC, HOME)


if __name__ == "__main__":
    unittest.main()
