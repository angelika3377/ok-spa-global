import math
import re
import time

import numpy as np

from ok import Logger
from src.combat_input import combat_input
from src.diagnostic_log import record_diagnostic
from src.frame_geometry import ASPECT_RATIO, ASPECT_TOLERANCE
from src.task_diagnostics import describe_box, record_poll
from src.tasks.GameTriggerTask import GameTriggerTask
from src.task_icons import task_icon
from src.tasks.foreground import ForegroundGuard

logger = Logger.get_logger(__name__)

# 由 ok_templates/0.png（1920x1080）的标注导出到 assets/templates，名称保持与 COCO 分类一致。
# 「线索1」「线索2」「线索3」只是同一类线索图标的三个外观样本，并不是三种不同的线索；
# 每次画面上可以出现任意数量，命中的外观样本由 deduplicate_clue_boxes 合并。
CLUE_INTERFACE_TEMPLATE = "线索收集界面"
# 16:9 下界面标题固定在右上角（1920x1080 实测位于 x=1443..1645、y=144..202），
# 只在该区域附近查找，避免在普通探索画面每轮都全帧匹配而阻塞其他触发任务。
# 16:9 未命中时不能回退到全帧：普通画面本来就没有标题，回退会重新引入整轮延迟；
# 仍在寻找线索的暗屏由下方右下角的「寻找线索操作提示」兜底。
CLUE_INTERFACE_SEARCH_X = 0.68
CLUE_INTERFACE_SEARCH_Y = 0.07
CLUE_INTERFACE_SEARCH_TO_X = 0.94
CLUE_INTERFACE_SEARCH_TO_Y = 0.25
# The English title "Press to collect evidence" has its own template.  It is
# see-through, so real screens score 0.76-1.00; other screens stay below 0.35.
CLUE_INTERFACE_ENGLISH_TEMPLATE = "线索收集界面英文"
CLUE_INTERFACE_ENGLISH_THRESHOLD = 0.65
CLUE_TEMPLATES = ("线索1", "线索2", "线索3")
# 线索的光芒会随动画变化，但中心白色靶心较稳定；补充它以便识别新的光线外观。
CLUE_CORE_TEMPLATE = "线索核心"
CLUE_SEARCH_TEMPLATES = (*CLUE_TEMPLATES, CLUE_CORE_TEMPLATE)
# The bullseye dims while a clue fades or sits on a bright background: markers
# that can still be clicked score 0.72-0.79 (ok-spa c069f21), other places on
# those screens below 0.55, so the default 0.8 would skip them.
CLUE_CORE_THRESHOLD = 0.65
# 最后一个线索消失后，画面会切换为「线索已集齐」并出现右下角的「结束观察」按钮。
END_OBSERVATION_TEMPLATE = "结束观察"
# 「线索已集齐」也可能同时显示「继续观察」和「结束观察」两个按钮，右侧按钮较窄、位置偏右。
END_OBSERVATION_TWO_BUTTON_TEMPLATE = "结束观察双按钮"
END_OBSERVATION_TEMPLATES = (END_OBSERVATION_TEMPLATE, END_OBSERVATION_TWO_BUTTON_TEMPLATE)
# 月卡等界面的金色「续订」按钮与结束观察按钮外形相近，只匹配整按钮轮廓会在月卡界面误触发。
# 整按钮命中后再在按钮区域内匹配一次「结束观察」文字，确认确实是要点的按钮。
END_OBSERVATION_TEXT_TEMPLATE = "结束观察文字"
# 即使把 Match Threshold 调得很低，文字确认也不能低于该值，否则月卡界面的误命中仍可能通过。
END_OBSERVATION_TEXT_MIN_THRESHOLD = 0.6
# 只在右下角查找结束按钮：避免其它界面上的同名文字或相似按钮误触发。
END_OBSERVATION_SEARCH_X = 0.70
END_OBSERVATION_SEARCH_Y = 0.80
# 点击后若界面尚未关闭，至少等待这么久再重试，避免连点。
END_OBSERVATION_REARM_SECONDS = 5.0
# The game draws the same button elsewhere, for example to buy in a shop or to
# save.  Only its label tells them apart, so any other or unreadable label is
# never clicked.  The English client says "End Inspection".
END_OBSERVATION_LABEL = re.compile(
    r"结束观察|\bend\s*(?:inspection|observation)\b", re.IGNORECASE)
# The templates carry the Chinese label, so the English button scores about
# 0.75-0.85.  The label check makes the lower score safe.
END_OBSERVATION_THRESHOLD = 0.6
END_OBSERVATION_OCR_THRESHOLD = 0.6

# 寻找线索时右下角会显示缩放/移动镜头提示；即使界面标题没识别到，也据此确认仍在寻找线索。
SEARCH_PROMPT_TEMPLATE = "寻找线索操作提示"
SEARCH_PROMPT_SEARCH_X = 0.70
SEARCH_PROMPT_SEARCH_Y = 0.80
# 当前没有可点击线索时，短按移动镜头键并等画面稳定后再检查，避免镜头刚转动就截到旧画面。
SEARCH_MOVE_KEY = "s"
SEARCH_MOVE_HOLD_SECONDS = 0.8
SEARCH_MOVE_SETTLE_SECONDS = 0.2
# The markers are hidden while a clicked clue is being described.
SEARCH_MOVE_AFTER_CLUE_SECONDS = 4.0
# The title can stay on screen after the last clue, for example above a
# finished item; stop turning the camera after this many moves without a clue.
SEARCH_MOVE_LIMIT = 10

# 同一线索会被多个外观模板命中；归一化中心相距很近或检测框高度重叠时视为同一个线索。
SAME_CLUE_CENTER_DISTANCE = 0.025
SAME_CLUE_IOU = 0.3
# 点击后图标可能还会停留一会儿：期间先跳过它去点其它线索；若它一直没消失，超时后允许重试。
SAME_CLUE_REARM_SECONDS = 5.0


def _is_16x9_frame(frame):
    shape = getattr(frame, "shape", None)
    if shape is None or len(shape) < 2:
        return False
    height, width = shape[:2]
    return (
        height > 0
        and width > 0
        and abs(width / height - ASPECT_RATIO) <= ASPECT_TOLERANCE
    )


def _center(box):
    return box.x + box.width / 2, box.y + box.height / 2


def _intersection_over_union(first, second):
    left = max(first.x, second.x)
    top = max(first.y, second.y)
    right = min(first.x + first.width, second.x + second.width)
    bottom = min(first.y + first.height, second.y + second.height)
    if right <= left or bottom <= top:
        return 0.0
    intersection = (right - left) * (bottom - top)
    union = first.width * first.height + second.width * second.height - intersection
    return intersection / union if union > 0 else 0.0


def is_same_clue(first, second, frame_width, frame_height):
    """判断两个检测框是否指向画面上的同一个线索图标。"""
    if _intersection_over_union(first, second) >= SAME_CLUE_IOU:
        return True
    first_x, first_y = _center(first)
    second_x, second_y = _center(second)
    distance = math.hypot(
        (first_x - second_x) / frame_width,
        (first_y - second_y) / frame_height,
    )
    return distance <= SAME_CLUE_CENTER_DISTANCE


def deduplicate_clue_boxes(candidates, frame_width, frame_height):
    """合并多个模板对同一线索的重复命中，并返回按置信度排序的独立线索。"""
    ordered = sorted(
        candidates,
        key=lambda box: (-float(box.confidence), box.y, box.x),
    )
    unique = []
    for candidate in ordered:
        if any(is_same_clue(candidate, kept, frame_width, frame_height) for kept in unique):
            continue
        unique.append(candidate)
    return unique


class AutoCollectCluesTask(ForegroundGuard, GameTriggerTask):
    """Trigger task: collect every clue visible on the clue-collection screen."""

    # The title is always in the upper right.  Its scale-tolerant retry over the
    # whole frame took 0.6-0.9 s and held up the dodge / resolve prompts.
    ROBUST_REGIONS = {CLUE_INTERFACE_TEMPLATE: (0.5, 0.0, 1.0, 0.35)}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.icon = task_icon("clues")
        self.name = "Auto Collect Clues"
        self.description = (
            "Automatically click visible clue markers while the clue-collection screen is detected and the "
            "game window is foreground; when no clues are visible, hold S to move the camera and keep "
            "searching, then click End Observation once clues are exhausted."
        )
        # 线索图标可能短暂停留，半秒检查一次；点击后进入冷却，避免连点。
        self.trigger_interval = 0.5
        self._last_click_at = 0.0
        # 连续线索之间的额外节拍；None 表示本次运行尚未点过线索。
        # 单独记录而不复用 _last_click_at，长间隔只约束线索到线索，不拖延最后的结束观察。
        self._last_clue_click_at = None
        # None 表示本次运行尚未点过结束观察；点击后按重新允许重试的时间判断是否再次点击。
        self._last_end_click_at = None
        # 近期点击过的线索中心（按画面宽高归一化）及点击时间；不限制画面上可见线索的总数。
        self._recent_clicks = []
        # Camera moves since a clue was last seen on this screen.
        self._search_moves = 0
        self.default_config.update({
            "_enabled": True,
            "Match Threshold": 0.8,
            "Click Cooldown (s)": 1.0,
            "Clue Click Interval (s)": 1.0,
        })
        self.config_description.update({
            "Match Threshold": (
                "Minimum template-matching confidence (0-1) required to accept the clue-collection screen "
                "or the bottom-right search prompt, clue markers, and the End Observation button. "
                "Faded clue markers and the English title use their own lower thresholds."
            ),
            "Click Cooldown (s)": "Minimum seconds between two automatic clue or End Observation clicks.",
            "Clue Click Interval (s)": (
                "Minimum seconds after one automatic clue click before clicking another clue. "
                "Does not delay the End Observation click, which only uses Click Cooldown."
            ),
        })

    def validate_config(self, key, value):
        if key == "Match Threshold":
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                return "Match Threshold must be a number between 0 and 1."
            if not 0 <= value <= 1:
                return "Match Threshold must be between 0 and 1."
            return None
        if key == "Click Cooldown (s)":
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                return "Click Cooldown must be a number between 0 and 60 seconds."
            if not 0 <= value <= 60:
                return "Click Cooldown must be between 0 and 60 seconds."
            return None
        if key == "Clue Click Interval (s)":
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                return "Clue Click Interval must be a number between 0 and 60 seconds."
            if not 0 <= value <= 60:
                return "Clue Click Interval must be between 0 and 60 seconds."
            return None
        return None

    def _find_all_clues(self, frame, threshold):
        """在整帧内找出全部线索实例，并合并多个模板对同一图标的重复命中。"""
        frame_height, frame_width = frame.shape[:2]
        candidates = []
        for template in CLUE_SEARCH_TEMPLATES:
            # 每个模板都搜完整画面且不限制命中数量：线索可能在任意位置，数量也可能多于三个。
            candidates.extend(
                self.find_feature(
                    template,
                    threshold=(
                        min(threshold, CLUE_CORE_THRESHOLD)
                        if template == CLUE_CORE_TEMPLATE else threshold
                    ),
                    frame=frame,
                    x=0,
                    y=0,
                    to_x=1,
                    to_y=1,
                    limit=0,
                )
            )
        return deduplicate_clue_boxes(candidates, frame_width, frame_height)

    def _button_text(self, frame, box):
        """Read the label of a matched button; empty when it cannot be read."""
        left, top = max(0, int(box.x)), max(0, int(box.y))
        crop = frame[top:int(box.y + box.height), left:int(box.x + box.width)]
        if crop.size == 0:
            return ""
        words = self.ocr(
            frame=np.ascontiguousarray(crop), threshold=END_OBSERVATION_OCR_THRESHOLD) or []
        words = sorted(words, key=lambda word: word.x)
        return " ".join(str(word.name or "") for word in words).strip()

    def _is_end_observation(self, frame, box):
        text = self._button_text(frame, box)
        accepted = bool(END_OBSERVATION_LABEL.search(text))
        if not accepted:
            record_poll(
                self, "end_button_rejected", interval=1.0,
                text=text, box=describe_box(box),
            )
        return accepted

    def _was_recently_clicked(self, box, frame_width, frame_height):
        center_x, center_y = _center(box)
        center_x /= frame_width
        center_y /= frame_height
        for clicked_x, clicked_y, _ in self._recent_clicks:
            if math.hypot(center_x - clicked_x, center_y - clicked_y) <= SAME_CLUE_CENTER_DISTANCE:
                return True
        return False

    def run(self):
        # 点击后线索可能还在淡出或等待响应，冷却期内不重复点击。
        cooldown = float(self.config.get("Click Cooldown (s)", 1.0))
        clue_interval = float(self.config.get("Clue Click Interval (s)", 1.0))
        now = time.monotonic()
        if now - self._last_click_at < cooldown:
            record_poll(
                self, "cooldown",
                remaining=round(cooldown - (now - self._last_click_at), 3),
            )
            return False
        # 只在前台输入：后台游戏等待用户呼出窗口，避免抢焦点或误点。
        if not self._is_foreground():
            record_poll(self, "not_foreground")
            return False
        if combat_input.in_combat():
            record_poll(self, "in_combat")
            return False

        frame = self.executor.frame
        if frame is None:
            record_poll(self, "no_frame")
            return False

        threshold = float(self.config.get("Match Threshold", 0.8))
        # 16:9 的界面标题只存在于右上角，定点查找以避免普通探索画面每轮全帧匹配。
        # 旧 16:10 等非 16:9 画面保留整帧查找兼容；标题没识别到时用右下角的寻找线索操作提示兜底。
        if _is_16x9_frame(frame):
            search_x, search_y = CLUE_INTERFACE_SEARCH_X, CLUE_INTERFACE_SEARCH_Y
            search_to_x, search_to_y = CLUE_INTERFACE_SEARCH_TO_X, CLUE_INTERFACE_SEARCH_TO_Y
        else:
            search_x, search_y, search_to_x, search_to_y = 0, 0, 1, 1
        interface_box = self.find_one(
            CLUE_INTERFACE_TEMPLATE,
            threshold=threshold,
            frame=frame,
            x=search_x,
            y=search_y,
            to_x=search_to_x,
            to_y=search_to_y,
        )
        if not interface_box and _is_16x9_frame(frame):
            interface_box = self.find_one(
                CLUE_INTERFACE_ENGLISH_TEMPLATE,
                threshold=min(threshold, CLUE_INTERFACE_ENGLISH_THRESHOLD),
                frame=frame,
                x=search_x,
                y=search_y,
                to_x=search_to_x,
                to_y=search_to_y,
            )
        search_prompt_box = None
        if not interface_box:
            search_prompt_box = self.find_one(
                SEARCH_PROMPT_TEMPLATE,
                threshold=threshold,
                frame=frame,
                x=SEARCH_PROMPT_SEARCH_X,
                y=SEARCH_PROMPT_SEARCH_Y,
                to_x=1,
                to_y=1,
            )
        searching_interface = interface_box or search_prompt_box
        if not searching_interface:
            # 已离开线索收集界面，清空记忆；下次进入时同一个位置的新线索仍可点击。
            self._recent_clicks.clear()
            self._search_moves = 0
        else:
            frame_height, frame_width = frame.shape[:2]
            boxes = self._find_all_clues(frame, threshold)
            if boxes:
                self._search_moves = 0
                now = time.monotonic()
                self._recent_clicks = [
                    clicked
                    for clicked in self._recent_clicks
                    if now - clicked[2] < SAME_CLUE_REARM_SECONDS
                ]
                # 即使上一次点击的图标还在淡出，也先跳过它，点击其它尚未处理的线索。
                available = [
                    box
                    for box in boxes
                    if not self._was_recently_clicked(box, frame_width, frame_height)
                ]
                if not available:
                    record_poll(
                        self, "all_recent", interval=0.5,
                        visible=len(boxes), recently_clicked=len(self._recent_clicks),
                    )
                    return False

                # 多个线索逐个点击时按设置拉开节奏；即使触发轮询已结束冷却也先等待。
                # 这里仅限制“线索→线索”，界面无可用线索时仍可立即按全局冷却点结束观察。
                if self._last_clue_click_at is not None:
                    elapsed = now - self._last_clue_click_at
                    if elapsed < clue_interval:
                        record_poll(
                            self, "clue_interval", interval=0.5,
                            remaining=round(clue_interval - elapsed, 3),
                            visible=len(boxes), available=len(available),
                        )
                        return False

                box = available[0]
                record_diagnostic(
                    self, "match",
                    visible=len(boxes), available=len(available),
                    interface_box=describe_box(searching_interface), box=describe_box(box),
                )
                interface_confidence = float(searching_interface.confidence)
                logger.info(
                    f"{len(boxes)} unique clue(s) visible on clue-collection screen "
                    f"(interface conf={interface_confidence:.2f}): next={box} conf={box.confidence:.2f}"
                )
                if not self._is_foreground():  # 匹配期间切到其他窗口则丢弃结果。
                    record_poll(
                        self, "focus_lost_after_match",
                        box=describe_box(box), visible=len(boxes),
                    )
                    return False  # 不计入冷却，也不记录本次点击。
                # 模板就是线索标记本身，直接点击匹配框中心。
                self.click_box(box, after_sleep=0.1)
                clicked_at = time.monotonic()
                self._last_click_at = clicked_at
                self._last_clue_click_at = clicked_at
                center_x, center_y = _center(box)
                self._recent_clicks.append(
                    (center_x / frame_width, center_y / frame_height, clicked_at)
                )
                record_diagnostic(
                    self, "clue_clicked",
                    box=describe_box(box),
                    visible=len(boxes),
                    after_sleep=0.1,
                )
                self.info_set("Last Match", f"{box.confidence:.2f}")
                self.log_info(
                    f"Clue at ({int(center_x)}, {int(center_y)}) detected "
                    f"(confidence {box.confidence:.2f}); clicked it to collect the clue.",
                    notify=True,
                )
                return True

            # 界面还在但没有可见线索（或都已收集完），忘掉上一批已消失的图标，
            # 然后检查是否已出现「结束观察」按钮。
            self._recent_clicks.clear()

        now = time.monotonic()
        if (
            self._last_end_click_at is not None
            and now - self._last_end_click_at < END_OBSERVATION_REARM_SECONDS
        ):
            record_poll(
                self, "end_observation_recent", interval=0.5,
                remaining=round(END_OBSERVATION_REARM_SECONDS - (now - self._last_end_click_at), 3),
            )
            return False

        # 结束时界面标题会从「点击收集线索」变为「线索已集齐」，线索收集界面标记可能同时消失；
        # 因此结束观察不依赖该标记，但仍要求画面上没有可见线索，且只在右下角搜索。
        end_box = None
        end_text_box = None
        end_text_threshold = max(threshold, END_OBSERVATION_TEXT_MIN_THRESHOLD)
        for template in END_OBSERVATION_TEMPLATES:
            candidate = self.find_one(
                template,
                threshold=min(threshold, END_OBSERVATION_THRESHOLD),
                frame=frame,
                x=END_OBSERVATION_SEARCH_X,
                y=END_OBSERVATION_SEARCH_Y,
                to_x=1,
                to_y=1,
            )
            if not candidate:
                continue
            # 整按钮外观可能被「续订」等金色按钮命中；只接受按钮内确实有「结束观察」文字的命中。
            # The text template is Chinese; the English label is read with OCR.
            text_box = self.find_one(
                END_OBSERVATION_TEXT_TEMPLATE,
                threshold=end_text_threshold,
                frame=frame,
                box=candidate,
            )
            if not text_box and not self._is_end_observation(frame, candidate):
                continue
            end_box = candidate
            end_text_box = text_box
            break
        if not end_box:
            if searching_interface:
                # 标题或右下提示确认还在寻找线索，但没有可见线索，也未出现结束按钮：按住 S 转动镜头继续找。
                if not self._is_foreground():
                    record_poll(self, "focus_lost_before_search_move")
                    return False
                if (
                    self._last_clue_click_at is not None
                    and now - self._last_clue_click_at < SEARCH_MOVE_AFTER_CLUE_SECONDS
                ):
                    record_poll(self, "clue_being_described", interval=1.0)
                    return False
                if self._search_moves >= SEARCH_MOVE_LIMIT:
                    record_poll(self, "search_move_limit", interval=1.0)
                    return False
                self._search_moves += 1
                self.send_key(
                    SEARCH_MOVE_KEY,
                    down_time=SEARCH_MOVE_HOLD_SECONDS,
                    after_sleep=SEARCH_MOVE_SETTLE_SECONDS,
                )
                record_diagnostic(
                    self, "search_move",
                    key=SEARCH_MOVE_KEY,
                    hold_seconds=SEARCH_MOVE_HOLD_SECONDS,
                    settle_seconds=SEARCH_MOVE_SETTLE_SECONDS,
                    interface_source="title" if interface_box else "prompt",
                )
                logger.info(
                    f"No visible clues on the active clue search screen; held '{SEARCH_MOVE_KEY}' for "
                    f"{SEARCH_MOVE_HOLD_SECONDS:.1f}s to move the camera and will scan again."
                )
                return True
            record_poll(self, "interface_miss", interval=1.0, threshold=threshold)
            return False

        record_diagnostic(
            self, "end_observation_ready",
            interface_box=describe_box(interface_box) if interface_box else None,
            box=describe_box(end_box),
            text_box=describe_box(end_text_box) if end_text_box else None,
        )
        logger.info(
            f"Clue collection finished; End Observation button detected "
            f"(confidence {end_box.confidence:.2f}, confirmed by "
            f"{'text template' if end_text_box else 'OCR label'})."
        )
        if not self._is_foreground():  # 匹配期间切到其他窗口则丢弃结果。
            record_poll(
                self, "focus_lost_after_end_match", box=describe_box(end_box),
            )
            return False
        self.click_box(end_box, after_sleep=0.1)
        clicked_at = time.monotonic()
        self._last_click_at = clicked_at
        self._last_end_click_at = clicked_at
        self._recent_clicks.clear()
        record_diagnostic(
            self, "end_observation_clicked",
            box=describe_box(end_box), after_sleep=0.1,
        )
        self.info_set("Last Match", f"{end_box.confidence:.2f}")
        self.log_info(
            f"End Observation button at ({int(_center(end_box)[0])}, {int(_center(end_box)[1])}) "
            f"detected (confidence {end_box.confidence:.2f}); clicked it to finish collecting clues.",
            notify=True,
        )
        return True
