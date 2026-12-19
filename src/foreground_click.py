"""Real mouse clicks for training screens that ignore window messages.

The game accepts background ``PostMessage`` keyboard input and many background
clicks, but the training category tabs do not follow synthetic clicks.  This
module sends a real left click only for an explicitly confirmed training
target.  It briefly raises the game window and restores the user's cursor
afterwards.  It never runs as a background fallback for arbitrary UI clicks.
"""
from __future__ import annotations

import time

from src.frame_geometry import (
    ASPECT_RATIO,
    ASPECT_TOLERANCE,
    CAPTURE_WITH_TITLE_BAR,
    CLIENT_TOP,
    REF_HEIGHT,
    REF_WIDTH,
)
from src.input_guard import held_user_controls


class ForegroundClickError(RuntimeError):
    """The foreground click was not sent because its safety checks failed."""


def normalized_to_raw_point(point, raw_shape):
    """Map a 1920x1080 training coordinate back to the captured frame.

    ``training_flow.normalize_frame`` strips the top 52 rows from a
    1924x1134 capture before resizing it; other 16:9 captures are only scaled.
    Keeping this conversion next to the click makes the real pointer land on
    the same UI element as the calibrated templates.
    """
    try:
        x, y = float(point[0]), float(point[1])
        height, width = int(raw_shape[0]), int(raw_shape[1])
    except (TypeError, ValueError, IndexError) as error:
        raise ForegroundClickError("未获取到历练画面的原始尺寸，未切换前台点击") from error
    if (
        not (0 <= x <= REF_WIDTH and 0 <= y <= REF_HEIGHT)
        or width <= 0
        or height <= 0
    ):
        raise ForegroundClickError("历练点击坐标超出标定画面，未切换前台点击")
    if (height, width) == CAPTURE_WITH_TITLE_BAR:
        return x * width / REF_WIDTH, CLIENT_TOP + y
    if abs(width / height - ASPECT_RATIO) > ASPECT_TOLERANCE:
        raise ForegroundClickError("历练原始画面不是 16:9，未切换前台点击")
    return x * width / REF_WIDTH, y * height / REF_HEIGHT


def _foreground_root(hwnd, *, win32gui):
    try:
        root = win32gui.GetAncestor(hwnd, 2)  # GA_ROOT
    except Exception:
        root = 0
    return int(root or hwnd)


def click_training_point(task, point, raw_shape):
    """Raise the game and send one real left click at a 1920x1080 UI point.

    Callers must have just recognised ``point`` on a fresh frame.  The helper
    rechecks stop/user-input state directly because the ordinary background
    guard deliberately does not require OS foreground while only posting keys.
    """
    try:
        import win32api
        import win32con
        import win32gui
    except ImportError as error:
        raise ForegroundClickError("当前环境无法向历练界面发送前台鼠标点击") from error

    try:
        if task.exit_is_set():
            raise ForegroundClickError("任务已停止，未向历练界面发送前台点击")
        window = task.hwnd
        hwnd = int(getattr(window, "hwnd", 0) or 0)
        if hwnd <= 0 or not win32gui.IsWindow(hwnd):
            raise ForegroundClickError("未确认游戏窗口，未向历练界面发送前台点击")
        if not win32gui.IsWindowVisible(hwnd) or win32gui.IsIconic(hwnd):
            raise ForegroundClickError("游戏窗口已隐藏或最小化，未向历练界面发送前台点击")
        interaction = task.executor.interaction
        capture = getattr(interaction, "capture", None)
        get_abs = getattr(capture, "get_abs_cords", None)
        if not callable(get_abs):
            raise ForegroundClickError("无法将历练点击换算为屏幕坐标，未切换前台")
        x, y = normalized_to_raw_point(point, raw_shape)
        screen = get_abs(int(round(x)), int(round(y)))
        screen_x, screen_y = int(screen[0]), int(screen[1])
    except ForegroundClickError:
        raise
    except Exception as error:
        raise ForegroundClickError(f"无法准备历练前台点击（{type(error).__name__}），未发送") from error

    held = held_user_controls()
    if held:
        raise ForegroundClickError(
            "用户正在使用输入（" + ", ".join(held) + "），未向历练界面发送真实点击")
    root = _foreground_root(hwnd, win32gui=win32gui)
    try:
        from src.quick_launch import _activate_window

        if not _activate_window(root) or int(win32gui.GetForegroundWindow()) != root:
            raise ForegroundClickError("无法将游戏切到前台，未向历练界面发送真实点击")
        if task.exit_is_set():
            raise ForegroundClickError("任务已停止，未向历练界面发送前台点击")
        held = held_user_controls()
        if held:
            raise ForegroundClickError(
                "用户正在使用输入（" + ", ".join(held) + "），未向历练界面发送真实点击")
        hit = win32gui.WindowFromPoint((screen_x, screen_y))
        if not hit or _foreground_root(hit, win32gui=win32gui) != root:
            raise ForegroundClickError("历练界面目标被其他窗口遮挡，未发送真实点击")
        if not win32gui.IsWindowVisible(hwnd) or win32gui.IsIconic(hwnd):
            raise ForegroundClickError("游戏窗口已隐藏或最小化，未向历练界面发送前台点击")
        if int(win32gui.GetForegroundWindow()) != root:
            raise ForegroundClickError("游戏失去前台焦点，未向历练界面发送真实点击")

        old_pos = win32api.GetCursorPos()
        pressed = False
        try:
            win32api.SetCursorPos((screen_x, screen_y))
            time.sleep(0.04)
            actual = win32api.GetCursorPos()
            if int(actual[0]) != screen_x or int(actual[1]) != screen_y:
                raise ForegroundClickError("无法将光标移到历练目标，未发送真实点击")
            if task.exit_is_set() or held_user_controls():
                raise ForegroundClickError("发送点击前任务停止或用户占用了输入，未向历练界面点击")
            if int(win32gui.GetForegroundWindow()) != root:
                raise ForegroundClickError("游戏失去前台焦点，未向历练界面发送真实点击")
            win32api.mouse_event(win32con.MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
            pressed = True
            time.sleep(0.045)
        finally:
            if pressed:
                try:
                    win32api.mouse_event(win32con.MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
                except Exception:
                    pass
            try:
                win32api.SetCursorPos(old_pos)
            except Exception:
                pass
    except ForegroundClickError:
        raise
    except Exception as error:
        raise ForegroundClickError(f"历练前台点击失败（{type(error).__name__}）") from error
