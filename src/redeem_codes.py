"""Redeem-code sources and result wording shared by the manual task.

The online list is only a convenience: the task always keeps a small built-in
list and accepts user-supplied codes, so a changed or unavailable community
page cannot make the task unusable.
"""
from __future__ import annotations

import re
from html.parser import HTMLParser
from urllib.request import Request, urlopen


# Public Global guide. No game data is sent with this request.
ONLINE_CODES_URL = "https://www.gamesradar.com/games/action-rpg/silver-palace-codes/"
BUILTIN_CODES = ("SP777", "SP888", "SP1214", "SILVERGIFT")

_CODE_RE = re.compile(r"[A-Z0-9]{4,32}")
_CUSTOM_SEPARATORS = re.compile(r"[\s,，、;；]+")
_ONLINE_CODE_SEPARATORS = re.compile(r"[\s,，、;；/|]+")
_MAX_RESPONSE_BYTES = 8 * 1024 * 1024  # The Global guide alone is over 2 MiB.


def normalize_code(raw):
    """Return an uppercase code, or an empty string when it is not code-like."""
    if not isinstance(raw, str):
        return ""
    code = raw.strip().upper()
    return code if _CODE_RE.fullmatch(code) else ""


def custom_code_tokens(raw):
    """Split the task's single-line custom field without losing bad tokens."""
    if raw is None:
        return []
    if not isinstance(raw, str):
        return [str(raw)]
    return [token for token in _CUSTOM_SEPARATORS.split(raw.strip()) if token]


def parse_custom_codes(raw):
    """Return normalized, unique custom codes; invalid tokens are ignored."""
    codes = []
    for token in custom_code_tokens(raw):
        code = normalize_code(token)
        if code and code not in codes:
            codes.append(code)
    return codes


def invalid_custom_tokens(raw):
    """Return tokens that cannot be entered as a code."""
    return [token for token in custom_code_tokens(raw) if not normalize_code(token)]


def merge_codes(*groups):
    """Merge code collections in priority order, removing duplicates."""
    merged = []
    for group in groups:
        for raw in group:
            code = normalize_code(raw)
            if code and code not in merged:
                merged.append(code)
    return merged


class _ArticleParagraphParser(HTMLParser):
    """Collect paragraph text from the first article, ignoring scripts/nav."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.paragraphs = []
        self._article_depth = 0
        self._article_done = False
        self._paragraph_parts = None

    def handle_starttag(self, tag, attrs):
        if self._article_done:
            return
        if tag == "article":
            self._article_depth += 1
        elif self._article_depth and tag == "p" and self._paragraph_parts is None:
            self._paragraph_parts = []
        elif self._paragraph_parts is not None and tag == "br":
            self._paragraph_parts.append(" ")

    def handle_data(self, data):
        if self._paragraph_parts is not None:
            self._paragraph_parts.append(data)

    def handle_endtag(self, tag):
        if self._article_done:
            return
        if tag == "p" and self._paragraph_parts is not None:
            self.paragraphs.append("".join(self._paragraph_parts))
            self._paragraph_parts = None
        elif tag == "article" and self._article_depth:
            self._article_depth -= 1
            if not self._article_depth:
                self._article_done = True
                self._paragraph_parts = None


def _codes_from_article_paragraphs(paragraphs):
    """Read code-only paragraphs following the article's ``兑换码：`` heading."""
    codes = []
    in_code_list = False
    for paragraph in paragraphs:
        compact = "".join(paragraph.split())
        if not compact:
            continue
        if not in_code_list:
            if compact in ("兑换码", "兑换码：", "兑换码:"):
                in_code_list = True
            continue
        tokens = [token for token in _ONLINE_CODE_SEPARATORS.split(compact) if token]
        normalized = [normalize_code(token) for token in tokens]
        if not tokens or not all(normalized):
            break
        for code in normalized:
            if code not in codes:
                codes.append(code)
    return codes


def parse_online_codes(page):
    """Read the explicit Global rewards list or a legacy 9game article."""
    from html import unescape
    flat = unescape(re.sub(r"<[^>]*>", "", re.sub(r"<li\b[^>]*>", "\n", page, flags=re.I)))
    start = re.search(r"following Silver Palace codes can be redeemed for rewards\s*:", flat, re.I)
    if start:
        section = re.split(r"expired|how to redeem|latest videos", flat[start.end():], flags=re.I)[0]
        codes = re.findall(r"(?m)^[ \t]*([A-Z0-9]{4,32})\s*[–—-]\s*\d", section[:3000])
        return merge_codes(codes[:25])
    parser = _ArticleParagraphParser()
    parser.feed(page)
    parser.close()
    return _codes_from_article_paragraphs(parser.paragraphs)


def fetch_online_codes(url=ONLINE_CODES_URL, timeout=6.0):
    """Fetch and parse the active code list; callers handle network failures."""
    request = Request(
        url,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/131.0 Safari/537.36 ok-spa/redeem-codes"
            ),
            "Accept": "text/html,application/xhtml+xml",
        },
    )
    with urlopen(request, timeout=timeout) as response:
        raw = response.read(_MAX_RESPONSE_BYTES + 1)
        if len(raw) > _MAX_RESPONSE_BYTES:
            raise ValueError("redeem-code page is larger than 8 MiB")
        charset = response.headers.get_content_charset() or "utf-8"
    return parse_online_codes(raw.decode(charset, errors="replace"))


_SUCCESS_HINTS = (
    "兑换成功",
    "成功兑换",
    "兑换完成",
    "领取成功",
    "奖励已发送",
    "已发送至邮箱",
    "已发送到邮箱",
)
_USED_HINTS = (
    "已使用",
    "已被使用",
    "已经使用",
    "已兑换",
    "已被兑换",
    "已经兑换",
    "已领取",
    "重复兑换",
    "不能重复",
)
_EXPIRED_HINTS = (
    "已过期",
    "过期",
    "已失效",
    "失效",
    "已结束",
    "已截止",
    "尚未开放",
    "未到开放",
)
_INVALID_HINTS = (
    "无效",
    "不正确",
    "不存在",
    "输入错误",
    "兑换码错误",
    "格式错误",
)
_BUSY_HINTS = ("繁忙", "稍后再试", "稍后重试", "请求过于频繁", "网络异常")
_FAILED_HINTS = ("兑换失败", "领取失败", "失败")


def classify_redemption_text(text):
    """Classify only recognizable in-game result wording.

    Unknown wording deliberately stays ``unknown`` instead of being reported
    as a successful redemption.
    """
    compact = "".join(str(text or "").split())
    if not compact:
        return "unknown"
    lower = compact.lower().rstrip(".!")
    for status, phrases in (
        ("already_used", ("alreadyredeemed", "alreadybeenredeemed", "alreadyused", "alreadybeenused", "alreadyclaimed")),
        ("expired", ("codeexpired", "codehasexpired", "codeisexpired")),
        ("invalid", ("invalidredemptioncode", "invalidcode", "codeisinvalid", "codedoesnotexist", "incorrectredemptioncode")),
        ("busy", ("toomanyrequests", "pleasetryagainlater", "redeemingtoofrequently")),
        ("failed", ("redemptionfailed", "failedtoredeem")),
        ("success", ("redemptionsuccessful", "redeemedsuccessfully", "successfullyredeemed", "redemptionsucceeded", "coderedeemed")),
    ):
        if any(phrase in lower for phrase in phrases):
            return status
    # A failure sentence can mention a used/expired code, so check specific
    # reasons before the generic failure and success phrases.
    for status, hints in (
        ("already_used", _USED_HINTS),
        ("expired", _EXPIRED_HINTS),
        ("invalid", _INVALID_HINTS),
        ("busy", _BUSY_HINTS),
        ("failed", _FAILED_HINTS),
        ("success", _SUCCESS_HINTS),
    ):
        if any(hint in compact for hint in hints):
            return status
    return "unknown"
