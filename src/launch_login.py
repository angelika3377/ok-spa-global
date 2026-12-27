"""Handle the "CLICK TO START" login screen while the game is starting.

Launching ok-spa with a onetime task (OK-Manager passes ``-t <n> -e``) starts
the task as soon as the game window is usable.  A onetime task takes priority
over every trigger task, so the Auto Login trigger never gets a chance to
click the login screen and the task fails on its first recognition.  The same
happens when a task is started while the connected game still shows the
login screen.

This module runs the same login click directly from the start sequence: after
the game window is stable (fresh launch) or right before a requested task is
queued (already connected game), while the executor is still paused.
"""

from __future__ import annotations

import time

from ok import Logger

logger = Logger.get_logger(__name__)

LOGIN_TEMPLATE = "login_title"
# Center of the "CLICK TO START" prompt (957, 761 on a 1920x1080 login screen),
# relative to the whole frame.  Matches LOGIN_CLICK_POINT in AutoLoginTask.
LOGIN_CLICK_POINT = (0.5, 0.705)

DEFAULT_THRESHOLD = 0.8
DEFAULT_COOLDOWN = 1.0

# A fresh launch: wait this long for the login screen to show up.
LOGIN_APPEAR_TIMEOUT = 45.0
# After a click, wait this long for the login screen to disappear.
LOGIN_LEAVE_TIMEOUT = 20.0
# How long an already connected game gets to produce a first frame.
LOGIN_CONNECTED_FRAME_TIMEOUT = 5.0
# While waiting for the login screen to disappear, do not click more often
# than the cooldown allows; retry bringing the window forward every so often.
FOCUS_RETRY_INTERVAL = 2.0
POLL_INTERVAL = 0.5

LOGIN_CLICKED = "clicked"
LOGIN_NOT_SEEN = "not_seen"
LOGIN_CANCELLED = "cancelled"
LOGIN_INPUT_FAILED = "input_failed"
WAIT, CLICK, READY = "wait", "click", "ready"

_missing_template_warned = False


def handle_launch_login(
    executor,
    controller=None,
    *,
    wait_for_appear=True,
    allow_focus=False,
    appear_timeout=None,
    leave_timeout=None,
    sleep=time.sleep,
    monotonic=time.monotonic,
    observe=None,
    active=None,
):
    """Click through the login screen during a start sequence.

    Args:
        executor: the ok-script TaskExecutor (must still be paused).
        controller: the StartController, used for cancellation.
        wait_for_appear: True for a fresh game launch (wait for the login
            screen); False for an already connected game (check once and only
            click when the login screen is currently showing).
        allow_focus: bring the game window to the foreground when it is not
            foreground, as the follow-up task start would do anyway.
        appear_timeout / leave_timeout: override the default timeouts.
        sleep / monotonic: injectable for tests.
        observe / active: optional strict pre-start evidence and target checks.
            The observer returns WAIT, CLICK or READY. A missing guard, lost
            target, failed input or timeout never implies READY.

    Returns:
        Strict mode only succeeds with READY. Normal starts return one of
        LOGIN_CLICKED, LOGIN_NOT_SEEN or LOGIN_CANCELLED.
        Capture or matching problems simply mean the login screen could not
        be handled and the start goes on as before.
    """
    global _missing_template_warned

    method = getattr(executor, "method", None)
    feature_set = getattr(executor, "feature_set", None)
    if executor is None or method is None or feature_set is None:
        return LOGIN_NOT_SEEN
    get_frame = getattr(method, "get_frame", None)
    if not callable(get_frame):
        return LOGIN_NOT_SEEN

    threshold, cooldown = _login_settings(executor)
    if appear_timeout is None:
        appear_timeout = LOGIN_APPEAR_TIMEOUT if wait_for_appear else LOGIN_CONNECTED_FRAME_TIMEOUT
    if leave_timeout is None:
        leave_timeout = LOGIN_LEAVE_TIMEOUT

    started = monotonic()
    deadline = started + max(0.0, appear_timeout)
    clicked = False
    first_click_logged = False
    last_click_at = None
    leave_deadline = None
    last_focus_at = None

    attempts = 0
    while True:
        if observe is not None:
            if active is None or not active():
                return LOGIN_CANCELLED
            if monotonic() >= deadline:
                return LOGIN_NOT_SEEN
        if _is_cancelled(controller):
            logger.info("launch login: start cancelled while waiting for the login screen")
            return LOGIN_CANCELLED

        frame = _capture_frame(get_frame)
        now = monotonic()

        if observe is not None:
            if not active():
                return LOGIN_CANCELLED
            if monotonic() >= deadline:
                return LOGIN_NOT_SEEN
            title = frame is not None and _find_login(feature_set, frame, threshold) is not None
            action = observe(frame, title)
            if action == READY:
                if not active():
                    return LOGIN_CANCELLED
                return READY if monotonic() < deadline else LOGIN_NOT_SEEN
            if (action == CLICK and title and attempts < 2
                    and (last_click_at is None or now - last_click_at >= max(3, cooldown))):
                if not active() or monotonic() >= deadline:
                    return LOGIN_CANCELLED
                if not _click_login(executor, method):
                    return LOGIN_INPUT_FAILED
                attempts += 1
                last_click_at = monotonic()
        elif frame is not None and not _exit_requested(controller):
            box = _find_login(feature_set, frame, threshold)
            if box is None:
                if clicked:
                    logger.info(
                        f"launch login: login screen dismissed after {now - started:.1f}s"
                    )
                    return LOGIN_CLICKED
                if not wait_for_appear:
                    # Game is already connected and is not showing the login screen.
                    return LOGIN_NOT_SEEN
            else:
                due = (
                    not clicked
                    or last_click_at is None
                    or now - last_click_at >= cooldown
                )
                if due:
                    if _can_click(executor):
                        if _click_login(executor, method):
                            clicked = True
                            last_click_at = now
                            if leave_deadline is None:  # Retries must not move it.
                                leave_deadline = now + max(0.0, leave_timeout)
                            if not first_click_logged:
                                first_click_logged = True
                                logger.info(
                                    "launch login: login screen detected "
                                    f"(confidence {float(getattr(box, 'confidence', 0.0)):.2f}); "
                                    "clicked the screen to enter the game"
                                )
                    elif allow_focus and (
                        last_focus_at is None or now - last_focus_at >= FOCUS_RETRY_INTERVAL
                    ):
                        last_focus_at = now
                        _attempt_focus(executor)

        now = monotonic()
        if clicked:
            if leave_deadline is not None and now >= leave_deadline:
                logger.warning(
                    "launch login: login screen did not disappear in time; continuing the start"
                )
                return LOGIN_CLICKED
        elif now >= deadline:
            if observe is not None:
                return LOGIN_NOT_SEEN
            logger.info(
                f"launch login: no login screen detected within {appear_timeout:.0f}s; "
                "continuing the start"
            )
            return LOGIN_NOT_SEEN

        wake_at = leave_deadline if clicked and leave_deadline is not None else deadline
        sleep(max(0.0, min(POLL_INTERVAL, wake_at - monotonic())))


def _login_settings(executor):
    """Reuse the Auto Login trigger task's threshold and click cooldown."""
    threshold = DEFAULT_THRESHOLD
    cooldown = DEFAULT_COOLDOWN
    for task in getattr(executor, "trigger_tasks", None) or []:
        if type(task).__name__ != "AutoLoginTask":
            continue
        config = getattr(task, "config", None) or {}
        try:
            threshold = float(config.get("Match Threshold", threshold))
        except (TypeError, ValueError):
            pass
        try:
            cooldown = float(config.get("Click Cooldown (s)", cooldown))
        except (TypeError, ValueError):
            pass
        break
    return max(0.0, min(1.0, threshold)), max(0.0, cooldown)


def _is_cancelled(controller):
    if controller is None:
        return False
    cancelled = getattr(controller, "_cancelled", None)
    if callable(cancelled):
        try:
            return bool(cancelled())
        except Exception as exc:  # noqa: BLE001 - cancellation must never break the start
            logger.debug(f"launch login: cancel check failed: {exc}")
            return False
    return _exit_requested(controller)


def _exit_requested(controller):
    if controller is None:
        return False
    event = getattr(controller, "exit_event", None)
    try:
        return bool(event is not None and event.is_set())
    except Exception:  # noqa: BLE001
        return False


def _capture_frame(get_frame):
    try:
        return get_frame(busy_wait=1.0)
    except Exception as exc:  # noqa: BLE001 - capture problems are handled by check_device_error
        logger.debug(f"launch login: capture failed: {exc}")
        return None


def _find_login(feature_set, frame, threshold):
    global _missing_template_warned
    try:
        boxes = feature_set.find_feature(
            frame, LOGIN_TEMPLATE, threshold=threshold, limit=1
        )
    except (KeyError, ValueError) as exc:
        if not _missing_template_warned:
            logger.warning(
                f"Launch login is waiting for template '{LOGIN_TEMPLATE}': {exc}"
            )
            _missing_template_warned = True
        return None
    _missing_template_warned = False
    if not boxes:
        return None
    return max(boxes, key=lambda box: float(getattr(box, "confidence", 0.0)))


def _can_click(executor):
    interaction = getattr(executor, "interaction", None)
    try:
        from src.input_guard import is_background_interaction

        if is_background_interaction(interaction):
            return True
    except Exception:  # noqa: BLE001
        pass
    window = getattr(getattr(executor, "device_manager", None), "hwnd_window", None)
    try:
        return bool(window is not None and window.is_foreground())
    except Exception:  # noqa: BLE001
        return False


def _attempt_focus(executor):
    """Bring the game window to the foreground, like the follow-up task start would."""
    window = getattr(getattr(executor, "device_manager", None), "hwnd_window", None)
    if window is None:
        return False
    try:
        from src.game_focus import focus_game_window

        logger.info(
            "launch login: bringing the game window to the foreground to click the login screen"
        )
        focus_game_window(executor)
        return True
    except Exception as exc:  # noqa: BLE001
        logger.debug(f"launch login: focus failed: {exc}")
        return False


def _click_login(executor, method):
    try:
        width = float(getattr(method, "width", 0))
        height = float(getattr(method, "height", 0))
        x = int(round(width * LOGIN_CLICK_POINT[0]))
        y = int(round(height * LOGIN_CLICK_POINT[1]))
        interaction = getattr(executor, "interaction", None)
        click = getattr(interaction, "click", None)
        if click is None or x <= 0 or y <= 0:
            logger.warning("launch login: no usable interaction to click the login screen")
            return False
        click(x, y, move=True, down_time=0.02)
        for trigger in getattr(executor, "trigger_tasks", None) or []:
            if type(trigger).__name__ == "AutoLoginTask":
                trigger._luna_until = time.monotonic() + 180
                trigger._luna_seen = False
        return True
    except Exception as exc:  # noqa: BLE001 - a failed click must not abort the start
        logger.error(f"launch login: click failed: {exc}")
        return False
