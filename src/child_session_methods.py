"""Select the matching capture and interaction methods when the child session is used.

ok-script pairs the ``ChildSession`` capture with the ``ChildSession`` interaction
only when the capture is picked by hand in the connection settings.  ok-spa turns
the child session on from the Child Session page instead, so
:func:`install_child_session_methods` wraps that page: enabling the child session
or signing in to it selects the ``ChildSession`` capture and interaction, and
stopping the session (or quitting ok-spa) puts back the methods that were in use
before.  A capture the user picked in the meantime is left alone.
"""
from __future__ import annotations

from ok import Logger

from src.ui_patch_guard import CHILD_SESSION_METHODS_REQUIREMENTS, guard_ui_patch

logger = Logger.get_logger(__name__)

CHILD_SESSION = "ChildSession"
_PREVIOUS_ATTRIBUTE = "_ok_spa_methods_before_child_session"
_TAB_FLAG = "_ok_spa_child_session_methods_installed"
_MANAGER_FLAG = "_ok_spa_child_session_close_installed"


def _can_use_child_session(device_manager) -> bool:
    if device_manager is None or getattr(device_manager, "in_child_session", False):
        return False
    if not getattr(device_manager, "child_session_config", None):
        return False
    try:
        preferred = device_manager.get_preferred_device()
    except Exception as exc:
        logger.debug(f"could not read the preferred device: {exc}")
        return False
    return bool(preferred) and preferred.get("device") == "windows"


def switch_to_child_session(device_manager) -> bool:
    """Make ChildSession the capture and interaction; return whether they are in effect."""
    if not _can_use_child_session(device_manager):
        return False
    config = device_manager.config
    if config.get("capture") == CHILD_SESSION:
        # Already on the child-session capture (picked by hand or by an earlier call):
        # nothing to remember, only make sure the interaction is paired.
        if config.get("interaction") != CHILD_SESSION:
            device_manager.set_interaction(CHILD_SESSION)
        return config.get("interaction") == CHILD_SESSION
    previous = (
        device_manager.get_preferred_capture(),
        device_manager.get_preferred_interaction(),
    )
    setattr(device_manager, _PREVIOUS_ATTRIBUTE, previous)
    device_manager.set_capture(CHILD_SESSION)
    if config.get("interaction") != CHILD_SESSION:
        device_manager.set_interaction(CHILD_SESSION)
    switched = (
        config.get("capture") == CHILD_SESSION
        and config.get("interaction") == CHILD_SESSION
    )
    if switched:
        logger.info(
            f"child session enabled: capture/interaction {previous[0]}/{previous[1]} "
            f"-> {CHILD_SESSION}"
        )
    else:
        try:
            delattr(device_manager, _PREVIOUS_ATTRIBUTE)
        except AttributeError:
            pass
    return switched


def restore_methods_after_child_session(device_manager, *, restart: bool = True) -> bool:
    """Put back the capture and interaction used before ok-spa selected ChildSession.

    ``restart=False`` only writes the saved config (used while ok-spa quits, when
    restarting capture methods would be wasted work).
    """
    if device_manager is None:
        return False
    previous = getattr(device_manager, _PREVIOUS_ATTRIBUTE, None)
    if previous is None:
        return False
    try:
        delattr(device_manager, _PREVIOUS_ATTRIBUTE)
    except AttributeError:
        pass
    config = device_manager.config
    if config.get("capture") != CHILD_SESSION:
        # The user picked another capture in the meantime; keep that choice.
        return False
    previous_capture, previous_interaction = previous
    if not previous_capture or previous_capture == CHILD_SESSION:
        return False
    if restart:
        device_manager.set_capture(previous_capture)
    else:
        config["capture"] = previous_capture
    if previous_interaction and previous_interaction != CHILD_SESSION:
        if restart:
            if device_manager.get_preferred_interaction() != previous_interaction:
                device_manager.set_interaction(previous_interaction)
        else:
            config["interaction"] = previous_interaction
    logger.info(
        f"child session stopped: capture/interaction {CHILD_SESSION} "
        f"-> {previous_capture}/{previous_interaction}"
    )
    return True


def install_child_session_methods(tab_module=None, device_manager_module=None) -> bool:
    """Wrap the Child Session page and ``DeviceManager.close`` (idempotent)."""
    if not guard_ui_patch("child session methods", CHILD_SESSION_METHODS_REQUIREMENTS):
        return False
    if tab_module is None:
        import ok.ui.qt.child_session.child_session_tab as tab_module
    if device_manager_module is None:
        import ok.device.DeviceManager as device_manager_module

    tab_class = tab_module.ChildSessionTab
    if not getattr(tab_class, _TAB_FLAG, False):
        original_init = tab_class.__init__
        original_apply_status = tab_class._apply_status
        original_enable = tab_class.enable_child_sessions
        original_login_complete = tab_class._on_login_complete
        original_stop = tab_class.stop_session

        def init(self, *args, **kwargs):
            original_init(self, *args, **kwargs)
            if hasattr(self, "aspect_view"):
                try:
                    from src.child_session_preview import add_preview_controls

                    add_preview_controls(self)
                except Exception as exc:
                    logger.error(f"failed to add child session preview controls: {exc}")

        def apply_status(self, status):
            result = original_apply_status(self, status)
            # The upstream handler discards old launch generations.
            if self._status is status and not self._disposed:
                from src.child_session_preview import sync_window_status

                sync_window_status(self, status)
            return result

        def enable_child_sessions(self, *args, **kwargs):
            result = original_enable(self, *args, **kwargs)
            try:
                from ok.child_session import win_api

                if win_api.is_enabled():
                    switch_to_child_session(getattr(self, "device_manager", None))
            except Exception as exc:
                logger.error(f"failed to select the ChildSession capture and interaction: {exc}")
            return result

        def _on_login_complete(self, *args, **kwargs):
            result = original_login_complete(self, *args, **kwargs)
            try:
                switch_to_child_session(getattr(self, "device_manager", None))
            except Exception as exc:
                logger.error(f"failed to select the ChildSession capture and interaction: {exc}")
            return result

        def stop_session(self, *args, **kwargs):
            result = original_stop(self, *args, **kwargs)
            try:
                if getattr(self, "_stopping", False):
                    restore_methods_after_child_session(getattr(self, "device_manager", None))
            except Exception as exc:
                logger.error(f"failed to restore the capture and interaction methods: {exc}")
            return result

        tab_class.__init__ = init
        tab_class._apply_status = apply_status
        tab_class.enable_child_sessions = enable_child_sessions
        tab_class._on_login_complete = _on_login_complete
        tab_class.stop_session = stop_session
        setattr(tab_class, _TAB_FLAG, True)

    manager_class = device_manager_module.DeviceManager
    if not getattr(manager_class, _MANAGER_FLAG, False):
        original_close = manager_class.close

        def close(self, *args, **kwargs):
            try:
                restore_methods_after_child_session(self, restart=False)
            except Exception as exc:
                logger.error(f"failed to restore the capture and interaction methods: {exc}")
            return original_close(self, *args, **kwargs)

        manager_class.close = close
        setattr(manager_class, _MANAGER_FLAG, True)
    return True
