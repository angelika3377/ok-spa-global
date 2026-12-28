"""Reading the held Informants in the English shop, and resetting a selection."""
import unittest
from unittest import mock

import numpy as np

from src.cardgame import owned
from src.cardgame.errors import CardGameExit
from tests.TestCardGameRunner import EnglishTableTests, L, RunnerTestBase

TWIN = "This Informant gains +8 Integrity if the cards played include a One Pair. Current Integrity +56"


class RecordTests(unittest.TestCase):
    def test_cards_counters_and_editions(self):
        for title, text, expected in (
            ("Twin Crown", TWIN, dict(name="双射之冠", red=56)),
            ("Solitary Crown", "This Informant gains +4 Integrity for every 1 unscored cards played. "
             "Current Integrity +13 Delight: 1.5× Integrity. Fate: Cannot be sold or destroyed.",
             dict(name="孤行之冠", red=13, joy=1.5, fate=True)),
            ("Consecutive Crown", "Gain +60 Chips if the cards played include a Straight. Fear: +50 Chips.",
             dict(name="承继之冠", blue=50)),
            ("Solitary Crown", "This Informant gains +4 Integrity for every 1 unscored cards played. "
             "Current Integrity +9 Fate: Cannot be sold or destroyed", dict(name="孤行之冠", red=9, fate=True)),
            ("Spy", "This Informant gains x0.3 Integrity with each face card that is destroyed. Current Integrity x1.6",
             dict(name="奸细", mult=1.6)),
            ("Betrayal", "This Informant gains +5 Chips for every 1 face cards discarded. Current Chips +1,035",
             dict(name=owned.UNKNOWN, title="Betrayal", blue=1035)),
        ):
            self.assertEqual(owned.record(title, text), dict(id="named", **expected), title)
            self.assertEqual(owned.record(title, text.replace(" ", "")), dict(id="named", **expected), title)

    def test_a_growing_card_without_a_clear_counter_is_refused(self):
        base = TWIN.split(" Current")[0]
        for text in (base, base + " Current Integrity", base + " Current Chips +5", base + " Current Integrity x5",
                     base + " Current Integrity +1O", base + " Current Integrity +O5"):
            self.assertIsNone(owned.record("Twin Crown", text), text)

    def test_tooltip_ignores_sell_rarity_and_the_offers_behind(self):
        def row(text, x, cy):
            return dict(t=text, x=x, cy=cy)
        lines = [row("4 | Sell", 460, 292), row("Twin Crown", 500, 316), row("Uncommon", 510, 340),
                 row("This Informant gains", 434, 370), row("+8 Integrity", 434, 392), row("Solo Lager", 602, 380)]
        self.assertEqual(owned.tooltip(lines, 278), ("Twin Crown", "This Informant gains +8 Integrity"))
        self.assertIsNone(owned.tooltip(lines, 100))

    def test_slots(self):
        self.assertEqual(owned.slot_centers(6)[::5], [(340, 278), (340, 548)])
        self.assertEqual(owned.slot_centers(3)[2], (340, 408))
        self.assertEqual(owned.slot_centers(9), [])


class ShopReadingTests(RunnerTestBase):
    TIPS = [("Twin Crown", TWIN), ("Spy", "This Informant gains x0.3 Integrity with each face card "
                                            "that is destroyed. Current Integrity x1.3")]

    def shop_runner(self, tips):
        self.s.set_page(EnglishTableTests.SHOP)
        r = self.new_runner(mode="pilot", pilot_idle_timeout=2.0)
        r._look()
        self.assertTrue(r._english)
        r.st["knowers"] = [dict(id="named", name=owned.UNKNOWN) for _ in range(2)]

        def ocr(frame):
            if frame.shape == (1080, 1920, 3):
                return [dict(line) for line in EnglishTableTests.SHOP]
            spots = [y for x, y, _ in self.s.clicks if x == owned.SLOT_X]
            tip = tips[owned.slot_centers(2).index((owned.SLOT_X, spots[-1]))] if spots else None
            return [L(tip[0], 130, 26), L(tip[1], 120, 80, x=20)] if tip else []
        self.s.ocr_handler = ocr
        return r

    def test_a_match_joined_late_gets_its_cards(self):
        r = self.shop_runner(self.TIPS)
        self.assertTrue(owned.due(r))
        self.assertTrue(owned.refresh(r, 2))
        self.assertEqual([(k["name"], k.get("red"), k.get("mult")) for k in r.st["knowers"]],
                         [("双射之冠", 56, None), ("奸细", None, 1.3)])
        self.assertEqual([c[:2] for c in self.s.clicks], [*owned.slot_centers(2), owned.EMPTY])
        self.assertFalse(owned.due(r))

    def test_an_unreadable_slot_keeps_the_old_list(self):
        r = self.shop_runner([self.TIPS[0], None])
        before = list(r.st["knowers"])
        self.assertFalse(owned.refresh(r, 2))
        self.assertEqual(r.st["knowers"], before)
        self.assertEqual(self.s.clicks[-1][:2], owned.EMPTY)
        self.assertEqual(r.st["owned_fails"], 1)

    def test_shop_reads_before_it_goes_on(self):
        r = self.shop_runner(self.TIPS)
        with mock.patch.object(r, "_stable_money", return_value=None):
            self.assertTrue(r.shop.run([]))
        self.assertEqual(r.st["knowers"][0]["name"], "双射之冠")

    def test_known_cards_are_not_clicked(self):
        r = self.shop_runner(self.TIPS)
        r.st["knowers"] = [dict(id="named", name="首秀")] * 2
        self.assertFalse(owned.due(r))
        r.st["recheck_owned"] = True
        self.assertTrue(owned.due(r))
        r._english = False
        self.assertFalse(owned.due(r))


class ResetTests(RunnerTestBase):
    def run_reset(self, hands):
        r = self.new_runner()
        steps = iter(hands)
        last = [hands[-1]]

        def hand(stable=True):
            last[0] = next(steps, last[0])
            return np.zeros((2, 2, 3)), last[0]
        with mock.patch.object(r, "_hand", side_effect=hand):
            r.pilot._reset_selection(350, 813)
        return r

    UP = [dict(card="9M", y=840, selected=True)]
    FLAT = [dict(card="9M", y=900, selected=False)]

    def test_waits_until_the_cards_lie_flat(self):
        self.run_reset([self.UP, self.UP, self.FLAT, self.FLAT])
        self.assertEqual(len(self.s.clicks), 1)

    def test_a_lost_click_is_repeated_once(self):
        with self.assertRaises(CardGameExit):
            self.run_reset([self.UP])
        self.assertEqual(len(self.s.clicks), 2)


if __name__ == "__main__":
    unittest.main()
