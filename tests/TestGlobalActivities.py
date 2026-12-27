import unittest
from unittest.mock import Mock, patch

from src.global_activities import monthly_claim, missing_target, weekly_card
from src.cardgame.market import next_goal, offers
from src.cardgame.runner import english_label
from src.cardgame.shop import CardGameShop
from src.redeem_codes import classify_redemption_text


class GlobalActivities(unittest.TestCase):
    def test_purchase_guard(self):
        rows = [("Luna’s Grace", .4, .3), ("Tap to claim", .5, .9)]
        self.assertEqual(monthly_claim(rows), (.5, .9))
        self.assertIsNone(monthly_claim(rows + [("Renew", .7, .8)]))
        self.assertIsNone(monthly_claim(rows[1:]))

    def test_target(self):
        rows = [("Training Target", 150, 45), ("Funds Gathering", 580, 294)]
        self.assertEqual(missing_target(rows+[("3/4", 800, 293)], ["Funds Gathering"]), "Funds Gathering")
        for value in ("4/4", "4/1", "3/?"):
            self.assertEqual(missing_target(rows+[(value, 800, 293)], ["Funds Gathering"]), "scroll")

    def test_weekly(self):
        name = "Farewells and Cinders"
        rows = [(name, 550, 213), ("Go", 640, 310)]
        self.assertIsNone(weekly_card(rows, name))
        self.assertEqual(weekly_card(rows+[("60", 560, 310)], name), (640, 310))
        self.assertIsNone(weekly_card(rows+[("60", 815, 310)], name))

    def test_next(self):
        r = Mock(st={}, _english=False)
        r._look.return_value = [{"t": english_label(s)} for s in ("Table Service", "Informants (5/5)", "Next")]
        self.assertTrue(CardGameShop(r).run([]))
        r._stable_money.assert_not_called()
        r._click.assert_not_called()
        self.assertEqual(len(r.st["knowers"]), 5)

    def test_unreadable_insider_info_moves_on_in_english(self):
        lines = [{"t": english_label(s)} for s in ("Table Service", "Informants: 2/5", "Next Round")]
        for english, expected in ((True, True), (False, False)):
            r = Mock(st={}, _english=english)
            r._look.return_value = lines
            r._stable_money.return_value = None
            with patch("src.cardgame.shop.owned.due", return_value=False):
                self.assertIs(CardGameShop(r).run([]), expected)
            r._click.assert_not_called()

    def test_unknown_informants_each_take_a_slot(self):
        held = {"knowers": [{"name": "未知知情者"}] * 6, "slots": 6}
        lines = [{"t": s, "x": x, "cx": x + 40, "cy": y} for s, x, y in (
            ("Frost Crown", 1144, 309), ("Snowflake cards grant", 1144, 339),
            ("+3 Integrity during scoring.", 1144, 359), ("Fear: +50 Chips", 1144, 393), ("5 Purchase", 1370, 476))]
        self.assertEqual(offers(held, lines), [])
        held["knowers"] = held["knowers"][:2]
        self.assertEqual([row[1] for row in offers(held, lines)], ["霜雪之冠"])

    def test_history(self):
        st = {"cur_round": "2/5", "targets": {"5": {"2": 150, "3": 450}}}
        self.assertEqual(next_goal(st), (150, 450))
        st["cur_round"] = "2/6"
        self.assertIsNone(next_goal(st))

    def test_code_status(self):
        for text, expected in [("Redemption successful!", "success"), ("Code has expired", "expired"),
                               ("Code already used", "already_used"), ("Confirm", "unknown")]:
            self.assertEqual(classify_redemption_text(text), expected)

    def test_global_guide(self):
        from src.redeem_codes import parse_online_codes
        page = """The following Silver Palace codes can be redeemed for rewards:
        <ul><li><strong>SILVERGIFT</strong> &ndash; 2 books</li></ul>
        <h2>Expired</h2><li>OLD123 - 3 coins</li>"""
        self.assertEqual(parse_online_codes(page), ["SILVERGIFT"])
