"""Hilbert's Hotel: screen reading and decisions, without a game or an OCR engine."""
import unittest
from unittest.mock import Mock, patch

import cv2
import numpy as np

from src.hotel.runner import HotelOptions, HotelRunner, _view
from src.hotel.session import GlobalSession, HotelExit
from src.hotel.vision import (
    TEMPLATES, BeaconTarget, DoorTarget, HotelObservation as Obs, HotelVision, OcrBox, RewardCard, ShopCard,
    ShopScan, is_clerk_label,
)

DOOR_LINE = ("Select a room door to enter.", .10, .285)
PROGRESS = ("Progress 3/12", .08, .22)


class ScreenVision(HotelVision):
    """Vision whose OCR returns the given (text, x, y) words inside each asked region."""

    def __init__(self, *words):
        super().__init__(lambda crop: ())
        self.words = words

    def ocr_region(self, frame, x0, y0, x1, y1, max_w=960):
        return [OcrBox(t, .99, x, y, x - .02, y - .01, x + .02, y + .01)
                for t, x, y in self.words if x0 <= x <= x1 and y0 <= y <= y1]


FRAME = np.zeros((1080, 1920, 3), np.uint8)


def read(*words, menu=False, **kw):
    return ScreenVision(*words).classify(FRAME, cursor_visible=menu, **kw)


class HotelVisionTest(unittest.TestCase):
    def test_menus(self):
        for state, *words in (
                ("shop", ("Store", .06, .05)),
                ("shop", ("Catalyst Shop", .08, .05), ("Confirm", .85, .92)),
                ("card_select", ("Select Catalysts", .10, .05)),
                ("dismiss", ("Mementos Obtained", .5, .10)),
                ("settlement", ("Check Out", .1, .08), ("Weekly Earnings", .4, .4)),
                ("entrance", ("Extend Stay", .7, .9)),
                ("tally_confirm", ("Stay Summary", .5, .3)),
                ("pause_menu", ("Leave for Now", .5, .6)),
                ("stamina_topup", ("Replenish Vitality", .5, .3)),
                ("event", ("Random Event", .1, .08), ("Open the box", .78, .4)),
                ("unknown", ("Something else", .5, .5))):
            for spaces in (True, False):  # OCR often drops the spaces.
                seen = read(*((t if spaces else t.replace(" ", ""), x, y) for t, x, y in words), menu=True)
                self.assertEqual(seen.state, state, words)
                self.assertTrue(seen.menu)

    def test_defeat_page_needs_a_failure_text(self):
        lost = read(("Battle Failed", .5, .22), ("End and Tally", .4, .9), ("Try Again", .6, .9), menu=True)
        self.assertEqual((lost.state, lost.confirm_pos), ("defeat", (.4, .9)))
        lost = read(("Battle Failed", .5, .22), ("Exit", .4, .9), ("Try Again", .6, .9), menu=True)
        self.assertEqual((lost.state, lost.confirm_pos), ("defeat", (.4, .9)))
        for words in ((("Leave for Now", .1, .8), ("End and Tally", .1, .9)),
                      (("Battle Failed", .5, .2), ("Leave for Now", .1, .8), ("End and Tally", .1, .9))):
            self.assertEqual(read(*words, menu=True).state, "pause_menu")

    def test_buttons_that_end_a_lost_stay_are_read(self):
        for label in ("Finish & Check Out", "End and Tally"):
            page = read((label, .79, .91), ("Extend Stay", .91, .91), menu=True)
            self.assertEqual((page.state, page.confirm_pos), ("entrance", (.79, .91)))
        self.assertIsNone(read(("Check-In Incentives", .8, .4), ("Check In", .85, .91), menu=True).confirm_pos)
        popup = read(("Stay Summary", .3, .27), ("Tally now?", .5, .5), ("Confirm", .6, .7), menu=True)
        self.assertEqual((popup.state, popup.confirm_pos), ("tally_confirm", (.6, .7)))

    def test_incentives_popup_needs_its_own_button(self):
        words = (("Check-In Incentives", .5, .2), ("Use Vitality to receive rewards", .5, .3))
        popup = read(*words, ("Give Up", .3, .8), ("Claim (1x)", .5, .8), ("Claim (2x)", .7, .8), menu=True)
        self.assertEqual((popup.state, popup.claim_1x_pos, popup.claim_2x_pos), ("redeem_popup", (.5, .8), (.7, .8)))
        self.assertNotEqual(read(*words, ("Claim Rewards", .6, .5), menu=True).state, "redeem_popup")

    def test_event_never_offers_a_buying_button(self):
        seen = read(("Random Event", .1, .08), ("Give Up", .78, .3), ("Talk to him", .78, .5), menu=True)
        self.assertEqual(seen.click_pos, (.78, .5))

    def test_world(self):
        self.assertEqual(read(("04:43.68", .5, .05)).state, "battle")
        self.assertEqual(read(("Defeat all enemies", .10, .285)).state, "battle")
        prompt = read(("Start Battle", .6, .5))
        self.assertEqual((prompt.state, prompt.interact_label), ("start_prompt", "startbattle"))
        doors = read(DOOR_LINE, PROGRESS, ("Elite Battle", .3, .3), ("Supplies Shop", .7, .3))
        self.assertEqual((doors.state, doors.door.kind, doors.progress), ("select_door", "shop", "3/12"))
        self.assertEqual(read(DOOR_LINE, PROGRESS).state, "select_door")

    def test_shop_prompt_is_ignored_unless_shopping_was_asked_for(self):
        self.assertNotEqual(read(PROGRESS, ("Purchase", .6, .5)).state, "start_prompt")
        self.assertEqual(read(PROGRESS, ("Purchase", .6, .5), shop_prompt=True).interact_label, "purchase")

    def test_last_room_and_incentives(self):
        line = ("Interact to finish this run and tally the results.", .12, .285)
        self.assertTrue(read(line).final_room)
        stack = (line, ("Check Out", .6, .5), ("Check-In Incentives", .6, .55))
        self.assertEqual(read(*stack).interact_label, "checkout")
        wanted = read(*stack, redeem=True)
        self.assertEqual((wanted.interact_label, wanted.prompt_index), ("incentives", 1))

    def test_vitality_chest_on_the_way_is_not_the_last_room(self):
        """Room 5/12: the optional chest was taken for the last room and stopped a stay (26.12, 18:48)."""
        elite = (("Progress 5/12", .08, .20), ("Select a room door to enter.", .10, .285),
                 ("(Optional) Use Vitality to receive", .10, .32), ("rewards.", .05, .35),
                 ("Check-In Incentives", .6, .5), ("Combat", .6, .3))
        for search in (False, True):
            for cursor in (False, True):
                seen = read(*elite, menu=cursor, door_search=search, redeem=True)
                self.assertEqual((seen.state, seen.final_room, seen.objective), ("select_door", False, "door"))
                self.assertEqual(seen.door.kind, "battle")
        chest = read(*elite[:4], ("Claim Rewards", .6, .5))
        self.assertNotEqual(chest.state, "start_prompt")

    def test_floating_labels_do_not_count_as_prompt_rows(self):
        stack = (DOOR_LINE, ("Restore HP", .6, .5), ("Purchase", .6, .55))
        seen = read(*stack, shop_prompt=True)
        self.assertEqual((seen.interact_label, seen.prompt_index, seen.prompt_count), ("purchase", 1, 2))
        seen = read(DOOR_LINE, ("Restore HP", .47, .42), ("Purchase", .6, .55), shop_prompt=True)
        self.assertEqual((seen.interact_label, seen.prompt_index, seen.prompt_count), ("purchase", 0, 1))

    def test_last_room_signs_are_steering_targets(self):
        line = ("Interact to finish this run and tally the results.", .12, .285)
        seen = read(line, ("Check Out", .7, .2))
        self.assertEqual((seen.state, seen.beacon.kind, seen.beacon.nx), ("find_target", "lobby", .7))
        seen = read(line, ("Check Out", .7, .2), ("Check-In Incentives", .4, .2), redeem=True)
        self.assertEqual((seen.beacon.kind, seen.beacon.nx), ("reward", .4))
        self.assertIsNone(read(line, ("Check-In Incentives", .1, .30)).beacon)  # The left HUD is no sign.

    def test_last_room_pictograms_are_found_far_away(self):
        for kind, redeem in (("exit", False), ("gift", True)):
            picture = np.zeros((720, 1280, 3), np.uint8)
            sign = cv2.imread(str(TEMPLATES / f"h-{kind}.png"))
            sign = cv2.resize(sign, (round(sign.shape[1]*14/sign.shape[0]), 14), interpolation=cv2.INTER_AREA)
            height, width = sign.shape[:2]
            picture[200:200 + height, 500:500 + width] = sign
            vision = ScreenVision()
            self.assertIsNone(vision.final_beacon(picture, redeem))  # No caption below it.
            picture[203 + height:206 + height, 495:520] = 255
            self.assertAlmostEqual(vision.final_beacon(picture, redeem).nx, (500 + width/2)/1280, delta=.01)

    def test_combat_start_is_found_by_its_sign_not_by_blue_glow(self):
        line = ("Interact with the target to start battling.", .12, .285)
        glow = FRAME.copy()
        glow[420:560, 600:670] = (255, 190, 40)  # The character's blue hair.
        lost = ScreenVision(("Progress 12/12", .08, .2), line).classify(glow)
        self.assertEqual((lost.state, lost.beacon), ("find_target", None))
        seen = ScreenVision(("Progress 12/12", .08, .2), line, ("Boss Battle", .66, .3)).classify(glow)
        self.assertEqual((seen.state, seen.beacon.kind, seen.beacon.nx), ("approach_hourglass", "boss", .66))

    def test_party_portraits_are_no_hourglass(self):
        portrait = np.zeros((720, 1280, 3), np.uint8)
        portrait[480:540, 145:185] = (0, 0, 255)
        self.assertIsNone(ScreenVision().find_hourglass_beacon(portrait))

    def test_event_table_is_found_by_its_label(self):
        line = ("Interact with the target to start a random event.", .12, .285)
        self.assertEqual(read(line).state, "find_target")
        seen = read(line, ("andom event", .24, .03))
        self.assertEqual((seen.state, seen.beacon.kind), ("approach_hourglass", "event"))

    def test_shop_room_shows_the_clerk_and_later_only_the_exit(self):
        room = (DOOR_LINE, PROGRESS, ("Supplies Shop", .3, .2), ("Battle", .8, .3))
        self.assertTrue(any(map(is_clerk_label, read(*room, clerk=True).boxes)))
        self.assertEqual(read(DOOR_LINE, PROGRESS, ("Supplies Shop", .3, .2), skip_shop=True).door, None)
        self.assertEqual(read(*room, skip_shop=True).door.kind, "battle")
        picture = np.zeros((720, 1280, 3), np.uint8)
        scales = cv2.resize(cv2.imread(str(TEMPLATES / "h-shop.png")), None, fx=.5, fy=.5, interpolation=cv2.INTER_AREA)
        picture[200:217, 650:667] = scales
        picture[219:221, 650:667] = 255
        far = ScreenVision(DOOR_LINE, PROGRESS, ("Battle", .8, .3))
        self.assertEqual(far.classify(picture, clerk=True).door.kind, "shop")
        self.assertEqual(far.classify(picture).door.kind, "battle")

    def test_cursor_over_the_world_is_not_a_menu(self):
        self.assertEqual(read(DOOR_LINE, PROGRESS, menu=True).state, "select_door")


class FakeSession:
    """Records input; time passes only while the runner waits."""

    def __init__(self):
        self.time, self.inputs, self.saved = 0.0, [], []
        self.task = Mock()

    def now(self):
        return self.time

    def sleep(self, seconds):
        self.time += seconds

    def screen(self):
        self.time += .2
        # Every picture differs, so moves count as successful.
        return np.full((1080, 1920, 3), int(self.time * 37) % 200, np.uint8)

    def cursor_visible(self):
        return False

    def combat_tasks(self):
        return [Mock()]

    def fight(self, tasks, seconds):
        self.time += seconds
        self.inputs.append(("fight",))

    def end_fight(self, tasks, reason="end"):
        pass

    def save(self, frame, tag):
        self.saved.append(tag)

    def log(self, *args):
        pass

    status = log

    def _record(self, *what):
        self.inputs.append(what)

    def click(self, x, y, delay=None):
        self._record("click", x, y)
        self.time += delay or .1

    def press(self, key):
        self._record("press", key)

    def hold(self, key, seconds):
        self._record("hold", key)
        self.time += seconds

    def turn(self, counts):
        self._record("turn", counts)

    def wheel(self, notches):
        self._record("wheel", notches)

    def scroll(self, x, y, notches):
        self._record("scroll", notches)


def menu(state, **kw):
    return Obs(state, menu=True, **kw)


class HotelRunnerTest(unittest.TestCase):
    def play(self, script, **options):
        """Show each (observation, count); the last one stays. Return (session, result or HotelExit)."""
        session = FakeSession()
        frames = [obs for obs, count in script for _ in range(count)]
        vision = Mock()
        vision.classify.side_effect = lambda *a, **kw: frames.pop(0) if len(frames) > 1 else frames[0]
        try:
            return session, HotelRunner(session, vision, HotelOptions(**options)).run()
        except HotelExit as exc:
            return session, exc

    def kinds(self, session):
        return [i[0] for i in session.inputs]

    def test_room_from_fight_to_the_last_room(self):
        door = Obs("select_door", door=DoorTarget("battle", .5, .4, 1, 0), objective="door", progress="1/12")
        cards = [RewardCard(1, 2, 0), RewardCard(2, 4, 0), RewardCard(3, 3, 0)]
        session, result = self.play([
            (Obs("start_prompt", interact_label="startbattle", prompt_count=1), 1),
            (Obs("battle"), 6),
            (menu("card_select", ocr="selectcatalysts", cards=cards, confirm_visible=True), 2),
            (menu("card_select", ocr="selectcatalysts", cards=cards, confirm_visible=True,
                  confirm_enabled=True, confirm_pos=(.89, .92)), 1),
            (door, 2),
            (Obs("start_prompt", interact_label="checkout", final_room=True, prompt_count=1), 1),
        ])
        self.assertIn("last room", result)
        self.assertIn("Battles won: 1", result)
        self.assertEqual([i[1] for i in session.inputs if i[0] == "press"], ["f", "2", "f"])
        self.assertIn(("hold", "w"), session.inputs)
        self.assertNotIn("click", self.kinds(session))

    def test_shop_is_closed_without_a_single_click(self):
        card = ShopCard("Doubled Chips", 10, 4, 0, False, .3, .4)
        scan = ShopScan(500, [card], 10, (.85, .92), True)
        session, result = self.play([(menu("shop", shop=scan), 400)])
        self.assertIsInstance(result, HotelExit)
        self.assertEqual(set(session.inputs), {("press", "esc")})

    def test_shopping_buys_only_after_the_game_shows_the_same_price(self):
        card = ShopCard("Doubled Chips", 10, 4, 0, False, .3, .4)
        shown = lambda balance, price, cards: menu("shop", shop=ShopScan(balance, cards, price, (.85, .92), True))
        # Seen by view: bottom, top; another price is selected at first.
        session, _ = self.play([(shown(50, 99, [card]), 4), (shown(50, 10, [card]), 1),
                                (shown(40, None, []), 400)], buy_in_shops=True)
        clicks = [i[1:] for i in session.inputs if i[0] == "click"]
        self.assertEqual(clicks.count((.85, .92)), 1)
        self.assertEqual(clicks[0], (.3, .4))

    def test_vitality_is_never_spent_or_refilled_unasked(self):
        popup = menu("redeem_popup", give_up_pos=(.3, .8), claim_1x_pos=(.5, .8), claim_2x_pos=(.7, .8))
        session, result = self.play([(popup, 5)])
        self.assertIn("yourself", str(result))
        self.assertEqual(session.inputs, [])
        session, _ = self.play([(menu("stamina_topup"), 400)])
        self.assertEqual(set(session.inputs), {("press", "esc")})

    def test_incentives_are_claimed_once_when_asked(self):
        popup = menu("redeem_popup", give_up_pos=(.3, .8), claim_1x_pos=(.5, .8), claim_2x_pos=(.7, .8))
        out = Obs("start_prompt", interact_label="checkout", final_room=True, prompt_count=1)
        session, result = self.play([(popup, 1), (out, 3)], claim_with_vitality=True)
        self.assertEqual(session.inputs, [("click", .7, .8)])
        self.assertIn("last room", result)
        # Too little Vitality for 2x: close the refill window, then 1x, then no more.
        session, result = self.play([(popup, 1), (menu("stamina_topup"), 3), (popup, 1), (menu("stamina_topup"), 3),
                                     (popup, 5)], claim_with_vitality=True)
        self.assertEqual([i[1] for i in session.inputs if i[0] == "click"], [.7, .5])
        self.assertIsInstance(result, HotelExit)

    def test_check_out_only_when_asked(self):
        out = Obs("start_prompt", interact_label="checkout", final_room=True, prompt_count=1)
        done = menu("settlement", confirm_pos=(.4, .9), ocr="checkout")
        session, _ = self.play([(out, 5)])
        self.assertEqual(session.inputs, [])
        session, result = self.play([(out, 1), (done, 1)], check_out=True)
        self.assertEqual(session.inputs, [("press", "f"), ("click", .4, .9)])
        self.assertIn("finished", result)

    def lose(self, script, left=lambda frame: False, **options):
        """Like play(), but returns the runner too and asks for the loss to be ended."""
        session = FakeSession()
        frames = [obs for obs, count in script for _ in range(count)]
        vision = Mock()
        vision.classify.side_effect = lambda *a, **kw: frames.pop(0) if len(frames) > 1 else frames[0]
        runner = HotelRunner(session, vision, HotelOptions(end_lost_stay=True, **options), left)
        try:
            return session, runner, runner.run()
        except HotelExit as exc:
            return session, runner, exc

    def test_lost_fight_is_not_counted_as_won_and_stops_without_input(self):
        for page in (menu("defeat", confirm_pos=(.4, .9)), menu("settlement", confirm_pos=(.4, .9), ocr="cancelroom")):
            for between in ((), ((Obs("unknown"), 20),)):
                session, result = self.play([(Obs("battle"), 8), *between, (page, 1)])
                self.assertIsInstance(result, HotelExit)
                self.assertIn("Battles won: 0", str(result))
                self.assertEqual(session.saved, ["failed"])
                self.assertNotIn("click", self.kinds(session))

    def test_lost_stay_is_ended_once_page_by_page(self):
        session, runner, result = self.lose([
            (Obs("battle"), 8), (menu("defeat", confirm_pos=(.4, .9)), 2),
            (menu("tally_confirm", confirm_pos=(.6, .7)), 2),
            (menu("settlement", ocr="cancelroom"), 3),
            (menu("settlement", ocr="cancelroom", confirm_pos=(.41, .93)), 1)])
        self.assertTrue(runner.lost)
        self.assertIn("lost", result)
        self.assertEqual([i for i in session.inputs if i[0] != "fight"],
                         [("click", .4, .9), ("click", .6, .7), ("click", .41, .93)])

    def test_unfinished_stay_page_right_after_a_fight_is_a_loss(self):
        page = menu("entrance", confirm_pos=(.79, .91))
        pages = [(Obs("battle", progress="3/8"), 8), (Obs("unknown"), 5), (page, 2), (menu("entrance"), 1)]
        session, runner, _ = self.lose(pages, left=lambda frame: True)
        self.assertTrue(runner.lost)
        self.assertEqual([i for i in session.inputs if i[0] == "click"], [("click", .79, .91)])

    def test_one_misread_picture_in_a_fight_is_not_a_loss(self):
        for page in (menu("defeat", confirm_pos=(.4, .9)), menu("entrance", confirm_pos=(.4, .9))):
            session, runner, _ = self.lose([(Obs("battle"), 8), (page, 1), (Obs("battle"), 3), (Obs("unknown"), 1)])
            self.assertFalse(runner.lost)
            self.assertNotIn("click", self.kinds(session))

    def test_unfinished_stay_the_player_left_is_never_ended(self):
        page = menu("entrance", confirm_pos=(.79, .91))
        for before in ([], [(Obs("battle", progress="3/8"), 8), (menu("pause_menu"), 2)],
                       [(Obs("find_target", progress="3/8"), 2)]):
            session, runner, result = self.lose([*before, (page, 1)], left=lambda frame: True)
            self.assertFalse(runner.lost)
            self.assertIsInstance(result, HotelExit)
            self.assertNotIn("click", self.kinds(session))

    def test_tally_popup_is_only_confirmed_after_a_loss(self):
        session, _, _ = self.lose([(menu("tally_confirm", confirm_pos=(.6, .7)), 1)])
        self.assertEqual(set(session.inputs), {("press", "esc")})

    def test_lost_stay_that_does_not_end_stops(self):
        session, runner, result = self.lose([(Obs("battle"), 8), (menu("defeat", confirm_pos=(.4, .9)), 1)])
        self.assertIsInstance(result, HotelExit)
        self.assertFalse(runner.lost)
        self.assertLessEqual(self.kinds(session).count("click"), 3)

    def test_results_wait_for_the_exit_button_when_checking_out(self):
        session, result = self.play([(menu("settlement", ocr="checkout"), 5),
                                     (menu("settlement", ocr="checkout", confirm_pos=(.4, .9)), 1)], check_out=True)
        self.assertEqual(session.inputs, [("click", .4, .9)])
        self.assertIn("finished", result)

    def test_stops_when_nothing_happens_or_this_is_not_the_hotel(self):
        for script, tag in (([(Obs("unknown"), 1)], "not_hotel"),
                            ([(Obs("find_target", progress="2/12", objective="target"), 1)], "stuck_find_target"),
                            ([(menu("dismiss", click_pos=(.5, .86)), 1)], "stuck_dismiss")):
            session, result = self.play(script)
            self.assertIsInstance(result, HotelExit)
            self.assertEqual(session.saved, [tag])
            self.assertLess(session.time, 400)
        session, _ = self.play([(Obs("unknown"), 1)])
        self.assertEqual(session.inputs, [])  # Outside the hotel nothing is pressed.

    def test_unknown_menu_gets_esc_but_never_a_click(self):
        session, result = self.play([(Obs("select_door", progress="1/12"), 1), (menu("unknown"), 400)])
        self.assertIsInstance(result, HotelExit)
        self.assertNotIn("click", self.kinds(session))
        self.assertLessEqual(session.inputs.count(("press", "esc")), 3)

    def test_turns_towards_door_and_hourglass(self):
        for obs in (Obs("select_door", door=DoorTarget("battle", .8, .4, 1, 0), objective="door"),
                    Obs("approach_hourglass", beacon=BeaconTarget(.8, .5, 80, "blue"), objective="target")):
            session, _ = self.play([(obs, 1), (Obs("start_prompt", interact_label="checkout"), 1)])
            self.assertEqual(session.inputs[0][0], "turn")
            self.assertGreater(session.inputs[0][1], 0)


class HotelNavigationTest(unittest.TestCase):
    """One action per shown screen, with a view that always changes."""

    def runner(self, **options):
        session = FakeSession()
        runner = HotelRunner(session, Mock(), HotelOptions(**options))
        runner._started = 0
        return session, runner

    def show(self, runner, *screens):
        for obs in screens:
            runner._frame = runner.session.screen()
            runner._view_now = _view(runner._frame)
            runner._watch(obs)
            runner._act(obs, runner.session.now())

    def moves(self, session):
        return "".join(i[1] if i[0] == "hold" else ("<" if i[1] < 0 else ">") for i in session.inputs)

    def door(self, nx=None, ny=.3, kind="battle", progress="10/12", boxes=()):
        return Obs("select_door", door=DoorTarget(kind, nx, ny, 1, 0) if nx else None, objective="door",
                   progress=progress, boxes=list(boxes))

    def test_close_door_is_entered_right_of_its_open_leaf(self):
        # The camera stands right of the character, so a centred label means walking into the left leaf.
        for nx, expected in ((.343, "<"), (.395, "<"), (.400, "<"), (.500, ">"), (.420, "w")):
            session, runner = self.runner()
            self.show(runner, self.door(nx, .14))
            self.assertEqual(self.moves(session), expected, nx)

    def test_door_label_lost_after_a_turn_is_looked_for_once_then_approached(self):
        for ny, expected in ((.33, ">aw"), (.24, ">sa")):
            session, runner = self.runner()
            self.show(runner, self.door(.62, ny), self.door())
            self.assertEqual(self.moves(session), ">")
            self.show(runner, self.door())
            self.assertEqual(self.moves(session), expected)

    def test_shop_room_is_searched_for_the_clerk_before_the_exit(self):
        clerk = OcrBox("Supplies Shop", .95, .49, .08, .42, .06, .56, .10)
        session, runner = self.runner(buy_in_shops=True)
        self.show(runner, self.door(.45, .2, "shop", "9/12"))
        session.inputs.clear()
        self.show(runner, self.door(.8, .3, boxes=[clerk]))
        self.assertEqual(self.moves(session), "w")   # To the clerk, not to the battle door.
        self.show(runner, self.door(), self.door(), self.door())
        self.assertEqual(self.moves(session), "www>")  # Two steps without the label, then look around.
        for _ in range(60):
            self.show(runner, self.door())
        self.assertTrue(runner._shop_done)
        session.inputs.clear()
        self.show(runner, self.door(.8, .3))
        self.assertEqual(self.moves(session), ">")

    def test_clerk_is_not_searched_without_shopping(self):
        session, runner = self.runner()
        self.show(runner, self.door(.45, .2, "shop", "9/12"), self.door(.8, .3))
        self.assertTrue(runner._shop_done)
        self.assertEqual(self.moves(session)[-1], ">")

    def test_vision_is_told_about_the_clerk_and_the_finished_shop(self):
        session, runner = self.runner(buy_in_shops=True)
        runner.vision.classify.return_value = self.door(.45, .2, "shop", "9/12")
        runner._tick()
        self.assertFalse(runner.vision.classify.call_args.kwargs["clerk"])
        runner.vision.classify.return_value = self.door()
        runner._tick()
        runner._tick()
        self.assertTrue(runner.vision.classify.call_args.kwargs["clerk"])
        runner._shop_done = True
        runner._tick()
        self.assertFalse(runner.vision.classify.call_args.kwargs["clerk"])
        self.assertTrue(runner.vision.classify.call_args.kwargs["skip_shop"])

    def last(self, nx=None, ny=.24, height=88, kind="lobby"):
        return Obs("find_target", progress="12/12", final_room=True, objective="target",
                   beacon=BeaconTarget(nx, ny, height, kind) if nx else None)

    def test_last_room_walks_to_the_sign_and_keeps_its_heading(self):
        session, runner = self.runner(check_out=True)
        self.show(runner, self.last(.22))
        self.assertEqual(self.moves(session), "<")
        self.show(runner, self.last())          # The character hides the sign.
        self.show(runner, self.last())
        self.assertEqual(self.moves(session), "<waw")
        self.show(runner, self.last())
        self.assertEqual(self.moves(session), "<waw>")
        self.show(runner, self.last(.46))
        self.assertEqual(self.moves(session), "<waw>w")

    def test_incentives_search_does_not_time_out_while_they_are_in_sight(self):
        session, runner = self.runner(check_out=True, claim_with_vitality=True)
        for _ in range(5):
            self.show(runner, self.last(.46, kind="reward", height=30))
            session.time += 15
        self.assertFalse(runner._redeem_done)
        for _ in range(5):
            self.show(runner, self.last())
            session.time += 15
        self.assertTrue(runner._redeem_done)

    def test_event_table_heading_is_kept_for_one_missing_picture(self):
        table = Obs("approach_hourglass", beacon=BeaconTarget(.24, .03, 70, "event"), objective="target")
        lost = Obs("find_target", objective="target")
        session, runner = self.runner()
        self.show(runner, table, lost, lost)
        self.assertEqual(self.moves(session), "<w>")

    def test_blocked_walk_to_a_sign_steps_aside(self):
        session, runner = self.runner(check_out=True)
        still = np.zeros((1080, 1920, 3), np.uint8)
        session.screen = lambda: still
        self.show(runner, self.last(.46), self.last(.46))
        self.assertEqual(self.moves(session), "wd")

    def test_glow_during_a_finisher_does_not_end_the_fight(self):
        session, runner = self.runner()
        shown = [Obs("battle")]*6 + [Obs("approach_hourglass", beacon=BeaconTarget(.8, .5, 80, "blue"))]*2 + [Obs("battle")]
        runner._tasks = [Mock()]
        for obs in shown:
            runner.vision.classify.return_value = obs
            runner._tick()
        self.assertEqual(set(session.inputs), {("fight",)})
        self.assertEqual(runner.battles, 0)


class HotelLogTest(unittest.TestCase):
    def test_screen_text_never_carries_the_uid(self):
        session = GlobalSession.__new__(GlobalSession)
        session.task = Mock()
        session.status("menu (obtained | uid:12345 | 107ms)")
        session.log("menu", "UID:12345")
        written = str(session.task.mock_calls)
        self.assertNotIn("12345", written)
        self.assertIn("UID:****", written)


class HotelTaskTest(unittest.TestCase):
    def test_risky_options_are_off_and_reach_the_runner(self):
        from src.tasks.BureauTasks import AutoHotelTask
        task = AutoHotelTask(Mock(), None)
        self.assertEqual({k for k, v in task.default_config.items() if v is True and k != "_enabled"},
                         {"Avoid Elite Rooms"})
        task.config = dict(task.default_config, **{"Check Out at the End": True})
        with patch("src.hotel.stay.HotelRunner") as runner:
            runner.return_value.run.return_value, runner.return_value.lost = "done", False
            self.assertEqual(task.play(Mock()), "done")
        self.assertEqual(runner.call_args.args[2], HotelOptions(check_out=True))

    def test_checking_in_is_left_to_the_player_unless_a_level_is_chosen(self):
        from src.tasks.BureauTasks import AutoHotelTask
        task = AutoHotelTask(Mock(), None)
        with patch("src.hotel.stay.HotelRunner") as runner, patch("src.hotel.stay.HotelEntry") as entry:
            runner.return_value.lost = False
            for level, entered in ((None, 0), ("Check In Myself", 0), ("Tiers of Glory", 1)):
                entry.reset_mock()
                task.config = dict(task.default_config, **({"Check In": level} if level else {}))
                task.play(Mock())
                self.assertEqual(entry.call_count, entered)
            options = entry.call_args.args[2]
            self.assertEqual((options.level, options.difficulty), ("Tiers of Glory", "Current"))
            task.config = dict(task.default_config, **{"Check In": "Penthouse"})
            with self.assertRaises(RuntimeError):
                task.play(Mock())
        self.assertEqual(runner.return_value.run.call_count, 3)

    def test_retries_and_free_rewards_need_what_they_depend_on(self):
        from src.tasks.BureauTasks import AutoHotelTask
        task = AutoHotelTask(Mock(), None)
        retry, free = "Retries After a Lost Fight", "Claim Free Weekly Rewards"
        self.assertEqual((task.default_config[retry], task.default_config[free]), (0, False))
        with patch("src.hotel.stay.play_stay", return_value="done") as play:
            for config in ({retry: 2}, {free: True}, {retry: 9, "Check In": "Tiers of Glory"}):
                task.config = dict(task.default_config, **config)
                with self.assertRaises(RuntimeError):
                    task.play(Mock())
            play.assert_not_called()
            task.config = dict(task.default_config, **{
                retry: 2, free: True, "Check In": "Tiers of Glory", "Check Out at the End": True})
            self.assertEqual(task.play(Mock()), "done")
        self.assertTrue(play.call_args.args[2].end_lost_stay)
        self.assertEqual((play.call_args.kwargs["retries"], play.call_args.kwargs["claim_free"]), (2, True))

    def test_stop_reason_is_shown(self):
        from src.tasks.BureauTasks import AutoHotelTask
        task = AutoHotelTask(Mock(), None)
        task._uses_background_input = lambda: False
        task.play = Mock(side_effect=HotelExit("No progress."))
        task.info_set, task.log_warning = Mock(), Mock()
        self.assertFalse(task.run())
        task.info_set.assert_called_with("Task Result", "No progress.")


if __name__ == "__main__":
    unittest.main()
