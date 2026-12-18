"""Route built-in application updates through a GitHub mirror.

pyappify hard-codes ``github.com`` download URLs.  This module rebinds
its HTTP entry points at startup so every package update request (release
index, delta/full package and ranged reads) is sent to the mirror prefix the
user configured in the GitHub Mirror field of the App update card.  Version
listing still uses api.github.com directly; when that API is unavailable
pyappify falls back to the latest index on github.com, which is rewritten here
as well.
"""
from __future__ import annotations

import os
import urllib.parse
import urllib.request

from ok import Logger

logger = Logger.get_logger(__name__)

UPDATE_MIRROR_KEY = 'GitHub Mirror'
ENV_MIRROR = 'OK_SPA_UPDATE_MIRROR'
# Stored in its own file (configs/update_mirror.json) rather than as a global
# config option so the field lives only on the App update card.
STORAGE_NAME = 'update_mirror'
STORAGE_KEY = 'mirror'
# Only download hosts are rewritten; mirrors generally do not proxy the API.
MIRRORABLE_HOSTS = frozenset({
    'github.com',
    'raw.githubusercontent.com',
    'gist.githubusercontent.com',
})

_storage = None


def _settings():
    global _storage
    if _storage is None:
        from ok.util.config import Config
        _storage = Config(STORAGE_NAME, {STORAGE_KEY: ''})
    return _storage


def saved_mirror() -> str:
    """Return the raw mirror text the user typed, or '' when unset/unreadable."""
    try:
        return str(_settings().get(STORAGE_KEY) or '')
    except Exception as e:
        logger.debug(f'could not read GitHub Mirror setting: {e}')
        return ''


def save_mirror(raw) -> None:
    """Persist the mirror text typed into the App update card."""
    value = str(raw or '').strip()
    try:
        config = _settings()
        if config.get(STORAGE_KEY) != value:
            config[STORAGE_KEY] = value
    except Exception as e:
        logger.warning(f'could not save GitHub Mirror setting: {e}')


def normalize_mirror(raw) -> str:
    """Return a usable mirror prefix/template, or '' for a direct connection."""
    value = str(raw or '').strip()
    if not value or value.lower() in ('off', 'direct', 'none'):
        return ''
    if '{url}' in value:
        return value
    return value.rstrip('/') + '/'


def configured_mirror() -> str:
    """Read the mirror setting at call time so changes apply without restart."""
    env = os.environ.get(ENV_MIRROR)
    if env is not None:
        return normalize_mirror(env)
    return normalize_mirror(saved_mirror())


def rewrite_github_url(url, mirror):
    """Prefix a GitHub download URL with ``mirror``; other URLs stay as they are."""
    if not mirror or not url:
        return url
    parts = urllib.parse.urlsplit(url)
    if parts.scheme != 'https' or parts.hostname not in MIRRORABLE_HOSTS:
        return url
    if '{url}' in mirror:
        return mirror.replace('{url}', url)
    return mirror + url


_installed = False


def install_update_mirror():
    """Patch pyappify's download helpers once; safe to call repeatedly."""
    global _installed
    if _installed:
        return
    try:
        from pyappify import package_range, package_update
    except Exception as e:
        logger.debug(f'pyappify is unavailable, update mirror not installed: {e}')
        return

    original_open = package_update._open

    def open_with_mirror(url, timeout, headers=None):
        target = rewrite_github_url(url, configured_mirror())
        if target != url:
            logger.info(f'pyappify update request via GitHub mirror: {target}')
        return original_open(target, timeout, headers)

    package_update._open = open_with_mirror

    original_range_open = package_range.RemoteFile._open

    def range_open_with_mirror(self, start, end):
        target = rewrite_github_url(self.url, configured_mirror())
        if target == self.url:
            return original_range_open(self, start, end)
        # Do not cache the redirected address: a mirror may redirect to a signed
        # GitHub CDN URL that would bypass the mirror on the next range read.
        headers = {'User-Agent': self.user_agent, 'Range': 'bytes={}-{}'.format(start, end - 1)}
        return urllib.request.urlopen(urllib.request.Request(target, headers=headers), timeout=self.timeout)

    package_range.RemoteFile._open = range_open_with_mirror
    _installed = True
    logger.info('installed GitHub mirror support for built-in application updates')


_ui_installed = False
MIRROR_TOOLTIP = (
    '应用更新下载使用的 GitHub 镜像站。留空直连 GitHub；可填镜像前缀'
    '（如 https://gh-proxy.com/ ，实际请求为 镜像前缀 + 原 GitHub 地址），'
    '或含 {url} 占位符的完整模板（如 https://gh-proxy.com/{url}）。'
    '只改写 GitHub 下载地址，版本查询仍走 api.github.com；'
    '镜像不支持分段下载时会自动回退到全量下载。修改后立即生效。'
)
MIRROR_TOOLTIP_EN = (
    'GitHub mirror used for application update downloads. Leave blank to connect '
    'directly to GitHub. Enter a mirror prefix (for example https://gh-proxy.com/; '
    'requests use mirror prefix + original GitHub URL), or a full template containing '
    '{url} (for example https://gh-proxy.com/{url}). Only GitHub download URLs are '
    'rewritten; version checks still use api.github.com. If the mirror does not support '
    'range downloads, the updater falls back to downloading the full package. Changes '
    'take effect immediately.'
)


def _uses_simplified_chinese_ui():
    from src.task_ui_i18n import uses_simplified_chinese_ui

    return uses_simplified_chinese_ui()


def mirror_tooltip():
    return MIRROR_TOOLTIP if _uses_simplified_chinese_ui() else MIRROR_TOOLTIP_EN


def install_update_mirror_ui():
    """Add the GitHub Mirror field to the App update card (About page)."""
    global _ui_installed
    if _ui_installed:
        return
    try:
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QHBoxLayout, QLineEdit, QWidget
        from ok.ui.qt.about.UpdateCard import UpdateCard
        from ok.ui.qt.kit.labels import Label
    except Exception as e:
        logger.debug(f'GitHub Mirror field not installed: {e}')
        return

    original_init = UpdateCard.__init__

    def init_with_mirror(self, *args, **kwargs):
        original_init(self, *args, **kwargs)
        row = QWidget(self)
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        edit = QLineEdit(row)
        edit.setPlaceholderText('https://gh-proxy.com/')
        edit.setText(saved_mirror())
        edit.setToolTip(mirror_tooltip())
        # Save shortly after typing stops, and also on Enter/focus loss, so the
        # value is already persisted when an update button is clicked.
        timer = QTimer(edit)
        timer.setSingleShot(True)
        timer.setInterval(400)
        timer.timeout.connect(lambda: save_mirror(edit.text()))
        edit.textChanged.connect(lambda _text: timer.start())
        edit.editingFinished.connect(lambda: save_mirror(edit.text()))
        layout.addWidget(Label(UPDATE_MIRROR_KEY, 'secondary', row))
        layout.addWidget(edit, 1)
        self.mirror_edit = edit
        # Keep the field between the version/action controls and the changelog.
        self.layout().insertWidget(1, row)

    UpdateCard.__init__ = init_with_mirror
    _ui_installed = True
    logger.info('installed GitHub Mirror field on the App update card')
