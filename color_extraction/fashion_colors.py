"""
StyleScout — XKCD Color NLP Extractor & CV Color Namer
=======================================================
Uses matplotlib's XKCD_COLORS dataset (954 colloquial color names)
for both NLP extraction from product text AND nearest-neighbor naming
of K-means extracted pixels.

XKCD colors cover Pakistani e-commerce naming conventions very well —
names like "dusty rose", "rust", "navy blue", "bottle green", "mustard"
are all in the dataset and match how brands write product titles.
"""

import re

# ---------------------------------------------------------------------------
# Load XKCD colors from matplotlib
# ---------------------------------------------------------------------------
try:
    from matplotlib.colors import XKCD_COLORS as _XKCD_RAW
    # Raw keys are "xkcd:color name" → strip the prefix, uppercase hex
    XKCD_COLOR_HEX: dict[str, str] = {
        k.replace("xkcd:", "").strip(): v.upper()
        for k, v in _XKCD_RAW.items()
    }
except ImportError:
    raise ImportError(
        "matplotlib is required for XKCD color support.\n"
        "Install it: pip install matplotlib"
    )


# ---------------------------------------------------------------------------
# Utility: RGB ↔ HEX ↔ LAB conversions (no extra dependencies)
# ---------------------------------------------------------------------------
def _hex_to_rgb(hex_code: str) -> tuple[int, int, int]:
    h = hex_code.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _rgb_to_hex(r: int, g: int, b: int) -> str:
    return f"#{int(r):02X}{int(g):02X}{int(b):02X}"


def _rgb_to_lab(r: float, g: float, b: float) -> tuple[float, float, float]:
    """sRGB (0-255) → CIE-LAB (perceptually uniform color space)."""
    r, g, b = r / 255.0, g / 255.0, b / 255.0

    def linearize(c: float) -> float:
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = linearize(r), linearize(g), linearize(b)
    X = r * 0.4124 + g * 0.3576 + b * 0.1805
    Y = r * 0.2126 + g * 0.7152 + b * 0.0722
    Z = r * 0.0193 + g * 0.1192 + b * 0.9505
    X, Y, Z = X / 0.95047, Y / 1.00000, Z / 1.08883

    def f(t: float) -> float:
        return t ** (1 / 3) if t > 0.008856 else 7.787 * t + 16 / 116

    return 116 * f(Y) - 16, 500 * (f(X) - f(Y)), 200 * (f(Y) - f(Z))


# ---------------------------------------------------------------------------
# Pre-compute LAB values for all 954 XKCD colors (done once at import, cheap)
# This avoids recomputing on every nearest-neighbor call.
# ---------------------------------------------------------------------------
_XKCD_LAB_INDEX: list[tuple[str, str, tuple]] = [
    (name, hex_code, _rgb_to_lab(*_hex_to_rgb(hex_code)))
    for name, hex_code in XKCD_COLOR_HEX.items()
]

# For NLP: sort by phrase length descending so "navy blue" matches before "blue"
_SORTED_NLP: list[tuple[str, str]] = sorted(
    XKCD_COLOR_HEX.items(),
    key=lambda x: len(x[0]),
    reverse=True,
)

# Words that indicate a patterned/multi-color item — NLP should not extract
# a single color from these, and we let CV try instead
_PATTERN_KEYWORDS: set[str] = {
    "printed", "floral", "striped", "checkered", "plaid", "abstract",
    "multicolor", "multicolour", "multi color", "multi colour",
    "patterned", "geometric", "embroidered", "embellished",
    "blocked", "colour block", "color block",
}


# ---------------------------------------------------------------------------
# NLP: extract a color name from product text
# ---------------------------------------------------------------------------
def extract_color_from_text(text: str) -> dict | None:
    """
    Scan product title / description / tags for a known XKCD color name.

    Returns:
        {"color_name": "Navy Blue", "hex": "#001146", "method": "nlp"}
            if a color name is found in the text.
        None
            if no color found (caller should fall back to computer vision).

    Matching rules:
    - Whole-word matching only (so "red" won't match inside "bored")
    - Longest match wins ("navy blue" beats "blue")
    - Pattern/multi-color keywords cause an early None return so CV runs
    """
    if not text:
        return None

    # Normalize: lowercase, remove punctuation that would break phrase matching
    normalized = re.sub(r'["\'()\[\]{}/\\|<>*]', " ", str(text).lower())
    normalized = re.sub(r"\s+", " ", normalized).strip()

    # If the title signals a patterned item, skip NLP — let CV handle it
    for kw in _PATTERN_KEYWORDS:
        if re.search(r"\b" + re.escape(kw) + r"\b", normalized):
            return None

    # Scan for XKCD color names (longest match first)
    for phrase, hex_code in _SORTED_NLP:
        if re.search(r"\b" + re.escape(phrase) + r"\b", normalized):
            return {
                "color_name": phrase.title(),
                "hex":        hex_code,
                "method":     "nlp",
            }

    return None


# ---------------------------------------------------------------------------
# CV naming: find the closest XKCD name to an extracted RGB value
# ---------------------------------------------------------------------------
def nearest_xkcd_color(r: int, g: int, b: int) -> tuple[str, str]:
    """
    Find the perceptually closest XKCD color to a given RGB value.

    Uses Euclidean distance in CIE-LAB space (perceptually uniform),
    so a dark teal pixel correctly gets "dark teal" not "blue".

    Returns:
        (name_titlecase, hex_string)  e.g. ("Dusty Rose", "#C0737A")
    """
    target_lab = _rgb_to_lab(r, g, b)
    best_name = best_hex = ""
    best_dist = float("inf")

    for name, hex_code, ref_lab in _XKCD_LAB_INDEX:
        dist = (
            (target_lab[0] - ref_lab[0]) ** 2 +
            (target_lab[1] - ref_lab[1]) ** 2 +
            (target_lab[2] - ref_lab[2]) ** 2
        ) ** 0.5
        if dist < best_dist:
            best_dist = dist
            best_name = name
            best_hex = hex_code

    return best_name.title(), best_hex
