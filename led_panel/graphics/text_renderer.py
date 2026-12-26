"""Fast NumPy-accelerated LED text renderer with pixel/TTF fonts, gradients, and seamless scroll frames."""

from __future__ import annotations

import colorsys
from dataclasses import dataclass
from typing import Any, Dict, List, Tuple

import numpy as np
from PIL import Image

from .pixel_fonts import (
    BUILTIN_PIXEL_FONTS,
    discover_system_fonts,
    render_pixel_glyph_mask,
    render_ttf_glyph_mask,
)


def hex_to_rgb(hex_str: str, default: Tuple[int, int, int] = (255, 255, 255)) -> Tuple[int, int, int]:
    try:
        s = str(hex_str).strip().lstrip("#")
        if len(s) == 3:
            s = "".join(c * 2 for c in s)
        if len(s) != 6:
            return default
        return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))
    except Exception:
        return default


def rgb_to_hex(rgb: Tuple[int, int, int]) -> str:
    return "#{:02X}{:02X}{:02X}".format(
        max(0, min(255, int(rgb[0]))),
        max(0, min(255, int(rgb[1]))),
        max(0, min(255, int(rgb[2]))),
    )


def lerp_rgb(c1: Tuple[int, int, int], c2: Tuple[int, int, int], t: float) -> Tuple[int, int, int]:
    t = max(0.0, min(1.0, t))
    return (
        int(c1[0] + (c2[0] - c1[0]) * t),
        int(c1[1] + (c2[1] - c1[1]) * t),
        int(c1[2] + (c2[2] - c1[2]) * t),
    )


@dataclass
class TextStyleConfig:
    text: str = "HELLO LED"
    font_type: str = "pixel"            # "pixel" | "ttf"
    font_name: str = "5x7 Classic"
    font_size: int = 12                 # TTF point size (7-18)
    pixel_scale: int = 1                # integer multiplier for pixel fonts
    letter_spacing: int = 1
    offset_x: int = 0
    offset_y: int = 0
    align: str = "center"               # "left" | "center" | "right"
    color_mode: str = "solid"           # "solid" | "gradient" | "rainbow"
    color1: str = "#00D4FF"
    color2: str = "#9500FF"
    gradient_dir: str = "horizontal"    # "horizontal" | "vertical" | "diagonal"
    bg_color: str = "#000000"
    animation: str = "static"           # "static"|"scroll_left"|"scroll_right"|"scroll_up"|"scroll_down"|"bounce"|"blink"
    speed: int = 60                     # 1..100
    send_mode: str = "gif"              # "gif" | "hardware"

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "TextStyleConfig":
        fields = {f.name for f in cls.__dataclass_fields__.values()}
        filtered = {k: v for k, v in d.items() if k in fields}
        return cls(**filtered)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "text": self.text,
            "font_type": self.font_type,
            "font_name": self.font_name,
            "font_size": self.font_size,
            "pixel_scale": self.pixel_scale,
            "letter_spacing": self.letter_spacing,
            "offset_x": self.offset_x,
            "offset_y": self.offset_y,
            "align": self.align,
            "color_mode": self.color_mode,
            "color1": self.color1,
            "color2": self.color2,
            "gradient_dir": self.gradient_dir,
            "bg_color": self.bg_color,
            "animation": self.animation,
            "speed": self.speed,
            "send_mode": self.send_mode,
        }


def render_text_mask_strip(cfg: TextStyleConfig) -> Image.Image:
    """Render the full text string into a single tight 'L' mask strip."""
    text = (cfg.text or " ").replace("\r\n", " ").replace("\n", " ")
    if not text:
        text = " "
    sys_fonts = discover_system_fonts() if cfg.font_type == "ttf" else {}
    ttf_path = sys_fonts.get(cfg.font_name, "")

    glyphs: List[Image.Image] = []
    for ch in text:
        if cfg.font_type == "ttf" and ttf_path:
            g = render_ttf_glyph_mask(ttf_path, ch, font_size=cfg.font_size)
        else:
            fname = cfg.font_name if cfg.font_name in BUILTIN_PIXEL_FONTS else "5x7 Classic"
            g = render_pixel_glyph_mask(fname, ch, scale=max(1, cfg.pixel_scale))
        glyphs.append(g)

    spacing = max(-1, int(cfg.letter_spacing))
    max_h = max((g.height for g in glyphs), default=7)
    total_w = sum(g.width for g in glyphs) + spacing * max(0, len(glyphs) - 1)
    total_w = max(1, total_w)

    strip = Image.new("L", (total_w, max_h), 0)
    cursor_x = 0
    for g in glyphs:
        y_pos = max_h - g.height
        strip.paste(g, (cursor_x, y_pos))
        cursor_x += g.width + spacing
    return strip


def colorize_mask(
    mask: Image.Image,
    cfg: TextStyleConfig,
    phase: float = 0.0,
) -> Image.Image:
    """Apply solid, gradient, or rainbow coloring via vectorized NumPy (instant, zero UI lag)."""
    arr = np.asarray(mask, dtype=np.uint8)
    h, w = arr.shape
    on = arr > 127
    rgba = np.zeros((h, w, 4), dtype=np.uint8)
    if not np.any(on):
        return Image.fromarray(rgba, mode="RGBA")

    c1 = np.array(hex_to_rgb(cfg.color1, (255, 255, 255)), dtype=np.float32)
    c2 = np.array(hex_to_rgb(cfg.color2, (149, 0, 255)), dtype=np.float32)
    mode = cfg.color_mode

    if mode == "solid":
        rgba[on, 0] = int(c1[0])
        rgba[on, 1] = int(c1[1])
        rgba[on, 2] = int(c1[2])
        rgba[on, 3] = 255
        return Image.fromarray(rgba, mode="RGBA")

    if mode == "rainbow":
        xs = np.linspace(0.0, 1.0, w, endpoint=False, dtype=np.float32)
        hues = (xs + phase) % 1.0
        # Vectorized HSV (s=1, v=1) -> RGB
        h6 = hues * 6.0
        sector = np.floor(h6).astype(np.int32) % 6
        f = h6 - np.floor(h6)
        q = 1.0 - f
        row_rgb = np.zeros((w, 3), dtype=np.uint8)
        for sec, vals in (
            (0, (1.0, f, 0.0)),
            (1, (q, 1.0, 0.0)),
            (2, (0.0, 1.0, f)),
            (3, (0.0, q, 1.0)),
            (4, (f, 0.0, 1.0)),
            (5, (1.0, 0.0, q)),
        ):
            m = sector == sec
            if np.any(m):
                for ch_i, val in enumerate(vals):
                    v = val[m] if isinstance(val, np.ndarray) else val
                    row_rgb[m, ch_i] = np.clip(v * 255.0, 0, 255).astype(np.uint8)
        full_rgb = np.broadcast_to(row_rgb[None, :, :], (h, w, 3))
        rgba[on, :3] = full_rgb[on]
        rgba[on, 3] = 255
        return Image.fromarray(rgba, mode="RGBA")

    # Gradient mode (quantized cleanly to 16 steps so panel GIF palettes stay ultra-lean!)
    gdir = cfg.gradient_dir
    if gdir == "vertical":
        t = np.linspace(0.0, 1.0, max(1, h), dtype=np.float32)[:, None]
        t = np.broadcast_to(t, (h, w))
    elif gdir == "diagonal":
        tx = np.linspace(0.0, 1.0, max(1, w), dtype=np.float32)[None, :]
        ty = np.linspace(0.0, 1.0, max(1, h), dtype=np.float32)[:, None]
        t = (tx + ty) * 0.5
    else:
        t = np.linspace(0.0, 1.0, max(1, w), dtype=np.float32)[None, :]
        t = np.broadcast_to(t, (h, w))

    # Quantize gradient slightly (24 discrete levels) for crisp LED transitions & small GIF size
    tq = np.round(t * 23.0) / 23.0
    rgb = (c1[None, None, :] * (1.0 - tq[:, :, None]) + c2[None, None, :] * tq[:, :, None]).clip(0, 255).astype(np.uint8)
    rgba[on, :3] = rgb[on]
    rgba[on, 3] = 255
    return Image.fromarray(rgba, mode="RGBA")


def render_static_text_frame(
    cfg: TextStyleConfig,
    width: int = 64,
    height: int = 16,
    phase: float = 0.0,
) -> Image.Image:
    """Render a single static frame of text positioned onto a (width, height) RGB canvas."""
    bg = hex_to_rgb(cfg.bg_color, (0, 0, 0))
    canvas = Image.new("RGB", (width, height), bg)
    mask = render_text_mask_strip(cfg)
    colored = colorize_mask(mask, cfg, phase=phase)

    if cfg.align == "left":
        base_x = 1
    elif cfg.align == "right":
        base_x = width - colored.width - 1
    else:
        base_x = (width - colored.width) // 2

    base_y = (height - colored.height) // 2
    x = base_x + int(cfg.offset_x)
    y = base_y + int(cfg.offset_y)

    canvas.paste(colored, (x, y), colored)
    return canvas


def speed_to_frame_duration_ms(speed: int) -> int:
    """Convert UI speed slider (1..100) to ms per frame (~190ms slow -> 35ms fast)."""
    s = max(1, min(100, int(speed)))
    return max(35, int(205 - s * 1.7))


def render_text_animation_frames(
    cfg: TextStyleConfig,
    width: int = 64,
    height: int = 16,
    max_frames: int = 44,
) -> Tuple[List[Image.Image], int]:
    """Generate smooth, hardware-safe animation frames + duration (ms) for preview & panel GIF."""
    bg = hex_to_rgb(cfg.bg_color, (0, 0, 0))
    dur_ms = speed_to_frame_duration_ms(cfg.speed)
    anim = cfg.animation

    if anim == "static":
        if cfg.color_mode == "rainbow":
            frames = [
                render_static_text_frame(cfg, width, height, phase=i / 16.0)
                for i in range(16)
            ]
            return frames, max(65, dur_ms)
        return [render_static_text_frame(cfg, width, height)], 100

    if anim == "blink":
        on_frame = render_static_text_frame(cfg, width, height)
        off_frame = Image.new("RGB", (width, height), bg)
        return [on_frame, off_frame], max(200, dur_ms * 3)

    mask = render_text_mask_strip(cfg)
    colored = colorize_mask(mask, cfg, phase=0.0)
    y_center = (height - colored.height) // 2 + int(cfg.offset_y)

    frames: List[Image.Image] = []

    if anim in ("scroll_left", "scroll_right"):
        # Smooth continuous wrap-around marquee: text exits left and seamlessly re-enters right!
        gap = max(8, width // 3)
        period = colored.width + gap
        # Keep frame count compact so multi-color gradient GIFs stay well under 12KB panel RAM!
        step = 1
        while period // step > max_frames:
            step += 1
        # Adjust period slightly? No — iterate exact integer steps so wrap is seamless
        offsets = list(range(0, period, step))
        if anim == "scroll_right":
            offsets.reverse()
        for off in offsets:
            frame = Image.new("RGB", (width, height), bg)
            # Tile twice so as tail exits left, head already enters from right with zero gap jump!
            x1 = -off
            while x1 < width:
                if x1 + colored.width > 0:
                    frame.paste(colored, (x1, y_center), colored)
                x1 += period
            frames.append(frame)
        # Compensate duration proportionally when step > 1 so visual speed stays consistent
        adj_dur = max(35, min(250, dur_ms * step))
        return frames or [render_static_text_frame(cfg, width, height)], adj_dur

    if anim == "bounce":
        if colored.width <= width:
            travel = max(1, width - colored.width)
            xs = list(range(0, travel + 1)) + list(range(travel - 1, 0, -1))
        else:
            travel = colored.width - width + 4
            xs = list(range(2, -travel - 1, -1)) + list(range(-travel + 1, 2))
        if len(xs) > max_frames:
            stride = max(1, (len(xs) + max_frames - 1) // max_frames)
            xs = xs[::stride]
            dur_ms = min(220, dur_ms * stride)
        for x in xs:
            frame = Image.new("RGB", (width, height), bg)
            frame.paste(colored, (x + int(cfg.offset_x), y_center), colored)
            frames.append(frame)
        return frames or [render_static_text_frame(cfg, width, height)], dur_ms

    if anim in ("scroll_up", "scroll_down"):
        base_x = (width - colored.width) // 2 + int(cfg.offset_x)
        period_y = height + colored.height + 4
        step = max(1, (period_y + max_frames - 1) // max_frames)
        ys = list(range(height, -colored.height - 4, -step))
        if anim == "scroll_down":
            ys.reverse()
        for y in ys:
            frame = Image.new("RGB", (width, height), bg)
            frame.paste(colored, (base_x, y), colored)
            frames.append(frame)
        return frames or [render_static_text_frame(cfg, width, height)], max(50, dur_ms)

    return [render_static_text_frame(cfg, width, height)], 100
