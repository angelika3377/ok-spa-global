"""Card-game turn pilot: hand decisions, action confirmation and page loop."""
from __future__ import annotations

import re

from PIL import Image

try:  # imported as ``src.cardgame.pilot``
    from . import advise, planner, seals
    from .errors import CardGameExit, _Stop
    from .runner import (
        DISC_BTN,
        ME_BOX,
        OPP_BOX,
        PLAY_BTN,
        SHOP_NEXT,
        _ACTION_POLL,
        _CLICK_POLL,
        _DISCARD_SETTLE,
        _ENGLISH_PAGE_WAIT,
        _PLAY_SETTLE,
        _SETTLE_SLOW_POLL,
        _SETTLE_WARN_AFTER,
        _UNKNOWN_PAGE_POLL,
        _UNSURE_POLL,
        _UNSURE_READS,
        _campaign_page,
        _text,
        check_action,
        confident,
        hand_size,
    )
except ImportError:  # pragma: no cover - direct script-style import
    import advise  # type: ignore
    import planner  # type: ignore
    import seals  # type: ignore
    from errors import CardGameExit, _Stop  # type: ignore
    from runner import (  # type: ignore
        DISC_BTN,
        ME_BOX,
        OPP_BOX,
        PLAY_BTN,
        SHOP_NEXT,
        _ACTION_POLL,
        _CLICK_POLL,
        _DISCARD_SETTLE,
        _ENGLISH_PAGE_WAIT,
        _PLAY_SETTLE,
        _SETTLE_SLOW_POLL,
        _SETTLE_WARN_AFTER,
        _UNKNOWN_PAGE_POLL,
        _UNSURE_POLL,
        _UNSURE_READS,
        _campaign_page,
        _text,
        check_action,
        confident,
        hand_size,
    )


# The speed button of the table (idea: Xicheng-Z/ok-sp, AGPL-3.0).
SPEED_BOX = (170, 40, 250, 80)
_SPEED_RE = re.compile(r"([12])\s*[.,]\s*0\s*[x×X]?")
_SPEED_WAIT = 2.0
_SPEED_TRIES = 2
TABLE_CENTER = (960, 540)


class CardGamePilot:
    """Play the current match using the runner's OCR/input/state primitives."""

    def __init__(self, runner):
        self.runner = runner
        self._speed_done = not runner.double_speed
        self._speed_clicks = self._speed_misses = 0

    def _speed(self, lines, frame):
        """Return (1 or 2, x, y) of the speed button, or None if it cannot be read."""
        x1, y1, x2, y2 = SPEED_BOX

        def read(found, scale=1, left=0, top=0):
            for line in found:
                match = _SPEED_RE.fullmatch(str(line.get("t", "")).strip())
                x, y = left + line.get("cx", -1) / scale, top + line.get("cy", -1) / scale
                if match and x1 <= x <= x2 and y1 <= y <= y2:
                    return int(match[1]), x, y
            return None

        found = read(lines)
        if found is None and frame is not None:  # Small text: once more, enlarged.
            crop = Image.fromarray(frame[y1:y2, x1:x2, ::-1])
            crop = crop.resize((crop.width * 3, crop.height * 3), Image.Resampling.BICUBIC)
            found = read(self.runner._ocr_image(crop), 3, x1, y1)
        return found

    def _speed_up(self, lines, frame):
        """Switch the table to 2.0x; return True after a click (read the page again).

        The game keeps the speed, so this stops once 2.0x was seen.  A second
        click on a label that is only slow to change would switch back to 1.0x:
        wait for the label before another try.
        """
        if self._speed_done:
            return False
        r = self.runner
        found = self._speed(lines, frame)
        if found is None:
            self._speed_misses += 1
            if self._speed_misses >= 2:
                self._speed_done = True
                r._log("未读出倍速按钮，按当前速度继续")
            return False
        speed, x, y = found
        if speed == 2:
            self._speed_done = True
            return False
        if self._speed_clicks >= _SPEED_TRIES:
            self._speed_done = True
            r._log("未能切换到两倍速，按当前速度继续")
            return False
        self._speed_clicks += 1
        r._click(x, y, 0.2)
        self._park_mouse()  # A highlighted button is harder to read.
        deadline = r.session.now() + _SPEED_WAIT
        while r.session.now() < deadline:
            r._sleep(_CLICK_POLL)
            found = self._speed((), r._screen())
            if found and found[0] == 2:
                self._speed_done = True
                r._log("已切换到两倍速")
                break
        return True

    def _park_mouse(self):
        """Move the pointer off a button, without clicking."""
        move = getattr(self.runner.session, "move", None)
        if callable(move):
            move(*TABLE_CENTER)

    def settle_action(self, action):
        """Wait until OCR acknowledges the clicked action, without clicking again.

        An unchanged old frame still showing the same remaining plays/discards is
        not an acknowledgement. Polling ends as soon as the new count or a named
        page appears. Keep normal polling during the initial grace period, then
        switch to low-frequency observation. Reaching the warning threshold only
        logs a warning: waiting continues, and neither the task nor the action is
        retried or disabled. Pause and stop still propagate immediately.
        """
        r = self.runner
        st = r.st
        key, target = ("plays", st.get("plays")) if action == "play" else ("discards", st.get("disc"))
        name = "出牌" if action == "play" else "弃牌"
        started = r.session.now()
        slow_at = started + (_PLAY_SETTLE if action == "play" else _DISCARD_SETTLE)
        warn_at = started + _SETTLE_WARN_AFTER
        slow_logged = False
        warn_logged = False
        new_rounds = 0
        r._sleep(_ACTION_POLL)
        while True:
            lines = r._look()
            text = _text(lines)
            status, _ = r._status(lines)
            acknowledged = status.get(key, "") == str(target)
            # A clearly different, named page (victory/shop/next round/summary)
            # also acknowledges the action.  Missing one OCR label is NOT
            # evidence of a transition: transient OCR noise must not return an
            # old hand to the strategy loop where it could be clicked again.
            page_changed = _campaign_page(lines, text) or any(
                marker in text for marker in ("胜利奖励", "桌边服务", "回合开始")
            )
            # Some English pages are unknown, so the player may click through
            # them.  Another round, read twice, is a new table.
            other_round = status.get("round") not in (None, st.get("cur_round"))
            new_rounds = new_rounds + 1 if r._english and other_round else 0
            page_changed = page_changed or (
                r._english and any(marker in text for marker in ("点击任意处继续", "重新挑战", "领取奖励")))
            if acknowledged or page_changed or new_rounds >= 2:
                r._next_lines = lines
                return
            now = r.session.now()
            if r._english and now - started >= _ENGLISH_PAGE_WAIT:
                raise _Stop("英文界面尚未支持，长时间未确认结果，已停止")
            if not slow_logged and now >= slow_at:
                slow_logged = True
                r._log(f"{name}仍在等待结果，改为低频观察（不会重复{name}）")
            if not warn_logged and now >= warn_at:
                warn_logged = True
                r._log(
                    f"警告：{name}结果等待已超过{int(_SETTLE_WARN_AFTER)}秒，"
                    f"继续低频观察（不会重复{name}）"
                )
            r._sleep(_SETTLE_SLOW_POLL if slow_logged else _ACTION_POLL)

    def wait_markers_gone(self, markers, timeout):
        """Wait for two frames that no longer contain any of ``markers``."""
        r = self.runner
        deadline = r.session.now() + timeout
        missing = 0
        while True:
            r._sleep(_CLICK_POLL)
            lines = r._look()
            text = _text(lines)
            if not any(marker in text for marker in markers):
                missing += 1
                if missing >= 2:
                    r._next_lines = lines
                    return True
            else:
                missing = 0
            if r.session.now() >= deadline:
                return False

    def table_click(self, x, y, markers, timeout):
        """Click a table control, then poll for its page marker to disappear.

        The original delay is retained as the worst-case timeout.  If a label
        remains readable, the full timeout still elapses just as before; only
        an observed transition shortens the pause.
        """
        r = self.runner
        r._click(x, y, 0.2)
        r._wait_markers_gone(markers, timeout)

    def hand(self, ls, status):
        """Port of pilot.hand: play or discard one confirmed hand."""
        r = self.runner
        st = r.st
        rnd = status.get("round") or st.get("banner")
        if not rnd:
            raise CardGameExit("回合未识别")
        if st.get("selecting"):
            reset = next(
                (
                    line for line in ls
                    if str(line.get("t", "")).strip() == "重置"
                    and abs(line.get("cx", 1e9) - 350) < 65
                    and abs(line.get("cy", 1e9) - 810) < 40
                ),
                None,
            )
            if reset:
                r._log("选牌异常，重置后重新识别")
                self._reset_selection(reset["cx"], reset["cy"])
            st.pop("selecting", None)
            r._save_state()
            return None
        frame, hand = r._hand()
        expected = hand_size(ls)
        self._trust_marked(hand)
        if not confident(hand, expected):
            st["unsure"] = st.get("unsure", 0) + 1
            if st["unsure"] < _UNSURE_READS:
                r._sleep(_UNSURE_POLL)
                return None
            r._log(
                "手牌识别",
                len(hand),
                "界面张数",
                expected,
                "低置信位置",
                [(i, card.get("card"), card["rank_conf"], float(card["suit_conf"])) for i, card in enumerate(hand, 1)
                 if card["rank_conf"] < 0.8 or card["suit_conf"] < 0.6],
                "全部牌",
                [f"{card.get('card')} {card['rank_conf']}/{card['suit_conf']}" for card in hand],
            )
            r._save_debug(frame, "hand_unsure")
            # This error ends the current reading streak.  The campaign loop will
            # retry this failed round, and that retry deserves the full budget of
            # fresh reads; carrying 8 forward made every following poll fail
            # immediately and exhausted max_errors in a few seconds.
            st["unsure"] = 0
            raise CardGameExit("手牌不确定")
        st["unsure"] = 0
        if any(card.get("selected") for card in hand):
            raise CardGameExit("已选牌，检查状态")

        if self._speed_up(ls, frame):
            return None

        cards = [card["card"] for card in hand]
        if st.get("cur_round") != rnd:
            st.update(
                cur_round=rnd,
                disc=st.get("max_disc", 3),
                plays=st.get("max_plays", 3),
                pred=0,
                seen=[],
            )
        for key, target in (("plays", "plays"), ("discards", "disc")):
            value = status.get(key, "")
            if value.isdigit() and 0 <= int(value) <= 7:
                st[target] = int(value)
        if st.get("plays", 0) < 1:
            raise CardGameExit("无出牌次数")

        me = r._num(ME_BOX)
        round_no, total_rounds = rnd.split("/")
        opp = r._num(OPP_BOX)
        # A boss can exceed the previous target by several times. Never synthesize a score.
        if st.get("verified_round") != rnd or opp != st.get("verified_target"):
            previous = st.get("verified_target") if st.get("verified_round") != rnd else None
            opp = r._verify_target(opp, previous, status.get("opp"))
            st.update(verified_round=rnd, verified_target=opp)
            r._log("目标已核对", rnd, opp)
        if me is None or me != st.get("pred", 0):
            check_me = r._read_num(ME_BOX, grab=True)
            if me is None or check_me != me:
                raise CardGameExit("我方分数未确认")
            if st.get("pred"):  # A card was scored differently: note it, to correct the rules later.
                r._log("得分与计算不符", rnd, "预计", st["pred"], "实际", me, [k.get("name") for k in st.get("knowers", [])])
                st["pred"] = me
                st["recheck_owned"] = True  # The next shop shows the real counters.
        if me >= opp:
            st["won_wait"] = st.get("won_wait", 0) + 1
            if st["won_wait"] > 10:
                raise CardGameExit("分数异常（我方>=对方但没出胜利画面）")
            r._sleep(1.2)
            return None
        st["won_wait"] = 0
        st["last_play"] = st.get("plays") == 1
        st.setdefault("targets", {}).setdefault(total_rounds, {})[round_no] = opp

        if st.get("balance_round") != rnd:
            money = r._money()
            st["money"] = money if money is not None and 0 <= money <= 150 else None
            st["balance_round"] = rnd
        if seals.use_on_hand(r, ls, hand):
            return None  # The cards or the page changed: read the table again.
        action, idx, best = planner.choose(cards, st, opp - me)
        check_action(action, idx, len(cards), st["disc"])
        r._log(rnd, me, "/", opp, "出弃", st["plays"], st["disc"], " ".join(cards), best["牌型"], best["分数"], action, idx)
        # Never act on a number/hand that changed while we were planning.
        again = r._hand(False)[1]
        self._trust_marked(again)
        if (
            not confident(again, len(cards))
            or any(card.get("selected") for card in again)
            or [card["card"] for card in again] != cards
        ):
            raise CardGameExit("手牌变化")
        st["selecting"] = True
        r._save_state()
        r._select(idx, before=again)
        st.pop("selecting", None)
        if action == "play":
            r._click(*PLAY_BTN, 0.2)
            held = st.get("knowers", [])
            st["knowers"] = advise.with_growth(held, advise.gains(held, best, len(idx)))
            st["pred"] = me + best["分数"]
            st["plays"] -= 1
            st.setdefault("played", {})
            st["played"][best["牌型"]] = st["played"].get(best["牌型"], 0) + 1
        else:
            r._click(*DISC_BTN, 0.2)
            st["disc"] = st.get("disc", 0) - 1
        st.setdefault("seen", []).extend(cards[i - 1] for i in idx)
        st["last_discards"] = st["disc"]
        r._save_state()
        if action == "discard":
            self._park_mouse()  # The highlighted button hides its new count.
        r._settle_action(action)
        return None

    def _trust_marked(self, hand):
        """A seal's ornament dims a card: expect a little less from cards marked by us."""
        marks = self.runner.st.get("marks") or {}
        for card in hand:
            if card.get("card") in marks and card["rank_conf"] >= 0.6 and card["suit_conf"] >= 0.45:
                card["rank_conf"] = max(card["rank_conf"], 0.8)
                card["suit_conf"] = max(card["suit_conf"], 0.6)

    def _reset_selection(self, x, y):
        """Click Reset and wait until every card lies flat again.

        A lost click is repeated once, but only if the raised cards did not move.
        """
        r = self.runner

        def layout():
            hand = r._hand(stable=False)[1]
            return [(card.get("card"), bool(card.get("selected")), card.get("y")) for card in hand]

        before = layout()
        for _ in range(2):
            r._click(x, y)
            flat = 0
            deadline = r.session.now() + 2.0
            while True:
                now = layout()
                flat = flat + 1 if now and not any(raised for _, raised, _ in now) else 0
                if flat >= 2:
                    return
                if r.session.now() >= deadline:
                    break
                r._sleep(_CLICK_POLL)
            if now != before:
                break
        raise CardGameExit("重置选牌未确认，未出牌")

    def run(self):
        """Port of pilot.run's page state machine.

        Returns ``'idle'`` when the pilot reaches a campaign-owned page
        (settlement, lobby, reward, refill) or cannot confirm the page for
        ``pilot_idle_timeout`` seconds.  It deliberately never clicks any
        settlement, reward, refill or endless choice itself.
        """
        r = self.runner
        st = r.st
        idle = r.session.now()
        t = ""
        while r.session.now() - idle < r.pilot_idle_timeout:
            ls = r._look()
            t = _text(ls)
            if "购买铁币" in t or "补充" in t or "行程不足" in t:
                cancel = next((line for line in ls if str(line.get("t", "")).strip() == "取消"), None)
                if cancel:
                    r._click(cancel["cx"], cancel["cy"])
                r._log("停止，补充提示")
                return "idle"
            # The English prompt is also shown inside a match, so it is handled below.
            if _campaign_page(ls, t) and not (r._english and "点击任意处继续" in t):
                r._log("交回推关流程", t[:250])
                return "idle"
            if r.use_seals and r._english and seals.choosing(ls):
                r._log("关闭未完成的火漆印章选牌")
                seals.leave(r)
                st["seal_skip"] = st.get("cur_round") or "?"
                r._save_state()
            elif "桌边服务" in t and "下一回合" in t:
                if not r._shop(ls):
                    return "idle"
                r._table_click(*SHOP_NEXT, ("下一回合", "桌边服务"), 1.3)
            elif "回合开始" in t and "对手得分" in t:
                match = re.search(r"回合(\d+/\d+)", t)
                if match:
                    r._new_english_match(match[1])
                    st = r.st
                    st["banner"] = match[1]
                r._table_click(960, 300, ("回合开始",), 0.9)
            elif "剩余出牌次数" in t or ("胜利奖励" in t and "秘密线索" in t):
                for knower in st.get("knowers", []):
                    if knower.get("name") == "苦修" and st.get("disc", 0) >= 3:
                        knower["mult"] = round(knower.get("mult", 1) + 0.3, 2)
                r._save_state()
                r._log("胜利", st.get("cur_round"))
                # clue/victory page: skip at once, then wait until the reward
                # heading is really gone instead of always sleeping a full second
                r._table_click(960, 250, ("胜利奖励", "秘密线索"), 1.0)
            elif ("出牌" in t or "弃牌" in t) and ("对方" in t or "火漆" in t) and "回合" in t:
                status, _ = r._status(ls)
                r._new_english_match(status.get("round"))
                st = r.st
                r._pilot_hand(ls, status)
            elif r._english and "点击任意处继续" in t:
                r._table_click(960, 300, ("点击任意处继续",), 1.0)
            else:
                r._sleep(_UNKNOWN_PAGE_POLL)
                continue
            idle = r.session.now()
        r._log("停止，无法确认界面", t[:300])
        return "idle"
