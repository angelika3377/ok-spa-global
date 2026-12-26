import time

import cv2
import numpy as np
from ok import Logger
from ok.feature.Box import Box
from src.combat_input import combat_input
from src.diagnostic_log import record_diagnostic
from src.input_guard import is_child_session_interaction
from src.input_timing import KEY_HOLD_SECONDS
from src.story_choice_vision import choice_is_safe, read_choice_menu
from src.story_vision import (
    DIALOGUE_STATUS_TEXTS,
    STORY_CANVAS_HEIGHT,
    STORY_CANVAS_WIDTH,
    STORY_OCR_TEXT_THRESHOLD,
    STORY_TEXT_BOTTOM_REGION,
    STORY_TEXT_MID_REGION,
    STORY_TEXT_PENDING_REGION,
    STORY_TEXT_TOP_REGIONS,
    StoryText,
    StoryVision,
    classify_story_texts,
    clean_story_texts,
    normalize_story_frame,
    story_gray,
)
from src.task_diagnostics import describe_box, record_poll
from src.tasks.GameTriggerTask import GameTriggerTask
from src.task_icons import task_icon
from src.tasks.foreground import ForegroundGuard

logger = Logger.get_logger(__name__)

# 由 ok_templates/coco_annotations.json 的「跳过键」标注导出的模板名。
SKIP_BUTTON_TEMPLATE = "skip_button"
# 原生 16:9 剧情截图新导出的同一按钮；与旧 16:10 模板并列保留。
SKIP_BUTTON_TEMPLATE_16X9 = "skip_button_16x9"
# 点击第一次跳过按钮后出现的“剧情梗概”确认窗口，识别其中的“跳过剧情”按钮。
SKIP_STORY_CONFIRM_BUTTON_TEMPLATE = "skip_story_confirm_button"

# 点击一次剧情跳过按钮后，等待并仅接受“确认跳过剧情”的时间窗口（秒）。
SKIP_CONFIRM_PENDING_SECONDS = 4.0
# 时间窗只是下限；至少完成两次确认阶段的观察，避免主循环卡顿错过短暂弹窗。
SKIP_CONFIRM_PENDING_POLLS = 2
# OCR 只做视觉锚点未命中时的兜底，按此最小间隔节流，降低常驻轮询开销。
STORY_OCR_MIN_INTERVAL = 0.6
# 前台点击前让真实鼠标产生一点相对位移，唤醒游戏自动隐藏的指针。
CURSOR_WAKE_DISTANCE_PX = 2
CURSOR_WAKE_SETTLE_SECONDS = 0.03

ONLY_CHOICE_CONFIG_KEY = "Pick Only Answer"
CHOICE_KEY = "f"
# The answer must be seen twice in the same place within this time.
CHOICE_CONFIRM_SECONDS = 1.0
CHOICE_ROW_TOLERANCE = 6
# An answer that stays on screen after this many presses is left to the player.
CHOICE_MAX_PRESSES = 3


class AutoSkipStoryTask(ForegroundGuard, GameTriggerTask):
    """Trigger task: advance story dialogue, optionally using story Skip controls."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.icon = task_icon("story")
        self.name = "Auto Advance Story"
        self.description = (
            "Automatically advances story dialogue by clicking the advance prompt or sending Space. "
            "Turn on 'Skip Story' to use story Skip buttons and confirmations instead. "
            "Only acts while the game window is foreground."
        )
        # 连续对话会很快切换分幕，缩短轮询间隔以尽快响应剧情推进提示。
        self.trigger_interval = 0.15
        self._last_click_at = 0.0
        self._last_ocr_at = float("-inf")
        self._skip_pending_until = 0.0
        self._skip_pending_polls = 0
        self._story_vision = StoryVision()
        self._choice_seen = None  # (time, row) of the last only answer
        self._choice_text = None
        self._choice_presses = 0
        self.default_config.update({
            "_enabled": True,
            "Match Threshold": 0.8,
            "Click Cooldown (s)": 1.0,
            "Skip Story": False,
            ONLY_CHOICE_CONFIG_KEY: True,
        })
        self.config_description.update({
            "Match Threshold": "Minimum template-matching confidence (0-1) required to accept the story Skip button.",
            "Click Cooldown (s)": "Minimum seconds between two automatic story actions.",
            "Skip Story": (
                "When enabled, click story Skip controls and confirmation buttons instead of only advancing dialogue. "
                "When disabled, only dialogue advancement is performed."
            ),
            ONLY_CHOICE_CONFIG_KEY: (
                "When a dialogue offers exactly one answer, press F to choose it. "
                "Two or more answers, and answers that mention spending, are always left to you."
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
        if key == "Skip Story":
            if not isinstance(value, bool):
                return "Skip Story must be true or false."
            return None
        if key == ONLY_CHOICE_CONFIG_KEY:
            if not isinstance(value, bool):
                return "Pick Only Answer must be true or false."
            return None
        return None

    def _find_skip_button(self, threshold):
        """Return the best Skip match across the calibrated screen profiles."""
        boxes = []
        for template in (SKIP_BUTTON_TEMPLATE, SKIP_BUTTON_TEMPLATE_16X9):
            box = self.find_one(template, threshold=threshold)
            if box is not None:
                boxes.append(box)
        if not boxes:
            return None
        return max(boxes, key=lambda box: box.confidence)

    def _find_confirm_button(self, threshold):
        """Return the second-step 'Skip Story' button in the synopsis dialog."""
        return self.find_one(SKIP_STORY_CONFIRM_BUTTON_TEMPLATE, threshold=threshold)

    def _normalized_frame(self):
        """Return the normalized story canvas together with the original frame shape."""
        try:
            frame = self.frame
        except Exception as error:  # frame source may be unavailable while loading.
            record_poll(self, "no_frame", error=str(error))
            return None
        if not isinstance(frame, np.ndarray) or frame.size == 0:
            record_poll(self, "no_frame")
            return None
        try:
            return normalize_story_frame(frame), frame.shape[:2]
        except Exception as error:
            record_poll(self, "invalid_frame", error=str(error))
            return None

    def _box_from_target(self, target, frame_shape):
        """Convert a 2560x1440-canvas target into a Box in original frame pixels."""
        height, width = frame_shape[:2]
        sx = width / STORY_CANVAS_WIDTH
        sy = height / STORY_CANVAS_HEIGHT
        # ok-script's Box rejects zero-sized boxes; one pixel preserves a point target.
        box_width = max(1, int(round(target.width * sx)))
        box_height = max(1, int(round(target.height * sy)))
        x = int(round(target.x * sx - box_width / 2.0))
        y = int(round(target.y * sy - box_height / 2.0))
        return Box(
            x, y, box_width, box_height, float(target.confidence), target.kind,
        )

    def _read_story_texts(self, normalized, region):
        left, top, right, bottom, scale = region
        crop = normalized[top:bottom, left:right]
        if crop.size == 0:
            return []
        if scale != 1.0:
            crop = cv2.resize(crop, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        crop = np.ascontiguousarray(crop)
        boxes = self.ocr(frame=crop, threshold=STORY_OCR_TEXT_THRESHOLD) or []
        words = []
        for item in boxes:
            raw_text = getattr(item, "name", None) or getattr(item, "text", "")
            confidence = float(getattr(item, "confidence", 1.0))
            if confidence < STORY_OCR_TEXT_THRESHOLD:
                continue
            box_x = float(getattr(item, "x", 0.0))
            box_y = float(getattr(item, "y", 0.0))
            box_width = float(getattr(item, "width", 0.0))
            box_height = float(getattr(item, "height", 0.0))
            center_x = left + (box_x + box_width / 2.0) / scale
            center_y = top + (box_y + box_height / 2.0) / scale
            words.append(StoryText(
                text=str(raw_text or ""),
                x=int(round(center_x)),
                y=int(round(center_y)),
                width=max(0, int(round(box_width / scale))),
                height=max(0, int(round(box_height / scale))),
                confidence=confidence,
            ))
        return words

    def _ocr_story_decision(self, normalized, *, skip_enabled, pending=False):
        if pending:
            mid = self._read_story_texts(normalized, STORY_TEXT_PENDING_REGION)
            return classify_story_texts(
                [], [], mid, skip_enabled=skip_enabled, pending=True,
            )

        top = []
        for region in STORY_TEXT_TOP_REGIONS:
            top.extend(self._read_story_texts(normalized, region))
        first = classify_story_texts(top, [], [], skip_enabled=skip_enabled)
        if first.target is not None:
            return first
        # 与参考实现一致：顶部没有对话控件或“跳过”字样时，不继续 OCR
        # 底部字幕和中部选项区，减少无谓开销。
        if not any(
            text in DIALOGUE_STATUS_TEXTS or "跳过" in text
            for text, _ in clean_story_texts(top)
        ):
            return first
        bottom = self._read_story_texts(normalized, STORY_TEXT_BOTTOM_REGION)
        mid = self._read_story_texts(normalized, STORY_TEXT_MID_REGION)
        return classify_story_texts(
            top, bottom, mid, skip_enabled=skip_enabled, pending=False,
        )

    def _click_box(self, box, *, kind, stage, notify=False):
        if not self._is_foreground():  # 匹配期间切到其他窗口则丢弃结果。
            record_poll(self, "focus_lost_after_match", stage=stage, kind=kind,
                        box=describe_box(box))
            return False  # 不计入冷却。
        record_diagnostic(self, "match", stage=stage, kind=kind, box=describe_box(box))
        logger.info(
            f"Story {stage} detected: {box} kind={kind} conf={box.confidence:.2f}"
        )
        # 点击后移开光标，避免悬停高亮改变按钮外观，导致下一幕或确认阶段无法再次匹配。
        # 游戏会在鼠标静止几秒后隐藏指针并忽略点击；每次前台点击前都重新唤醒它。
        original_cursor = self._wake_cursor(box)
        try:
            self.click_box(box, after_sleep=0.1, move_back=True)
        finally:
            if original_cursor is not None:
                self._restore_cursor(original_cursor)
        clicked_at = time.monotonic()
        self._last_click_at = clicked_at
        if kind == "skip":
            self._skip_pending_until = clicked_at + SKIP_CONFIRM_PENDING_SECONDS
            self._skip_pending_polls = SKIP_CONFIRM_PENDING_POLLS
        elif kind == "confirm":
            self._skip_pending_until = 0.0
            self._skip_pending_polls = 0
        event = "skip_clicked" if kind in ("skip", "confirm") else "advance_clicked"
        record_diagnostic(
            self, event,
            stage=stage,
            kind=kind,
            box=describe_box(box),
            after_sleep=0.1,
            move_back=True,
        )
        self.info_set("Last Match", f"{box.confidence:.2f}")
        if kind == "confirm":
            message = (
                f"Story skip confirmation button detected (confidence {box.confidence:.2f}); "
                "clicked it to confirm skipping the story."
            )
        elif kind == "skip":
            message = (
                f"Story Skip button detected (confidence {box.confidence:.2f}); "
                "clicked it to skip the story."
            )
        elif kind == "next":
            message = (
                f"Story dialogue advance prompt detected (confidence {box.confidence:.2f}); "
                "clicked it to advance the dialogue."
            )
        else:
            message = (
                f"Story dialogue subtitle detected (confidence {box.confidence:.2f}); "
                "sent Space to advance the dialogue."
            )
        logger.info(message)
        self.log_info(message, notify=notify)
        return True

    def _wakes_host_cursor(self):
        """Whether a click needs the host's real cursor woken up first.

        Only ok-script's host foreground backends (Pynput/PyDirect) do.  The
        PostMessage backend posts messages, and the ChildSession backend moves
        the cursor inside the child session through the agent; waking the host
        pointer for either would move the user's own mouse without reaching
        the game.
        """
        if self._uses_background_input():
            return False
        interaction = getattr(getattr(self, "executor", None), "interaction", None)
        return not is_child_session_interaction(interaction)

    def _wake_cursor(self, box):
        """Wake an auto-hidden foreground game cursor and return its prior position."""
        if not self._wakes_host_cursor():
            return None
        try:
            import win32api
            import win32con

            original = win32api.GetCursorPos()
            target_x = int(round(box.x + box.width / 2.0))
            target_y = int(round(box.y + box.height / 2.0))
            # 绝对定位让游戏窗口内的指针落到目标附近；再发相对移动事件唤醒自动隐藏状态。
            self.move(target_x, target_y)
            cursor_x, _ = win32api.GetCursorPos()
            delta_x = CURSOR_WAKE_DISTANCE_PX
            if cursor_x + delta_x >= win32api.GetSystemMetrics(0) or cursor_x - delta_x < 0:
                delta_x = -delta_x
            win32api.mouse_event(win32con.MOUSEEVENTF_MOVE, delta_x, 0, 0, 0)
            time.sleep(CURSOR_WAKE_SETTLE_SECONDS)
            win32api.mouse_event(win32con.MOUSEEVENTF_MOVE, -delta_x, 0, 0, 0)
            time.sleep(CURSOR_WAKE_SETTLE_SECONDS)
            record_diagnostic(
                self, "cursor_woken", box=describe_box(box),
                target=[target_x, target_y],
            )
            return original
        except Exception as error:
            record_diagnostic(
                self, "cursor_wake_failed", box=describe_box(box),
                error=f"{type(error).__name__}: {error}",
            )
            return None

    def _restore_cursor(self, position):
        if position is None or not self._wakes_host_cursor():
            return
        try:
            import win32api

            win32api.SetCursorPos(position)
        except Exception as error:
            record_diagnostic(
                self, "cursor_restore_failed", position=list(position),
                error=f"{type(error).__name__}: {error}",
            )

    def _send_advance_space(self, target, *, stage):
        if not self._is_foreground():
            record_poll(self, "focus_lost_after_match", stage=stage, kind=target.kind)
            return False
        box = self._box_from_target(target, (STORY_CANVAS_HEIGHT, STORY_CANVAS_WIDTH))
        record_diagnostic(self, "match", stage=stage, kind=target.kind,
                          box=describe_box(box))
        self.send_key("Space", after_sleep=0.1)
        clicked_at = time.monotonic()
        self._last_click_at = clicked_at
        self._skip_pending_until = 0.0
        self._skip_pending_polls = 0
        record_diagnostic(
            self, "advance_clicked",
            stage=stage,
            kind=target.kind,
            key="Space",
            after_sleep=0.1,
        )
        self.info_set("Last Match", f"{target.confidence:.2f}")
        message = (
            f"Story dialogue subtitle detected (confidence {target.confidence:.2f}); "
            "sent Space to advance the dialogue."
        )
        logger.info(message)
        self.log_info(message)
        return True

    def _read_choice_text(self, menu):
        words = self.ocr(frame=menu.text_image, threshold=STORY_OCR_TEXT_THRESHOLD) or []
        words = sorted(words, key=lambda word: word.x)
        return " ".join(str(word.name or "") for word in words).strip()

    def _forget_choice(self):
        self._choice_seen = self._choice_text = None
        self._choice_presses = 0

    def _pick_only_choice(self):
        """Press F when the dialogue offers exactly one answer.

        Returns None when no answers are on screen, otherwise whether F was
        pressed; nothing else may advance the story while answers are shown.
        """
        if self.config.get(ONLY_CHOICE_CONFIG_KEY, True) is not True:
            return None
        try:
            frame = self.frame
        except Exception as error:  # frame source may be unavailable while loading.
            record_poll(self, "no_frame", error=str(error))
            return None
        menu = read_choice_menu(frame) if isinstance(frame, np.ndarray) else None
        if menu is None:
            self._forget_choice()
            return None
        if not menu.only:
            self._choice_seen = None
            record_poll(self, "choice_left_to_player", interval=1.0, rows=menu.rows)
            return False
        now = time.monotonic()
        previous, self._choice_seen = self._choice_seen, (now, menu.y)
        if (
            previous is None
            or now - previous[0] > CHOICE_CONFIRM_SECONDS
            or abs(menu.y - previous[1]) > CHOICE_ROW_TOLERANCE
        ):
            return False
        # Reading the answer takes a while, so it shares the pace of the story OCR.
        if now - self._last_ocr_at < STORY_OCR_MIN_INTERVAL:
            return False
        self._last_ocr_at = now
        text = self._read_choice_text(menu)
        if not choice_is_safe(text):
            record_poll(self, "choice_not_safe", interval=1.0, text=text)
            return False
        if text != self._choice_text:
            self._choice_text, self._choice_presses = text, 0
        if self._choice_presses >= CHOICE_MAX_PRESSES:
            record_poll(self, "choice_not_taken", interval=1.0, text=text)
            return False
        if not self._is_foreground():
            record_poll(self, "focus_lost_after_match", stage="only answer")
            return False
        self.send_key(CHOICE_KEY, down_time=KEY_HOLD_SECONDS, after_sleep=0.1)
        self._last_click_at = time.monotonic()
        self._choice_seen = None
        self._choice_presses += 1
        record_diagnostic(
            self, "only_answer_chosen", key=CHOICE_KEY, text=text, attempt=self._choice_presses,
        )
        self.log_info(f"The dialogue offers one answer ({text}); pressed F to choose it.")
        return True

    def _click_target(self, target, frame_shape):
        # target 使用标准化剧情画布坐标，点击必须按原始帧尺寸换算回截图坐标。
        box = self._box_from_target(target, frame_shape)
        stage = target.stage or target.kind
        if target.kind == "space":
            return self._send_advance_space(target, stage=stage)
        return self._click_box(
            box,
            kind=target.kind,
            stage=stage,
            notify=target.kind in ("skip", "confirm"),
        )

    def run(self):
        # 点击后按钮可能还在淡出或等待响应，冷却期内不重复点击。
        cooldown = float(self.config.get("Click Cooldown (s)", 1.0))
        now = time.monotonic()
        skip_enabled = self.config.get("Skip Story", False) is True
        if not skip_enabled:
            self._skip_pending_until = 0.0
            self._skip_pending_polls = 0
        elif (
            self._skip_pending_until
            and now >= self._skip_pending_until
            and self._skip_pending_polls <= 0
        ):
            self._skip_pending_until = 0.0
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

        threshold = float(self.config.get("Match Threshold", 0.8))

        if skip_enabled:
            # 确认弹窗出现时优先点其中的“跳过剧情”，避免继续点击被遮挡的首次跳过按钮。
            confirm_box = self._find_confirm_button(threshold)
            if confirm_box is not None:
                return self._click_box(
                    confirm_box, kind="confirm", stage="confirmation button", notify=True,
                )

            pending = self._skip_pending_polls > 0 or now < self._skip_pending_until
            if pending:
                story_frame = self._normalized_frame()
                if story_frame is None:
                    record_poll(self, "awaiting_skip_confirmation", reason="no_frame")
                    return False
                normalized, frame_shape = story_frame
                self._last_ocr_at = time.monotonic()
                decision = self._ocr_story_decision(
                    normalized, skip_enabled=True, pending=True,
                )
                if decision.target is not None:
                    return self._click_target(decision.target, frame_shape)
                if self._skip_pending_polls > 0:
                    self._skip_pending_polls -= 1
                record_poll(
                    self, "awaiting_skip_confirmation", label=decision.label,
                    remaining=round(max(0.0, self._skip_pending_until - now), 3),
                    polls=self._skip_pending_polls,
                )
                return False

            skip_box = self._find_skip_button(threshold)
            if skip_box is not None:
                return self._click_box(
                    skip_box, kind="skip", stage="button", notify=True,
                )
        else:
            pending = False

        answered = self._pick_only_choice()
        if answered is not None:
            return answered

        story_frame = self._normalized_frame()
        if story_frame is None:
            return False
        normalized, frame_shape = story_frame

        if not pending and time.monotonic() - self._last_ocr_at < STORY_OCR_MIN_INTERVAL:
            record_poll(
                self, "ocr_throttled", interval=STORY_OCR_MIN_INTERVAL,
                threshold=threshold,
            )
            return False

        gray = story_gray(normalized)
        visual = self._story_vision.scan(gray, skip_enabled=skip_enabled)
        if visual.exploration:
            record_poll(self, "exploration_ui", scores=visual.scores)
            return False
        if visual.target is not None:
            return self._click_target(visual.target, frame_shape)

        if not pending:
            self._last_ocr_at = time.monotonic()
        decision = self._ocr_story_decision(
            normalized, skip_enabled=skip_enabled, pending=pending,
        )
        if decision.target is not None:
            return self._click_target(decision.target, frame_shape)
        record_poll(
            self, "no_action", label=decision.label, threshold=threshold,
            scores=visual.scores,
        )
        return False
