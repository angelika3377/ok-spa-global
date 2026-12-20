"""Let ok-script use WGC on Windows 10 2004 (build 19041) and newer.

ok-script 3.0.31 still gates Windows Graphics Capture at build 20348 (Windows Server
2022 / Windows 11) because borderless capture needs a newer interface.  The
capture path itself already treats borders and frame cadence as optional on
older systems, so that gate unnecessarily removes WGC on Windows 10.

This module replaces only the availability probe.  It checks the WinRT
``GraphicsCaptureItem`` activation factory on build 19041+, returns False when
the interface is absent, and leaves ok-script's selected capture method and
BitBlt fallback unchanged.  No installed files are modified.
"""

from __future__ import annotations

import logging
import sys

WGC_MIN_BUILD = 19041
WGC_NO_BORDER_MIN_BUILD = 20348
_COMPAT_MARKER = "_ok_spa_wgc_compat"


def _activate_graphics_capture_item() -> None:
    """Ask WinRT for the capture item interop used by ok-script's WGC path."""
    from ok.rotypes import idldsl  # noqa: F401 - loads the interface declarations
    from ok.rotypes.Windows.Graphics.Capture import IGraphicsCaptureItemInterop
    from ok.rotypes.roapi import GetActivationFactory

    GetActivationFactory("Windows.Graphics.Capture.GraphicsCaptureItem").astype(
        IGraphicsCaptureItemInterop
    )


def wgc_available(build_number: int, activate=None, logger=None) -> bool:
    """Return whether WGC should be offered on this Windows build.

    ``activate`` is injectable for offline tests; production passes the WinRT
    probe above.  The build check comes first so unsupported systems never
    load WinRT capture interfaces.
    """
    log = logger or logging.getLogger(__name__)
    if int(build_number) < WGC_MIN_BUILD:
        log.info("WGC unavailable: Windows build %s is older than %s", build_number, WGC_MIN_BUILD)
        return False
    try:
        (activate or _activate_graphics_capture_item)()
    except Exception as error:  # Missing WinRT types, disabled capture, COM failure, ...
        log.warning("WGC unavailable: GraphicsCaptureItem activation failed: %s", error)
        return False
    log.info("WGC available: GraphicsCaptureItem activation succeeded on build %s", build_number)
    return True


def install_wgc_compat(backend=None, window_facade=None, modules=None) -> bool:
    """Install the wider probe before ``ok.OK(config)`` reads its capability.

    ``ok.util.window`` lazily forwards attributes to ``win32_window``, and ok's
    lazy loader re-exports that probe.  Some modules imported it with
    ``from ... import`` before this policy runs, so also replace every live
    ``ok.*`` module attribute that still points at the original function.
    Returns False on non-Windows or when the installed framework lacks the
    expected backend; in that case native ok-script behavior is untouched.
    """
    if backend is None or window_facade is None:
        try:
            from ok.util import win32_window as backend
            from ok.util import window as window_facade
        except Exception as error:
            logging.getLogger(__name__).warning(
                "WGC compatibility policy skipped: native window backend unavailable: %s", error
            )
            return False

    original = getattr(backend, "windows_graphics_available", None)
    if original is None:
        logging.getLogger(__name__).warning("WGC compatibility policy skipped: probe not found")
        return False
    if getattr(original, _COMPAT_MARKER, False):
        return True

    def windows_graphics_available():
        # Read the backend's build number on every call.  This also keeps the
        # existing ok-script test seam (monkeypatching WINDOWS_BUILD_NUMBER)
        # working after installation.
        return wgc_available(backend.WINDOWS_BUILD_NUMBER, activate=_activate_graphics_capture_item)

    setattr(windows_graphics_available, _COMPAT_MARKER, True)
    backend.windows_graphics_available = windows_graphics_available
    window_facade.windows_graphics_available = windows_graphics_available

    for module in list((sys.modules if modules is None else modules).values()):
        name = getattr(module, "__name__", "")
        if module is None or not (name == "ok" or name.startswith("ok.")):
            continue
        for attribute, value in list(vars(module).items()):
            if value is original:
                try:
                    setattr(module, attribute, windows_graphics_available)
                except Exception:
                    logging.getLogger(__name__).debug(
                        "Could not replace %s.%s", name, attribute, exc_info=True
                    )
    return True
