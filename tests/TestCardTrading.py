"""Wax Seals and selling Informants on the English client."""
import unittest
from unittest import mock

from src.cardgame import advise, market, owned, seals, worth
from src.cardgame.errors import CardGameExit
from tests.TestCardGameRunner import EnglishTableTests, L, RunnerTestBase, hand_cards

# Effect texts as OCR read them on the live English client.
LIVE = {
    "Data Leak": "Double your Insider Info to a maximum of 20.",
    "Ascension": "Apply the Seize Insignia to 2 cards of your choice. (Seize Insignia: +30 Chips)",
    "Empowerment": "Apply the Bellow Insignia to 2 selected cards of your choice. (Bellow Insignia: +4 Integrity)",
    "Offering": "Apply the Sacrifice Insignia to 1 card of your choice. (Sacrifice Insignia: 2× Integrity, with a "
                "25% chance of this card being destroyed when played)",
    "Deterrence": "Apply Fear to 1 card of your choice. (Fear: +50 Chips)",
    "Ingratiation": "Apply Delight to 1 card of your choice. (Delight: 1.5× Integrity)",
}
OTHER = {
    "Decay": "Destroy up to 2 selected cards.",
    "Spout Wings": "Transform up to 3 cards into Feather cards.",
    "Alchemy": "Apply the Morph Insignia to 1 card of your choice. (Morph Insignia: Counts as any suit)",
    "Disappearance": "Apply the Lurk Insignia to 1 card of your choice. (Lurk Insignia: 1.5× Integrity while this "
                     "card is in your hand)",
}


def card(name, **extra):
    return dict(id="named", name=name, **extra)


class SealRuleTests(unittest.TestCase):
    def test_live_texts(self):
        for title, text in LIVE.items():
            self.assertEqual(seals.name(title, text), title)
            self.assertEqual(seals.name(title, text.replace(" ", "")), title)
            self.assertIsNone(seals.name("Decay", text))
            self.assertIsNone(market.english_shop.card(title, text, market.LAGER)[0], title)
        for title, text in OTHER.items():
            self.assertIsNone(seals.name(title, text), title)
        self.assertIsNone(seals.name("Deterrence", LIVE["Deterrence"].replace("50", "5")))

    def test_what_is_worth_its_price(self):
        early, late = dict(cur_round="1/12"), dict(cur_round="5/12")
        self.assertTrue(seals.wanted(early, "Ascension", 3, 10))
        self.assertFalse(seals.wanted(late, "Ascension", 3, 10))
        self.assertTrue(seals.wanted(late, "Ingratiation", 7, 20))
        self.assertFalse(seals.wanted(late, "Ingratiation", 7, 6))
        self.assertEqual([seals.wanted(late, seals.LEAK, 4, money) for money in (11, 12, 30, 72)],
                         [False, True, True, False])

    def test_marks_change_the_score_of_scoring_cards_only(self):
        st = dict(levels={}, knowers=[], enhanced=True)
        pair = ["KM", "KR", "3S"]
        plain = advise.evaluate(pair, st)
        st["marks"] = {"KM": {"blue": 30}, "KR": {"mult": 2}, "3S": {"red": 4}}
        marked = advise.evaluate(pair, st)
        self.assertEqual(marked["传闻"], plain["传闻"] + 30)
        self.assertEqual(marked["可信度"], plain["可信度"] * 2)

    def test_targets_are_unmarked_cards_of_the_best_play(self):
        cards = ["AM", "9R", "9S", "4F", "2M"]
        st = dict(levels={}, knowers=[], disc=2)
        self.assertEqual(seals.targets("Ascension", cards, st), [2, 3])
        st["marks"] = {"9R": {"blue": 30}}
        self.assertIn(3, seals.targets("Deterrence", cards, st))


class SwapRuleTests(unittest.TestCase):
    HELD = [card("双子之冠"), card("长风之冠"), card("首秀"), card("偶数至上"), card("奇巧之冠")]

    def swap(self, held, offer=("加冕", card("加冕"), 5), rnd="6/12", money=60):
        return worth.best_swap(dict(knowers=held, cur_round=rnd, levels={}), [offer], money)

    def test_a_clearly_better_offer_replaces_a_weak_card(self):
        gain, index, offer = self.swap(self.HELD)
        self.assertGreater(gain, 0)
        self.assertEqual(offer[0], "加冕")
        self.assertIn(index, range(5))

    def test_no_swap(self):
        self.assertIsNone(self.swap([dict(k, fate=True) for k in self.HELD]))
        self.assertIsNone(self.swap([card(owned.UNKNOWN), card("奸细", mult=1.3), card("挑剔")]))
        self.assertIsNone(self.swap(self.HELD, money=4))
        self.assertIsNone(self.swap(self.HELD, rnd="12/12"))
        grown = [card("双射之冠", red=160), dict(card("同盟"), id="alliance"), card("亲与爱")]
        self.assertIsNone(self.swap(grown, ("金月之冠", card("金月之冠"), 4)))


class SellTests(RunnerTestBase):
    TWIN = "This Informant gains +8 Integrity if the cards played include a One Pair. Current Integrity +56"

    def seller(self, tip, sells=True, pill="4 | Sell"):
        self.state = dict(held=2, open=False)

        def shop():
            lines = [dict(line, t=line["t"].replace("2/5", f"{self.state['held']}/5")) for line in EnglishTableTests.SHOP]
            if self.state["open"] and pill:
                lines.append(L(pill, 480, 343))
            return lines

        def click(_, x, y):
            if (x, y) == owned.slot_centers(2)[1]:
                self.state["open"] = True
            elif (x, y) == (480, 343) and self.state["open"]:
                self.state.update(open=False, held=1 if sells else 2)
            else:
                self.state["open"] = False
        self.s.set_page(EnglishTableTests.SHOP, click)
        r = self.new_runner(mode="pilot", sell_informants=True)
        r._look()
        r.st["knowers"] = [card("首秀"), card("双射之冠", red=56)]
        self.s.ocr_handler = lambda frame: shop() if frame.shape == (1080, 1920, 3) else (
            [L(tip[0], 130, 26), L(tip[1], 120, 80, x=20)] if self.state["open"] else [])
        return r

    def test_sold_only_when_the_tooltip_names_the_card(self):
        r = self.seller(("Twin Crown", self.TWIN))
        self.assertTrue(owned.sell(r, 1, 2))
        self.assertEqual([k["name"] for k in r.st["knowers"]], ["首秀"])

    def test_nothing_is_sold(self):
        spy = "This Informant gains x0.3 Integrity with each face card that is destroyed. Current Integrity x1.3"
        for tip, pill in ((("Spy", spy), "4 | Sell"), (("Twin Crown", self.TWIN), None),
                          (("Twin Crown", self.TWIN + " Fate: Cannot be sold or destroyed."), "4 | Sell")):
            r = self.seller(tip, pill=pill)
            self.s.clicks.clear()
            self.assertFalse(owned.sell(r, 1, 2))
            self.assertNotIn((480, 343), [c[:2] for c in self.s.clicks])
            self.assertEqual(len(r.st["knowers"]), 2)

    def test_an_unconfirmed_sale_is_not_booked_and_not_repeated(self):
        r = self.seller(("Twin Crown", self.TWIN), sells=False)
        self.assertFalse(owned.sell(r, 1, 2))
        self.assertEqual([c[:2] for c in self.s.clicks].count((480, 343)), 1)
        self.assertEqual(len(r.st["knowers"]), 2)
        self.assertTrue(r.st["recheck_owned"])


class SealUseTests(RunnerTestBase):
    """A small model of the table: seal slot, Use pill, card choice, Confirm."""

    def start(self, title="Ascension", confirm="Confirm", works=True, pill="Use"):
        g = self.g = dict(held=1, page="table")
        table = [line for line in EnglishTableTests.table() if not line["t"].startswith("Wax")]

        def lines(frame):
            if frame.shape != (1080, 1920, 3):
                return []
            count = [L(f"Wax Seals: {g['held']}/2", 1610, 345)]
            if g["page"] == "choice":
                return count + [L("Cancel", 700, 989), L(confirm, 1210, 989), L("Informants: 0/5", 325, 141),
                                L("Opponent: 300", 1800, 157), L("Integrity", 1066, 149)]
            tip = [L(title, 1330, 300, x=1260), L("3 | Sell", 1610, 342)] if g["page"] == "tip" else count
            return table + tip + ([L(pill, 1610, 397)] if g["page"] == "tip" and pill else [])

        def click(_, x, y):
            if g["page"] == "table" and (x, y) == (1608, 275):
                g["page"] = "tip"
            elif g["page"] == "tip" and abs(y - 397) < 4:
                g["page"] = "choice"
            elif g["page"] == "choice" and (x, y) == (1210, 989):
                if works:
                    g.update(page="table", held=g["held"] - 1)
            elif g["page"] == "choice" and (x, y) == (700, 989) or g["page"] == "tip":
                g["page"] = "table"
        self.s.set_page([], click)
        self.s.ocr_handler = lines
        r = self.new_runner(mode="pilot", use_seals=True)
        r._look()
        r.st.update(cur_round="3/6", disc=3, plays=3, marks={}, seal_skip=None, seal_fails=0)
        self.hand = hand_cards(5)
        r._hand = mock.Mock(side_effect=lambda stable=True: (self.s.frame, [dict(c) for c in self.hand]))
        r._select = mock.Mock()
        return r

    def use(self, r):
        return seals.use_on_hand(r, r._look(), self.hand)

    def clicked(self, x, y):
        return (x, y) in [c[:2] for c in self.s.clicks]

    def test_a_seal_is_used_and_remembered(self):
        r = self.start()
        self.assertTrue(self.use(r))
        self.assertEqual(self.g, dict(held=0, page="table"))
        self.assertEqual(len(r.st["marks"]), 2)
        self.assertEqual(set(map(str, r.st["marks"].values())), {"{'blue': 30}"})
        self.assertFalse(self.use(r))

    def test_use_is_found_below_sell(self):
        r = self.start(pill=None)
        self.assertTrue(self.use(r))
        self.assertEqual(self.g["held"], 0)
        self.assertFalse(self.clicked(1610, 342))

    def test_doubt_cancels_and_keeps_the_seal(self):
        cases = (dict(confirm="Replenish"), dict(), dict())
        for number, case in enumerate(cases):
            r = self.start(**case)
            if number == 1:
                r._select.side_effect = CardGameExit("选中不符")
            if number == 2:
                hands = iter([hand_cards(4)])
                r._hand.side_effect = lambda stable=True: (None, next(hands))
            self.s.clicks.clear()
            self.assertTrue(self.use(r))
            self.assertEqual(self.g, dict(held=1, page="table"))
            self.assertFalse(self.clicked(1210, 989))
            self.assertEqual(r.st["marks"], {})
            self.assertFalse(self.use(r))  # Not again in this round.

    def test_an_unanswered_confirm_is_not_booked(self):
        r = self.start(works=False)
        self.assertTrue(self.use(r))
        self.assertEqual([c[:2] for c in self.s.clicks].count((1210, 989)), 1)
        self.assertFalse(r.st.get("marks"))
        self.assertEqual(self.g["page"], "table")

    def test_an_unknown_seal_is_left_alone(self):
        r = self.start(title="Decay")
        self.assertTrue(self.use(r))
        self.assertEqual(self.g, dict(held=1, page="table"))
        self.assertFalse(self.use(r))

    def test_off_by_default(self):
        r = self.start()
        r.use_seals = False
        self.s.clicks.clear()
        self.assertFalse(self.use(r))
        self.assertEqual(self.s.clicks, [])


class ShopTests(RunnerTestBase):
    """Whole shop visits with full slots."""

    def shop(self, offer, held, money=40, full=True, **options):
        title, text, price = offer
        g = self.g = dict(money=money, held=len(held), seals=0, sold=False, open=None, used=False)
        slots = len(held) if full else len(held) + 1

        def lines(frame):
            if frame.shape != (1080, 1920, 3):
                if g["open"] is None:
                    return []
                return [L("Vogue", 130, 26, x=20), L("+3 Integrity", 120, 80, x=20)]
            out = [L("Table Service", 530, 250), L(f"Informants: {g['held']}/{slots}", 323, 231),
                   L("Next Round", 1203, 967), L("Integrity", 900, 90), L("Purchase", 1426, 698)]
            if g["open"] is None:
                out.append(L(f"Wax Seals: {g['seals']}/2", 1608, 435))
            if not g["sold"]:
                out += [L(title, 650, 309, x=604), L(text, 760, 345, x=602), L(f"{price} Purchase", 862, 476)]
            if g["open"] == "seal":
                out += [L("Data Leak", 1330, 380, x=1260), L("2 | Sell", 1608, 432), L("Use", 1608, 487)]
            return out

        def click(_, x, y):
            if (x, y) == (857, 476) and not g["sold"]:
                g.update(sold=True, money=g["money"] - price)
                g["seals" if title in seals.SEALS else "held"] += 1
            elif (x, y) == (1608, 365) and g["seals"]:
                g["open"] = "seal"
            elif (x, y) == (1608, 487) and g["open"] == "seal":
                g.update(open=None, used=True, seals=0, money=g["money"] + min(20, g["money"]))
            else:
                g["open"] = None
        self.s.set_page([], click)
        self.s.ocr_handler = lines
        r = self.new_runner(mode="pilot", **options)
        r._look()
        r.st.update(knowers=held, cur_round="3/12")
        r._money = lambda: g["money"]
        r._price = lambda at: 99
        self.assertTrue(r._shop(r._look()))
        return r

    CORONATION = ("Coronation", "K and Q cards grant 2x Integrity during scoring.", 5)

    def test_full_slots_sell_then_buy(self):
        held = [dict(k) for k in SwapRuleTests.HELD]

        def sell(r, index, count):
            r.st["knowers"].pop(index)
            self.g["held"] -= 1
            return True
        with mock.patch.object(owned, "sell", side_effect=sell) as sold:
            r = self.shop(self.CORONATION, held, sell_informants=True)
        sold.assert_called_once()
        self.assertEqual(len(r.st["knowers"]), 5)
        self.assertEqual(r.st["knowers"][-1]["name"], "加冕")

    def test_full_slots_without_the_option_only_advance(self):
        r = self.shop(self.CORONATION, [dict(k) for k in SwapRuleTests.HELD])
        self.assertEqual(self.g["money"], 40)
        self.assertEqual(self.s.clicks, [])
        self.assertEqual(len(r.st["knowers"]), 5)

    def test_a_failed_sale_buys_nothing(self):
        with mock.patch.object(owned, "sell", return_value=False):
            self.shop(self.CORONATION, [dict(k) for k in SwapRuleTests.HELD], sell_informants=True)
        self.assertEqual(self.g["money"], 40)

    def test_seals_are_bought_with_full_and_with_free_slots(self):
        for full in (True, False):
            r = self.shop(("Ascension", LIVE["Ascension"], 3), [card("首秀")], money=20, full=full, use_seals=True)
            self.assertEqual((self.g["seals"], self.g["money"]), (1, 17))
            self.assertIn("Ascension", r.st["owned"])
            self.assertEqual(len(r.st["knowers"]), 1)

    def test_data_leak_is_used_at_once(self):
        r = self.shop(("Data Leak", LIVE["Data Leak"], 4), [card("首秀")], money=20, use_seals=True)
        self.assertTrue(self.g["used"])
        self.assertEqual(self.g["money"], 32)
        self.assertFalse(r.st["leak_held"])

    def test_a_seal_that_is_not_known_is_never_bought(self):
        self.shop(("Decay", OTHER["Decay"], 3), [card("首秀")], money=60, use_seals=True, sell_informants=True)
        self.assertEqual(self.g["money"], 60)


if __name__ == "__main__":
    unittest.main()
