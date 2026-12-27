"""The 2.0x speed button of the card table, and the pointer after a discard."""
from unittest import mock

from src.cardgame import planner
from src.cardgame.runner import DISC_BTN, OPP_BOX, PLAY_BTN
from tests.TestCardGameRunner import EnglishTableTests, L, RunnerTestBase, hand_cards

BUTTON = (207, 58)
CENTER = (960, 540)


class SpeedTests(RunnerTestBase):
    def start(self, label="1.0x", works=True, lag=0.0, small=False, **options):
        g = self.g = dict(label=label, changed=None)
        table = EnglishTableTests.table()

        def lines(frame):
            if g["changed"] is not None and self.s.clock >= g["changed"]:
                g.update(label="2.0x", changed=None)
            if frame.shape == (120, 240, 3):  # The enlarged button.
                return [L(g["label"], 111, 54)] if g["label"] else []
            if frame.shape != (1080, 1920, 3):
                return []
            return table + ([L(g["label"], *BUTTON)] if g["label"] and not small else [])

        def click(_, x, y):
            if abs(x - BUTTON[0]) < 2 and abs(y - BUTTON[1]) < 2 and works:
                g["changed"] = self.s.clock + lag
        self.s.set_page([], click)
        self.s.ocr_handler = lines
        self.moves = []
        self.s.move = lambda x, y: self.moves.append((x, y, len(self.s.clicks)))
        options.setdefault("double_speed", True)
        r = self.new_runner(mode="pilot", **options)
        r._look()
        return r

    def step(self, r):
        return r.pilot._speed_up(r._look(), self.s.frame)

    def test_one_click_switches_to_double_speed(self):
        for lag, small in ((0.0, False), (1.0, False), (0.0, True)):
            r = self.start(lag=lag, small=small)
            self.s.clicks.clear()
            self.assertTrue(self.step(r))
            self.assertFalse(self.step(r))
            self.assertEqual([c[:2] for c in self.s.clicks], [BUTTON])
            self.assertEqual(self.moves, [(*CENTER, 1)])

    def test_double_speed_is_left_alone(self):
        r = self.start("2.0x")
        self.assertFalse(self.step(r))
        self.g["label"] = "1.0x"  # The player chose it later.
        self.assertFalse(self.step(r))
        self.assertEqual(self.s.clicks, [])

    def test_gives_up_without_stopping(self):
        r = self.start(works=False)
        self.assertEqual([self.step(r) for _ in range(4)], [True, True, False, False])
        self.assertEqual(len(self.s.clicks), 2)
        r = self.start(label=None)
        self.s.clicks.clear()
        self.assertEqual([self.step(r) for _ in range(3)], [False] * 3)
        self.assertEqual(self.s.clicks, [])

    def test_other_numbers_are_not_the_button(self):
        r = self.start(label=None)
        for line in (L("1.0x", 900, 500), L("x1.0", *BUTTON), L("11.0x", *BUTTON), L("30", *BUTTON)):
            self.assertIsNone(r.pilot._speed([line], None))

    def test_off_never_clicks(self):
        r = self.start(double_speed=False)
        self.assertFalse(self.step(r))
        self.assertEqual(self.s.clicks, [])

    def turn(self, action, label="2.0x"):
        r = self.start(label)
        r.st.update(cur_round="3/6", plays=3, disc=3, max_plays=3, max_disc=3,
                    verified_round="3/6", verified_target=300, balance_round="3/6")
        cards = hand_cards(5)
        r._hand = mock.Mock(side_effect=lambda stable=True: (self.s.frame, [dict(c) for c in cards]))
        r._num = mock.Mock(side_effect=lambda box: 300 if box == OPP_BOX else 0)
        r._select = mock.Mock()
        r._settle_action = mock.Mock(side_effect=lambda name: self.settled.append(list(self.moves)))
        self.settled = []
        best = {"牌型": "高牌", "分数": 5}
        self.s.clicks.clear()
        with mock.patch.object(planner, "choose", return_value=(action, [1], best)), \
             mock.patch("src.cardgame.pilot.hand_size", return_value=5), \
             mock.patch("src.cardgame.pilot.advise.gains", return_value={}), \
             mock.patch("src.cardgame.pilot.advise.with_growth", side_effect=lambda held, _: held):
            lines = r._look()
            r.pilot.hand(lines, dict(round="3/6", plays="3", discards="3"))
        return r

    def test_pointer_leaves_the_discard_button_before_the_wait(self):
        self.turn("discard")
        self.assertEqual([c[:2] for c in self.s.clicks], [DISC_BTN])
        self.assertEqual(self.settled, [[(*CENTER, 1)]])

    def test_playing_does_not_move_the_pointer(self):
        self.turn("play")
        self.assertEqual([c[:2] for c in self.s.clicks], [PLAY_BTN])
        self.assertEqual(self.settled, [[]])

    def test_speed_comes_before_any_card(self):
        r = self.turn("play", label="1.0x")
        self.assertEqual([c[:2] for c in self.s.clicks], [BUTTON])
        r._select.assert_not_called()
