"""Make pyappify understand ok-spa's appended-beta test version tags.

Stable tags are ``vX.Y`` / ``vX.Y.Z``; test builds keep that stable version
number and append ``betaN`` (``v0.15beta1``, ``v0.15beta2`` ...).  pyappify
1.0.28 cannot compare such suffixes and orders every prerelease before its
base release, so the update card would show test builds as "other"/older.

This module rebinds pyappify's version comparison and ordering at startup.
Tags are ordered by numeric version, then by channel:

    v0.15 < v0.15beta1 < v0.15beta2 < v0.16

Standard legacy tags (for example ``v0.1.4-beta.1``) still sort before their
base release, so upgrades from the old scheme work as well.  Whether a tag is
listed for ordinary users is still decided by the unchanged
``is_release_version`` / GitHub prerelease flag: appended betas are always
prereleases.
"""
from __future__ import annotations

import re

from ok import Logger

logger = Logger.get_logger(__name__)

_PLAIN_RE = re.compile(r"[vV]?(\d+\.\d+(?:\.\d+){0,2})")
_APPENDED_BETA_RE = re.compile(r"[vV]?(\d+\.\d+(?:\.\d+){0,2})beta(\d+)")


def _base_key(numbers: str) -> tuple[int, int, int, int]:
    parts = [int(part) for part in numbers.split(".")]
    return tuple(parts + [0] * (4 - len(parts)))


def version_order_key(version):
    """Return a comparable key, or None when ``version`` is not a version tag."""
    if not isinstance(version, str):
        return None
    text = version.strip()
    match = _APPENDED_BETA_RE.fullmatch(text)
    if match:
        # Test builds released after the stable version they are based on.
        return _base_key(match.group(1)) + (1, int(match.group(2)))
    match = _PLAIN_RE.fullmatch(text)
    if match:
        return _base_key(match.group(1)) + (0, 0)
    try:
        from pyappify.versions import version_tag_key
        standard = version_tag_key(text)
    except Exception:
        standard = None
    if standard is None:
        return None
    # Keep pyappify's ordering for legacy suffixes: dev/alpha/beta/rc < release < post.
    parts = tuple(standard[:4])
    stage = int(standard[4]) - 5
    number = standard[5]
    return parts + (stage, number if isinstance(number, int) and number >= 0 else 0)


def is_greater_version(version1, version2) -> bool:
    """True only when both values parse and ``version1`` sorts after ``version2``."""
    first = version_order_key(version1)
    second = version_order_key(version2)
    if first is None or second is None:
        return False
    return first > second


def sort_version_tags(tag_names):
    """Return version tags newest first under ``version_order_key``."""
    keyed = [(version_order_key(name), name) for name in tag_names]
    keyed = [(key, name) for key, name in keyed if key is not None]
    keyed.sort(key=lambda item: item[1])
    keyed.sort(key=lambda item: item[0], reverse=True)
    return [name for _key, name in keyed]


_installed = False


def install_update_versions():
    """Patch pyappify's version helpers once; safe to call repeatedly."""
    global _installed
    if _installed:
        return
    try:
        import pyappify
        from pyappify import package_update, versions
    except Exception as e:
        logger.debug(f'pyappify is unavailable, version ordering not installed: {e}')
        return

    # ok-script's update card calls pyappify.is_greater_version; pyappify's own
    # package listing compares and sorts through its imported bindings.
    versions.is_greater_version = is_greater_version
    versions.sort_version_tags = sort_version_tags
    pyappify.is_greater_version = is_greater_version
    package_update.is_greater_version = is_greater_version
    package_update.sort_version_tags = sort_version_tags
    _installed = True
    logger.info('installed appended-beta version ordering for application updates')
