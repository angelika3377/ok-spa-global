"""Automated driver for the card game (竞秘 / 红藤秘弈).

This is a port of the *active* upstream driver: ``campaign.py`` navigates the
menus and owns the safety stops, ``pilot.py`` plays and shops, and a few pure
helpers come from ``game.py`` and ``auto.py``.  The old interactive shop in
``auto.py`` is not part of that flow; the active shop (including rerolls and
level upgrades) lives in ``pilot.shop`` and is what is ported here.

Everything that touches the game goes through the small session protocol:

    session.screen() -> BGR uint8 ndarray, shape (1080, 1920, 3)
    session.click(x, y, delay=0.7)  # foreground click, then sleep(delay)
    session.sleep(seconds)
    session.now() -> monotonic float
    session.ocr(frame) -> [{'t', 'x', 'y', 'cx', 'cy'}, ...]
    session.log(*args)
    session.save(frame, tag)        # optional, best effort
    session.state_dir               # writable folder for state files

No screenshots, keyboard hooks, clicker sockets or OCR engines are touched by
this module.  Expected exits and safety stops raise :class:`CardGameExit`
with a user-facing Chinese message.  ``run()`` returns a short status string
for normal, intentional endings (for example ``'single_done'``).
"""
from __future__ import annotations

import copy
import json
import math
import os
import re
import tempfile

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps

try:  # imported as ``cardgame.runner`` / ``src.cardgame.runner``
    from . import advise, market, planner, recog, strategy, target_guard
except ImportError:  # pragma: no cover - direct script-style import
    import advise  # type: ignore
    import market  # type: ignore
    import planner  # type: ignore
    import recog  # type: ignore
    import strategy  # type: ignore
    import target_guard  # type: ignore


class CardGameExit(Exception):
    """Expected abort with a message suitable for showing to the user."""


class _Stop(CardGameExit):
    """A terminal campaign safety stop; the retry loop must not swallow it."""


# Button centres measured from the 1920x1080 game client.  OCR only decides
# WHICH page is visible; these fixed buttons are never taken from OCR centres.
FIX = {
    "挑战": (1680, 950),
    "开始竞秘": (1666, 986),
    "右箭头": (1844, 530),
    "结算": (699, 969),
    "跳过": (706, 989),
    "取消": (788, 763),
    "继续": (960, 900),
}
PLAY_BTN = (1227, 692)
DISC_BTN = (692, 692)
SHOP_REROLL = (748, 967)
SHOP_NEXT = (1203, 967)
ME_BOX = (1576, 137, 1656, 177)
OPP_BOX = (1803, 137, 1900, 177)
MONEY_BOX = (330, 38, 430, 92)

_DONE_RE = re.compile(r"已通.?3[/／]3")
_LOCKED_RE = re.compile(r"未解锁|解锁条件")
_STOP_WORDS = (
    "f8", "停止", "中止", "中断", "取消", "退出", "stop", "cancel", "abort",
    "interrupt", "session_locked", "会话已锁",
)
_PERMANENT_WORDS = ("模板缺失", "最小化", "尺寸变化", "分辨率", "无法独占", "session locked")
_TRANSIENT_WORDS = ("切换", "焦点", "前台", "activate", "foreground", "被占用", "遮挡", "focus", "激活")
_FOCUS_GIVE_UP = "游戏一直无法切到前台（窗口被遮挡、最小化或键鼠被占用）"
_UNSURE_READS = 8
_UNSURE_POLL = 0.35

# 画面的稳定与动画等待留有余量，但避免每一步都用肉眼可见的长停顿。
_HAND_SETTLE = 0.32
_SELECT_SETTLE = 0.14
_SELECT_CONFIRM = 0.09
_SELECT_CLICK_SETTLE = 0.06
# 出牌/弃牌不再盲等：看到次数已扣减才返回；超时则安全停下，绝不重按。
_PLAY_SETTLE = 2.4
_DISCARD_SETTLE = 0.9
_ACTION_POLL = 0.12
_CLICK_POLL = 0.12
_BALANCE_READ_DELAY = 0.3
_BALANCE_POLL_DELAYS = (0.25, 0.3, 0.35, 0.45, 0.55, 0.7, 0.9, 1.0)
_SHOP_CLICK_SETTLE = 0.35
_UNKNOWN_PAGE_POLL = 0.28


def _text(lines):
    return "|".join(str(line.get("t", "")).replace(" ", "").replace("／", "/") for line in lines)


def hand_size(lines):
    """Read the ``n/12`` hand counter shown above the cards."""
    for line in lines:
        if abs(line.get("cx", 1e9) - 965) > 80 or not 980 <= line.get("cy", -1e9) <= 1030:
            continue
        match = re.fullmatch(r"(\d{1,2})/(\d{1,2})", _text([line]))
        if match and 5 <= int(match[1]) <= int(match[2]) <= 12:
            return int(match[1])
    return None


def confident(cards, expected=None):
    """Accept five or more cards only when OCR confidence is high enough."""
    return (
        len(cards) >= 5
        and (expected is None or len(cards) == expected)
        and all(card["rank_conf"] >= 0.8 and card["suit_conf"] >= 0.6 for card in cards)
    )


def check_action(action, idx, size, discards):
    """Reject malformed strategy output before any card is clicked."""
    if (
        action not in ("play", "discard")
        or not isinstance(idx, (list, tuple))
        or not 1 <= len(idx) <= 5
        or any(type(i) is not int or not 1 <= i <= size for i in idx)
        or len(set(idx)) != len(idx)
        or (action == "discard" and discards < 1)
    ):
        raise CardGameExit("选牌指令异常，未点击")


def displayed_price(lines, x, y):
    """Read a shop price printed at the offer row, not inferred from change."""
    digits = []
    for line in lines:
        if abs(line.get("cy", -1e9) - y) > 12:
            continue
        label = str(line.get("t", "")).replace(" ", "")
        merged = label.endswith("购买")
        if abs(line.get("cx", 1e9) - (x if merged else x - 22)) > (20 if merged else 14):
            continue
        match = re.fullmatch(r"值?([1-9]|1[0-8])(?:[|丨]购买)?", label)
        if match:
            digits.append(int(match[1]))
    return digits[0] if len(digits) == 1 else None


def _btn(lines, name):
    """Return the OCR line whose whole text (ignoring spaces) is ``name``."""
    for line in lines:
        if str(line.get("t", "")).replace(" ", "") == name:
            return line
    return None


def _contains_any(message, words):
    low = str(message).lower()
    return any(word.lower() in low for word in words)


def _is_stop(exc):
    return _contains_any(exc, _STOP_WORDS)


def _is_permanent(exc):
    return _contains_any(exc, _PERMANENT_WORDS)


def _is_transient(exc):
    return _contains_any(exc, _TRANSIENT_WORDS)


def _font(size):
    # Upstream uses arial.ttf.  Fall back to Pillow's bundled font on hosts
    # without it; OCR here only needs the same dark-on-white context style.
    for name in ("arial.ttf", os.path.join("C:\\Windows\\Fonts", "arial.ttf"), "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    try:
        return ImageFont.load_default(size=size)
    except TypeError:  # older Pillow
        return ImageFont.load_default()


def _digits(lines):
    return re.sub(r"\D", "", " ".join(str(line.get("t", "")) for line in (lines or [])))


def _fresh_persistent_state():
    defaults = copy.deepcopy(getattr(advise, "DEFAULT_STATE", {
        "levels": {}, "knowers": [], "seals": [], "last_discards": 3,
        "max_disc": 3, "max_plays": 3, "slots": 6, "targets": {},
    }))
    for key, value in {
        "levels": {}, "knowers": [], "seals": [], "owned": [], "played": {},
        "targets": {}, "pending": None,
    }.items():
        defaults.setdefault(key, copy.deepcopy(value))
    return defaults


class CardGameRunner:
    """Play the card game through a foreground UI session.

    ``mode`` is one of:

    * ``'campaign'`` (default): navigate menus and play until all characters
      are finished, a safety stop triggers, or ``idle_timeout`` expires.
    * ``'single'``: campaign navigation, but return ``'single_done'`` after
      the first settlement page has been handled (reward/skip/retry).
    * ``'pilot'``: only play/shop the match currently on screen; return
      ``'idle'`` when a campaign-owned page (settlement, reward, refill or
      lobby) is visible or after ``pilot_idle_timeout`` without progress.

    ``run()`` returns ``'single_done'`` or ``'all_cleared'`` for campaign
    modes, and ``'idle'`` for pilot mode.  Every stop/failure raises
    :class:`CardGameExit`.

    State is persisted atomically as ``state.json`` and ``character.json``
    under ``state_dir`` (default: ``session.state_dir``).  ``state_path``
    overrides the former while keeping the latter beside it.
    """

    def __init__(
        self,
        session,
        rewards=False,
        mode="campaign",
        *,
        state_dir=None,
        state_path=None,
        pilot_idle_timeout=24.0,
        idle_timeout=90.0,
        max_losses=5,
        max_errors=6,
        max_transient=120,
        max_character_hops=8,
    ):
        if mode not in ("campaign", "single", "pilot"):
            raise ValueError("mode must be 'campaign', 'single' or 'pilot'")
        for attr in ("screen", "click", "sleep", "now", "ocr", "log"):
            if not callable(getattr(session, attr, None)):
                raise TypeError(f"session.{attr} must be callable")
        for name, value, minimum in (
            ("pilot_idle_timeout", pilot_idle_timeout, 0.0),
            ("idle_timeout", idle_timeout, 0.0),
            ("max_losses", max_losses, 1),
            ("max_errors", max_errors, 1),
            ("max_transient", max_transient, 0),
            ("max_character_hops", max_character_hops, 1),
        ):
            if not isinstance(value, (int, float)) or isinstance(value, bool) or value < minimum or not math.isfinite(value):
                raise ValueError(f"{name} must be a finite number >= {minimum}")

        self.session = session
        self.rewards = bool(rewards)
        self.mode = mode
        self.pilot_idle_timeout = float(pilot_idle_timeout)
        self.idle_timeout = float(idle_timeout)
        self.max_losses = int(max_losses)
        self.max_errors = int(max_errors)
        self.max_transient = int(max_transient)
        self.max_character_hops = int(max_character_hops)

        if state_path is None:
            if state_dir is None:
                state_dir = getattr(session, "state_dir", None)
            if not state_dir:
                raise ValueError("state_dir or state_path is required")
            self.state_dir = os.fspath(state_dir)
            self.state_path = os.path.join(self.state_dir, "state.json")
        else:
            self.state_path = os.path.abspath(os.fspath(state_path))
            self.state_dir = os.fspath(state_dir) if state_dir is not None else os.path.dirname(self.state_path)
        os.makedirs(self.state_dir, exist_ok=True)
        self.character_path = os.path.join(self.state_dir, "character.json")

        self._last_frame = None
        # One already-observed OCR result may be consumed by the next _look(),
        # so an adaptive wait does not pay for the same frame twice.
        self._next_lines = None
        self._last_lines = []
        self._click_count = 0
        self._transient_failures = 0
        self.st = self._load_state()

    # ------------------------------------------------------------------ state
    def _load_state(self):
        st = _fresh_persistent_state()
        if os.path.exists(self.state_path):
            try:
                with open(self.state_path, encoding="utf-8-sig") as f:
                    data = json.load(f)
            except (OSError, ValueError) as exc:
                raise CardGameExit(f"状态文件无法读取：{self.state_path}") from exc
            if not isinstance(data, dict):
                raise CardGameExit(f"状态文件格式错误：{self.state_path}")
            st.update(data)
        # Old/partial files (for example from the pre-pilot auto.py) may lack
        # containers that strategy/market mutate unconditionally.
        for key, value in {
            "levels": {}, "knowers": [], "seals": [], "owned": [], "played": {},
            "targets": {}, "max_disc": 3, "max_plays": 3, "slots": 6,
        }.items():
            st.setdefault(key, copy.deepcopy(value))
        return st

    @staticmethod
    def _atomic_write_json(path, obj, **dump):
        folder = os.path.dirname(os.path.abspath(path))
        os.makedirs(folder, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=f".{os.path.basename(path)}.", suffix=".tmp", dir=folder)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(obj, f, **dump)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, path)
        finally:
            try:
                if os.path.exists(tmp):
                    os.unlink(tmp)
            except OSError:
                pass

    def _save_state(self):
        self._atomic_write_json(self.state_path, self.st, ensure_ascii=False, indent=1)

    def _read_character(self):
        if not os.path.exists(self.character_path):
            return {}
        try:
            with open(self.character_path, encoding="utf-8-sig") as f:
                data = json.load(f)
        except (OSError, ValueError) as exc:
            raise CardGameExit("角色规则文件无法读取") from exc
        if not isinstance(data, dict):
            raise CardGameExit("角色规则文件格式错误")
        return data

    def _write_character(self, data):
        self._atomic_write_json(self.character_path, data, ensure_ascii=False, indent=1)

    def _new_run(self):
        old = self.st
        st = {
            "levels": {},
            "knowers": [],
            "seals": [],
            "last_discards": 3,
            "max_disc": old.get("max_disc", 3),
            "max_plays": old.get("max_plays", 3),
            "slots": old.get("slots", 6),
            "targets": copy.deepcopy(old.get("targets", {})),
        }
        st.update(self._read_character())  # e.g. no_face for a deck without J/Q/K
        self.st = st
        self._save_state()

    # ------------------------------------------------------- session wrappers
    def _log(self, *args):
        try:
            self.session.log(*args)
        except Exception:
            # Logging is diagnostic only and must never abort gameplay.
            pass

    def _sleep(self, seconds):
        self.session.sleep(float(seconds))

    def _click(self, x, y, delay=0.7):
        self._click_count += 1
        return self.session.click(float(x), float(y), delay=float(delay))

    def _screen(self):
        frame = self.session.screen()
        if (
            not isinstance(frame, np.ndarray)
            or frame.shape != (1080, 1920, 3)
            or frame.dtype != np.uint8
        ):
            raise CardGameExit("游戏最小化或尺寸变化（需要 1920x1080 BGR uint8 画面）")
        # A fresh capture invalidates any one-shot OCR result not yet consumed.
        self._next_lines = None
        self._last_frame = frame
        return frame

    def _read_lines_from_frame(self, frame):
        lines = self.session.ocr(frame)
        if lines is None:
            return []
        if not isinstance(lines, (list, tuple)):
            raise CardGameExit("OCR 返回格式无效")
        out = []
        for line in lines:
            if isinstance(line, dict) and "t" in line:
                item = dict(line)
                item["t"] = str(item["t"])
                out.append(item)
        return out

    def _look(self):
        if self._next_lines is not None:
            lines = self._next_lines
            self._next_lines = None
            self._last_lines = lines
            return lines
        frame = self._screen()
        lines = self._read_lines_from_frame(frame)
        self._last_lines = lines
        return lines

    def _ocr_image(self, image):
        """OCR an in-memory Pillow image in the frozen BGR-array protocol."""
        if image.mode != "RGB":
            image = image.convert("RGB")
        rgb = np.asarray(image, dtype=np.uint8)
        bgr = np.ascontiguousarray(rgb[:, :, ::-1])
        return self.session.ocr(bgr)

    def _save_debug(self, frame, tag):
        save = getattr(self.session, "save", None)
        if not callable(save):
            return
        try:
            save(frame, tag)
        except Exception:
            pass

    # ------------------------------------------------------- OCR/read numbers
    def _read_num(self, box, grab=True):
        """OCR a number inside ``box``; a new frame is read when ``grab``."""
        frame = self._screen() if (grab or self._last_frame is None) else self._last_frame
        x1, y1, x2, y2 = (int(v) for v in box)
        raw = Image.fromarray(np.ascontiguousarray(frame[y1:y2, x1:x2, ::-1]), "RGB")
        digits = _digits(self._ocr_image(raw))
        if digits:
            return int(digits)
        im = raw.convert("L")
        im = im.point(lambda v: 0 if v > 150 else 255)
        im = im.resize((im.width * 2, im.height * 2))
        canvas = Image.new("L", (im.width + 340, max(160, im.height + 40)), 255)
        canvas.paste(im, (320, 20))
        ImageDraw.Draw(canvas).text((20, 50), "Gold", fill=0, font=_font(56))
        digits = _digits(self._ocr_image(canvas))
        return int(digits) if digits else None

    def _num(self, box):
        return self._read_num(box, grab=False)

    def _money(self):
        frame = self._screen()
        x1, y1, x2, y2 = MONEY_BOX
        raw = Image.fromarray(np.ascontiguousarray(frame[y1:y2, x1:x2, ::-1]), "RGB")
        digits = _digits(self._ocr_image(raw))
        if digits:
            return int(digits)
        src = raw.convert("L")
        variants = [(150, 2), (100, 2), (190, 1.5), (None, 2)]
        for threshold, scale in variants:
            im = ImageOps.invert(src) if threshold is None else src.point(lambda v, th=threshold: 0 if v > th else 255)
            im = im.resize((int(100 * scale), int(54 * scale)), Image.LANCZOS)
            canvas = Image.new("L", (700, 200), 255)
            canvas.paste(im, (320, (200 - im.height) // 2))
            ImageDraw.Draw(canvas).text((20, 60), "Gold", fill=0, font=_font(56))
            digits = _digits(self._ocr_image(canvas))
            if digits:
                return int(digits)
        return self._read_num((342, 38, 420, 88), grab=False)

    def _stable_money(self):
        """Money read twice a short pause apart; only equal in-range reads are a balance."""
        a = self._money()
        self._sleep(_BALANCE_READ_DELAY)
        b = self._money()
        if a == b and a is not None and 0 <= a <= 150:
            return a
        return None

    def _verify_target(self, first, previous=None, full=None):
        value = target_guard.confirmed_target(
            first, lambda: self._read_num(OPP_BOX, grab=True), previous, full, self._log
        )
        if value is None:
            raise CardGameExit("目标分未确认")
        return value

    def _settled_balance(self, expected):
        """Wait for the purchase animation to show the expected balance."""
        balance = self._money()
        # Poll sooner, but keep the original ~4.5 s worst-case observation
        # window: a static longer sleep can miss a fast UI and is slower than
        # necessary, while shortening the deadline would weaken verification.
        for delay in _BALANCE_POLL_DELAYS:
            if balance == expected:
                return balance
            self._sleep(delay)
            balance = self._money()
        return balance

    def _price(self, btn):
        """Read only the price digits, preserving anti-aliased strokes."""
        if self._last_frame is None:
            self._screen()
        frame = self._last_frame
        x, y = btn
        raw = Image.fromarray(np.ascontiguousarray(frame[y - 12:y + 12, x - 36:x - 5, ::-1]), "RGB")
        gray = ImageOps.autocontrast(raw.convert("L"))
        gray = gray.resize((gray.width * 5, gray.height * 5), Image.Resampling.LANCZOS)
        lines = self._ocr_image(gray) or []
        if len(lines) == 1:
            price_text = str(lines[0].get("t", "")).strip()
            if re.fullmatch(r"[1-9]|1[0-8]", price_text):
                return int(price_text)
        return 99

    # ----------------------------------------------------------- hand/select
    def _hand(self, stable=True):
        """Return (last BGR frame, recognised hand); retry while still moving."""
        prev = None
        hand = []
        frame = None
        for _ in range(8):
            frame = self._screen()
            try:
                hand = recog.read_hand(frame)
            except SystemExit as exc:  # template validation in recog.templates()
                raise CardGameExit(str(exc) or "卡牌模板缺失，请重新安装") from exc
            sig = [(c.get("x"), c.get("card")) for c in hand]
            if not stable or (sig == prev and hand):
                return frame, hand
            prev = sig
            self._sleep(_HAND_SETTLE)
        return frame, hand

    def _select(self, idx, before=None):
        """Select exactly the 1-based card positions in ``idx`` before acting.

        ``before`` is the confirmed pre-selection hand.  With it, raised cards
        are verified against that known layout (raised-corner crop and the
        lower-edge strip) instead of trusting the reader's own flags; without
        it the reader's flags are used as before.
        """
        desired = set(idx)
        tpls = None
        if before is not None:
            try:
                tpls = recog.templates()
            except SystemExit as exc:
                raise CardGameExit(str(exc) or "卡牌模板缺失，请重新安装") from exc

        def scan():
            frame, hand = self._hand(stable=False)
            if before is not None:
                return hand, recog.checked_selection(frame, hand, before, tpls=tpls)

            def raised(cards):
                return {i + 1 for i, card in enumerate(cards) if card.get("selected")}

            return hand, raised(hand)

        got = None
        for attempt in range(4):
            self._sleep(_SELECT_SETTLE)
            hand, got = scan()
            if got is None:
                continue
            if attempt or got:
                self._sleep(_SELECT_CONFIRM)
                other, confirmed = scan()
                if len(other) != len(hand) or confirmed != got:
                    got = None
                    continue
            if got == desired:
                return
            if attempt == 3 or not desired.issubset(range(1, len(hand) + 1)):
                break
            for i in sorted(got ^ desired):
                card = hand[i - 1]
                if before is not None and i not in got:
                    # A false top may place the observed click point above the card.
                    card = before[i - 1]
                # A raised card's centre moved up by about 60px.
                self._click(card["x"], card["y"] - (60 if i in got else 0))
                self._sleep(_SELECT_CLICK_SETTLE)
        if got is None:
            raise CardGameExit("选牌后牌面或位置无法确认，未出牌")
        raise CardGameExit(f"选中不符: 想要 {sorted(idx)} 实际 {sorted(got)}，未出牌")

    # --------------------------------------------------------------- game text
    @staticmethod
    def _status(lines):
        """Port of game.status: round/plays/discards from one OCR result."""
        joined = " | ".join(str(line.get("t", "")) for line in lines)
        status = {}
        patterns = [
            ("round", r"回合\s*(\d+)\s*[/／]\s*(\d+)"),
            ("opp", r"对方\W*(\d+)"),
            ("me", r"我方\W*(\d+)"),
            ("plays", r"出牌\W*(\d+)"),
            ("discards", r"弃牌\W*(\d+)"),
            ("deck", r"(\d+)\s*[/／]\s*52"),
        ]
        for key, pattern in patterns:
            match = re.search(pattern, joined)
            if match:
                status[key] = "/".join(match.groups())
        if "me" not in status:
            anchor = next((line for line in lines if "方" in str(line.get("t", "")) and line.get("cx", 9999) < 1700 and line.get("cy", 9999) < 200), None)
            if anchor:
                nums = [
                    line for line in lines
                    if re.fullmatch(r"[\d,，]+", str(line.get("t", "")).replace(" ", ""))
                    and abs(line.get("cy", 1e9) - anchor["cy"]) < 20
                    and 0 < line.get("cx", -1e9) - anchor["cx"] < 200
                ]
                if nums:
                    status["me"] = re.sub(r"\D", "", str(nums[0]["t"]))
        return status, joined

    @staticmethod
    def _next_round_btn(lines):
        return any(
            str(line.get("t", "")).replace(" ", "") == "下一回合"
            and abs(line.get("cx", 1e9) - 1203) < 25
            and abs(line.get("cy", 1e9) - 967) < 20
            for line in lines
        )

    @staticmethod
    def _offer_present(rows, name, x, y):
        return any(tuple(row[1:4]) == (name, x, y) for row in rows)

    # ------------------------------------------------------------------ pilot
    def _settle_action(self, action):
        """Wait until OCR acknowledges the clicked action, never for a full animation.

        An unchanged old frame still showing the same remaining plays/discards is
        not an acknowledgement.  Timing out raises instead of returning to the
        strategy loop, which could otherwise click PLAY/DISCARD a second time.
        """
        st = self.st
        key, target = ("plays", st.get("plays")) if action == "play" else ("discards", st.get("disc"))
        timeout = _PLAY_SETTLE if action == "play" else _DISCARD_SETTLE
        deadline = self.session.now() + timeout
        self._sleep(_ACTION_POLL)
        while True:
            lines = self._look()
            text = _text(lines)
            status, _ = self._status(lines)
            acknowledged = status.get(key, "") == str(target)
            # A clearly different, named page (victory/shop/next round/summary)
            # also acknowledges the action.  Missing one OCR label is NOT
            # evidence of a transition: transient OCR noise must not return an
            # old hand to the strategy loop where it could be clicked again.
            page_changed = any(
                marker in text
                for marker in ("胜利奖励", "桌边服务", "回合开始", "竞秘失败", "领取奖励", "结算")
            )
            if acknowledged or page_changed:
                self._next_lines = lines
                return
            if self.session.now() >= deadline:
                raise CardGameExit("出牌结果未确认" if action == "play" else "弃牌结果未确认")
            self._sleep(_ACTION_POLL)

    def _wait_markers_gone(self, markers, timeout):
        """Wait for two frames that no longer contain any of ``markers``."""
        deadline = self.session.now() + timeout
        missing = 0
        while True:
            self._sleep(_CLICK_POLL)
            lines = self._look()
            text = _text(lines)
            if not any(marker in text for marker in markers):
                missing += 1
                if missing >= 2:
                    self._next_lines = lines
                    return True
            else:
                missing = 0
            if self.session.now() >= deadline:
                return False

    def _table_click(self, x, y, markers, timeout):
        """Click a table control, then poll for its page marker to disappear.

        The original delay is retained as the worst-case timeout.  If a label
        remains readable, the full timeout still elapses just as before; only
        an observed transition shortens the pause.
        """
        self._click(x, y, 0.2)
        self._wait_markers_gone(markers, timeout)

    def _pilot_hand(self, ls, status):
        """Port of pilot.hand: play or discard one confirmed hand."""
        st = self.st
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
                self._log("选牌异常，重置后重新识别")
                self._click(reset["cx"], reset["cy"])
            st.pop("selecting", None)
            self._save_state()
            return None
        frame, hand = self._hand()
        expected = hand_size(ls)
        if not confident(hand, expected):
            st["unsure"] = st.get("unsure", 0) + 1
            if st["unsure"] < _UNSURE_READS:
                self._sleep(_UNSURE_POLL)
                return None
            self._log(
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
            self._save_debug(frame, "hand_unsure")
            # This error ends the current reading streak.  The campaign loop will
            # retry this failed round, and that retry deserves the full budget of
            # fresh reads; carrying 8 forward made every following poll fail
            # immediately and exhausted max_errors in a few seconds.
            st["unsure"] = 0
            raise CardGameExit("手牌不确定")
        st["unsure"] = 0
        if any(card.get("selected") for card in hand):
            raise CardGameExit("已选牌，检查状态")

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

        me = self._num(ME_BOX)
        r, n = rnd.split("/")
        opp = self._num(OPP_BOX)
        # A boss can exceed the previous target by several times. Never synthesize a score.
        if st.get("verified_round") != rnd or opp != st.get("verified_target"):
            previous = st.get("verified_target") if st.get("verified_round") != rnd else None
            opp = self._verify_target(opp, previous, status.get("opp"))
            st.update(verified_round=rnd, verified_target=opp)
            self._log("目标已核对", rnd, opp)
        if me is None or me != st.get("pred", 0):
            check_me = self._read_num(ME_BOX, grab=True)
            if me is None or check_me != me:
                raise CardGameExit("我方分数未确认")
        if me >= opp:
            st["won_wait"] = st.get("won_wait", 0) + 1
            if st["won_wait"] > 10:
                raise CardGameExit("分数异常（我方>=对方但没出胜利画面）")
            self._sleep(1.2)
            return None
        st["won_wait"] = 0
        st["last_play"] = st.get("plays") == 1
        st.setdefault("targets", {}).setdefault(n, {})[r] = opp

        if st.get("balance_round") != rnd:
            money = self._money()
            st["money"] = money if money is not None and 0 <= money <= 150 else None
            st["balance_round"] = rnd
        action, idx, best = planner.choose(cards, st, opp - me)
        check_action(action, idx, len(cards), st["disc"])
        self._log(rnd, me, "/", opp, "出弃", st["plays"], st["disc"], " ".join(cards), best["牌型"], best["分数"], action, idx)
        # Never act on a number/hand that changed while we were planning.
        again = self._hand(False)[1]
        if (
            not confident(again, len(cards))
            or any(card.get("selected") for card in again)
            or [card["card"] for card in again] != cards
        ):
            raise CardGameExit("手牌变化")
        st["selecting"] = True
        self._save_state()
        self._select(idx, before=again)
        st.pop("selecting", None)
        if action == "play":
            self._click(*PLAY_BTN, 0.2)
            for knower in st.get("knowers", []):
                if knower.get("name") == "双射之冠" and best["牌型"] in ("成对", "双发", "三方", "三二互证", "四家族"):
                    knower["red"] = knower.get("red", 0) + 8
                if knower.get("name") == "饱和集" and len(best.get("计分牌", [])) == 5:
                    knower["red"] = knower.get("red", 0) + 4
            st["pred"] = me + best["分数"]
            st["plays"] -= 1
            st.setdefault("played", {})
            st["played"][best["牌型"]] = st["played"].get(best["牌型"], 0) + 1
        else:
            self._click(*DISC_BTN, 0.2)
            st["disc"] = st.get("disc", 0) - 1
        st.setdefault("seen", []).extend(cards[i - 1] for i in idx)
        st["last_discards"] = st["disc"]
        self._save_state()
        self._settle_action(action)
        return None

    def _shop(self, ls):
        st = self.st
        rerolls = 0
        for turn in range(7):
            ls = self._look()
            t = _text(ls)
            if "桌边服务" not in t or "下一回合" not in t or "领取" in t or "确认" in t:
                return False
            count = re.search(r"知情者(\d+)/(\d+)", t)
            if not count:
                # Without the knower count a purchase cannot be accounted for.
                self._log("知情者数量未确认，跳过交易")
                return True
            n, slots = int(count[1]), int(count[2])
            if not 1 <= slots <= 9 or n > slots:
                self._log("知情者数量不符，跳过交易", count[0])
                return True
            knowers = st.setdefault("knowers", [])
            if n == len(knowers) + 1 and st.get("pending"):
                # Bought, but the script stopped before recording it.
                knowers.append(st["pending"])
                self._log("补记知情者", st["pending"].get("name"))
                st["pending"] = None
            while n > len(knowers):
                # Unknown extra knower: placeholder keeps play going.
                knowers.append(dict(id="named", name="未知知情者"))
                self._log("补记未知知情者")
            if n < len(knowers):
                st["knowers"] = knowers[:n]
                self._log("知情者按屏幕修正", count[1])
            if n != len(st.get("knowers", [])):
                self._log("知情者数量不符，跳过交易", count[0])
                return True
            st["slots"] = slots
            self._save_state()

            money = self._stable_money()
            if money is None:
                self._sleep(0.8)
                money = self._stable_money()  # label sometimes unreadable right after a purchase
            if money is None and turn > 0:
                return True  # already shopped this round: move on
            if money is None:
                self._log("停止，钱读不到", money)
                return False

            rows = market.select_lagers(st, market.offers(st, ls))
            self._log("商店", money, [l["t"] for l in ls if min(abs(l.get("cy", 1e9) - 309), abs(l.get("cy", 1e9) - 531)) < 10], [(row[0], row[1]) for row in rows])
            for w, n, x, y, rec in rows:
                local = self._price((x, y))
                full = displayed_price(ls, x, y)
                if full and local not in (99, full):
                    self._log("价格不一致，跳过", n, full, local)
                    continue
                cost = full or local
                if cost == 99:
                    self._log("价格未识别，跳过", n)
                    continue
                if cost > money or not 1 <= cost <= 18 or (money - cost < 5 and w < 10):
                    continue
                verify = self._look()
                if not self._offer_present(market.offers(st, verify), n, x, y) or "下一回合" not in _text(verify):
                    return False
                verified_full = displayed_price(verify, x, y)
                verified_local = self._price((x, y))
                if (verified_full not in (None, cost) or verified_local not in (99, cost)
                        or cost not in (verified_full, verified_local)):
                    self._log("价格不一致，跳过", n, cost, verified_full, verified_local)
                    continue
                st["pending"] = rec
                self._save_state()  # remembered in case stopped before purchase is recorded
                # The click itself only needs to land; balance polling below
                # confirms the purchase before any state or money is trusted.
                self._click(x, y, _SHOP_CLICK_SETTLE)
                after = self._settled_balance(money - cost)
                if after != money - cost:
                    self._log("交易待核实", money, n, cost, after)
                    return False
                if rec:
                    st.setdefault("knowers", []).append(rec)
                else:
                    h, b, r = market.LAGER[n]
                    a, c = st.setdefault("levels", {}).get(h, advise.BASE[h])
                    st["levels"][h] = [a + b, c + r]
                st["pending"] = None
                st.setdefault("owned", []).append(n)
                self._save_state()
                self._log("买入", n, cost, after, rec)
                break
            else:
                if money >= 23 and turn < 3 and any(
                    str(line.get("t", "")).strip() == "更换"
                    and abs(line.get("cx", 1e9) - 748) < 25
                    and abs(line.get("cy", 1e9) - 967) < 25
                    for line in ls
                ):
                    expected = money - 4 - rerolls
                    self._click(*SHOP_REROLL, _SHOP_CLICK_SETTLE)
                    # Each reroll costs one more than the previous: 4, 5, 6.
                    # Wait adaptively for the deduction, then still require a
                    # second equal read before treating the reroll as settled.
                    if self._settled_balance(expected) != expected or self._stable_money() != expected:
                        self._log("更换未确认")
                        return False
                    rerolls += 1
                    continue
                return self._next_round_btn(ls)
        return False

    def _pilot_run(self):
        """Port of pilot.run's page state machine.

        Returns ``'idle'`` when the pilot reaches a campaign-owned page
        (settlement, lobby, reward, refill) or cannot confirm the page for
        ``pilot_idle_timeout`` seconds.  It deliberately never clicks any
        settlement, reward, refill or endless choice itself.
        """
        st = self.st
        idle = self.session.now()
        t = ""
        while self.session.now() - idle < self.pilot_idle_timeout:
            ls = self._look()
            t = _text(ls)
            if "购买铁币" in t or "补充" in t or "行程不足" in t:
                cancel = next((line for line in ls if str(line.get("t", "")).strip() == "取消"), None)
                if cancel:
                    self._click(cancel["cx"], cancel["cy"])
                self._log("停止，补充提示")
                return "idle"
            if any(word in t for word in ("竞秘失败", "领取奖励", "重新挑战", "红藤尽头", "结算")):
                self._log("停止，结算", t[:250])
                return "idle"
            if "桌边服务" in t and "下一回合" in t:
                if not self._shop(ls):
                    return "idle"
                self._table_click(*SHOP_NEXT, ("下一回合", "桌边服务"), 1.3)
            elif "回合开始" in t and "对手得分" in t:
                match = re.search(r"回合(\d+/\d+)", t)
                if match:
                    st["banner"] = match[1]
                self._table_click(960, 300, ("回合开始",), 0.9)
            elif "剩余出牌次数" in t or ("胜利奖励" in t and "秘密线索" in t):
                for knower in st.get("knowers", []):
                    if knower.get("name") == "苦修" and st.get("disc", 0) >= 3:
                        knower["mult"] = round(knower.get("mult", 1) + 0.3, 2)
                self._save_state()
                self._log("胜利", st.get("cur_round"))
                # clue/victory page: skip at once, then wait until the reward
                # heading is really gone instead of always sleeping a full second
                self._table_click(960, 250, ("胜利奖励", "秘密线索"), 1.0)
            elif ("出牌" in t or "弃牌" in t) and ("对方" in t or "火漆" in t) and "回合" in t:
                status, _ = self._status(ls)
                self._pilot_hand(ls, status)
            else:
                self._sleep(_UNKNOWN_PAGE_POLL)
                continue
            idle = self.session.now()
        self._log("停止，无法确认界面", t[:300])
        return "idle"

    # --------------------------------------------------------------- campaign
    @staticmethod
    def _control_at(lines, x, y, text=None):
        """Find the OCR control nearest a click point (optionally by label)."""
        candidates = []
        for item in lines:
            label = _text([item])
            cx, cy = item.get("cx", 1e9), item.get("cy", -1e9)
            if abs(cx - x) > 120 or abs(cy - y) > 70:
                continue
            if text is not None and label != text:
                continue
            candidates.append((abs(cx - x) + abs(cy - y), cx, cy, label))
        return min(candidates, key=lambda value: value[0]) if candidates else None

    def _wait_control_gone(self, before, x, y, timeout):
        """Wait for two frames confirming the clicked control is really gone."""
        grep = self._control_at(before, x, y)
        if not grep:
            # Never turn an unreadable button into an instant retry.
            self._sleep(timeout)
            return False
        baseline_labels = {_text([item]) for item in before}
        label = grep[3]
        deadline = self.session.now() + timeout
        missing = 0
        while True:
            self._sleep(_CLICK_POLL)
            lines = self._look()
            if not self._control_at(lines, x, y, label):
                missing += 1
                # A missing OCR box alone is not proof that the click worked.
                # Require two such frames *and* some new page text as positive
                # evidence; a blank loading frame or a dropped label keeps the
                # original full timeout instead of inviting a duplicate click.
                current_labels = (_text([item]) for item in lines)
                new_text = any(text and text not in baseline_labels for text in current_labels)
                if missing >= 2 and new_text:
                    # The next outer loop can classify this already-observed
                    # page without immediately taking a duplicate screenshot.
                    self._next_lines = lines
                    return True
            else:
                missing = 0
            if self.session.now() >= deadline:
                return False

    def _campaign_click(self, x, y, wait=4):
        before = self._last_lines
        self._click(x, y, 0.0)
        # Keep the original timeout budget.  On a normal transition two
        # consecutive frames without the old control return much sooner;
        # loading pages, slow transitions and unreadable labels still get the
        # full conservative wait.
        self._wait_control_gone(before, x, y, wait * 0.55)

    @staticmethod
    def _stamina(ls):
        for item in ls:
            if item.get("cx", 0) < 1480 or item.get("cy", 9999) > 130:
                continue
            match = re.search(r"(?<!\d)(\d{1,3})[/／]300(?!\d)", str(item.get("t", "")).replace(" ", ""))
            if match and int(match[1]) <= 300:
                return int(match[1])
        return None

    def _switch_character(self):
        """Advance past every 3/3 character; return switched/all_cleared."""
        for _hop in range(self.max_character_hops):
            self._click(*FIX["右箭头"], 1.65)
            ls2, t2 = [], ""
            for _ in range(3):
                ls2 = self._look()
                t2 = _text(ls2)
                if _btn(ls2, "挑战") or _LOCKED_RE.search(t2):
                    break
                self._sleep(1.5)
            if _LOCKED_RE.search(t2):
                return "all_cleared"
            if _btn(ls2, "挑战") and not _DONE_RE.search(t2):
                return "switched"
        self._save_debug(self._last_frame, "char_done")
        raise _Stop("切换下一个角色失败（看 char_done）")

    def _campaign_body(self, state):
        ls = self._look()
        t = _text(ls)
        # Refill/trip/iron-coin purchase prompts: cancel only, never confirm.
        if any(word in t for word in ("补充", "行程不足", "购买铁币", "铁币不足")) or (state["tried"] and "购买" in t):
            cancel = _btn(ls, "取消")
            if not cancel:
                raise _Stop("未识别取消，不购买")
            state["tried"] = True
            self._campaign_click(cancel["cx"], cancel["cy"], 2)
            self._log("取消补充，不购买")
            return None
        if "红藤尽头" in t and _btn(ls, "结算"):
            self._log("通关，点结算")
            state["last"] = "win"
            state["losses"] = 0
            self._campaign_click(*FIX["结算"], 5)
            return None
        if ("点击空白处继续" in t or "点击任意处继续" in t) and "回合" not in t:
            self._campaign_click(*FIX["继续"], 3)
            return None
        if "领取奖励" in t:
            reward = _btn(ls, "领取奖励")
            retry = _btn(ls, "重新挑战")
            skip = _btn(ls, "跳过")
            if not reward or not (retry or skip):
                raise _Stop("结算按钮未确认")
            lost = "失败" in t or bool(retry and not skip and state["last"] != "win")
            if lost:
                state["last"] = "loss"
            energy = self._stamina(ls)
            if self.rewards and not state["tried"] and (energy is None or energy >= 5):
                state["tried"] = True
                self._log("尝试领取奖励，行程", energy)
                self._campaign_click(reward["cx"], reward["cy"], 5)
                return None
            if self.mode == "single" and lost:
                return "single_done"
            if lost:
                state["losses"] += 1
                if state["losses"] >= self.max_losses:
                    raise _Stop("连续失败，已停止")
                if not retry:
                    raise _Stop("未识别重新挑战")
                self._new_run()
                state["tried"] = False
                self._log("失败，重新挑战")
                self._campaign_click(retry["cx"], retry["cy"], 5)
                return None
            if not skip:
                raise _Stop("未识别跳过，保留结算页")
            self._log("跳过领奖")
            self._campaign_click(skip["cx"], skip["cy"], 4)
            if self.mode == "single":
                return "single_done"
            return None
        retry = _btn(ls, "重新挑战")
        exit_btn = _btn(ls, "退出")
        if retry and exit_btn:  # after claim/skip
            if self.mode == "single":
                return "single_done"
            state["tried"] = False
            target = retry if state["last"] == "loss" else exit_btn
            if state["last"] == "loss":
                self._new_run()
            name = "重新挑战" if state["last"] == "loss" else "退出"
            self._log("点", name)
            self._campaign_click(target["cx"], target["cy"], 5)
            return None
        if "开始竞秘" in t:
            state["tried"] = False
            state["last"] = None
            self._new_run()
            difficulty = re.search(r"难度\S{0,4}", t)
            self._log("开新局", difficulty[0] if difficulty else "")
            self._campaign_click(*FIX["开始竞秘"], 6)
            return None
        if _btn(ls, "挑战"):  # character page
            if _DONE_RE.search(t):  # character done: right arrow -> next character
                result = self._switch_character()
                if result == "all_cleared":
                    self._log("STOP 下一个角色未解锁，全部角色已打完")
                    return "all_cleared"
                self._log("角色全通，切到下一个角色", t[:80])
                return None
            self._write_character(dict(no_face="没有人物" in t))
            self._log("点挑战")
            self._campaign_click(*FIX["挑战"], 5)
            return None
        return "pilot"

    def _campaign_run(self):
        state = {"losses": 0, "errors": 0, "last": None, "tried": False}
        kicks = 0
        transient = 0
        mark = self._click_count
        moved = self.session.now()
        self._log("自动推关开始")
        while True:
            if self._click_count != mark:
                mark = self._click_count
                transient = 0
                kicks = 0
                moved = self.session.now()
            now = self.session.now()
            if now - moved >= self.idle_timeout:
                raise _Stop("长时间无进展（界面未识别或没有可点击的按钮），已停止")
            before = self._click_count
            try:
                action = self._campaign_body(state)
                if action == "pilot":
                    self._pilot_run()
                    if self._click_count != before:
                        kicks = 0
                    else:
                        kicks += 1
                        # The pilot spins internally on unknown pages; when it
                        # returns without a click, pause briefly so the idle
                        # deadline (rather than a hot loop) bounds retries.
                        self._sleep(_UNKNOWN_PAGE_POLL)
                    if kicks >= 120:
                        raise _Stop("长时间无可操作按钮，已停止")
                    continue
                if action in ("single_done", "all_cleared"):
                    return action
                if self._click_count == before:
                    kicks += 1
            except _Stop:
                raise
            except CardGameExit as exc:
                if _is_stop(exc) or _is_permanent(exc):
                    raise
                if _is_transient(exc):
                    transient += 1
                    if transient > self.max_transient:
                        raise CardGameExit(_FOCUS_GIVE_UP) from exc
                    self._log("窗口/焦点暂不可用，重试", transient, str(exc))
                    self._sleep(1.5)
                    continue
                state["errors"] += 1
                self._log("本轮异常", state["errors"], str(exc))
                if state["errors"] >= self.max_errors:
                    raise CardGameExit(f"异常过多，已停止：{exc}") from exc
                self._sleep(2.0)
                continue
            except Exception as exc:
                state["errors"] += 1
                self._log("本轮异常", state["errors"], repr(exc))
                if state["errors"] >= self.max_errors:
                    raise CardGameExit(f"异常过多，已停止：{exc}") from exc
                self._sleep(2.0)
                continue
            except KeyboardInterrupt:
                raise CardGameExit("用户已停止（F8）") from None
            if kicks >= 120:
                raise _Stop("长时间无可操作按钮，已停止")

    def run(self):
        """Run the configured mode.  Returns a status; raises CardGameExit."""
        if self.mode == "pilot":
            return self._pilot_run()
        return self._campaign_run()


__all__ = ["CardGameExit", "CardGameRunner", "FIX", "PLAY_BTN", "DISC_BTN"]
