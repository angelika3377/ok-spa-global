"""Choose application update routes and support a custom GitHub mirror.

A saved MirrorChyan CD-KEY takes priority.  Without one, pyappify must not
query or try MirrorChyan; GitHub is used through the configured custom mirror
when present, or directly otherwise.  GitHub downloads (release indexes,
delta/full packages and ranged reads) are rewritten at pyappify's HTTP entry
points.  GitHub version checks still use api.github.com directly; when that
API is unavailable the latest index on github.com is rewritten as well.
"""
from __future__ import annotations

import os
import urllib.parse
import urllib.request

from ok import Logger

from src.ui_patch_guard import UPDATE_MIRROR_UI_REQUIREMENTS, guard_ui_patch

logger = Logger.get_logger(__name__)

UPDATE_MIRROR_KEY = 'Custom GitHub mirror (optional)'
UPDATE_MIRROR_KEY_ZH = '自定义GitHub镜像站(可选)'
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


def ordered_update_sources(app_dir, sources):
    """Put the automatic route first and do not try MirrorChyan without a CD-KEY.

    A CD-KEY selects MirrorChyan first, with GitHub as the fallback.  Without a
    CD-KEY, GitHub is first and MirrorChyan is omitted even as a fallback.
    Custom HTTP sources keep their relative order after GitHub.
    """
    from pyappify import package_update

    sources = list(sources or [])
    has_cdk = bool(package_update._cdk(app_dir))
    preferred = (
        (package_update.SOURCE_MIRRORCHYAN, package_update.SOURCE_GITHUB)
        if has_cdk else (package_update.SOURCE_GITHUB,)
    )
    ordered = [
        source for source_type in preferred
        for source in sources if source.get('type') == source_type
    ]
    for source in sources:
        if source.get('type') == package_update.SOURCE_MIRRORCHYAN:
            continue
        if not any(source is selected for selected in ordered):
            ordered.append(source)
    return ordered


_installed = False
_original_ordered_sources = None


def install_update_mirror():
    """Patch pyappify's update routing and download helpers once."""
    global _installed, _original_ordered_sources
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
    _original_ordered_sources = package_update._ordered_sources
    package_update._ordered_sources = ordered_update_sources
    _installed = True
    logger.info('installed automatic update-source routing and GitHub mirror support')


_ui_installed = False
MIRROR_TOOLTIP = (
    '未保存 Mirror 酱 CDK 时使用的 GitHub 镜像站；保存 CDK 后优先走 Mirror 酱。'
    '留空直连 GitHub；可填镜像前缀'
    '（如 https://gh-proxy.com/ ，实际请求为 镜像前缀 + 原 GitHub 地址），'
    '或含 {url} 占位符的完整模板（如 https://gh-proxy.com/{url}）。'
    '只改写 GitHub 下载地址，版本查询仍走 api.github.com；'
    '镜像不支持分段下载时会自动回退到全量下载。修改后立即生效，'
    '已在使用的下载会沿用开始时的设置。'
)
MIRROR_TOOLTIP_EN = (
    'GitHub mirror used when no MirrorChyan CD-KEY is saved; with a CD-KEY, '
    'MirrorChyan is preferred. Leave blank to connect directly to GitHub. '
    'Enter a mirror prefix (for example https://gh-proxy.com/; '
    'requests use mirror prefix + original GitHub URL), or a full template containing '
    '{url} (for example https://gh-proxy.com/{url}). Only GitHub download URLs are '
    'rewritten; version checks still use api.github.com. If the mirror does not support '
    'range downloads, the updater falls back to downloading the full package. Changes '
    'take effect immediately and apply to new downloads.'
)


def _uses_simplified_chinese_ui():
    from src.ui_text import uses_simplified_chinese_ui

    return uses_simplified_chinese_ui()


def mirror_tooltip():
    return MIRROR_TOOLTIP if _uses_simplified_chinese_ui() else MIRROR_TOOLTIP_EN


def mirror_label():
    return UPDATE_MIRROR_KEY_ZH if _uses_simplified_chinese_ui() else UPDATE_MIRROR_KEY


def install_update_mirror_ui():
    """Add the optional custom GitHub mirror field to the App update card."""
    global _ui_installed
    if _ui_installed:
        return True
    if not guard_ui_patch("GitHub Mirror update field", UPDATE_MIRROR_UI_REQUIREMENTS):
        return False
    try:
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QHBoxLayout, QLineEdit, QWidget
        from ok.ui.qt.about.UpdateCard import UpdateCard
        from ok.ui.qt.kit.labels import Label
    except Exception as e:
        logger.debug(f'GitHub Mirror field not installed: {e}')
        return False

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
        layout.addWidget(Label(mirror_label(), 'secondary', row))
        layout.addWidget(edit, 1)
        self.mirror_edit = edit
        # Keep the field between the version/action controls and the changelog.
        self.layout().insertWidget(1, row)

    UpdateCard.__init__ = init_with_mirror
    _ui_installed = True
    logger.info('installed custom GitHub mirror field on the App update card')
    return True
