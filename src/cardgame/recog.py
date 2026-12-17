"""Recognise the hand from one game frame (1920x1080 client, OpenCV BGR).

Frame in, result out: this module never captures screens, touches the mouse or
keyboard, imports GUI libraries, or writes to disk.  It is a port of the
upstream ``recog.py`` hand recogniser; upstream fed it RGB frames loaded with
PIL, while here the input is the BGR ``numpy`` frame an ok-script task already
has.  The OpenCV colour conversions use the BGR constants accordingly.

Ranks: ``TM_CCOEFF_NORMED`` template matching against the thresholded glyph
templates in ``assets/cardgame/templates`` (relative to the repository root).
Suits: colour of the centre icon: gold=M moon, red=R rose, blue=S snow,
green=F feather.  Card ids are ``<rank><suit>`` (e.g. ``AM``, ``TS``).
"""
import os

import cv2
import numpy as np

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(os.path.dirname(_HERE))
TPL = os.path.join(_ROOT, "assets", "cardgame", "templates")
CW = 110  # card width in px
GLYPH, GLYPH_FRAME = (40, 36), (1080, 1920)  # rank glyph h, w; frame h, w (BGR, 3 channels)
RANKS = "A23456789TJQK"  # templates() fails unless every rank has a usable template

# Card count seen when no card was raised.  Raised cards can fool the width
# rule, so the next read retries with this count.  Kept as a one-element list
# for compatibility with the upstream module-level cache.
LAST_N = [None]


def load(path):
    """Read an image from a caller-supplied path as an OpenCV BGR frame.

    np.fromfile + cv2.imdecode keeps non-ASCII Windows paths working (cv2.imread
    returns None for them).  Frames captured live by an ok-script task should be
    passed straight to :func:`read_hand`; this helper is only for saved images.
    """
    buf = np.fromfile(path, np.uint8)
    return cv2.imdecode(buf, cv2.IMREAD_COLOR) if buf.size else None


def cards(a, n_fix=None, band=None):
    """Return a list of ``(left, top)`` for each hand card, left to right."""
    return _layout(_hand_band(a) if band is None else band, n_fix)


def _hand_band(a):
    """Return the full-width greyscale rows used by the hand detector.

    Keeping all rows from y=650 down lets ``card_top`` verify card bodies that
    extend below the initial search band.  The minimum of the three BGR
    channels is the same brightness measure as ``a.min(2)`` in the old port.
    """
    rgb = a[650:]
    return np.minimum(np.minimum(rgb[..., 0], rgb[..., 1]), rgb[..., 2])


def _layout(g, n_fix=None):
    """Lay out cards on the supplied greyscale image, optionally forcing a count."""
    band = g[:350, 300:1700] > 215
    col = band.sum(0)
    xs = np.where(col > 60)[0]
    if len(xs) == 0:
        return []
    x0, x1 = xs.min() + 300, xs.max() + 300
    span = x1 - x0 + 1
    n = round(span / CW)
    pitch = CW
    if span - n * CW > 10:  # 9+ cards overlap: same width, last card full, others closer together
        n += 1
    if n_fix:
        n = n_fix
    if n > 1 and (span - n * CW < -10 or span - n * CW > 10):
        pitch = (span - CW) / (n - 1)  # n == 1 has no pitch
    out = []
    for i in range(n):
        left = int(round(x0 + i * pitch))
        out.append((int(left), card_top(g, left)))
    return out


def card_top(g, l):
    """Top edge = start of a mostly-bright stretch >=60px in the card's top margin columns."""
    # g starts at frame row 650.  Use the inside of the glyph corner rather
    # than its outer edge: raised cards shift that edge during a deal.
    cols = (g[:350, l + 52:l + 83] > 215).mean(1) > 0.8  # rows where top band is white
    run = 0
    for y, v in enumerate(cols):
        run = run + 1 if v else 0
        if run >= 4:  # top margin row band found; verify card body below is mostly bright
            y0 = y - 3
            if (g[y0:y0 + 150, l + 8:l + 100] > 200).mean() > 0.5:
                return 650 + y0
            run = 0
    return 808


def glyph(a, l, t):
    """Return the 40x36 thresholded rank glyph image, or a wrong-shaped array if cut off."""
    c = a[t + 6:t + 46, l + 6:l + 42]
    if c.shape[:2] != GLYPH:
        # cut off (cvtColor asserts on empty): callers check the shape
        return np.zeros(c.shape[:2], np.uint8)
    g = cv2.cvtColor(c, cv2.COLOR_BGR2GRAY)
    return (g < 110).astype(np.uint8) * 255


def suit(a, l, t):
    """Return ``(suit_letter, confidence)`` from the coloured centre icon (``'?'`` if absent)."""
    reg = a[t + 50:t + 135, l + 12:l + 98]
    hsv = cv2.cvtColor(reg, cv2.COLOR_BGR2HSV)
    m = (hsv[..., 1] > 90) & (hsv[..., 2] > 60)
    if m.sum() < 40:
        return "?", 0
    h = hsv[..., 0][m].astype(int)  # 0..179
    votes = dict(R=((h < 8) | (h > 165)).sum(), M=((h >= 12) & (h <= 32)).sum(),
                 F=((h >= 40) & (h <= 90)).sum(), S=((h >= 95) & (h <= 130)).sum())
    k = max(votes, key=votes.get)
    return k, round(votes[k] / max(1, m.sum()), 2)


def templates():
    """Load and validate the shipped rank glyph templates, keyed by rank in RANKS."""
    out = {}
    names = os.listdir(TPL) if os.path.isdir(TPL) else []
    for f in names:
        if f.endswith(".png"):
            # cv2.imread returns None for non-ASCII paths on Windows (e.g. a folder
            # named 桌面), which later fails matchTemplate with (-215) !_templ.empty();
            # decode from bytes instead.
            buf = np.fromfile(os.path.join(TPL, f), np.uint8)
            t = cv2.imdecode(buf, cv2.IMREAD_GRAYSCALE) if buf.size else None  # imdecode raises on 0 bytes
            # A one-colour template has no features and TM_CCOEFF_NORMED scores it 1.0 against anything.
            if t is not None and t.shape == GLYPH and t.min() < t.max():
                out.setdefault(f.split("_")[0], []).append(t)
    # A missing rank is never reported as '?': its cards match the nearest other rank with high confidence.
    missing = [r for r in RANKS if r not in out]
    if missing:
        raise SystemExit(f'模板缺失：缺少点数 {" ".join(missing)} 的可用模板（{TPL}），请重新下载安装')
    return out


_RANK_RETRY_BELOW = 0.68
_RANK_SCALES = (0.95, 1.0, 1.05)


def _rank_dog(gray):
    """Local structural signal for a dim glyph (kept import-free for hygiene)."""
    base = cv2.GaussianBlur(gray.astype(np.float32), (0, 0), 1.0)
    return base - cv2.GaussianBlur(base, (0, 0), 4.0)


def _rank_robust_score(g, dog_g, template):
    """Raw correlation constrained by the same glyph's edge response."""
    best = -1.0
    for scale in _RANK_SCALES:
        if scale == 1.0:
            raw_t = template
        else:
            raw_t = cv2.resize(template, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        if raw_t.shape[0] > g.shape[0] or raw_t.shape[1] > g.shape[1]:
            continue
        raw = cv2.matchTemplate(g, raw_t, cv2.TM_CCOEFF_NORMED)
        dog_t = _rank_dog(raw_t)
        dog = cv2.matchTemplate(dog_g, dog_t, cv2.TM_CCOEFF_NORMED)
        if raw.shape != dog.shape:
            continue
        combined = np.minimum(np.nan_to_num(raw, nan=0.0), np.nan_to_num(dog, nan=-1.0, neginf=-1.0))
        best = max(best, float(combined.max()))
    return max(0.0, best)


def rank(gl, tpls):
    """Return ``(rank, confidence)``.  Confidence is lifted to 0.85 when the winner is clearly ahead."""
    g = cv2.copyMakeBorder(gl, 4, 4, 4, 4, cv2.BORDER_CONSTANT)
    sc = {r: max(float(cv2.matchTemplate(g, t, cv2.TM_CCOEFF_NORMED).max()) for t in lst) for r, lst in tpls.items()}
    if sc and max(sc.values()) < _RANK_RETRY_BELOW:
        # Ordinary matching handles normal frames; dim or slightly rescaled
        # glyphs retry with a grayscale high-pass constraint at nearby scales.
        dog_g = _rank_dog(g)
        sc = {r: max(_rank_robust_score(g, dog_g, t) for t in lst) for r, lst in tpls.items()}
    if not sc:
        return "?", 0.0
    top = sorted(sc.items(), key=lambda kv: -kv[1])
    best, score = top[0]
    second = top[1][1] if len(top) > 1 else 0
    if score >= 0.65 and score - second >= 0.15:
        score = max(score, 0.85)
    return best, round(score, 2)


def read_hand(a):
    """Recognise one BGR frame of shape ``(1080, 1920, 3)``.

    Returns a left-to-right list of dicts with keys ``card``, ``rank_conf``,
    ``suit_conf``, ``x``, ``y`` and ``selected``.  ``[]`` means the frame could
    not be read (wrong size, no cards, or a card glyph cut off by the frame):
    the caller should grab a new frame.  Missing/invalid rank templates raise
    ``SystemExit`` via :func:`templates`.
    """
    tpls = templates()
    res = []
    if not isinstance(a, np.ndarray) or a.shape != GLYPH_FRAME + (3,):
        return []
    band = _hand_band(a)
    cs = cards(a, band=band)
    ranks = {}

    def at(l, t):
        if (l, t) not in ranks:
            g = glyph(a, l, t)
            ranks[l, t] = rank(g, tpls) if g.shape == GLYPH else ("?", 0)
        return ranks[l, t]

    # Nine and ten cards occupy the same tray.  During a deal the width rule
    # may see only the leading nine outlines; compare the rank glyphs at both
    # spacings before deciding which cards are raised or dropping the hand.
    if len(cs) == 9:
        ten = _layout(band, 10)

        def quality(layout):
            return sum(at(*pos)[1] for pos in layout) / len(layout)

        if quality(ten) > quality(cs):
            cs = ten
    base = max(t for l, t in cs) if cs else 0
    raised = any(base - t > 15 for l, t in cs)
    if not raised:
        LAST_N[0] = len(cs)
    elif LAST_N[0] and LAST_N[0] != len(cs):
        cs = _layout(band, LAST_N[0])
        base = max(t for l, t in cs) if cs else 0
    for l, t in cs:
        r, rs = at(l, t)
        if r == "?":
            return []  # drop the whole hand, never a guessed or partial one
        s, ss = suit(a, l, t)
        res.append(dict(card=r + s, rank_conf=rs, suit_conf=ss, x=l + CW // 2, y=t + 90,
                        selected=bool(base - t > 15)))
    return res
