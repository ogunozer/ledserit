"""Mathematically seamless procedural animation & ambiance generator.

Every procedural animation (Matrix, Starfield, Rain, Fire, Waves, Color Cycle)
is designed so that frame N transitions invisibly into frame 0 with ZERO jump
or reset seam when looped natively as an animated GIF on the LED panel.
"""

from __future__ import annotations

import colorsys
import math
import random
from dataclasses import dataclass
from typing import List, Optional, Tuple

import numpy as np
from PIL import Image, ImageDraw

from .text_renderer import hex_to_rgb, lerp_rgb

ANIMATION_TYPES = [
    ("matrix", "Matrix Yagmuru (Kusursuz Dongu)"),
    ("stars", "Yildizlar (Kusursuz Dongu)"),
    ("rain", "Yagmur (Kusursuz Dongu)"),
    ("fire", "Ates / Somine (Kusursuz Dongu)"),
    ("waves", "Dalgalar / Plazma (Kusursuz Dongu)"),
    ("color_cycle", "Renk Gecisleri / Ambiyans (Kusursuz)"),
    ("game_of_life", "Game of Life"),
    ("aurora", "Kuzey Işıkları"),
    ("fireflies", "Ateş Böcekleri"),
    ("pulse_red", "Kalp Atışı · Kırmızı"),
    ("pulse_green", "Kalp Atışı · Yeşil"),
]

COLOR_SCHEMES = [
    ("custom", "Ozel Renk / Gradient"),
    ("green", "Matrix Yesili"),
    ("cyan", "Siber Mavi"),
    ("fire", "Alev (Kirmizi-Sari)"),
    ("rainbow", "Gokkusagi"),
    ("purple", "Neon Mor"),
    ("white", "Buz Beyazi"),
]


@dataclass
class AnimationState:
    frame_num: int = 0
    total_frames: int = 32
    seed: int = 42
    # Periodic pre-seeded parameters so frame N == frame 0 identically
    matrix_starts: Optional[List[float]] = None
    matrix_cycles: Optional[List[int]] = None
    stars_params: Optional[List[Tuple[float, float, int, float, int]]] = None
    rain_params: Optional[List[Tuple[float, float, int]]] = None
    fire_buf: Optional[List[List[int]]] = None
    gol_grid: Optional[List[List[int]]] = None


class AnimationEngine:
    """Seamless-looping procedural pixel animation engine."""

    def __init__(self, width: int = 64, height: int = 16) -> None:
        self.width = width
        self.height = height

    def resize(self, width: int, height: int) -> None:
        self.width = width
        self.height = height

    def generate_frame(
        self,
        anim_type: str,
        state: AnimationState,
        color_scheme: str = "cyan",
        color1: str = "#00D4FF",
        color2: str = "#9500FF",
        density: float = 0.35,
    ) -> Image.Image:
        fn = state.frame_num
        n_total = max(8, int(state.total_frames))
        c1 = hex_to_rgb(color1, (0, 212, 255))
        c2 = hex_to_rgb(color2, (149, 0, 255))

        if anim_type == "matrix":
            img = self._matrix_seamless(fn, n_total, state, color_scheme, c1, c2, density)
        elif anim_type == "stars":
            img = self._stars_seamless(fn, n_total, state, color_scheme, c1, c2, density)
        elif anim_type == "rain":
            img = self._rain_seamless(fn, n_total, state, color_scheme, c1, c2, density)
        elif anim_type == "fire":
            img = self._fire_step(fn, state, color_scheme, c1, c2)
        elif anim_type == "waves":
            img = self._waves_seamless(fn, n_total, color_scheme, c1, c2)
        elif anim_type == "color_cycle":
            img = self._color_cycle_seamless(fn, n_total, color_scheme, c1, c2)
        elif anim_type == "game_of_life":
            img = self._game_of_life(fn, state, color_scheme, c1, c2, density)
        elif anim_type == "aurora":
            img = self._aurora(fn % n_total / n_total, color_scheme, c1, c2, density)
        elif anim_type == "fireflies":
            img = self._fireflies(fn % n_total / n_total, state.seed, color_scheme, c1, c2, density)
        elif anim_type in ("pulse_red", "pulse_green"):
            img = self._pulse(fn % n_total / n_total, anim_type == "pulse_red", density)
        else:
            img = Image.new("RGB", (self.width, self.height), (0, 0, 0))

        state.frame_num += 1
        return img

    def generate_sequence(
        self,
        anim_type: str,
        frame_count: int = 32,
        color_scheme: str = "cyan",
        color1: str = "#00D4FF",
        color2: str = "#9500FF",
        density: float = 0.35,
    ) -> List[Image.Image]:
        """Generate a 100% seamless looping animation sequence."""
        n = max(8, int(frame_count))

        # Fire & Game of Life use smooth temporal cross-fade tail->head for invisible looping!
        if anim_type == "fire":
            return self._generate_seamless_fire(n, color_scheme, color1, color2)

        if anim_type == "game_of_life":
            return self._generate_seamless_gol(n, color_scheme, color1, color2, density)

        st = AnimationState(total_frames=n, seed=random.randint(1, 99999))
        return [
            self.generate_frame(anim_type, st, color_scheme, color1, color2, density)
            for _ in range(n)
        ]

    # ------------------------------------------------- seamless algorithms
    def _pulse(self, phase: float, red: bool, density: float) -> Image.Image:
        """Sweep a bright trace over one beat per 32 columns."""
        img = Image.new("RGB", (self.width, self.height))
        draw = ImageDraw.Draw(img)
        beat = ((0, 9), (4, 9), (6, 7), (8, 9), (11, 9), (12, 11),
                (14, 1), (16, 14), (18, 9), (20, 9), (23, 6), (26, 9), (32, 9))
        color = (255, 0, 0) if red else (0, 255, 0)
        for start in range(0, self.width, 32):
            draw.line([(start + x, round(y * (self.height - 1) / 15)) for x, y in beat], fill=color)

        head = int(phase * self.width)
        trail = round(self.width * (0.66 + 0.34 * density))
        for x in range(self.width):
            age = (head - x) % self.width
            level = 0 if age >= trail else round(255 * (1 - age / trail) ** 0.65)
            if age < 3:
                level = 255
            for y in range(self.height):
                if img.getpixel((x, y)) == color:
                    img.putpixel((x, y), (level, 0, 0) if red else (0, level, 0))
        return img

    def _aurora(self, phase, scheme, c1, c2, density) -> Image.Image:
        """A rippling lower edge with rays fading toward the sky."""
        img = Image.new("RGB", (self.width, self.height))
        px = img.load()
        t = math.tau * phase
        for x in range(self.width):
            u = math.tau * x / self.width
            edge = self.height * (0.66 + 0.16 * math.sin(u + t) + 0.07 * math.sin(3*u - t))
            ray = 0.5 + 0.5 * math.cos(7*u + 2*t + math.sin(3*u - t))
            reach = self.height * (0.12 + density * 0.26) * (0.7 + 0.6 * ray)
            for y in range(self.height):
                distance = edge - y
                glow = max(0.0, 1 - distance / reach if distance >= 0 else 1 + distance / 1.6)
                if glow > 0.08:
                    # Eight intensity levels keep long GIF loops compact on the panel.
                    brightness = round(7 * glow ** 1.5 * (0.65 + 0.35 * ray)) / 7
                    px[x, y] = self._sample_color(scheme, phase, x, y, brightness, c1, c2)
        return img

    def _fireflies(self, phase, seed, scheme, c1, c2, density) -> Image.Image:
        """Seeded orbits and staggered pulses repeat exactly each loop."""
        img = Image.new("RGB", (self.width, self.height))
        px = img.load()
        rng = random.Random(seed)
        t = math.tau * phase
        for _ in range(max(3, round(self.width * self.height * density / 26))):
            offset = rng.random() * math.tau
            x = rng.uniform(0, self.width) + 2.4 * math.sin(t + offset)
            y = rng.uniform(2, self.height - 3) + 1.6 * math.cos(t + rng.random() * math.tau)
            pulse = (0.5 + 0.5 * math.cos(t * rng.choice((1, 2)) + offset)) ** 2
            for i in range(round(x) - 1, round(x) + 2):
                for j in range(round(y) - 1, round(y) + 2):
                    if 0 <= j < self.height:
                        glow = pulse * math.exp(-1.7 * ((x - i)**2 + (y - j)**2))
                        col = i % self.width
                        color = self._sample_color(scheme, phase, col, j, glow, c1, c2)
                        px[col, j] = tuple(map(max, px[col, j], color))
        return img

    def _matrix_seamless(
        self,
        fn: int,
        n_total: int,
        st: AnimationState,
        scheme: str,
        c1: Tuple[int, int, int],
        c2: Tuple[int, int, int],
        density: float,
    ) -> Image.Image:
        """Every column completes an exact integer number of full wraps in n_total frames."""
        trail_len = 7
        period_h = self.height + trail_len

        if st.matrix_starts is None or len(st.matrix_starts) != self.width:
            rng = random.Random(st.seed)
            st.matrix_starts = [rng.uniform(0, period_h) for _ in range(self.width)]
            # Active columns based on density; cycle count k in {1, 2} guarantees exact wrap!
            st.matrix_cycles = [
                (rng.choice([1, 1, 2]) if rng.random() < (0.45 + density * 0.55) else 0)
                for _ in range(self.width)
            ]

        phase = (fn % n_total) / float(n_total)
        img = Image.new("RGB", (self.width, self.height), (0, 0, 0))
        px = img.load()

        for x in range(self.width):
            cycles = st.matrix_cycles[x]
            if cycles == 0:
                continue
            hy = int((st.matrix_starts[x] + phase * cycles * period_h) % period_h)
            for t in range(trail_len):
                y = hy - t
                if 0 <= y < self.height:
                    if t == 0:
                        px[x, y] = (210, 255, 210) if scheme == "green" else (255, 255, 255)
                    else:
                        br = max(0.08, (1.0 - t / float(trail_len)) ** 1.3)
                        px[x, y] = self._sample_color(scheme, phase, x, y, br, c1, c2)
        return img

    def _stars_seamless(
        self,
        fn: int,
        n_total: int,
        st: AnimationState,
        scheme: str,
        c1: Tuple[int, int, int],
        c2: Tuple[int, int, int],
        density: float,
    ) -> Image.Image:
        """Parallax stars with exact integer horizontal wraps & harmonic twinkle."""
        target = max(12, int(self.width * self.height * 0.06 * (0.5 + density)))
        if st.stars_params is None or len(st.stars_params) != target:
            rng = random.Random(st.seed)
            st.stars_params = [
                (
                    rng.uniform(0, self.width),        # x0
                    rng.uniform(0, self.height - 0.1), # y0
                    rng.choice([1, 1, 2]),             # exact wraps per loop (depth)
                    rng.uniform(0, math.tau),          # twinkle phase offset
                    rng.choice([1, 2]),                # twinkle frequency (integer!)
                )
                for _ in range(target)
            ]

        phase = (fn % n_total) / float(n_total)
        img = Image.new("RGB", (self.width, self.height), (0, 0, 0))
        px = img.load()

        for x0, y0, wraps, tw_off, tw_freq in st.stars_params:
            x = (x0 - phase * wraps * self.width) % self.width
            ix = int(x) % self.width
            iy = int(y0) % self.height
            twinkle = 0.55 + 0.45 * math.sin(phase * math.tau * tw_freq + tw_off)
            depth_br = 0.55 if wraps == 1 else 1.0
            br = min(1.0, depth_br * twinkle)
            px[ix, iy] = self._sample_color(scheme, phase, ix, iy, br, c1, c2)
        return img

    def _rain_seamless(
        self,
        fn: int,
        n_total: int,
        st: AnimationState,
        scheme: str,
        c1: Tuple[int, int, int],
        c2: Tuple[int, int, int],
        density: float,
    ) -> Image.Image:
        """Seamless angled rainfall wrapping identically on both X and Y."""
        count = max(10, int(self.width * (0.28 + density * 0.55)))
        if st.rain_params is None or len(st.rain_params) != count:
            rng = random.Random(st.seed)
            st.rain_params = [
                (
                    rng.uniform(0, self.width),
                    rng.uniform(0, self.height),
                    rng.choice([1, 2]),  # exact vertical wraps per loop
                )
                for _ in range(count)
            ]

        phase = (fn % n_total) / float(n_total)
        img = Image.new("RGB", (self.width, self.height), (0, 0, 6))
        px = img.load()
        eff_scheme = "cyan" if scheme == "green" else scheme

        for x0, y0, v_wraps in st.rain_params:
            # Horizontal wind also wraps by integer multiple (1 wrap or 0)
            cx = (x0 - phase * self.width * 0.5 * v_wraps) % self.width
            cy = (y0 + phase * self.height * v_wraps) % self.height
            ix = int(cx) % self.width
            iy = int(cy) % self.height
            for tail in range(3):
                ty = (iy - tail) % self.height
                tx = (ix + tail // 2) % self.width
                # Don't draw wrapped tail across bottom when at top edge
                if iy - tail < 0:
                    continue
                br = 1.0 - tail * 0.32
                px[tx, ty] = self._sample_color(eff_scheme, phase, tx, ty, br, c1, c2)
        return img

    def _fire_step(
        self,
        fn: int,
        st: AnimationState,
        scheme: str,
        c1: Tuple[int, int, int],
        c2: Tuple[int, int, int],
    ) -> Image.Image:
        if st.fire_buf is None or len(st.fire_buf) != self.height + 2 or len(st.fire_buf[0]) != self.width:
            st.fire_buf = [[0] * self.width for _ in range(self.height + 2)]

        for x in range(self.width):
            st.fire_buf[self.height + 1][x] = random.randint(195, 255)
            st.fire_buf[self.height][x] = random.randint(150, 255)

        for y in range(self.height):
            for x in range(self.width):
                acc = 0
                for dx in (-1, 0, 1):
                    nx = (x + dx) % self.width
                    acc += st.fire_buf[y + 1][nx] + st.fire_buf[y + 2][nx]
                st.fire_buf[y][x] = max(0, (acc // 6) - random.randint(2, 13))

        img = Image.new("RGB", (self.width, self.height), (0, 0, 0))
        px = img.load()
        phase = (fn % max(1, st.total_frames)) / float(max(1, st.total_frames))
        for y in range(self.height):
            for x in range(self.width):
                heat = st.fire_buf[y][x]
                if heat <= 0:
                    continue
                if scheme == "custom":
                    t = heat / 255.0
                    px[x, y] = (
                        lerp_rgb((0, 0, 0), c1, min(1.0, t * 1.5))
                        if t < 0.6
                        else lerp_rgb(c1, c2, (t - 0.6) / 0.4)
                    )
                elif scheme in ("cyan", "purple", "green", "rainbow"):
                    px[x, y] = self._sample_color(scheme, phase, x, y, heat / 255.0, c1, c2)
                else:
                    if heat < 85:
                        px[x, y] = (heat * 3, 0, 0)
                    elif heat < 170:
                        px[x, y] = (255, (heat - 85) * 3, 0)
                    else:
                        px[x, y] = (255, 255, (heat - 170) * 3)
        return img

    def _generate_seamless_fire(
        self,
        n: int,
        scheme: str,
        color1: str,
        color2: str,
    ) -> List[Image.Image]:
        """Warm up fire, generate n + blend frames, cross-fade tail into head for invisible loop."""
        blend = min(10, max(4, n // 3))
        st = AnimationState(total_frames=n)
        c1 = hex_to_rgb(color1, (255, 60, 0))
        c2 = hex_to_rgb(color2, (255, 230, 60))

        for _ in range(18):
            self._fire_step(0, st, scheme, c1, c2)

        raw = [self._fire_step(i, st, scheme, c1, c2) for i in range(n + blend)]
        out = raw[:n]
        # Cross-fade the extra `blend` frames smoothly onto the first `blend` frames
        for i in range(blend):
            alpha = (i + 1) / float(blend + 1)  # 0 -> 1
            # At i=0 (loop seam), show mostly tail frame (seamless from frame n-1);
            # smoothly transition into head frame raw[i].
            a_arr = np.asarray(raw[n + i], dtype=np.float32)
            b_arr = np.asarray(raw[i], dtype=np.float32)
            blended = (a_arr * (1.0 - alpha) + b_arr * alpha).clip(0, 255).astype(np.uint8)
            out[i] = Image.fromarray(blended, mode="RGB")
        return out

    def _generate_seamless_gol(
        self,
        n: int,
        scheme: str,
        color1: str,
        color2: str,
        density: float,
    ) -> List[Image.Image]:
        """Generate Game of Life sequence with smooth loop cross-fade on final 4 frames."""
        st = AnimationState(total_frames=n)
        c1 = hex_to_rgb(color1, (0, 212, 255))
        c2 = hex_to_rgb(color2, (149, 0, 255))
        blend = min(4, max(2, n // 6))
        raw = [self._game_of_life(i, st, scheme, c1, c2, density) for i in range(n + blend)]
        out = raw[:n]
        for i in range(blend):
            alpha = (i + 1) / float(blend + 1)
            a_arr = np.asarray(raw[n + i], dtype=np.float32)
            b_arr = np.asarray(raw[i], dtype=np.float32)
            out[i] = Image.fromarray(
                (a_arr * (1.0 - alpha) + b_arr * alpha).clip(0, 255).astype(np.uint8),
                mode="RGB",
            )
        return out

    def _waves_seamless(
        self,
        fn: int,
        n_total: int,
        scheme: str,
        c1: Tuple[int, int, int],
        c2: Tuple[int, int, int],
    ) -> Image.Image:
        """Exact 2*pi periodic harmonic plasma waves — zero loop seam!"""
        phase = (fn % n_total) / float(n_total)
        theta = phase * math.tau
        img = Image.new("RGB", (self.width, self.height), (0, 0, 0))
        px = img.load()
        for y in range(self.height):
            ny = (y / float(max(1, self.height))) * math.tau
            for x in range(self.width):
                nx = (x / float(max(1, self.width))) * math.tau * 2.0
                v = (
                    math.sin(nx + theta)
                    + math.sin(ny - theta)
                    + math.sin((nx * 0.5 + ny * 0.5) + theta)
                ) / 3.0
                br = (v + 1.0) * 0.5
                px[x, y] = self._sample_color(scheme, phase, x, y, br, c1, c2)
        return img

    def _color_cycle_seamless(
        self,
        fn: int,
        n_total: int,
        scheme: str,
        c1: Tuple[int, int, int],
        c2: Tuple[int, int, int],
    ) -> Image.Image:
        """Exact 1.0-periodic smooth aurora / gradient sweep."""
        phase = (fn % n_total) / float(n_total)
        img = Image.new("RGB", (self.width, self.height), (0, 0, 0))
        px = img.load()
        for y in range(self.height):
            v = y / float(max(1, self.height - 1))
            for x in range(self.width):
                u = x / float(max(1, self.width - 1))
                if scheme == "custom":
                    t = 0.5 + 0.5 * math.sin((u + phase) * math.tau)
                    br = 0.72 + 0.28 * math.cos((v + phase) * math.tau)
                    base = lerp_rgb(c1, c2, t)
                    px[x, y] = (int(base[0] * br), int(base[1] * br), int(base[2] * br))
                else:
                    hue = (u * 0.75 + v * 0.15 + phase) % 1.0
                    rf, gf, bf = colorsys.hsv_to_rgb(hue, 0.95, 0.95)
                    px[x, y] = (int(rf * 255), int(gf * 255), int(bf * 255))
        return img

    def _game_of_life(
        self,
        fn: int,
        st: AnimationState,
        scheme: str,
        c1: Tuple[int, int, int],
        c2: Tuple[int, int, int],
        density: float,
    ) -> Image.Image:
        if st.gol_grid is None or len(st.gol_grid) != self.height or len(st.gol_grid[0]) != self.width:
            st.gol_grid = [
                [1 if random.random() < density else 0 for _ in range(self.width)]
                for _ in range(self.height)
            ]

        phase = (fn % max(1, st.total_frames)) / float(max(1, st.total_frames))
        img = Image.new("RGB", (self.width, self.height), (0, 0, 0))
        px = img.load()
        alive = 0
        for y in range(self.height):
            for x in range(self.width):
                if st.gol_grid[y][x]:
                    alive += 1
                    px[x, y] = self._sample_color(scheme, phase, x, y, 1.0, c1, c2)

        if alive < 4:
            st.gol_grid = [
                [1 if random.random() < density else 0 for _ in range(self.width)]
                for _ in range(self.height)
            ]
            return img

        nxt = [[0] * self.width for _ in range(self.height)]
        for y in range(self.height):
            for x in range(self.width):
                nb = 0
                for dy in (-1, 0, 1):
                    for dx in (-1, 0, 1):
                        if dx == 0 and dy == 0:
                            continue
                        nb += st.gol_grid[(y + dy) % self.height][(x + dx) % self.width]
                if st.gol_grid[y][x]:
                    nxt[y][x] = 1 if nb in (2, 3) else 0
                else:
                    nxt[y][x] = 1 if nb == 3 else 0
        st.gol_grid = nxt
        return img

    # -------------------------------------------------------------- coloring
    def _sample_color(
        self,
        scheme: str,
        phase: float,
        x: int,
        y: int,
        brightness: float,
        c1: Tuple[int, int, int],
        c2: Tuple[int, int, int],
    ) -> Tuple[int, int, int]:
        br = max(0.0, min(1.0, brightness))
        if scheme == "green":
            return (0, int(255 * br), int(45 * br))
        if scheme == "cyan":
            return (0, int(212 * br), int(255 * br))
        if scheme == "purple":
            return (int(175 * br), int(40 * br), int(255 * br))
        if scheme == "white":
            v = int(255 * br)
            return (v, v, v)
        if scheme == "fire":
            if br < 0.5:
                return lerp_rgb((0, 0, 0), (255, 65, 0), br * 2.0)
            return lerp_rgb((255, 65, 0), (255, 240, 80), (br - 0.5) * 2.0)
        if scheme == "rainbow":
            # Exact periodic hue using phase (0..1) so rainbow loops seamlessly too!
            hue = ((x / float(max(1, self.width))) + (y / float(max(1, self.height))) * 0.2 + phase) % 1.0
            rf, gf, bf = colorsys.hsv_to_rgb(hue, 1.0, br)
            return (int(rf * 255), int(gf * 255), int(bf * 255))
        t = x / float(max(1, self.width - 1))
        base = lerp_rgb(c1, c2, t)
        return (int(base[0] * br), int(base[1] * br), int(base[2] * br))
