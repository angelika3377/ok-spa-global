"""Small shared helpers for inline bilingual UI copy.

The ok-script views translate task/config strings through Qt's catalog.  Custom
widgets sometimes need a short inline choice between Simplified Chinese and
English before a catalog entry exists; keep that decision in one place.
"""
from __future__ import annotations


def uses_simplified_chinese(locale) -> bool:
    """Return whether a QLocale selects Simplified Chinese UI text."""
    from PySide6.QtCore import QLocale

    if not isinstance(locale, QLocale):
        return False
    return locale.language() == QLocale.Language.Chinese and locale.script() in (
        QLocale.Script.SimplifiedHanScript,
        QLocale.Script.AnyScript,
    )


def uses_simplified_chinese_ui() -> bool:
    """Whether the configured interface language is Simplified Chinese."""
    from ok.ui.qt.common.config import cfg

    return uses_simplified_chinese(cfg.language.value)


def tr(zh: str, en: str) -> str:
    """Pick Simplified Chinese or English for a short inline UI string."""
    return zh if uses_simplified_chinese_ui() else en
