"""Hilbert's Hotel state machine for the English client.

Ported from silver-palace-bureau ``hilbert.py`` (Copyright (c) 2026 Murasaki,
MIT; see third_party/silver-palace-bureau/LICENSE).  What differs here:

* fights are played by this project's Auto Battle / Dodge / Resolve tasks;
* only the foreground game is driven, through the task's input guard;
* buying in shops, claiming with Vitality and checking out are separate
  options that are off by default, and with shopping off the runner never
  clicks in a shop: it only presses Esc;
* a step that makes no progress stops the run with a saved screenshot.
"""
from __future__ import annotations

from dataclasses import dataclass, replace

import cv2

from src.hotel.session import HotelExit
from src.hotel.vision import (
    CARD_CLICK_Y,
    CARD_CONFIRM_XY,
    CARD_KEYWORDS,
    CARD_SLOTS_X,
    best_reward,
    is_clerk_label,
    pick_card,
)

BATTLE_GRACE = 2.5      # OCR may lose the fight's texts this long before it counts as over.
FINISHER_GRACE = 7.0    # A finisher hides the whole HUD, the room counter too, for some seconds.
MIN_BATTLE = 5.0        # Shorter "battles" are not counted as won.
BATTLE_SLICE = 1.15
DOOR_MOMENTUM = 2.5     # Keep walking after the label scrolled off the top, at the archway.
DOOR_MOMENTUM_HIGH, DOOR_HIGH_Y = 5.5, .22
# Camera turns in view widths; counts per view width as measured by the original.
COUNTS_PER_VIEW = 2400
SCAN_STEP, SCAN_STEPS = .45, 9
TURN_AWAY = 1.25
STEER_GAIN, DOOR_TOL, BEACON_TOL = .7, .04, .055
DOOR_TOL_CLOSE, DOOR_CLOSE_Y = .025, .30
DOOR_THRESHOLD_Y = .198  # Above this the next steps go through the door.
DOOR_LOST = 3.5         # A label lost right after a turn is still close.
UNSTICK = .45
SHOP_SEARCH, SHOP_SWEEPS, SHOP_TURNS, SHOP_TURN = 32.0, 55, 16, .62  # Looking for the clerk.
VIEW_STILL = 2.5        # Mean grey change of a view that did not move.
CARD_SETTLE = .65
CARD_CLOSING = 8.5      # A confirmed card flies off for 5 to 8 seconds.
CARD_RETRY = 2.0
CARD_BLIND_TRIES = 4
DISMISS_SETTLE = 1.0
REDEEM_SEARCH, REDEEM_WAIT = 60.0, 4.0
SHOP_MAX_BUYS, SHOP_MAX_FAILS, SHOP_MAX_TICKS, SHOP_MAX_SCROLLS, SHOP_MAX_PROMPTS = 25, 2, 80, 3, 3
SHOP_SCROLL_XY, SHOP_SCROLL_NOTCHES = (.35, .50), 10

# Seconds one kind of screen may last before the run stops.  Loading screens
# are long, so an unread picture inside the hotel gets two minutes.
STATE_LIMITS = {
    "battle": 900, "select_door": 240, "find_target": 180, "approach_hourglass": 120,
    "start_prompt": 45, "card_select": 150, "event": 180, "shop": 240, "dismiss": 45,
    "pause_menu": 30, "tally_confirm": 30, "defeat": 45, "stamina_topup": 30, "redeem_popup": 60,
    "entrance": 300, "unknown": 120,
}
START_LIMIT = 60        # Nothing of the hotel was recognised since the start.
ROOM_LIMIT = 1200       # One room, its fight included.
EXIT_WAIT = 15.0        # The results fade in, their buttons last.
END_CLICKS, END_RETRY = 3, 5.0  # Clicks on one button that ends a lost stay.


@dataclass(frozen=True)
class HotelOptions:
    avoid_elite: bool = True
    buy_in_shops: bool = False
    claim_with_vitality: bool = False
    check_out: bool = False
    end_lost_stay: bool = False  # After a lost fight, so that the stay can be repeated.


def _view(frame):
    """Small grey copy of the walls above the character, to notice a dead move."""
    height, width = frame.shape[:2]
    band = cv2.cvtColor(frame[int(height * .04):int(height * .30), int(width * .25):], cv2.COLOR_BGR2GRAY)
    return cv2.GaussianBlur(cv2.resize(band, (96, 28), interpolation=cv2.INTER_AREA), (3, 3), 0)


def _still(before, after):
    return (before is not None and after is not None
            and float(cv2.absdiff(before, after).mean()) < VIEW_STILL)


def _card_set(obs):
    return (next((k for k in CARD_KEYWORDS if k in obs.ocr), ""),
            tuple((c.slot, c.tier, c.level) for c in obs.cards))


def _door_tolerance(door):
    return DOOR_TOL_CLOSE if door.ny < DOOR_CLOSE_Y else DOOR_TOL


class HotelRunner:
    """Play one stay, from any room to the last one."""

    def __init__(self, session, vision, options=HotelOptions(), left=lambda frame: False):
        """``left``: whether a picture shows the world, a menu or the check-in page outside a stay."""
        self.session, self.vision, self.options, self._left = session, vision, options, left
        self.lost = self.checked_out = False
        self._ending, self._ended, self._outside = False, {}, 0
        self._before = self._known = ""
        self._unproven_win = False
        self.battles = self.cards = self.bought = 0
        self._tasks = None
        self._seen_hotel = False
        self._frame = self._view_now = None
        # Watchdog
        self._state, self._state_since = "", 0.0
        self._progress, self._room_since = "", 0.0
        self._started = 0.0
        # Battle
        self._fighting, self._battle_since, self._battle_seen = False, 0.0, 0.0
        # Navigation
        self._cleared = ""          # Progress of a room whose doors are open ("?": unread).
        self._aligned, self._door_at, self._door_y = False, 0.0, 1.0
        self._door_walks = self._beacon_walks = self._scans = 0
        self._turned, self._lost_turns = False, 0  # The last step only turned towards the door.
        self._sign = None           # Kind of the sign walked to in the last room, or "event".
        self._sign_at, self._sign_steps = 0.0, 0
        self._side, self._turn_sign = "a", 1
        self._walk_from = self._turn_from = None
        self._turn_dead, self._recaptured = False, float("-inf")
        self._esc_at, self._escs = float("-inf"), 0
        # Cards and tips
        self._card_tries, self._card_waited = 0, False
        self._card_pending, self._card_hidden, self._card_set = False, False, ()
        self._card_at = self._card_closing = 0.0
        self._dismiss_since, self._dismiss_at = None, float("-inf")
        # Shop
        self._visit, self._shop_done, self._shop_prompts, self._shop_escs = None, False, 0, 0
        self._heading = None        # Kind of the door walked to.
        self._end_clerk_search()
        # Check-In Incentives: at most one claim per run
        self._redeem_done, self._redeem_step, self._redeem_clicks = False, "", 0
        self._redeem_at, self._redeem_topup, self._redeem_search = 0.0, False, None

    # ---- helpers ----------------------------------------------------
    def _stop(self, message, tag="stopped"):
        if self._frame is not None:
            self.session.save(self._frame, tag)
        raise HotelExit(f"{message} Battles won: {self.battles}.")

    @property
    def _redeem_wanted(self):
        return self.options.claim_with_vitality and not self._redeem_done

    @property
    def _shop_prompt(self):
        return (self.options.buy_in_shops and not self._shop_done
                and self._shop_prompts < SHOP_MAX_PROMPTS)

    def _walk(self, seconds, key="w"):
        self._walk_from = self._view_now
        self.session.hold(key, seconds)

    def _turn(self, views):
        self.session.turn(round(views * COUNTS_PER_VIEW))

    def _steer(self, nx, tolerance):
        """Turn towards ``nx``; True when it is already centred."""
        if abs(nx - .5) <= tolerance:
            return True
        self._turn((nx - .5) * STEER_GAIN)
        return False

    def _sidestep(self, seconds):
        self._walk(seconds, self._side)
        self._side = "d" if self._side == "a" else "a"

    def _blocked(self):
        """Whether the last walk left the view as it was."""
        started, self._walk_from = self._walk_from, None
        return _still(started, self._view_now)

    def _end_clerk_search(self):
        self._clerk_until, self._clerk_sweeps, self._clerk_turns = None, 0, 0
        self._clerk_near, self._clerk_at, self._clerk_steps = False, float("-inf"), 0

    def _esc(self, now, why):
        if now - self._esc_at >= 1.5:
            self._esc_at = now
            self.session.log(f"Esc: {why}")
            self.session.press("esc")
        self.session.sleep(.6)

    # ---- main loop --------------------------------------------------
    def run(self):
        self._tasks = self.session.combat_tasks()
        self._started = self._state_since = self._room_since = self.session.now()
        try:
            while True:
                result = self._tick()
                if result:
                    return result
        finally:
            self.session.end_fight(self._tasks)

    def _tick(self):
        self._frame = self.session.screen()
        self._view_now = _view(self._frame)
        shown = self.session.cursor_visible()
        obs = self.vision.classify(
            self._frame, cursor_visible=shown, prefer_safe_doors=self.options.avoid_elite,
            shop_prompt=self._shop_prompt, door_search=bool(self._cleared), redeem=self._redeem_wanted,
            clerk=self._clerk_until is not None and not self._shop_done, skip_shop=self._shop_done)
        obs = self._door_lock(self._battle_grace(obs))
        self._watch(obs)
        if obs.state == "battle":
            if not self._fighting:
                self._fighting, self._battle_since = True, self.session.now()
                self.session.log("Battle started")
            self.session.status("Fighting")
            self.session.fight(self._tasks, BATTLE_SLICE)
            return None
        # Only with the hotel's own HUD on screen: never a blind click in a menu.
        if not obs.menu and (obs.objective or obs.progress) and (shown or self._turn_dead):
            self._recapture()
        return self._act(obs, self.session.now())

    def _watch(self, obs):
        """Note progress and stop a run that no longer gets anywhere."""
        now = self.session.now()
        steady = obs.state == self._state
        if obs.state != self._state:
            self.session.log(f"{self._state or 'start'} -> {obs.state}: {obs.detail}")
            self._state, self._state_since, self._escs = obs.state, now, 0
        if obs.progress and obs.progress != self._progress:
            self.session.log(f"Room {obs.progress}")
            if self._progress:
                # Without shopping the clerk is only a label that looks like another shop door.
                shop = self._heading == "shop"
                self._shop_done, self._shop_prompts = shop and not self.options.buy_in_shops, 0
                self._aligned, self._turned, self._heading, self._sign = False, False, None, None
                self._end_clerk_search()
                if shop and self.options.buy_in_shops:
                    self._clerk_until = now + SHOP_SEARCH
                    self.session.log("Shop room: looking for the clerk")
            self._progress, self._room_since, self._state_since = obs.progress, now, now
        if obs.state not in ("unknown", "battle"):
            self._seen_hotel = True
        if obs.state not in ("unknown", self._known):
            self._before, self._known = self._known, obs.state
        if self._is_loss(obs, steady):
            self._ending = True
            if self._unproven_win:
                self.battles -= 1
            self.session.log("The fight was lost")
            self._unproven_win = False
        elif obs.state not in ("unknown", "defeat", "entrance"):
            self._unproven_win = False
        turned, self._turn_from = self._turn_from, None
        if not obs.menu and _still(turned, self._view_now):
            self._turn_dead = True
        if not self._seen_hotel:
            if now - self._started > START_LIMIT and obs.state != "battle":
                self._stop("Hilbert's Hotel was not recognised. Check in first, then start inside a room.",
                           "not_hotel")
            return
        if now - self._state_since > STATE_LIMITS.get(obs.state, 120):
            self._stop(f"No progress on this screen ({obs.state}).", f"stuck_{obs.state}")
        if now - self._room_since > ROOM_LIMIT and obs.state != "entrance":
            self._stop("No new room for 20 minutes.", "stuck_room")

    def _battle_grace(self, obs):
        now = self.session.now()
        if obs.state == "battle":
            self._battle_seen = now
            return obs
        if not self._fighting:
            return obs
        grace = BATTLE_GRACE if obs.progress else FINISHER_GRACE
        if (obs.state in ("unknown", "approach_hourglass") and not obs.menu and not obs.objective
                and now - self._battle_seen < grace):
            return replace(obs, state="battle")
        self._fighting = False
        self.session.end_fight(self._tasks)
        if self._battle_seen - self._battle_since >= MIN_BATTLE:
            self.battles += 1
            self._unproven_win = True  # Until the next page shows how it ended.
            self.session.log(f"Battle finished, {self.battles} so far")
        return obs

    def _is_loss(self, obs, steady):
        """A page that ends a lost fight; all but the results must show twice in a row.

        The game may also show the check-in page of the unfinished stay at
        once.  That counts only right after a fight, never after the pause
        menu: then the player left and wants to come back.
        """
        if self._ending:
            return False
        if obs.state == "settlement":
            return "cancelroom" in obs.ocr or "challengefailed" in obs.ocr
        return steady and (obs.state == "defeat" or (
            obs.state == "entrance" and obs.confirm_pos is not None and self._before == "battle"))

    def _door_lock(self, obs):
        """Keep looking for a door until the room really changes.

        The hourglass finder also lights up on blue wall lamps, and one misread
        objective must not end the search.
        """
        if obs.objective == "door":
            self._cleared = obs.progress or self._cleared or "?"
        elif self._cleared:
            if self._cleared == "?" and obs.progress:
                self._cleared = obs.progress
            if (obs.objective == "target" or obs.state in ("battle", "card_select", "event", "settlement")
                    or (obs.progress and obs.progress != self._cleared)):
                self._cleared = ""
        if self._cleared and not obs.menu and (obs.state == "approach_hourglass" or (
                obs.state == "unknown" and obs.progress and obs.progress == self._cleared)):
            return replace(obs, state="select_door", detail="Looking for the next door", beacon=None)
        return obs

    def _recapture(self):
        """Give the mouse back to the game by clicking the middle of the 3D view."""
        self._turn_dead = False
        now = self.session.now()
        if now - self._recaptured >= 3:
            self._recaptured = now
            self.session.click(.50, .60)

    # ---- one action per screen --------------------------------------
    def _act(self, obs, now):
        state = obs.state
        self._leave_states(obs)
        self.session.status(obs.detail[:60] or state)

        if self._ending and state in ("defeat", "tally_confirm", "entrance", "unknown"):
            return self._end_stay(obs)
        if state == "settlement":
            return self._settle(obs)
        if state == "start_prompt":
            return self._start_prompt(obs)
        if state == "find_target" and obs.final_room and not self.options.check_out and not self._redeem_wanted:
            return self._last_room()
        if state == "entrance":
            self.session.status("Choose Check In or Extend Stay yourself")
            self.session.sleep(.5)
        elif state in ("pause_menu", "tally_confirm"):
            self._esc(now, "closing the pause menu")
        elif state == "dismiss":
            if self._dismiss_since is None:
                self._dismiss_since = now
            if now - self._dismiss_since >= DISMISS_SETTLE and now - self._dismiss_at >= 1.5:
                self._dismiss_at = now
                self.session.click(*obs.click_pos)
            self.session.sleep(.4)
        elif state == "stamina_topup":
            # It would spend refill items: only ever closed.
            self._redeem_topup = True
            if self._redeem_step != "2x":
                self._redeem_done = True
            self._esc(now, "closing the Vitality refill window")
        elif state == "redeem_popup":
            self._redeem(obs, now)
        elif state == "card_select":
            self._pick_card(obs, now)
        elif state == "shop":
            self._shop(obs)
        elif state == "event":
            self.session.click(*obs.click_pos, delay=.9)
        elif state == "find_target":
            self._find_target(obs, now)
        elif state == "approach_hourglass":
            self._go_to_start(obs, now)
        elif state == "select_door":
            self._go_to_door(obs, now)
        else:
            self._unknown(obs, now)
        return None

    def _leave_states(self, obs):
        """Reset what belongs to a screen that is no longer shown."""
        state = obs.state
        if state not in ("select_door", "approach_hourglass", "find_target"):
            self._walk_from = None
        if state not in ("approach_hourglass", "find_target"):
            self._sign = None
        if state in ("shop", "battle"):
            self._end_clerk_search()
        if state != "card_select":
            self._count_card()
            self._card_tries, self._card_waited = 0, False
            if state not in ("dismiss", "unknown"):
                self._card_closing = 0.0
            elif self._card_closing:
                self._card_hidden = True
        if state != "dismiss":
            self._dismiss_since = None
        if (self._redeem_step and not self._redeem_done and not self._redeem_topup
                and state not in ("redeem_popup", "stamina_topup", "unknown")):
            self._redeem_done = True
            self.session.log(f"Check-In Incentives claimed ({self._redeem_step})")
        if state != "shop":
            self._shop_escs = 0
            if self._visit is not None and state not in ("dismiss", "unknown"):
                self._visit, self._shop_done = None, True
        if state in ("card_select", "event") or (
                state == "start_prompt" and obs.interact_label not in ("purchase", "restorehp")):
            self._shop_done, self._shop_prompts = False, 0

    def _settle(self, obs):
        if self.options.check_out or (self._ending and self.options.end_lost_stay):
            if obs.confirm_pos:
                self.session.click(*obs.confirm_pos, delay=1)  # "Exit", never "Try Again".
                self.checked_out = not self._ending
            elif self.session.now() - self._state_since < EXIT_WAIT:
                self.session.sleep(.3)
                return None
            elif self._ending:
                self._stop("The results of the lost stay have no readable Exit button.", "failed")
        if self._ending:
            return self._lost()
        return f"Hilbert's Hotel finished. Battles won: {self.battles}."

    def _lost(self):
        if not self.options.end_lost_stay:
            self._stop("The stay ended with a lost fight.", "failed")
        self.lost = True
        return f"The stay was lost. Battles won: {self.battles}."

    def _end_stay(self, obs):
        """Leave a lost stay page by page until the hotel or the world is back."""
        if not self.options.end_lost_stay:
            return self._lost()
        if obs.confirm_pos:
            self._outside = 0
            count, at = self._ended.get(obs.state, (0, float("-inf")))
            if count < END_CLICKS and self.session.now() - at >= END_RETRY:
                self._ended[obs.state] = count + 1, self.session.now()
                self.session.save(self._frame, f"lost_{obs.state}")
                self.session.log(f"Ending the lost stay: {obs.state}")
                self.session.click(*obs.confirm_pos, delay=1)
                return None
        elif self._ended and self._left(self._frame):
            self._outside += 1
            if self._outside >= 2:
                return self._lost()
        else:
            self._outside = 0
        self.session.sleep(.3)
        return None

    def _last_room(self):
        self.session.save(self._frame, "last_room")
        return ("Reached the last room. Claim the Check-In Incentives if you want them, then press F at "
                f"Check Out yourself. Battles won: {self.battles}.")

    def _start_prompt(self, obs):
        self._beacon_walks = 0
        label = obs.interact_label
        if label == "checkout" and not self.options.check_out:
            return self._last_room()
        if label == "purchase":
            self._shop_prompts += 1
            self._end_clerk_search()
            self._clerk_until = self.session.now() + SHOP_SEARCH  # When the shop does not open.
        if obs.prompt_index:
            # The list opens with its top row selected; one notch moves one row.
            self.session.wheel(obs.prompt_count)
            self.session.wheel(-obs.prompt_index)
        self.session.log(f"F: {label}")
        self.session.press("f")
        self.session.sleep(.9)
        return None

    def _unknown(self, obs, now):
        waited = now - self._state_since
        if waited < 2.5 or not self._seen_hotel:
            self.session.sleep(.3)
        elif obs.menu:
            # An unread menu: Esc closes most of them. Never a click.
            if self._escs >= 3 and now - self._esc_at >= 8:
                self._stop("An unknown menu did not close.", "unknown_menu")
            if waited >= 6 and self._escs < 3 and now - self._esc_at >= 4:
                self._escs += 1
                self._esc(now, "unknown menu")
            self.session.sleep(.4)
        elif obs.progress or obs.objective:
            self._scan()
        else:
            self.session.sleep(.5)  # Loading or a room change: no hotel HUD, no movement.

    # ---- navigation -------------------------------------------------
    def _find_target(self, obs, now):
        """Walk to the last room's Check Out or Check-In Incentives; without a sign look around."""
        if self._redeem_wanted and obs.final_room:
            if self._redeem_search is None or (obs.beacon and obs.beacon.kind == "reward"):
                self._redeem_search = now
            elif now - self._redeem_search > REDEEM_SEARCH:
                self._redeem_done, self._sign = True, None
                self.session.log("Check-In Incentives not found")
                return
        sign = obs.beacon
        if sign:
            self._sign, self._sign_at, self._sign_steps, self._scans = sign.kind, now, 0, 0
            # The camera stands right of the character, most of all close to the exit.
            high = sign.ny < .18
            goal = .40 if high else .445 if sign.kind == "exit" else .457
            if self._blocked():
                self._walk(.19, "d")
            elif self._steer(sign.nx + .5 - goal, .075 if high else .067):
                if sign.kind == "lobby":
                    self._walk(1.0 if sign.height_720 < 96 else .5)
                else:
                    self._walk(.24 if sign.height_720 >= (54 if sign.kind == "reward" else 184) else .65)
            return
        # The character can hide a sign right after a turn towards it: keep the heading for a moment.
        event = self._sign == "event"
        if self._sign and now - self._sign_at < (2.5 if event else 3.5) and self._sign_steps < (1 if event else 2):
            self._sign_steps += 1
            if self._sign_steps == 2:
                self._sidestep(.4)
            self._walk(.4 if event else .63 if self._sign_steps == 1 else .46)
            return
        self._sign = None
        self._scan(2.0 if obs.final_room else 1.0)

    def _go_to_start(self, obs, now):
        """Walk to the hourglass or the event table that starts this room."""
        sign = obs.beacon
        self._scans = 0
        self._sign = None
        if sign.kind == "event":
            self._sign, self._sign_at, self._sign_steps = "event", now, 0
        if self._blocked():
            self._unstick()
        elif self._steer(sign.nx + .052, .073):
            self._beacon_walks += 1
            named = sign.kind in ("boss", "elite", "battle")
            if sign.kind == "crimson":
                self._walk(.16 if sign.height_720 > 225 else .27)
            elif named and sign.ny < .165:
                self._walk(.19)
            elif named and sign.ny > .285:
                self._walk(.67)
            else:
                self._walk(.45 if sign.height_720 < 100 else .21)
            if self._beacon_walks >= 14:
                self._unstick()

    def _find_clerk(self, obs, now):
        """In a shop room: walk to the clerk until the Purchase prompt shows. False when given up."""
        if not self._shop_prompt or now >= self._clerk_until or self._clerk_sweeps >= SHOP_SWEEPS:
            self._shop_done = True
            self._end_clerk_search()
            self.session.log("The clerk was not found, looking for the exit")
            return False
        self._clerk_sweeps += 1
        clerk = next(filter(is_clerk_label, obs.boxes), None)
        scales = obs.door if obs.door and obs.door.kind == "shop" else None
        if clerk or scales:
            nx, ny = (clerk.cx, clerk.cy) if clerk else (scales.nx, scales.ny)
            offset = (.04 if ny < .16 else .08) if clerk else 0
            self._clerk_near, self._clerk_steps = False, 0
            if self._blocked():
                self._walk(.28, "d" if nx > .4 else "a")
            elif self._steer(nx + offset, .075 if ny < .16 else .064):
                self._clerk_near, self._clerk_at = ny < .26, now
                self._walk(.51 if ny >= .26 else .30 if ny >= .18 else .19)
        elif self._clerk_near and now - self._clerk_at < 2.5 and self._clerk_steps < 2:
            self._clerk_steps += 1  # The label is above the screen: the last steps to the counter.
            self._walk(.33)
        elif self._clerk_sweeps == 1:
            self._walk(.41)
        elif self._clerk_turns < SHOP_TURNS:
            self._clerk_turns += 1
            self._clerk_near = False
            self._turn_from = self._view_now
            self._turn(SHOP_TURN)
        else:
            self._clerk_until = now
        return True

    def _scan(self, walk=1.0):
        """Look around in overlapping steps; after a full turn walk on."""
        self._scans += 1
        if self._scans <= SCAN_STEPS:
            self._turn_from = self._view_now
            self._turn(SCAN_STEP)
        else:
            self._scans = 0
            self._walk(walk)

    def _unstick(self, door=None, at_door=False):
        if at_door:
            side = ("a" if door.nx < .5 else "d") if door and abs(door.nx - .5) > .01 else self._side
            self._walk(UNSTICK, "s")
            self._walk(UNSTICK, side)
        else:
            self._walk(.3, self._side)
        self._side = "d" if self._side == "a" else "a"
        self._door_walks = self._beacon_walks = 0

    def _go_to_door(self, obs, now):
        """Walk through the chosen door. F is never pressed near doors."""
        if self._clerk_until is not None and self._find_clerk(obs, now):
            return
        if self._blocked():
            if obs.door or self._aligned:
                self._unstick(obs.door, at_door=True)
                self._aligned = False
            else:
                self._turn_sign = -self._turn_sign
                self._turn(TURN_AWAY * self._turn_sign)
                self._walk(.6)
                self._scans = 0
            self._walk_from = None
            return
        if obs.door:
            self._approach_door(obs.door, now)
        elif self._turned and now - self._door_at < DOOR_LOST and obs.objective == "door" and obs.progress:
            # The turn often hides the label for a moment: look once more, then change the place.
            self._lost_turns += 1
            if self._lost_turns == 1:
                self.session.sleep(.13)
                return
            self._turned, self._lost_turns = False, 0
            if self._door_y < .265:
                self._unstick(at_door=True)
            else:
                self._sidestep(.5)
                self._walk(.63)
                self._scans = 0
        elif self._aligned and now - self._door_at < (
                DOOR_MOMENTUM_HIGH if self._door_y < DOOR_HIGH_Y else DOOR_MOMENTUM):
            self._walk(.7)
        else:
            self._aligned = self._turned = False
            self._scan()

    def _approach_door(self, door, now):
        self._heading = door.kind
        self._door_at, self._door_y = now, door.ny
        # The camera stands right of the character. Centring the label walks into the open left leaf,
        # so the closer the door, the further left of the centre its label must be.
        aim = .5 - min(.093, max(.025, (.336 - door.ny) * .53))
        close = door.ny < DOOR_THRESHOLD_Y
        tolerance = _door_tolerance(door)
        if close and door.nx < .405:  # The frame on the left would be hit: always correct.
            aim, tolerance = max(aim, .435), 0
        self._aligned = self._steer(door.nx + .5 - aim, tolerance)
        near = close and door.nx >= .405 and abs(door.nx - aim) < .042
        self._aligned = self._aligned or near  # After the last small turn go through without another look.
        self._turned = not self._aligned
        if self._aligned:
            self._scans = self._lost_turns = 0
            self._door_walks += 1
            self._walk(.95 if near else 1.1 if door.ny > .26 else .7)
            if self._door_walks >= 12 and not close:
                self._unstick(door, at_door=True)

    # ---- reward cards -----------------------------------------------
    def _count_card(self):
        if self._card_pending:
            self._card_pending = False
            self.cards += 1

    def _confirmed(self, now):
        self._card_at, self._card_closing = now, now + CARD_CLOSING

    def _pick_card(self, obs, now):
        """Keys 1/2/3 pick, F confirms. Clicks only when the keys did nothing."""
        self._door_walks = self._beacon_walks = self._scans = 0
        shown = _card_set(obs)
        if now < self._card_closing:
            if not obs.confirm_visible:
                self._card_hidden = True
                self.session.sleep(.3)
                return
            if not self._card_hidden and shown == self._card_set:
                if obs.confirm_enabled and now - self._card_at >= CARD_RETRY:
                    self.session.click(*(obs.confirm_pos or CARD_CONFIRM_XY))
                    self._confirmed(now)
                self.session.sleep(.3)
                return
            self._count_card()
            self._card_closing, self._card_tries, self._card_waited = 0.0, 0, False
            self._state_since = now
        if not self._card_waited:
            self._card_waited = True
            self.session.sleep(CARD_SETTLE)
            return
        if self._card_tries and (obs.confirm_enabled or (
                obs.confirm_visible and self._card_tries >= CARD_BLIND_TRIES)):
            self.session.press("f")
            self._card_pending, self._card_set, self._card_hidden = True, shown, False
            self._confirmed(now)
            self.session.sleep(.5)
            return
        self._card_tries += 1
        best = best_reward(obs.cards)
        slot = best.slot if best and self._card_tries <= 2 else 1
        self.session.log(f"Card {slot} of {[(c.tier, c.level) for c in obs.cards]}")
        self.session.press(str(slot))
        if self._card_tries >= 2:
            self.session.click(CARD_SLOTS_X[slot - 1], CARD_CLICK_Y)
        self.session.sleep(.35 if self._card_tries <= 4 else 2)

    # ---- Check-In Incentives ----------------------------------------
    def _redeem(self, obs, now):
        """Claim 2x, else 1x after the 2x price was too high; then give up."""
        if not self._redeem_wanted:
            # "Give Up" could lose the reward, so that is never clicked here.
            self._stop("The Check-In Incentives are open. Claim or leave them yourself.", "incentives")
        if self._redeem_topup:
            self._redeem_topup = False
            step = "1x" if self._redeem_step == "2x" else ""
        elif self._redeem_step:
            if now - self._redeem_at < REDEEM_WAIT:
                self.session.sleep(.4)
                return
            step = self._redeem_step if self._redeem_clicks < 2 else ""
        else:
            step = "2x" if obs.claim_2x_pos else "1x"
        target = {"2x": obs.claim_2x_pos, "1x": obs.claim_1x_pos}.get(step)
        if target is None:
            self._redeem_done = True
            self._redeem(obs, now)
            return
        self._redeem_clicks = self._redeem_clicks + 1 if step == self._redeem_step else 1
        self._redeem_step, self._redeem_at = step, now
        self.session.log(f"Claim {step} with Vitality, click {self._redeem_clicks}")
        self.session.click(*target, delay=1)

    # ---- shop -------------------------------------------------------
    def _shop(self, obs):
        if self.options.buy_in_shops and self._buy(obs.shop):
            return
        self._shop_escs += 1
        if self._shop_escs > 4:
            self._stop("The shop did not close with Esc.", "shop_open")
        self.session.log("Esc: leaving the shop")
        self.session.press("esc")
        self.session.sleep(1)

    def _buy(self, scan):
        """One buying step with the run's own vouchers; False when finished.

        An item is clicked first and bought only once the game shows the same
        price in the right pane and lights the button.
        """
        v = self._visit
        if v is None:
            v = self._visit = {"view": 0, "seen": {}, "skip": set(), "selected": None, "tries": 0,
                               "pending": None, "buys": 0, "fails": 0, "ticks": 0, "scrolls": 0, "done": False}
        v["ticks"] += 1
        if v["done"]:
            return False
        balance = scan.balance if scan else None
        if v["pending"] and balance is not None:
            before, card = v["pending"]
            v["pending"] = None
            if balance != before:
                v["buys"] += 1
                self.bought += 1
                self.session.log(f"Bought {card.name}: vouchers {before} -> {balance}")
            else:
                v["fails"] += 1
                v["skip"].add(card.name)
        if balance is None:
            v["fails"] += 1
        if v["buys"] >= SHOP_MAX_BUYS or v["fails"] >= SHOP_MAX_FAILS or v["ticks"] > SHOP_MAX_TICKS:
            v["done"] = True
            return False
        if balance is None:
            self.session.sleep(.4)
            return True
        if v["view"] is not None:
            v["seen"][v["view"]] = scan.cards
        best = {view: pick_card(cards, balance, v["skip"]) for view, cards in v["seen"].items()}
        unseen = [view for view in (1, 0) if view not in v["seen"]]
        target = unseen[0] if unseen else max(
            (0, 1), key=lambda view: (best[view].rank if best[view] else (), view == v["view"]))
        if target != v["view"] and v["scrolls"] < SHOP_MAX_SCROLLS:
            v.update(view=target, selected=None, scrolls=v["scrolls"] + 1)
            self.session.scroll(*SHOP_SCROLL_XY, -SHOP_SCROLL_NOTCHES if target else SHOP_SCROLL_NOTCHES)
            self.session.sleep(.35)
            return True
        card = pick_card(scan.cards, balance, v["skip"])
        if card is None:
            v["done"] = True
            return False
        chosen = v["selected"]
        same = (chosen is not None and chosen[2] == card.price
                and abs(chosen[0] - card.nx) < .02 and abs(chosen[1] - card.ny) < .02)
        if same and scan.buy_pos and scan.buy_enabled and scan.selected_price == card.price:
            self.session.log(f"Buying {card.name} for {card.price} of {balance} vouchers")
            self.session.click(*scan.buy_pos, delay=.45)
            v.update(pending=(balance, card), selected=None, view=None, tries=0, scrolls=0)
            return True
        v["tries"] = v["tries"] + 1 if same else 1
        if v["tries"] > 3:
            v["fails"] += 1
            v["skip"].add(card.name)
            v.update(selected=None, tries=0)
            return True
        self.session.click(card.nx, card.ny, delay=.25)
        v["selected"] = (card.nx, card.ny, card.price)
        return True
