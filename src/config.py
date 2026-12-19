# Application settings based on the official ok-script-app template.

import os

from src.quick_launch import game_launch_option
from src.screenshot_privacy import privacy_mask_option

version = "dev"
# Keep dev here. Packaging injects the release version.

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
    'gui_title': 'ok-spa',  # Application window title.
    'version': version,
    # About page links.
    'links': {
        'default': {
            'github': 'https://github.com/yiboTvT/ok-spa',
            'download': 'https://github.com/yiboTvT/ok-spa/releases/latest',
            'qq_group': 'https://qm.qq.com/q/gkZUCKG3x6',
            'faq': 'https://yibotvt.github.io/docs/faq/',
            # The share button copies this value instead of opening it.
            'share': 'https://github.com/yiboTvT/ok-spa',
        }
    },
    # Local development MCP binds to loopback. Tokens are under logs/mcp/connections.
    # Development tools use it for inspection, reloads and screenshots.
    # Regular tasks work with MCP disabled.
    'mcp': {
        'enabled': version == 'dev',  # Release builds disable the development interface by default.
        'port': 8765,
        'artifact_directory': 'logs/mcp',
        'retention_days': 7,
    },
    # Same MirrorChyan resource as in pyappify.yml.
    'mirrorchyan_rid': 'yiboTvT_ok-spa',
    'my_app': ['src.globals', 'Globals'],
    # Standalone daily tasks page: toggle every step on one screen, reorder by
    # dragging or arrow keys, then run.
    'custom_tabs': [
        ['src.daily_tasks_page', 'DailyTasksPage'],
        ['src.gift_page', 'GiftPage'],
    ],
    'onetime_tasks': [
        ['src.tasks.AutoDailyTask', 'AutoDailyTask'],
        ['src.tasks.AutoTrainingTask', 'AutoTrainingTask'],
        ['src.tasks.AutoEstateTask', 'AutoEstateTask'],
        ['src.tasks.AutoCardGameTask', 'AutoCardGameTask'],
        ['src.tasks.AutoCoffeeTask', 'AutoCoffeeTask'],
        ['src.tasks.BureauTasks', 'AutoPeakTask'],
        ['src.tasks.BureauTasks', 'AutoStandardTask'],
        ['src.tasks.BureauTasks', 'AutoHotelTask'],
    ],
    'trigger_tasks': [
        ['src.tasks.AutoLoginTask', 'AutoLoginTask'],  # Click to enter when the login screen appears.
        ['src.tasks.AutoSkipStoryTask', 'AutoSkipStoryTask'],  # Click the story skip button when available.
        ['src.tasks.AutoCollectCluesTask', 'AutoCollectCluesTask'],  # Click clues on the investigation screen.
        ['src.tasks.AutoResolveTask', 'AutoResolveTask'],  # Right-click on the Resolve prompt.
        ['src.tasks.AutoDodgeTask', 'AutoDodgeTask'],  # Press Shift on the Dodge prompt.
        ['src.tasks.AutoBattleTask', 'AutoBattleTask'],  # Lock on, approach and hold attack. Separate triggers handle Resolve and Dodge.
    ],
}
