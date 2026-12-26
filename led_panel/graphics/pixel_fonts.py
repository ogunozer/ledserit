"""Built-in crisp bitmap pixel fonts, system TTF lookup, and sprite sheet loader.

Includes 5 built-in pixel-perfect fonts tailored for 64x16 (and 32x16) LED matrices,
with full uppercase/lowercase, digits, punctuation, and Turkish diacritics
(C/G/I/O/S/U variants).
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from PIL import Image, ImageDraw, ImageFont

# ---------------------------------------------------------------------------
# 3x5 Micro Pixel Font (fits HH:mm:ss + date easily on 64x16 and HH:mm on 32x16!)
# ---------------------------------------------------------------------------
FONT_3X5: Dict[str, List[str]] = {
    " ": ["...", "...", "...", "...", "..."],
    "0": ["111", "1.1", "1.1", "1.1", "111"],
    "1": [".1.", "11.", ".1.", ".1.", "111"],
    "2": ["111", "..1", "111", "1..", "111"],
    "3": ["111", "..1", "111", "..1", "111"],
    "4": ["1.1", "1.1", "111", "..1", "..1"],
    "5": ["111", "1..", "111", "..1", "111"],
    "6": ["111", "1..", "111", "1.1", "111"],
    "7": ["111", "..1", ".1.", ".1.", ".1."],
    "8": ["111", "1.1", "111", "1.1", "111"],
    "9": ["111", "1.1", "111", "..1", "111"],
    "A": [".1.", "1.1", "111", "1.1", "1.1"],
    "B": ["11.", "1.1", "11.", "1.1", "11."],
    "C": [".11", "1..", "1..", "1..", ".11"],
    "D": ["11.", "1.1", "1.1", "1.1", "11."],
    "E": ["111", "1..", "11.", "1..", "111"],
    "F": ["111", "1..", "11.", "1..", "1.."],
    "G": [".11", "1..", "1.1", "1.1", ".11"],
    "H": ["1.1", "1.1", "111", "1.1", "1.1"],
    "I": ["111", ".1.", ".1.", ".1.", "111"],
    "J": ["..1", "..1", "..1", "1.1", ".1."],
    "K": ["1.1", "1.1", "11.", "1.1", "1.1"],
    "L": ["1..", "1..", "1..", "1..", "111"],
    "M": ["1.1", "111", "111", "1.1", "1.1"],
    "N": ["111", "1.1", "1.1", "1.1", "1.1"],
    "O": [".1.", "1.1", "1.1", "1.1", ".1."],
    "P": ["11.", "1.1", "11.", "1..", "1.."],
    "Q": [".1.", "1.1", "1.1", ".11", "..1"],
    "R": ["11.", "1.1", "11.", "1.1", "1.1"],
    "S": [".11", "1..", ".1.", "..1", "11."],
    "T": ["111", ".1.", ".1.", ".1.", ".1."],
    "U": ["1.1", "1.1", "1.1", "1.1", "111"],
    "V": ["1.1", "1.1", "1.1", "1.1", ".1."],
    "W": ["1.1", "1.1", "111", "111", "1.1"],
    "X": ["1.1", "1.1", ".1.", "1.1", "1.1"],
    "Y": ["1.1", "1.1", ".1.", ".1.", ".1."],
    "Z": ["111", "..1", ".1.", "1..", "111"],
    ":": ["...", ".1.", "...", ".1.", "..."],
    ".": ["...", "...", "...", "...", ".1."],
    "-": ["...", "...", "111", "...", "..."],
    "/": ["..1", "..1", ".1.", "1..", "1.."],
    "+": ["...", ".1.", "111", ".1.", "..."],
    "!": [".1.", ".1.", ".1.", "...", ".1."],
    "?": ["11.", "..1", ".1.", "...", ".1."],
    "%": ["1.1", "..1", ".1.", "1..", "1.1"],
    ",": ["...", "...", "...", ".1.", "1.."],
    "'": [".1.", ".1.", "...", "...", "..."],
    "(": [".1.", "1..", "1..", "1..", ".1."],
    ")": [".1.", "..1", "..1", "..1", ".1."],
    "#": ["1.1", "111", "1.1", "111", "1.1"],
    "°": [".1.", "1.1", ".1.", "...", "..."],
    # Turkish uppercase accents mapped compactly
    "Ç": [".11", "1..", "1..", ".11", ".1."],
    "Ğ": ["111", "1..", "1.1", "1.1", "111"],
    "İ": [".1.", "...", ".1.", ".1.", ".1."],
    "Ö": ["1.1", "...", "111", "1.1", "111"],
    "Ş": [".11", "1..", ".1.", "11.", ".1."],
    "Ü": ["1.1", "...", "1.1", "1.1", "111"],
}

# ---------------------------------------------------------------------------
# 5x7 Classic LED Matrix Pixel Font (Crisp, iconic LED display look)
# ---------------------------------------------------------------------------
FONT_5X7: Dict[str, List[str]] = {
    " ": [".....", ".....", ".....", ".....", ".....", ".....", "....."],
    "0": [".111.", "1...1", "1..11", "1.1.1", "11..1", "1...1", ".111."],
    "1": ["..1..", ".11..", "..1..", "..1..", "..1..", "..1..", ".111."],
    "2": [".111.", "1...1", "....1", "..11.", ".1...", "1....", "11111"],
    "3": [".111.", "1...1", "....1", "..11.", "....1", "1...1", ".111."],
    "4": ["...1.", "..11.", ".1.1.", "1..1.", "11111", "...1.", "...1."],
    "5": ["11111", "1....", "1111.", "....1", "....1", "1...1", ".111."],
    "6": [".111.", "1....", "1111.", "1...1", "1...1", "1...1", ".111."],
    "7": ["11111", "....1", "...1.", "..1..", ".1...", ".1...", ".1..."],
    "8": [".111.", "1...1", "1...1", ".111.", "1...1", "1...1", ".111."],
    "9": [".111.", "1...1", "1...1", ".1111", "....1", "....1", ".111."],
    "A": [".111.", "1...1", "1...1", "11111", "1...1", "1...1", "1...1"],
    "B": ["1111.", "1...1", "1...1", "1111.", "1...1", "1...1", "1111."],
    "C": [".111.", "1...1", "1....", "1....", "1....", "1...1", ".111."],
    "D": ["1111.", "1...1", "1...1", "1...1", "1...1", "1...1", "1111."],
    "E": ["11111", "1....", "1....", "1111.", "1....", "1....", "11111"],
    "F": ["11111", "1....", "1....", "1111.", "1....", "1....", "1...."],
    "G": [".111.", "1...1", "1....", "1..11", "1...1", "1...1", ".111."],
    "H": ["1...1", "1...1", "1...1", "11111", "1...1", "1...1", "1...1"],
    "I": [".111.", "..1..", "..1..", "..1..", "..1..", "..1..", ".111."],
    "J": ["..111", "...1.", "...1.", "...1.", "1..1.", "1..1.", ".11.."],
    "K": ["1...1", "1..1.", "1.1..", "11...", "1.1..", "1..1.", "1...1"],
    "L": ["1....", "1....", "1....", "1....", "1....", "1....", "11111"],
    "M": ["1...1", "11.11", "1.1.1", "1.1.1", "1...1", "1...1", "1...1"],
    "N": ["1...1", "11..1", "1.1.1", "1..11", "1...1", "1...1", "1...1"],
    "O": [".111.", "1...1", "1...1", "1...1", "1...1", "1...1", ".111."],
    "P": ["1111.", "1...1", "1...1", "1111.", "1....", "1....", "1...."],
    "Q": [".111.", "1...1", "1...1", "1...1", "1.1.1", "1..1.", ".11.1"],
    "R": ["1111.", "1...1", "1...1", "1111.", "1.1..", "1..1.", "1...1"],
    "S": [".1111", "1....", "1....", ".111.", "....1", "....1", "1111."],
    "T": ["11111", "..1..", "..1..", "..1..", "..1..", "..1..", "..1.."],
    "U": ["1...1", "1...1", "1...1", "1...1", "1...1", "1...1", ".111."],
    "V": ["1...1", "1...1", "1...1", "1...1", ".1.1.", ".1.1.", "..1.."],
    "W": ["1...1", "1...1", "1...1", "1.1.1", "1.1.1", "11.11", "1...1"],
    "X": ["1...1", "1...1", ".1.1.", "..1..", ".1.1.", "1...1", "1...1"],
    "Y": ["1...1", "1...1", ".1.1.", "..1..", "..1..", "..1..", "..1.."],
    "Z": ["11111", "....1", "...1.", "..1..", ".1...", "1....", "11111"],
    "a": [".....", ".....", ".111.", "....1", ".1111", "1...1", ".1111"],
    "b": ["1....", "1....", "1111.", "1...1", "1...1", "1...1", "1111."],
    "c": [".....", ".....", ".111.", "1...1", "1....", "1...1", ".111."],
    "d": ["....1", "....1", ".1111", "1...1", "1...1", "1...1", ".1111"],
    "e": [".....", ".....", ".111.", "1...1", "11111", "1....", ".111."],
    "f": ["..11.", ".1...", "1111.", ".1...", ".1...", ".1...", ".1..."],
    "g": [".....", ".1111", "1...1", "1...1", ".1111", "....1", ".111."],
    "h": ["1....", "1....", "1111.", "1...1", "1...1", "1...1", "1...1"],
    "i": ["..1..", ".....", ".11..", "..1..", "..1..", "..1..", ".111."],
    "j": ["...1.", ".....", "..11.", "...1.", "...1.", "1..1.", ".11.."],
    "k": ["1....", "1....", "1..1.", "1.1..", "11...", "1.1..", "1..1."],
    "l": [".11..", "..1..", "..1..", "..1..", "..1..", "..1..", ".111."],
    "m": [".....", ".....", "11.1.", "1.1.1", "1.1.1", "1...1", "1...1"],
    "n": [".....", ".....", "1111.", "1...1", "1...1", "1...1", "1...1"],
    "o": [".....", ".....", ".111.", "1...1", "1...1", "1...1", ".111."],
    "p": [".....", "1111.", "1...1", "1...1", "1111.", "1....", "1...."],
    "q": [".....", ".1111", "1...1", "1...1", ".1111", "....1", "....1"],
    "r": [".....", ".....", "1.11.", "11..1", "1....", "1....", "1...."],
    "s": [".....", ".....", ".1111", "1....", ".111.", "....1", "1111."],
    "t": [".1...", ".1...", "1111.", ".1...", ".1...", ".1..1", "..11."],
    "u": [".....", ".....", "1...1", "1...1", "1...1", "1...1", ".1111"],
    "v": [".....", ".....", "1...1", "1...1", ".1.1.", ".1.1.", "..1.."],
    "w": [".....", ".....", "1...1", "1...1", "1.1.1", "11.11", "1...1"],
    "x": [".....", ".....", "1...1", ".1.1.", "..1..", ".1.1.", "1...1"],
    "y": [".....", "1...1", "1...1", "1...1", ".1111", "....1", ".111."],
    "z": [".....", ".....", "11111", "...1.", "..1..", ".1...", "11111"],
    ":": ["..", "..", "11", "..", "..", "11", ".."],
    ".": ["..", "..", "..", "..", "..", "11", "11"],
    ",": ["...", "...", "...", "...", "..1", "..1", ".1."],
    "-": [".....", ".....", ".....", "11111", ".....", ".....", "....."],
    "_": [".....", ".....", ".....", ".....", ".....", ".....", "11111"],
    "/": ["....1", "...1.", "...1.", "..1..", ".1...", ".1...", "1...."],
    "+": [".....", "..1..", "..1..", "11111", "..1..", "..1..", "....."],
    "!": ["..1..", "..1..", "..1..", "..1..", "..1..", ".....", "..1.."],
    "?": [".111.", "1...1", "....1", "..11.", "..1..", ".....", "..1.."],
    "%": ["11..1", "11.1.", "..1..", ".1...", "1..11", "1..11", "....."],
    "#": [".1.1.", ".1.1.", "11111", ".1.1.", "11111", ".1.1.", ".1.1."],
    "&": [".11..", "1..1.", ".11..", "1..11", "1..1.", "1..1.", ".11.1"],
    "@": [".111.", "1...1", "1.111", "1.1.1", "1.111", "1....", ".111."],
    "(": ["..1..", ".1...", "1....", "1....", "1....", ".1...", "..1.."],
    ")": ["..1..", "...1.", "....1", "....1", "....1", "...1.", "..1.."],
    "'": ["..1..", "..1..", ".....", ".....", ".....", ".....", "....."],
    '"': [".1.1.", ".1.1.", ".....", ".....", ".....", ".....", "....."],
    "°": [".11..", "1..1.", ".11..", ".....", ".....", ".....", "....."],
    "♥": [".....", ".1.1.", "11111", "11111", ".111.", "..1..", "....."],
    # Turkish characters
    "Ç": [".111.", "1...1", "1....", "1....", "1...1", ".111.", "..1.."],
    "ç": [".....", ".111.", "1....", "1....", "1...1", ".111.", "..1.."],
    "Ğ": [".111.", ".....", ".111.", "1....", "1..11", "1...1", ".111."],
    "ğ": [".111.", ".....", ".1111", "1...1", ".1111", "....1", ".111."],
    "İ": ["..1..", ".....", ".111.", "..1..", "..1..", "..1..", ".111."],
    "ı": [".....", ".....", ".11..", "..1..", "..1..", "..1..", ".111."],
    "Ö": [".1.1.", ".....", ".111.", "1...1", "1...1", "1...1", ".111."],
    "ö": [".....", ".1.1.", ".....", ".111.", "1...1", "1...1", ".111."],
    "Ş": [".1111", "1....", ".111.", "....1", "1111.", "..1..", "....."],
    "ş": [".....", ".1111", "1....", ".111.", "....1", "1111.", "..1.."],
    "Ü": [".1.1.", ".....", "1...1", "1...1", "1...1", "1...1", ".111."],
    "ü": [".....", ".1.1.", ".....", "1...1", "1...1", "1...1", ".1111"],
}


def _scale_glyph(rows: List[str], sx: int, sy: int) -> List[str]:
    out: List[str] = []
    for row in rows:
        stretched = "".join(ch * sx for ch in row)
        for _ in range(sy):
            out.append(stretched)
    return out


def _thicken_glyph(rows: List[str]) -> List[str]:
    """Create a bold variant by widening horizontal strokes by 1 px."""
    out: List[str] = []
    for row in rows:
        chars = list(row + ".")
        bold = ["."] * len(chars)
        for i, c in enumerate(row):
            if c == "1":
                bold[i] = "1"
                bold[i + 1] = "1"
        out.append("".join(bold))
    return out


def _tall_glyph(rows: List[str]) -> List[str]:
    """Create a 11-12px tall display font from 5x7 by vertically stretching middle rows."""
    if len(rows) != 7:
        return rows
    # Duplicate rows 1, 2, 4, 5 -> 11px tall, super crisp for 16px height!
    order = [0, 1, 1, 2, 2, 3, 4, 4, 5, 5, 6]
    return [rows[i] for i in order]


def _compact_4x6(rows: List[str]) -> List[str]:
    """Derive a clean 4x6 compact font from 3x5 (or dedicated digits)."""
    # Expand vertically by 1 row and keep crisp proportions
    if len(rows) != 5:
        return rows
    order = [0, 1, 2, 2, 3, 4]
    return [rows[i] for i in order]


# Dedicated ultra-crisp 4x6 digits for compact clocks
DIGITS_4X6: Dict[str, List[str]] = {
    "0": [".11.", "1..1", "1..1", "1..1", "1..1", ".11."],
    "1": ["..1.", ".11.", "..1.", "..1.", "..1.", ".111"],
    "2": [".11.", "1..1", "...1", "..1.", ".1..", "1111"],
    "3": ["111.", "...1", ".11.", "...1", "...1", "111."],
    "4": ["1..1", "1..1", "1111", "...1", "...1", "...1"],
    "5": ["1111", "1...", "111.", "...1", "...1", "111."],
    "6": [".111", "1...", "111.", "1..1", "1..1", ".11."],
    "7": ["1111", "...1", "..1.", "..1.", ".1..", ".1.."],
    "8": [".11.", "1..1", ".11.", "1..1", "1..1", ".11."],
    "9": [".11.", "1..1", ".111", "...1", "...1", "111."],
    ":": ["..", "1.", "..", "..", "1.", ".."],
    ".": ["..", "..", "..", "..", "..", "1."],
    "-": ["...", "...", "111", "...", "...", "..."],
    "/": ["..1", "..1", ".1.", ".1.", "1..", "1.."],
    " ": ["..", "..", "..", "..", "..", ".."],
}


class PixelFontSpec:
    def __init__(self, name: str, height: int, glyphs: Dict[str, List[str]], uppercase_only: bool = False) -> None:
        self.name = name
        self.height = height
        self.glyphs = glyphs
        self.uppercase_only = uppercase_only

    def get_glyph(self, ch: str) -> List[str]:
        if ch in self.glyphs:
            return self.glyphs[ch]
        if self.uppercase_only:
            up = ch.upper()
            if up in self.glyphs:
                return self.glyphs[up]
        # Fallback for Turkish lowercase/uppercase
        tr_map = {"ı": "I", "i": "İ", "ğ": "Ğ", "ü": "Ü", "ş": "Ş", "ö": "Ö", "ç": "Ç"}
        alt = tr_map.get(ch, ch.upper())
        if alt in self.glyphs:
            return self.glyphs[alt]
        return self.glyphs.get("?", self.glyphs[" "])


def _build_builtin_fonts() -> Dict[str, PixelFontSpec]:
    f3x5 = PixelFontSpec("3x5 Micro", 5, FONT_3X5, uppercase_only=True)

    glyphs_4x6 = {k: _compact_4x6(v) for k, v in FONT_3X5.items()}
    glyphs_4x6.update(DIGITS_4X6)
    f4x6 = PixelFontSpec("4x6 Compact", 6, glyphs_4x6, uppercase_only=True)

    f5x7 = PixelFontSpec("5x7 Classic", 7, FONT_5X7, uppercase_only=False)

    glyphs_bold = {k: _thicken_glyph(v) for k, v in FONT_5X7.items()}
    f6x7_bold = PixelFontSpec("6x7 Bold", 7, glyphs_bold, uppercase_only=False)

    glyphs_tall = {k: _tall_glyph(v) for k, v in FONT_5X7.items()}
    f5x11_tall = PixelFontSpec("5x11 Tall", 11, glyphs_tall, uppercase_only=False)

    glyphs_big = {k: _scale_glyph(v, 2, 2) for k, v in FONT_5X7.items()}
    f10x14_big = PixelFontSpec("10x14 Big LED", 14, glyphs_big, uppercase_only=False)

    return {
        f3x5.name: f3x5,
        f4x6.name: f4x6,
        f5x7.name: f5x7,
        f6x7_bold.name: f6x7_bold,
        f5x11_tall.name: f5x11_tall,
        f10x14_big.name: f10x14_big,
    }


BUILTIN_PIXEL_FONTS: Dict[str, PixelFontSpec] = _build_builtin_fonts()


def list_pixel_font_names() -> List[str]:
    return list(BUILTIN_PIXEL_FONTS.keys())


def render_pixel_glyph_mask(font_name: str, ch: str, scale: int = 1) -> Image.Image:
    """Render a single character as an 'L' (0/255) mask image."""
    spec = BUILTIN_PIXEL_FONTS.get(font_name) or BUILTIN_PIXEL_FONTS["5x7 Classic"]
    rows = spec.get_glyph(ch)
    h = len(rows)
    w = max((len(r) for r in rows), default=1)
    scale = max(1, int(scale))
    img = Image.new("L", (w * scale, h * scale), 0)
    px = img.load()
    for y, row in enumerate(rows):
        for x, bit in enumerate(row):
            if bit == "1":
                for dy in range(scale):
                    for dx in range(scale):
                        px[x * scale + dx, y * scale + dy] = 255
    return img


# ---------------------------------------------------------------------------
# System TrueType Font discovery (offline, Windows Fonts folder)
# ---------------------------------------------------------------------------
@lru_cache(maxsize=1)
def discover_system_fonts() -> Dict[str, str]:
    """Return {display_name: ttf_path} for crisp Windows system fonts."""
    fonts: Dict[str, str] = {}
    search_dirs = []
    windir = os.environ.get("WINDIR", r"C:\Windows")
    search_dirs.append(Path(windir) / "Fonts")
    local_app = os.environ.get("LOCALAPPDATA", "")
    if local_app:
        search_dirs.append(Path(local_app) / "Microsoft" / "Windows" / "Fonts")

    preferred = [
        ("Consolas", "consola.ttf"),
        ("Consolas Bold", "consolab.ttf"),
        ("Arial", "arial.ttf"),
        ("Arial Bold", "arialbd.ttf"),
        ("Segoe UI", "segoeui.ttf"),
        ("Segoe UI Bold", "segoeuib.ttf"),
        ("Tahoma", "tahoma.ttf"),
        ("Tahoma Bold", "tahomabd.ttf"),
        ("Verdana", "verdana.ttf"),
        ("Verdana Bold", "verdanab.ttf"),
        ("Courier New Bold", "courbd.ttf"),
        ("Impact", "impact.ttf"),
        ("Lucida Console", "lucon.ttf"),
    ]
    for label, fname in preferred:
        for d in search_dirs:
            p = d / fname
            if p.is_file():
                fonts[label] = str(p)
                break

    # Also include extra .ttf files found in Windows Fonts (up to 60 total)
    for d in search_dirs:
        if not d.is_dir():
            continue
        for p in sorted(d.glob("*.ttf")):
            if len(fonts) >= 60:
                break
            stem = p.stem.replace("_", " ").replace("-", " ").title()
            if stem not in fonts and str(p) not in fonts.values():
                fonts[stem] = str(p)

    return fonts


def render_ttf_glyph_mask(
    ttf_path: str,
    ch: str,
    font_size: int = 12,
    threshold: int = 110,
) -> Image.Image:
    """Render a single character using a TrueType font into a crisp 1-bit-like 'L' mask."""
    font_size = max(6, min(32, int(font_size)))
    try:
        font = ImageFont.truetype(ttf_path, size=font_size)
    except Exception:
        font = ImageFont.load_default()

    if ch == " ":
        sp_w = max(2, font_size // 3)
        return Image.new("L", (sp_w, font_size), 0)

    canvas_w = max(16, font_size * 2)
    canvas_h = max(16, font_size * 2)
    tmp = Image.new("L", (canvas_w, canvas_h), 0)
    draw = ImageDraw.Draw(tmp)
    draw.text((2, 2), ch, fill=255, font=font)

    # Threshold anti-aliasing so LEDs stay razor sharp
    tmp = tmp.point(lambda p: 255 if p >= threshold else 0)
    bbox = tmp.getbbox()
    if bbox is None:
        return Image.new("L", (max(2, font_size // 3), font_size), 0)
    # Keep consistent vertical baseline using ascent reference
    ref = Image.new("L", (canvas_w, canvas_h), 0)
    ImageDraw.Draw(ref).text((2, 2), "H", fill=255, font=font)
    ref_box = ref.point(lambda p: 255 if p >= threshold else 0).getbbox()
    top = min(bbox[1], ref_box[1]) if ref_box else bbox[1]
    bottom = max(bbox[3], ref_box[3]) if ref_box else bbox[3]
    return tmp.crop((bbox[0], top, bbox[2], bottom))
