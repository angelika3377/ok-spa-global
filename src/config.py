# Application settings based on the official ok-script-app template.

import os

from src.quick_launch import game_launch_option
from src.screenshot_privacy import privacy_mask_option


def _runtime_version():
    """发布版从 PyAppify 运行状态取版本；源码运行保持 version 标记。"""
    try:
        import pyappify
        from pyappify.updates import uses_launcher
        # HTTP/ZIP 包带安装清单；Git setup 由启动器拉起，二者都没有工作区版本注入。
        if pyappify.is_package_install() or uses_launcher():
            return getattr(pyappify, 'app_version', None) or 'packaged'
    except Exception:
        pass
    return version


version = "dev"
# Keep dev here. A packaged release is recognised at runtime: its Git checkout does
# not contain the version that the build workflow writes into this file.
version = _runtime_version()

gui_config = {
    'type': 'qt',
    'window_size': {
        'width': 1200,
        'height': 800,
        'min_width': 600,
        'min_height': 450,
    },
}

config = {
    'custom_tasks': True,  # Allow users to create and edit custom tasks.
    'debug': False,
    'gui': gui_config,
    'config_folder': 'configs',
    'global_configs': [game_launch_option, privacy_mask_option],
    'gui_icon': 'icons/icon.png',
    'wait_until_before_delay': 0,
    'wait_until_check_delay': 0,
    'wait_until_settle_time': 0,
    'ocr': {  # Use the bundled ONNX OCR engine (PP-OCRv6).
        'lib': 'onnxocr',
        'auto_simplify': True,
        'params': {
            'use_openvino': True,
        },
    },
    # ok_templates exports annotated login and story skip images to assets/templates.
    # The login and story skip triggers use find_one to detect them.
    'template_matching': {
        'template_folder': os.path.join('assets', 'templates'),
        'default_horizontal_variance': 0.002,
        'default_vertical_variance': 0.002,
        'default_threshold': 0.8,
    },
    'windows': {  # Target the Windows desktop game.
        # The launcher starts the Silver Palace Shipping process.
        # ok-script locates its visible window automatically.
        'exe': ['SilverPalaceClient-Win64-Shipping.exe'],
        # The observed class is UnrealWindow. The title ends with two spaces.
        # Filter by class to avoid querying every top-level window with psutil.
        # Stale windows from exited processes can otherwise cause errors every 0.2 seconds.
        'hwnd_class': 'UnrealWindow',
        # Pynput by default, falling back to PyDirect. Live tests showed that
        # PostMessage only sends some keyboard input and plain clicks reliably:
        # it cannot switch the training category tabs and breaks combat assist,
        # which needs real foreground input. Keep foreground input as the default.
        'interaction': ['Pynput', 'PyDirect'],
        # Prefer WGC capture by window handle. Fall back to GetWindowDC/BitBlt.
        # BitBlt may return stale frames when covered. Keep the game visible without WGC.
        'capture_method': ['WGC', 'BitBlt_RenderFull', 'BitBlt'],
    },
    # Child session (built into ok-script): the game runs in its own Windows session,
    # so the desktop stays free. It must be enabled and signed in to once on its page;
    # ok-spa then switches capture and input (see src/child_session_methods.py).
    'child_session': {
        'resolution': (1920, 1080),  # Preview aspect ratio, 16:9.
    },
    # PC only. Omit the adb key entirely, including empty dictionaries.
    # DeviceManager checks whether adb is None. An empty dictionary enables ADB
    # and starts emulator discovery and adb connection attempts.
    # Omitting the key limits discovery to Windows without starting ADB.
    'start_timeout': 120,
    # ok-script 3.0.23 only supports one ratio and adjusts relative coordinates.
    # src.resolution checks the actual frame at startup instead.
    'resolution_modes': {
        '16:9': (1280, 720),
        '16:10': (1280, 800),
    },
    'screenshots_folder': 'screenshots',  # Task screenshots are cleared at startup.
    'gui_title': 'ok-spa Global',  # Application window title.
    'version': version,
    # About page links.
    'links': {
        'default': {
            'github': 'https://github.com/angelika3377/ok-spa-global',
            'download': 'https://github.com/angelika3377/ok-spa-global/releases/latest',
            'qq_group': 'https://qm.qq.com/q/gkZUCKG3x6',
            'faq': 'https://yibotvt.github.io/docs/faq/',
            # The share button copies this value instead of opening it.
            'share': 'https://github.com/angelika3377/ok-spa-global',
        }
    },
    # Local development MCP binds to loopback. Tokens are under logs/mcp/connections.
    # Development tools use it for inspection, reloads and screenshots.
    # Regular tasks work with MCP disabled.
    'mcp': {
        'enabled': version == 'dev',  # On for source runs only, off in releases.
        'port': 8765,
        'artifact_directory': 'logs/mcp',
        'retention_days': 7,
    },
    # No MirrorChyan resource: the one of ok-spa would install the official code.
    'mirrorchyan_rid': '',
    'my_app': ['src.globals', 'Globals'],
    # Standalone daily tasks page: toggle every step on one screen, reorder by
    # dragging or arrow keys, then run.
    'custom_tabs': [
        ['src.daily_tasks_page', 'DailyTasksPage'],
        ['src.gift_page', 'GiftPage'],
        ['src.gacha_page', 'GachaPage'],
    ],
    'onetime_tasks': [
        ['src.tasks.AutoDailyTask', 'AutoDailyTask'],
        ['src.tasks.AutoTrainingTask', 'AutoTrainingTask'],
        ['src.tasks.AutoEstateTask', 'AutoEstateTask'],
        ['src.tasks.AutoRedeemCodeTask', 'AutoRedeemCodeTask'],
        ['src.tasks.AutoCardGameTask', 'AutoCardGameTask'],
        # AutoCoffeeTask reads the Simplified Chinese UI only; the two EN coffee tasks replace it here.
        ['src.tasks.BureauTasks', 'AutoPeakTask'],
        ['src.tasks.BureauTasks', 'AutoStandardTask'],
        ['src.tasks.BureauTasks', 'AutoHotelTask'],
        ['src.tasks.AutoRidingTask', 'AutoRidingTask'],
        ['src.tasks.GlobalActivities', 'TrainingTargetTask'],
        ['src.tasks.GlobalActivities', 'WeeklyBossTask'],
        ['src.tasks.AutoBountyTask', 'AutoBountyTask'],
    ],
    'trigger_tasks': [
        ['src.tasks.AutoLoginTask', 'AutoLoginTask'],  # Click to enter when the login screen appears.
        ['src.tasks.AutoMapTravelTask', 'AutoMapTravelTask'],
        ['src.tasks.AutoSkipStoryTask', 'AutoSkipStoryTask'],  # Click the story skip button when available.
        ['src.tasks.AutoCollectCluesTask', 'AutoCollectCluesTask'],  # Click clues on the investigation screen.
        ['src.tasks.AutoResolveTask', 'AutoResolveTask'],  # Right-click on the Resolve prompt.
        ['src.tasks.AutoDodgeTask', 'AutoDodgeTask'],  # Press Shift on the Dodge prompt.
        ['src.tasks.AutoSkillDialTask', 'AutoSkillDialTask'],  # Press E on the skill's timing dial.
        ['src.tasks.AutoFPromptTask', 'AutoFPromptTask'],  # Press F on the finisher ring and the QTE disc.
        ['src.tasks.AutoBattleTask', 'AutoBattleTask'],  # Lock on, approach and hold attack. Separate triggers handle Resolve and Dodge.
    ],
}
