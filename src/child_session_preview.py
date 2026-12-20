"""Host-only controls for the embedded Child Session view."""
from __future__ import annotations

from src.ui_text import tr


def add_preview_controls(tab):
    from ok.ui.qt.kit.buttons import Button
    from ok.ui.qt.kit.labels import Label
    from ok.ui.qt.kit.switch import Switch

    # Keep the native RDP control in its original parent and let AspectView
    # resize it. Reparenting would break its native clipping and input.
    root = tab.layout()
    header = root.itemAt(0).layout()
    help_label = root.itemAt(1).widget()
    bar = root.itemAt(root.indexOf(tab.aspect_view) + 1).layout()
    expand = tr("放大预览", "Expand preview")
    restore = tr("还原预览", "Restore preview")
    button = Button(expand, variant="subtle", size="small", parent=tab)
    button.setObjectName("child_session_expand")
    header.insertWidget(header.indexOf(tab.start_button), button)
    hidden = []
    maximized_here = False

    def toggle():
        nonlocal maximized_here
        window = tab.window()
        if hidden:
            for widget in hidden:
                widget.show()
            hidden.clear()
            if maximized_here and window.isMaximized():
                window.showNormal()
            button.setText(expand)
            return
        # isHidden tracks explicit visibility even before the first show.
        for widget in (help_label, tab.settings_button, tab.settings_group):
            if not widget.isHidden():
                hidden.append(widget)
                widget.hide()
        maximized_here = not window.isMaximized() and not window.isFullScreen()
        if maximized_here:
            window.showMaximized()
        button.setText(restore)

    button.clicked.connect(toggle)

    # The pinned app defaults to a 1080p desktop. Leave custom sizes alone.
    # This changes the next RDP connection only, never the running desktop.
    if tuple(tab.resolution) == (1920, 1080):
        label = Label(tr("下次启动使用 720p", "Use 720p on next start"), "secondary", tab)
        low = Switch(False, tab)
        low.setObjectName("child_session_720p")
        low.setAccessibleName(label.text())
        bar.insertWidget(1, label)
        bar.insertWidget(2, low)

        def set_resolution(on):
            tab.resolution = (1280, 720) if on else (1920, 1080)

        low.toggled.connect(set_resolution)


def sync_window_status(tab, status):
    """Reuse the tab's accepted background poll. Never block Qt on another RPC."""
    manager = tab.device_manager
    if not manager.uses_child_session() or not getattr(manager.hwnd_window, "is_child_session", False):
        return
    device = manager.get_preferred_device()
    if not device or device.get("device") != "windows" or "agent" not in status:
        return
    info = status["agent"] or {}
    device["connected"] = bool(info.get("exists"))
    if not device["connected"]:
        return
    width, height = info.get("width"), info.get("height")
    if width and height:
        device.update(width=width, height=height, resolution=f"{width}x{height}")
    if getattr(manager.capture_method, "_ok_spa_empty_frames", 0) >= 2:
        hint = tr("抓屏正在等待新画面", "Waiting for a fresh capture frame")
        tab.info_label.setText(f"{tab.info_label.text()} · {hint}")
