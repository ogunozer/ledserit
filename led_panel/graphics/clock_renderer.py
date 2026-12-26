"""Customisable LED Clock Designer renderer.

Supports:
- Formats: HH:mm, HH:mm:ss, HH:mm + Date stacked (fits 64x16 cleanly!), Date only,
  Day + HH:mm, 12-hour format
- Custom separators (:, ., -, /, space)
- Blinking separator toggle
- Independent per-character RGB colors (every digit/separator can have its own color!)
- Custom pixel fonts & X/Y positioning
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from PIL import Image

from .pixel_fonts import BUILTIN_PIXEL_FONTS, render_pixel_glyph_mask
from .text_renderer import hex_to_rgb

TR_WEEKDAYS = ["PZT", "SAL", "CAR", "PER", "CUM", "CMT", "PAZ"]

CLOCK_LAYOUTS = [
    ("hm", "Saat (HH:mm)"),
    ("hms", "Saat + Saniye (HH:mm:ss)"),
    ("hm_date_stack", "Kompakt Saat + Tarih (Alt Alta)"),
    ("hm_day_stack", "Kompakt Gun + Saat (Alt Alta)"),
    ("date_dmy", "Tarih (GG.AA.YY)"),
    ("date_dm", "Kisa Tarih (GG.AA)"),
    ("hm_12", "12 Saat (hh:mm)"),
]


@dataclass
class ClockDesignConfig:
    mode: str = "software"              # "software" | "builtin"
    layout: str = "hms"                 # see CLOCK_LAYOUTS
    separator: str = ":"
    date_separator: str = "."
    blink_colon: bool = True
    font_name: str = "5x7 Classic"
    pixel_scale: int = 1
    letter_spacing: int = 1
    offset_x: int = 0
    offset_y: int = 0
    bg_color: str = "#000000"
    use_per_char_colors: bool = True
    default_color: str = "#00D4FF"
    char_colors: List[str] = field(
        default_factory=lambda: [
            "#00D4FF", "#00D4FF", "#FFFFFF",
            "#00FF88", "#00FF88", "#FFFFFF",
            "#FFAA00", "#FFAA00",
        ]
    )
    date_color: str = "#A0B3C6"
    # Hardware built-in clock options
    builtin_style: int = 1
    builtin_show_date: bool = False
    builtin_format_24: bool = True

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "ClockDesignConfig":
        fields = {f.name for f in cls.__dataclass_fields__.values()}
        filtered = {k: v for k, v in d.items() if k in fields}
        cfg = cls(**filtered)
        if not isinstance(cfg.char_colors, list) or len(cfg.char_colors) < 8:
            base = list(cfg.char_colors) if isinstance(cfg.char_colors, list) else []
            while len(base) < 8:
                base.append(cfg.default_color)
            cfg.char_colors = base
        return cfg

    def to_dict(self) -> Dict[str, Any]:
        return {
            "mode": self.mode,
            "layout": self.layout,
            "separator": self.separator,
            "date_separator": self.date_separator,
            "blink_colon": self.blink_colon,
            "font_name": self.font_name,
            "pixel_scale": self.pixel_scale,
            "letter_spacing": self.letter_spacing,
            "offset_x": self.offset_x,
            "offset_y": self.offset_y,
            "bg_color": self.bg_color,
            "use_per_char_colors": self.use_per_char_colors,
            "default_color": self.default_color,
            "char_colors": list(self.char_colors[:8]),
            "date_color": self.date_color,
            "builtin_style": self.builtin_style,
            "builtin_show_date": self.builtin_show_date,
            "builtin_format_24": self.builtin_format_24,
        }


def _render_colored_line(
    text: str,
    font_name: str,
    scale: int,
    spacing: int,
    colors: List[Tuple[int, int, int]],
    hide_indices: Optional[set] = None,
) -> Image.Image:
    fname = font_name if font_name in BUILTIN_PIXEL_FONTS else "5x7 Classic"
    glyphs = [render_pixel_glyph_mask(fname, ch, scale=max(1, scale)) for ch in text]
    if not glyphs:
        return Image.new("RGBA", (1, 1), (0, 0, 0, 0))
    max_h = max(g.height for g in glyphs)
    total_w = max(1, sum(g.width for g in glyphs) + spacing * max(0, len(glyphs) - 1))
    out = Image.new("RGBA", (total_w, max_h), (0, 0, 0, 0))
    o_px = out.load()

    cx = 0
    for idx, g in enumerate(glyphs):
        col = colors[idx] if idx < len(colors) else colors[-1]
        if not (hide_indices and idx in hide_indices):
            g_px = g.load()
            y_off = max_h - g.height
            for y in range(g.height):
                for x in range(g.width):
                    if g_px[x, y] > 127:
                        px_x = cx + x
                        px_y = y_off + y
                        if 0 <= px_x < total_w and 0 <= px_y < max_h:
                            o_px[px_x, px_y] = (col[0], col[1], col[2], 255)
        cx += g.width + spacing
    return out


def render_clock_frame(
    cfg: ClockDesignConfig,
    width: int = 64,
    height: int = 16,
    now: Optional[datetime] = None,
    blink_on: bool = True,
) -> Image.Image:
    """Render a crisp LED clock frame for the given datetime and blink phase."""
    now = now or datetime.now()
    bg = hex_to_rgb(cfg.bg_color, (0, 0, 0))
    canvas = Image.new("RGB", (width, height), bg)

    sep = (cfg.separator or ":")[0]
    dsep = (cfg.date_separator or ".")[0]
    default_rgb = hex_to_rgb(cfg.default_color, (0, 212, 255))
    date_rgb = hex_to_rgb(cfg.date_color, (160, 179, 198))

    def char_palette(n: int) -> List[Tuple[int, int, int]]:
        if not cfg.use_per_char_colors:
            return [default_rgb] * n
        cols = []
        for i in range(n):
            hx = cfg.char_colors[i] if i < len(cfg.char_colors) else cfg.default_color
            cols.append(hex_to_rgb(hx, default_rgb))
        return cols

    hide_sep = cfg.blink_colon and not blink_on
    layout = cfg.layout

    # Stacked compact layouts (fit cleanly into 16px height!)
    if layout in ("hm_date_stack", "hm_day_stack"):
        time_str = f"{now:%H}{sep}{now:%M}"
        if layout == "hm_date_stack":
            sub_str = f"{now:%d}{dsep}{now:%m}{dsep}{now:%y}" if width >= 48 else f"{now:%d}{dsep}{now:%m}"
        else:
            day_lbl = TR_WEEKDAYS[now.weekday()]
            sub_str = f"{day_lbl} {now:%d}{dsep}{now:%m}" if width >= 48 else day_lbl

        top_font = "5x7 Classic" if cfg.font_name not in ("3x5 Micro", "4x6 Compact") else cfg.font_name
        bot_font = "3x5 Micro"
        hide_idx = {2} if hide_sep else set()

        top_img = _render_colored_line(
            time_str, top_font, 1, cfg.letter_spacing, char_palette(len(time_str)), hide_idx
        )
        bot_img = _render_colored_line(
            sub_str, bot_font, 1, 1, [date_rgb] * len(sub_str)
        )

        gap = max(1, height - top_img.height - bot_img.height - 2)
        total_h = top_img.height + min(2, gap) + bot_img.height
        start_y = (height - total_h) // 2 + int(cfg.offset_y)
        tx = (width - top_img.width) // 2 + int(cfg.offset_x)
        bx = (width - bot_img.width) // 2 + int(cfg.offset_x)
        canvas.paste(top_img, (tx, start_y), top_img)
        canvas.paste(bot_img, (bx, start_y + top_img.height + min(2, gap)), bot_img)
        return canvas

    # Single-line layouts
    hide_idx: set = set()
    if layout == "hm":
        text = f"{now:%H}{sep}{now:%M}"
        hide_idx = {2} if hide_sep else set()
        cols = char_palette(len(text))
    elif layout == "hm_12":
        text = f"{now:%I}{sep}{now:%M}"
        hide_idx = {2} if hide_sep else set()
        cols = char_palette(len(text))
    elif layout == "hms":
        text = f"{now:%H}{sep}{now:%M}{sep}{now:%S}"
        hide_idx = {2, 5} if hide_sep else set()
        cols = char_palette(len(text))
    elif layout == "date_dmy":
        text = f"{now:%d}{dsep}{now:%m}{dsep}{now:%y}"
        cols = char_palette(len(text))
    elif layout == "date_dm":
        text = f"{now:%d}{dsep}{now:%m}"
        cols = char_palette(len(text))
    else:
        text = f"{now:%H}{sep}{now:%M}"
        hide_idx = {2} if hide_sep else set()
        cols = char_palette(len(text))

    # Auto-fit font gracefully if wider than panel and user chose a huge font
    font_name = cfg.font_name
    scale = max(1, int(cfg.pixel_scale))
    line = _render_colored_line(text, font_name, scale, cfg.letter_spacing, cols, hide_idx)
    if line.width > width and scale > 1:
        line = _render_colored_line(text, font_name, 1, cfg.letter_spacing, cols, hide_idx)
    if line.width > width and font_name not in ("3x5 Micro", "4x6 Compact"):
        # Compact fallback only if spacing=0 still overflows
        compact_try = _render_colored_line(text, font_name, 1, 0, cols, hide_idx)
        if compact_try.width <= width:
            line = compact_try

    x = (width - line.width) // 2 + int(cfg.offset_x)
    y = (height - line.height) // 2 + int(cfg.offset_y)
    canvas.paste(line, (x, y), line)
    return canvas
