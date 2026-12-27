"""Manual, foreground-only redemption of Silver Palace gift codes."""
from __future__ import annotations

import time
from pathlib import Path
from types import SimpleNamespace
import cv2
import numpy as np

from ok import Logger

from src.input_timing import KEY_HOLD_SECONDS
from src.redeem_codes import (
    BUILTIN_CODES,
    ONLINE_CODES_URL,
    classify_redemption_text,
    fetch_online_codes,
    invalid_custom_tokens,
    merge_codes,
    parse_custom_codes,
)
from src.task_icons import task_icon
from src.tasks.foreground import ForegroundGuard
from src.tasks.MyBaseTask import MyBaseTask


logger = Logger.get_logger(__name__)

# Exported from the annotated 1920x1080 samples (设置 / 账户 / 兑换码).
SETTINGS_TEMPLATE = "设置入口"
ACCOUNT_TEMPLATE = "账户设置"
REDEEM_ENTRY_TEMPLATE = "兑换码入口"
MATCH_THRESHOLD = 0.8
OCR_THRESHOLD = 0.5

# Calibrated on the annotated 1920x1080 redemption dialog.
INPUT_POINT = (0.5, 0.486)
DIALOG_REGION = (0.24, 0.32, 0.76, 0.70)
FIELD_REGION = (0.33, 0.455, 0.67, 0.515)

NAVIGATION_TIMEOUT = 65.0
RESULT_TIMEOUT = 8.0

_STATUS_BUCKETS = (
    "success",
    "already_used",
    "expired",
    "invalid",
    "busy",
    "failed",
    "unconfirmed",
    "dialog_closed",
)


class AutoRedeemCodeTask(ForegroundGuard, MyBaseTask):
    """Open the redemption dialog and submit each configured code once."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.icon = task_icon("redeem")
        self.name = "Auto Redeem Codes"
        self.description = (
            "From the game, open Settings > Account > Redemption Code, enter each "
            "code, verify the field text and confirm it once. Active Global codes "
            "come from a GamesRadar Global guide, with four built-in "
            "codes and an optional custom list as fallback and supplement. Rewards are "
            "delivered by in-game mail. Requires English or Simplified Chinese UI, a 16:9 "
            "foreground game window and manual start. A result is marked successful "
            "only when the game shows a recognized success message; other submissions "
            "are reported as unconfirmed, already used, invalid/expired or failed."
        )
        self.default_config.update({
            "Custom Codes": "",
            "Fetch Online Codes": True,
        })
        self.config_description.update({
            "Custom Codes": (
                "Extra codes to redeem after the online/built-in list. Separate several "
                "codes with commas, semicolons or spaces; letters and digits only, "
                "4–32 characters each. Codes are converted to uppercase and duplicates "
                "are skipped. Leave empty when no extra codes are needed."
            ),
            "Fetch Online Codes": (
                "Fetch currently listed Global codes from the continuously updated "
                "GamesRadar Global codes guide before "
                "starting. If the page is unavailable or has no recognized codes, the "
                "four built-in codes (SP777, SP888, SP1214, "
                "SILVERGIFT) and Custom Codes are still used."
            ),
        })
        self.last_report = None

    def validate_config(self, key, value):
        if key == "Fetch Online Codes":
            if not isinstance(value, bool):
                return "Fetch Online Codes must be true or false."
            return None
        if key == "Custom Codes":
            if value is None:
                return None
            if not isinstance(value, str):
                return "Custom Codes must be a line of text."
            invalid = invalid_custom_tokens(value)
            if invalid:
                sample = ", ".join(invalid[:3])
                return (
                    f"Custom Codes contains an unsupported entry ({sample}). "
                    "Use 4–32 uppercase letters or digits per code."
                )
            return None
        return None

    # ------------------------------------------------------------------ input
    def _input_allowed(self):
        decision = self._input_guard_check()
        if not decision.ok:
            self.log_warning(decision.detail or f"Input blocked ({decision.code}).")
            return False
        return True

    @staticmethod
    def _box_center(box, frame):
        height, width = frame.shape[:2]
        return (
            (float(box.x) + float(box.width) / 2.0) / float(width),
            (float(box.y) + float(box.height) / 2.0) / float(height),
        )

    def _click_box(self, box, frame):
        if not self._input_allowed():
            return False
        self.click_relative(*self._box_center(box, frame), after_sleep=0.45)
        return True

    def _press_escape(self):
        if not self._input_allowed():
            return False
        self.send_key("esc", down_time=KEY_HOLD_SECONDS, after_sleep=0.35)
        return True

    def _type_code(self, code):
        """Focus, clear and type one code, always releasing a held Ctrl."""
        if not self._input_allowed():
            return False
        self.click_relative(*INPUT_POINT, after_sleep=0.18)
        ctrl_down = False
        try:
            if not self._input_allowed():
                return False
            ctrl_down = True
            self.send_key_down("ctrl")
            decision = self._input_guard_check(owned_controls=("ctrl",))
            if not decision.ok:
                self.log_warning(decision.detail or f"Input blocked ({decision.code}).")
                return False
            self.send_key("a", down_time=0.03, after_sleep=0.04)
            self.send_key_up("ctrl")
            ctrl_down = False
            if not self._input_allowed():
                return False
            self.send_key("backspace", down_time=0.03, after_sleep=0.05)
            for character in code:
                if not self._input_allowed():
                    return False
                self.send_key(character, down_time=0.03, after_sleep=0.035)
        except Exception as error:
            self.log_warning(
                f"Typing stopped after {type(error).__name__}; the code was not confirmed."
            )
            return False
        finally:
            if ctrl_down:
                try:
                    self.send_key_up("ctrl")
                except Exception:
                    logger.exception("Could not release Ctrl after typing a redeem code.")
        self.sleep(0.15)
        return True

    # ------------------------------------------------------------------- OCR
    def _dialog_ocr(self, frame):
        return self.ocr(
            x=DIALOG_REGION[0],
            y=DIALOG_REGION[1],
            to_x=DIALOG_REGION[2],
            to_y=DIALOG_REGION[3],
            frame=frame,
            threshold=OCR_THRESHOLD,
        ) or []

    @staticmethod
    def _compact(box):
        return "".join(str(getattr(box, "name", "") or "").split())

    def _is_dialog(self, boxes):
        texts = [self._compact(box) for box in boxes]
        words = {text.lower() for text in texts}
        if any(word.startswith(("enterredemptioncode", "enterredeemcode", "pleaseenterredemptioncode", "inputredemptioncode")) for word in words):
            return True
        if words & {"redemptioncode", "redeemcode", "coderedemption"} and "cancel" in words and words & {"confirm", "redeem"}:
            return True
        if any("输入兑换码" in text for text in texts):
            return True
        return any("确认" in text for text in texts) and any("取消" in text for text in texts)

    def _field_text(self, frame):
        boxes = self.ocr(
            x=FIELD_REGION[0],
            y=FIELD_REGION[1],
            to_x=FIELD_REGION[2],
            to_y=FIELD_REGION[3],
            frame=frame,
            threshold=OCR_THRESHOLD,
        ) or []
        text = "".join(self._compact(box).upper() for box in boxes)
        return "".join(
            character for character in text
            if "A" <= character <= "Z" or "0" <= character <= "9"
        )

    def _matches_code(self, frame, code):
        """The blinking text cursor behind the code can be read as I or L."""
        observed = self._field_text(frame)
        return observed in (code, code + "I", code + "L"), observed

    def _hint(self, frame):
        """Return ``(message, Confirm box)`` of the English result window, or ``None``."""
        boxes = self._dialog_ocr(frame)
        words = [self._compact(box).lower() for box in boxes]
        if "hint" not in words or "cancel" in words or words.count("confirm") != 1:
            return None
        message = " ".join(
            str(box.name).strip()
            for box, word in sorted(zip(boxes, words), key=lambda item: (item[0].y, item[0].x))
            if word not in ("hint", "confirm")
        )
        return message, boxes[words.index("confirm")]

    def _dismiss_hint(self):
        """Close the result window; its Confirm only acknowledges the message."""
        for _ in range(3):
            frame = self.next_frame()
            hint = self._hint(frame)
            if hint is None:
                return True
            if not self._click_box(hint[1], frame):
                return False
            self.sleep(0.5)
        return self._hint(self.next_frame()) is None

    def _scan_result(self, frame):
        boxes = self.ocr(frame=frame, threshold=OCR_THRESHOLD) or []
        for box in boxes:
            status = classify_redemption_text(getattr(box, "name", ""))
            if status != "unknown":
                return status
        return "unknown"

    # -------------------------------------------------------------- navigation
    def _english_entry(self, frame):
        h, w = frame.shape[:2]
        boxes = self.ocr(frame=frame, threshold=.65, log=False, screenshot=False) or []
        items = [(self._compact(box).lower(), *self._box_center(box, frame), box) for box in boxes]
        labels = {t for t, x, y, _ in items}
        if "settings" in labels:
            rows = [y for t, x, y, _ in items if t in ("redemptioncode", "redeemcode") and x < .45]
            if rows:
                go = [b for t, x, y, b in items if t == "go" and x > .60 and abs(y-rows[0]) < .025]
                return ("redeem", go[0]) if len(rows) == len(go) == 1 else None
            if "account" in labels:
                return None
            state, name, region = "account", "1094_32", (890, 0, 1240, 130)
        elif len(labels & {"cityaffairs", "agenda", "revelation", "phaseplan", "inventory", "commissions"}) >= 3:
            state, name, region = "settings", "1528_297", (1460, 245, 1750, 410)
        else:
            return None
        root = Path(__file__).resolve().parents[2] / "assets/templates"
        path = next(root.glob("*_1920x1080_" + name + ".png"), None)
        if path is None:
            return None
        icon = cv2.imdecode(np.frombuffer(path.read_bytes(), np.uint8), 0)
        if state == "account":
            icon = icon[15:48, 22:64]
        x, y, r, b = region
        crop = cv2.resize(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), (1920, 1080))[y:b, x:r]
        best = .73 if state == "account" else .80
        hit = None
        for scale in (.8, .9, 1., 1.05, 1.1, 1.15, 1.2, 1.25):
            target = cv2.resize(icon, None, fx=scale, fy=scale)
            _, score, _, (dx, dy) = cv2.minMaxLoc(cv2.matchTemplate(crop, target, cv2.TM_CCOEFF_NORMED))
            if score > best:
                best = score
                hit = state, SimpleNamespace(x=(x+dx)*w/1920, y=(y+dy)*h/1080,
                    width=target.shape[1]*w/1920, height=target.shape[0]*h/1080)
        if hit is None and state == "account":
            return "settings_page", None  # Another tab is open and its icon was not found.
        return hit

    def _observe_ui(self, frame=None):
        """Classify one frame as dialog / redeem row / account tab / settings."""
        if frame is None:
            frame = self.next_frame()
        central = self._dialog_ocr(frame)
        if self._is_dialog(central):
            return "dialog", frame, None, central
        english = self._english_entry(frame)
        if english:
            return english[0], frame, english[1], central
        for state, template in (
            ("redeem", REDEEM_ENTRY_TEMPLATE),
            ("account", ACCOUNT_TEMPLATE),
            ("settings", SETTINGS_TEMPLATE),
        ):
            box = self.find_one(template, threshold=MATCH_THRESHOLD, frame=frame)
            if box:
                return state, frame, box, central
        return "unknown", frame, None, central

    def _wait_state(self, wanted, timeout):
        deadline = time.monotonic() + timeout
        while True:
            state, frame, box, central = self._observe_ui()
            if state in wanted:
                return state, frame, box, central
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return state, frame, box, central
            self.sleep(min(0.2, remaining))

    def _goto_dialog(self):
        """Resume from a known page, or press Esc until the main menu appears."""
        deadline = time.monotonic() + NAVIGATION_TIMEOUT
        escape_count = 0
        settings_clicks = 0
        account_clicks = 0
        redeem_clicks = 0
        tab_steps = 0
        state, frame, box, _ = self._observe_ui()
        while time.monotonic() < deadline:
            if state == "dialog":
                return True
            if state == "redeem":
                if redeem_clicks >= 2:
                    break
                if not self._click_box(box, frame):
                    return False
                redeem_clicks += 1
                state, frame, box, _ = self._wait_state({"dialog"}, 3.0)
                continue
            if state == "account":
                if account_clicks >= 2:
                    break
                if not self._click_box(box, frame):
                    return False
                account_clicks += 1
                state, frame, box, _ = self._wait_state({"redeem", "dialog"}, 6.0)
                continue
            if state == "settings_page":
                if tab_steps >= 9 or not self._input_allowed():
                    break
                self.send_key("e", down_time=KEY_HOLD_SECONDS, after_sleep=0.5)
                tab_steps += 1
                state, frame, box, _ = self._wait_state(
                    {"redeem", "dialog", "account", "settings_page"}, 2.0)
                continue
            if state == "settings":
                if settings_clicks >= 2:
                    break
                if not self._click_box(box, frame):
                    return False
                settings_clicks += 1
                state, frame, box, _ = self._wait_state(
                    {"account", "redeem", "settings_page"}, 3.5)
                continue
            remaining = deadline - time.monotonic()
            if escape_count >= 8 or remaining < 0.35:
                break
            if not self._press_escape():
                return False
            escape_count += 1
            state, frame, box, _ = self._wait_state(
                {"dialog", "redeem", "account", "settings", "settings_page"},
                min(1.2, max(0.1, deadline - time.monotonic())),
            )
        return False

    # --------------------------------------------------------------- one code
    def _enter_and_verify(self, code):
        """Never confirm unless OCR reads exactly the intended code in the field."""
        for attempt in range(2):
            if not self._type_code(code):
                return False
            frame = self.next_frame()
            matches, observed = self._matches_code(frame, code)
            if matches:
                return True
            self.log_warning(
                f"Code field check did not match on attempt {attempt + 1} "
                f"(read {observed or 'nothing'}); no confirmation was sent."
            )
        return False

    def _confirm(self, code):
        """Recheck the field and locate the 确认 button on a brand-new frame."""
        frame = self.next_frame()
        boxes = self._dialog_ocr(frame)
        if not self._is_dialog(boxes):
            return False
        if not self._matches_code(frame, code)[0]:
            self.log_warning("The code field changed before confirmation; no click was sent.")
            return False
        confirm_box = next(
            (box for box in boxes if "确认" in self._compact(box) or self._compact(box).lower() in {"confirm", "redeem"}), None
        )
        if confirm_box is None:
            return False
        return self._click_box(confirm_box, frame)

    def _wait_result(self):
        deadline = time.monotonic() + RESULT_TIMEOUT
        while True:
            frame = self.next_frame()
            status = self._scan_result(frame)
            if status != "unknown":
                return status
            hint = self._hint(frame)
            if hint is not None:
                status = classify_redemption_text(hint[0])
                if status == "unknown":
                    self.log_warning(f"Unrecognised redemption message: {hint[0]}")
                    return "unconfirmed"
                return status
            if not self._is_dialog(self._dialog_ocr(frame)):
                return "dialog_closed"
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return "unconfirmed"
            self.sleep(min(0.2, remaining))

    def _settle_after_result(self):
        """Wait for a toast to clear; inline messages may clear on the next input."""
        deadline = time.monotonic() + 3.0
        while True:
            frame = self.next_frame()
            if self._scan_result(frame) == "unknown":
                return True
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                # Do not abandon remaining codes: typing the next code usually
                # clears inline feedback. Navigation is re-observed per code.
                return True
            self.sleep(min(0.2, remaining))

    # ---------------------------------------------------------------- report
    def _collect_codes(self, report):
        online = []
        if bool(self.config.get("Fetch Online Codes", True)):
            try:
                online = fetch_online_codes()
            except Exception as error:
                self.log_warning(
                    "Online redeem-code list unavailable "
                    f"({type(error).__name__}); using built-in and custom codes."
                )
            else:
                if not online:
                    self.log_warning(
                        "Online redeem-code page had no recognized active codes; "
                        "using built-in and custom codes."
                    )
                else:
                    report["online_source"] = ONLINE_CODES_URL
                    report["online_codes"] = list(online)
        raw_custom = self.config.get("Custom Codes", "")
        invalid = invalid_custom_tokens(raw_custom)
        if invalid:
            self.log_warning(
                "Ignored invalid custom redeem-code entries: " + ", ".join(invalid[:5])
            )
        custom = parse_custom_codes(raw_custom)
        codes = merge_codes(online, BUILTIN_CODES, custom)
        report["codes"] = list(codes)
        return codes

    @staticmethod
    def _summary(report):
        parts = [
            f"success {len(report['success'])}",
            f"already used {len(report['already_used'])}",
            f"invalid/expired {len(report['invalid']) + len(report['expired'])}",
            f"unconfirmed {len(report['unconfirmed']) + len(report['dialog_closed'])}",
            f"skipped {len(report['skipped'])}",
        ]
        if report["busy"]:
            parts.append(f"busy {len(report['busy'])}")
        if report["failed"]:
            parts.append(f"failed {len(report['failed'])}")
        summary = "Redeem codes finished: " + ", ".join(parts) + "."
        if report.get("error"):
            summary += f" Error: {report['error']}"
        return summary

    @staticmethod
    def _report_ok(report):
        if report.get("error"):
            return False
        if not report["submitted"] and not report["already_used"]:
            return False
        return not any(
            report[key]
            for key in (
                "invalid", "expired", "busy", "failed", "unconfirmed",
                "dialog_closed", "skipped",
            )
        )

    # ------------------------------------------------------------------- run
    def run(self):
        report = {key: [] for key in (*_STATUS_BUCKETS, "submitted", "skipped")}
        self.last_report = report
        try:
            codes = self._collect_codes(report)
            if not codes:
                self.log_warning("No redeem codes are configured.")
            elif not self._goto_dialog():
                report["skipped"].extend(codes)
                self.log_warning(
                    "Could not reach the redemption dialog; no code was entered."
                )
            else:
                for index, code in enumerate(codes):
                    if self.exit_is_set():
                        report["skipped"].extend(codes[index:])
                        break
                    state, _, _, _ = self._observe_ui()
                    if state != "dialog" and not self._goto_dialog():
                        report["skipped"].extend(codes[index:])
                        break
                    if not self._enter_and_verify(code):
                        report["skipped"].append(code)
                        continue
                    if not self._confirm(code):
                        report["skipped"].append(code)
                        continue
                    report["submitted"].append(code)
                    status = self._wait_result()
                    report[status].append(code)
                    self.log_info(f"Redeem code {code}: {status}.")
                    if not self._dismiss_hint():
                        report["skipped"].extend(codes[index + 1:])
                        self.log_warning("The result window did not close; remaining codes were not entered.")
                        break
                    if index < len(codes) - 1:
                        if not self._settle_after_result():
                            report["skipped"].extend(codes[index + 1:])
                            self.log_warning(
                                "A result message stayed on screen; remaining codes were not entered."
                            )
                            break
                        self.sleep(0.3)
        except Exception as error:
            logger.exception(error)
            report["error"] = f"{type(error).__name__}: {error}"
        summary = self._summary(report)
        self.last_report = report
        self.info_set("Task Result", summary)
        self.log_info(summary, notify=True)
        return self._report_ok(report)
