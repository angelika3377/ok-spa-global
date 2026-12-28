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

import math
import os
import re

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps

from src.task_control import is_task_cancel

try:  # imported as ``cardgame.runner`` / ``src.cardgame.runner``
    from . import advise, market, planner, recog, strategy, target_guard
    from .errors import CardGameExit, _Stop
    from .store import CardGameStore
except ImportError:  # pragma: no cover - direct script-style import
    import advise  # type: ignore
    import market  # type: ignore
    import planner  # type: ignore
    import recog  # type: ignore
    import strategy  # type: ignore
    import target_guard  # type: ignore
    from errors import CardGameExit, _Stop  # type: ignore
    from store import CardGameStore  # type: ignore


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
# The English score lines ("You: 21") are centred, so a longer number starts
# further left than in the Chinese boxes.  These boxes hold the whole line.
ENGLISH_BOXES = {ME_BOX: (1500, 137, 1660, 177), OPP_BOX: (1720, 137, 1900, 177)}

# The table of the English client, read as the Chinese labels the driver knows.
# Only whole lines count.  Shop offers are read by ``english_shop`` and the
# character and difficulty pages by ``_read_english_lobby``.
_ENGLISH_TABLE = (
    (re.compile(r"Round\s*(\d+)\s*[/／]\s*(\d+)"), "回合{0}/{1}"),
    (re.compile(r"Opponent\W*(\d[\d,]*)"), "对方{0}"),
    (re.compile(r"You\W*(\d[\d,]*)"), "我方{0}"),
    (re.compile(r"Play\s*[(（]\s*(\d+)\s*[)）]"), "出牌({0})"),
    (re.compile(r"Discard\s*[(（]\s*(\d+)\s*[)）]"), "弃牌({0})"),
    (re.compile(r"Reset"), "重置"),
    (re.compile(r"Informants?\W*(\d+)\s*[/／]\s*(\d+)\)?", re.I), "知情者{0}/{1}"),
    (re.compile(r"Table Service"), "桌边服务"),
    (re.compile(r"Next(?:\s*Round)?", re.I), "下一回合"),
    (re.compile(r"Reroll"), "更换"),
    (re.compile(r"Round Start"), "回合开始"),
    (re.compile(r"Opponent\W?s Score"), "对手得分"),
    (re.compile(r"Victory Rewards"), "胜利奖励"),
    (re.compile(r"Remaining Plays"), "剩余出牌次数"),  # Only on the page of a won round.
    (re.compile(r"Press anywhere to continue\W*"), "点击任意处继续"),
)
# How long to wait on an English page that is not supported yet: the player can
# click through it (for example settlement) and the run goes on at the table.
_ENGLISH_PAGE_WAIT = 180.0
_ENGLISH_PAGE_SAVES = 12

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
# 出牌/弃牌不再盲等：看到次数已扣减或明确换页就立即返回。这两个值只是
# 切换为低频观察的时点，不是等待上限；画面变化得早，仍然会在第一帧确认。
# 出牌后的计分/胜利动画可能让次数读数消失数秒（真机日志约 3 秒以上），
# 超过这个阶段后仍继续观察，不能把短暂读不到当成失败并停止或重试。
_PLAY_SETTLE = 10.0
_DISCARD_SETTLE = 3.0
# 长时间等待时降低 OCR 频率；60 秒只用于记录一次警告，不停止任务、不禁用
# 功能，也不重新点击。暂停或停止任务仍会立即中断观察。
_SETTLE_SLOW_POLL = 1.0
_SETTLE_WARN_AFTER = 60.0
_ACTION_POLL = 0.12
_CLICK_POLL = 0.12
_BALANCE_READ_DELAY = 0.3
_BALANCE_POLL_DELAYS = (0.25, 0.3, 0.35, 0.45, 0.55, 0.7, 0.9, 1.0)
_SHOP_CLICK_SETTLE = 0.35
_UNKNOWN_PAGE_POLL = 0.28


def _text(lines):
    return "|".join(str(line.get("t", "")).replace(" ", "").replace("／", "/") for line in lines)


def english_label(text):
    """Return the Chinese table label for one English OCR line, or ``None``."""
    for pattern, label in _ENGLISH_TABLE:
        match = pattern.fullmatch(text.strip())
        if match:
            return label.format(*(value.replace(",", "") for value in match.groups()))
    return None


def _read_english_lobby(lines):
    """Translate the character and difficulty pages, each by several texts together."""
    texts = {line["t"].strip(): line for line in lines}
    if "Level Selection" in texts and "Begin" in texts:
        # The game selects the newest open difficulty, so Begin is enough.
        texts["Begin"]["t"] = "开始竞秘"
        for text, line in texts.items():
            if re.fullmatch(r"Difficulty [IVX]+", text):
                line["t"] = text.replace("Difficulty ", "难度")
        return
    cleared = next(filter(None, (re.fullmatch(r"Cleared\W*(\d+)\s*[/／]\s*(\d+)", text) for text in texts)), None)
    if "Scarlet Gambit" not in texts or "Challenge" not in texts or not cleared:
        return
    done, total = int(cleared[1]), int(cleared[2])
    texts["Challenge"]["t"] = "挑战"
    # The driver knows a finished character by 3/3; there are up to 8 difficulties.
    texts[cleared[0].strip()]["t"] = "已通关3/3" if done >= total > 0 else f"已通关({done}of{total})"


_ENGLISH_RETRY = ("Try Again", "Retry", "Challenge Again", "Rechallenge", "Play Again")


def _read_english_result(lines):
    """Translate the two pages at the end of a match.

    First Skip stands beside Claim Rewards, then Exit beside Try Again.  With a
    prompt on top (a refill offer, for example) nothing is translated.
    """
    texts = {line["t"].strip(): line for line in lines}
    if any(text in ("Confirm", "Cancel", "Purchase") for text in texts):
        return
    if "Skip" in texts and "Claim Rewards" in texts:
        texts["Skip"]["t"] = "跳过"
        texts["Claim Rewards"]["t"] = "领取奖励"
        return
    retry = next((text for text in _ENGLISH_RETRY if text in texts), None)
    if "Exit" in texts and retry:
        texts["Exit"]["t"] = "退出"
        texts[retry]["t"] = "重新挑战"


def is_english_page(lines):
    """A page with several English words and at most a few Chinese characters.

    OCR reads ornaments as single characters such as 田, so a few are allowed.
    """
    text = " ".join(str(line.get("t", "")) for line in lines)
    words = len(re.findall(r"[A-Za-z]{4,}", text))
    return words >= 3 and len(re.findall("[\u4e00-\u9fff]", text)) <= words // 3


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
        merged = label.endswith(("购买", "Purchase"))
        if abs(line.get("cx", 1e9) - (x if merged else x - 22)) > (20 if merged else 14):
            continue
        match = re.fullmatch(r"值?([1-9]|1[0-8])(?:[|丨]购买|[|丨]?Purchase)?", label)
        if match:
            digits.append(int(match[1]))
    return digits[0] if len(digits) == 1 else None


def _btn(lines, name):
    """Return the OCR line whose whole text (ignoring spaces) is ``name``."""
    for line in lines:
        if str(line.get("t", "")).replace(" ", "") == name:
            return line
    return None


def _continue_prompt(text):
    return "回合" not in text and ("点击空白处继续" in text or "点击任意处继续" in text)


def _campaign_page(lines, text):
    """Pages owned by the campaign, even when a loading frame sent us to the pilot."""
    return (
        any(word in text for word in ("竞秘成功", "竞秘失败", "领取奖励", "重新挑战", "红藤尽头", "结算"))
        or _continue_prompt(text)
        or _btn(lines, "挑战") is not None
        or _btn(lines, "开始竞秘") is not None
        or "关卡选择" in text
    )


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
        use_seals=False,
        sell_informants=False,
        double_speed=False,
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
        self.use_seals = bool(use_seals)  # English client only.
        self.sell_informants = bool(sell_informants)  # English client only.
        self.double_speed = bool(double_speed)
        self.mode = mode
        self.pilot_idle_timeout = float(pilot_idle_timeout)
        self.idle_timeout = float(idle_timeout)
        self.max_losses = int(max_losses)
        self.max_errors = int(max_errors)
        self.max_transient = int(max_transient)
        self.max_character_hops = int(max_character_hops)

        if state_path is None and state_dir is None:
            state_dir = getattr(session, "state_dir", None)
        self.store = CardGameStore(state_dir=state_dir, state_path=state_path)
        self.state_dir = self.store.state_dir
        self.state_path = self.store.state_path
        self.character_path = self.store.character_path

        self._last_frame = None
        # One already-observed OCR result may be consumed by the next _look(),
        # so an adaptive wait does not pay for the same frame twice.
        self._next_lines = None
        self._last_lines = []
        self._english = False
        self._page_key = None
        self._saved_pages = set()
        self._click_count = 0
        self._transient_failures = 0
        self.st = self._load_state()
        if __package__:
            from .pilot import CardGamePilot
            from .shop import CardGameShop
        else:  # pragma: no cover - direct script-style import
            from pilot import CardGamePilot  # type: ignore
            from shop import CardGameShop  # type: ignore

        self.pilot = CardGamePilot(self)
        self.shop = CardGameShop(self)

    # ------------------------------------------------------------------ state
    def _load_state(self):
        return self.store.load_state()

    @staticmethod
    def _atomic_write_json(path, obj, **dump):
        return CardGameStore.atomic_write_json(path, obj, **dump)

    def _save_state(self):
        self.store.save_state(self.st)

    def _read_character(self):
        return self.store.read_character()

    def _write_character(self, data):
        self.store.write_character(data)

    def _new_run(self):
        self.st = self.store.new_run(self.st)

    def _new_english_match(self, rnd):
        """Forget the upgrades of the last match: its start page is not read yet."""
        old = self.st.get("cur_round")
        if not (self._english and rnd and old):
            return
        (now, total), (before, old_total) = (map(int, value.split("/")) for value in (rnd, old))
        if total != old_total or now < before:
            self._log("新对局，重置局内记录", old, rnd)
            self._new_run()

    # ------------------------------------------------------- session wrappers
    def _log(self, *args):
        try:
            self.session.log(*args)
        except Exception as exc:
            if is_task_cancel(exc):
                raise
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
        if is_english_page(out):
            self._english = True
            self._read_english(frame, out)
        return out

    def _read_english(self, frame, lines):
        """Translate the table labels in place; keep a picture of other pages."""
        # Digits change during animations and must not make a page look new.
        key = frozenset(re.sub(r"[^a-z]", "", line["t"].lower()) for line in lines)
        for line in lines:
            line["t"] = english_label(line["t"]) or line["t"]
        _read_english_lobby(lines)
        _read_english_result(lines)
        if any(label in _text(lines) for label in ("已通关", "开始竞秘", "重新挑战", "领取奖励", "剩余出牌次数", "出牌(", "对方", "桌边服务", "回合开始")):
            key = None
        elif key == self._page_key and key not in self._saved_pages and len(self._saved_pages) < _ENGLISH_PAGE_SAVES:
            self._saved_pages.add(key)
            self._log("英文界面尚未支持，已保存截图", _text(lines)[:200])
            self._save_debug(frame, "english_page")
        self._page_key = key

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
        except Exception as exc:
            if is_task_cancel(exc):
                raise
            pass

    # ------------------------------------------------------- OCR/read numbers
    def _read_num(self, box, grab=True):
        """OCR a number inside ``box``; a new frame is read when ``grab``."""
        frame = self._screen() if (grab or self._last_frame is None) else self._last_frame
        if self._english:
            box = ENGLISH_BOXES.get(tuple(box), box)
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
        return self.pilot.settle_action(action)

    def _wait_markers_gone(self, markers, timeout):
        return self.pilot.wait_markers_gone(markers, timeout)

    def _table_click(self, x, y, markers, timeout):
        return self.pilot.table_click(x, y, markers, timeout)

    def _pilot_hand(self, ls, status):
        return self.pilot.hand(ls, status)

    def _shop(self, ls):
        return self.shop.run(ls)

    def _pilot_run(self):
        return self.pilot.run()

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
            # Never turn an unreadable button into an instant retry.  Nothing
            # can end this pause early, so it stays shorter than the polling.
            self._sleep(timeout * 0.55)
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
        # On a normal transition two consecutive frames without the old control
        # return much sooner; a slow loading page gets the full wait, so the
        # old page is not clicked again too early.
        self._wait_control_gone(before, x, y, wait)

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
        if _continue_prompt(t):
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
            difficulty = re.search(r"难度\S{0,4}", t)
            if self._english:
                # Exit is clicked after a win and after a loss.  The game then
                # selects the next level, or the same one again after a loss.
                level = difficulty[0].split("|")[0] if difficulty else ""
                state["losses"] = state["losses"] + 1 if level == state.get("level") else 0
                state["level"] = level
                if state["losses"] >= self.max_losses:
                    raise _Stop("连续失败，已停止")
            self._new_run()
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
            if now - moved >= (max(self.idle_timeout, _ENGLISH_PAGE_WAIT) if self._english else self.idle_timeout):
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
                # A disabled/finished task is a terminal cancellation from
                # ok-script, not a transient game error.  Swallowing it here
                # would leave this worker clicking with no current task for
                # the framework to stop on the next sleep.
                if is_task_cancel(exc):
                    raise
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
