"""Track sustained foreground holds so losing focus can release them safely."""
from __future__ import annotations

import threading
import weakref

from ok import Logger

logger = Logger.get_logger(__name__)

_lock = threading.RLock()
_held = weakref.WeakKeyDictionary()
_pause_listeners = weakref.WeakKeyDictionary()


def _executor_of(subject):
    return getattr(subject, "executor", subject)


def mark_held(subject, kind, name):
    executor = _executor_of(subject)
    if executor is None:
        return
    try:
        with _lock:
            entries = _held.setdefault(executor, set())
            entries.add((kind, str(name).lower()))
    except (TypeError, AttributeError):
        # A non-weak-referenceable unit-test stub does not need tracking.
        pass


def mark_released(subject, kind, name):
    executor = _executor_of(subject)
    if executor is None:
        return
    try:
        with _lock:
            entries = _held.get(executor)
            if entries is not None:
                entries.discard((kind, str(name).lower()))
                if not entries:
                    _held.pop(executor, None)
    except (TypeError, AttributeError):
        pass


def held_controls(subject):
    executor = _executor_of(subject)
    try:
        with _lock:
            return frozenset(_held.get(executor, ()))
    except (TypeError, AttributeError):
        return frozenset()


def register_pause_listener(subject, callback):
    """Call ``callback`` before pause; returns an idempotent unregister function."""
    executor = _executor_of(subject)
    if executor is None or not callable(callback):
        return lambda: None
    try:
        with _lock:
            _pause_listeners.setdefault(executor, []).append(callback)
    except (TypeError, AttributeError):
        return lambda: None

    def unregister():
        try:
            with _lock:
                callbacks = _pause_listeners.get(executor)
                if callbacks and callback in callbacks:
                    callbacks.remove(callback)
                    if not callbacks:
                        _pause_listeners.pop(executor, None)
        except (TypeError, AttributeError):
            pass

    return unregister


def _take_pause_listeners(executor):
    try:
        with _lock:
            return list(_pause_listeners.get(executor, ()))
    except (TypeError, AttributeError):
        return []


def _raw_release(interaction, kind, name):
    """Release through the backend's raw controller, bypassing focus checks."""
    if interaction is None:
        return False
    key_controller = getattr(interaction, "_key_controller", None)
    if callable(key_controller):
        controller, parsed = key_controller(name)
        controller.release(parsed)
        return True
    from src.input_guard import is_child_session_interaction
    if is_child_session_interaction(interaction):
        # The ChildSession agent presses keys/buttons inside the child session.
        # Its mouse_up/key_up calls only send the release (no foreground gate,
        # no pointer move), so they also work while the host window is unfocused.
        if kind == "mouse":
            interaction.mouse_up(key=name)
        else:
            interaction.send_key_up(name)
        return True
    return _raw_pydirect_release(interaction, kind, name)


def _raw_pydirect_release(interaction, kind, name):
    """Mirror PyDirectInteraction's own input primitives without focus gates.

    PyDirect does not expose Pynput's ``_key_controller``.  Its normal up
    methods refuse input when the game is in the background, which is exactly
    the situation during a focus pause, so call the same underlying Win32
    primitives directly instead.
    """
    try:
        from ok.device.interaction_methods import pydirect as backend
        from ok.device.interaction_methods.keys import (
            MOUSEEVENTF_XUP,
            get_mouse_button,
            is_mouse_button,
            normalize_pydirect_key,
        )
    except (ImportError, AttributeError):
        return False
    if not isinstance(interaction, backend.PyDirectInteraction):
        return False
    if kind == "mouse":
        backend.pydirectinput.mouseUp(button=interaction.get_mouse_button(name))
        return True
    if is_mouse_button(name):
        backend.user32.mouse_event(
            MOUSEEVENTF_XUP, 0, 0, get_mouse_button(name), 0
        )
        return True
    backend.pydirectinput.keyUp(normalize_pydirect_key(name))
    return True


def release_held_inputs(executor, *, run_listeners=True):
    """Best-effort release of every sustained hold owned by this executor."""
    if executor is None:
        return 0
    with _lock:
        try:
            entries = list(_held.pop(executor, ()))
        except TypeError:
            entries = []
    interaction = getattr(executor, "interaction", None)
    released = 0
    # A set has no stable iteration order.  Release mouse buttons before keys
    # so a focus change stops held attack/aim input deterministically.
    for kind, name in sorted(entries, key=lambda item: (item[0] != "mouse", item[1])):
        try:
            if _raw_release(interaction, kind, name):
                released += 1
        except Exception as exc:
            logger.warning(f"could not release tracked {kind} {name} on focus loss: {exc}")
    if run_listeners:
        for callback in _take_pause_listeners(executor):
            try:
                callback()
            except Exception as exc:
                logger.warning(f"pause listener failed while releasing input: {exc}")
    return released


def release_all_on_executor(executor):
    """Drain listeners too when a paused task is finally released."""
    return release_held_inputs(executor)
