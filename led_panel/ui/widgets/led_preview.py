"""Realistic 64x16 (or 32x16) RGB LED matrix live preview widget.

Renders crisp circular LED diodes (or square pixels) with realistic unlit-LED
matrix dots, hardware bezel framing, and smooth built-in multi-frame animation
playback so the user sees exact output before sending to the physical panel.
"""

from __future__ import annotations

from typing import List, Optional, Tuple

from PIL import Image
from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QBrush, QColor, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget


class LedMatrixPreview(QWidget):
    """High-contrast 64x16 RGB LED matrix simulator widget."""

    def __init__(
        self,
        width: int = 64,
        height: int = 16,
        led_style: str = "dots",
        show_grid: bool = True,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._cols = width
        self._rows = height
        self._led_style = led_style  # "dots" | "squares"
        self._show_grid = show_grid
        self._frames: List[Image.Image] = [Image.new("RGB", (width, height), (0, 0, 0))]
        self._durations: List[int] = [100]
        self._frame_idx: int = 0
        self._pixel_cache: List[Tuple[int, int, int]] = [(0, 0, 0)] * (width * height)

        self._anim_timer = QTimer(self)
        self._anim_timer.setSingleShot(True)
        self._anim_timer.timeout.connect(self._advance_frame)

        self.setMinimumHeight(96)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_style(self, led_style: str, show_grid: bool) -> None:
        self._led_style = led_style
        self._show_grid = show_grid
        self.update()

    def set_frame(self, img: Image.Image) -> None:
        """Display a single static PIL Image frame."""
        self._anim_timer.stop()
        rgb = img.convert("RGB")
        self._cols, self._rows = rgb.size
        self._frames = [rgb]
        self._durations = [100]
        self._frame_idx = 0
        self._refresh_cache(rgb)
        self.update()

    def set_animation(
        self,
        frames: List[Image.Image],
        durations_ms: List[int] | int = 100,
    ) -> None:
        """Play a looping multi-frame animation in the live preview."""
        self._anim_timer.stop()
        if not frames:
            return
        self._frames = [f.convert("RGB") for f in frames]
        self._cols, self._rows = self._frames[0].size
        if isinstance(durations_ms, int):
            self._durations = [max(25, durations_ms)] * len(self._frames)
        else:
            self._durations = [max(25, int(d)) for d in durations_ms]
            while len(self._durations) < len(self._frames):
                self._durations.append(100)
        self._frame_idx = 0
        self._refresh_cache(self._frames[0])
        self.update()
        if len(self._frames) > 1:
            self._anim_timer.start(self._durations[0])

    def stop_animation(self) -> None:
        self._anim_timer.stop()

    def get_current_frames(self) -> Tuple[List[Image.Image], List[int]]:
        return list(self._frames), list(self._durations)

    def _advance_frame(self) -> None:
        if len(self._frames) <= 1:
            return
        self._frame_idx = (self._frame_idx + 1) % len(self._frames)
        self._refresh_cache(self._frames[self._frame_idx])
        self.update()
        self._anim_timer.start(self._durations[self._frame_idx])

    def _refresh_cache(self, rgb: Image.Image) -> None:
        self._pixel_cache = list(rgb.getdata())

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, self._led_style == "dots")

        w = self.width()
        h = self.height()

        # Outer bezel background
        bezel_pad = 6
        avail_w = max(1, w - bezel_pad * 2)
        avail_h = max(1, h - bezel_pad * 2)

        cell = min(avail_w / max(1, self._cols), avail_h / max(1, self._rows))
        board_w = cell * self._cols
        board_h = cell * self._rows
        ox = (w - board_w) * 0.5
        oy = (h - board_h) * 0.5

        # Hardware panel chassis
        chassis = QRectF(ox - 5, oy - 5, board_w + 10, board_h + 10)
        painter.setPen(QPen(QColor("#2c3440"), 1.5))
        painter.setBrush(QBrush(QColor("#05070a")))
        painter.drawRoundedRect(chassis, 7, 7)

        # Draw each LED diode
        gap = max(0.8, cell * 0.16) if self._show_grid else 0.0
        led_size = max(1.0, cell - gap)
        unlit_color = QColor(18, 22, 28)

        pixels = self._pixel_cache
        cols = self._cols
        rows = self._rows
        is_dots = self._led_style == "dots"

        painter.setPen(Qt.PenStyle.NoPen)
        for y in range(rows):
            row_offset = y * cols
            py = oy + y * cell + gap * 0.5
            for x in range(cols):
                r, g, b = pixels[row_offset + x]
                px = ox + x * cell + gap * 0.5
                rect = QRectF(px, py, led_size, led_size)
                if r == 0 and g == 0 and b == 0:
                    painter.setBrush(unlit_color)
                    if is_dots:
                        painter.drawEllipse(rect)
                    else:
                        painter.drawRect(rect)
                else:
                    # Subtle glow halo for lit LEDs when cell is large enough
                    if cell >= 5.5:
                        glow = QColor(r, g, b, 55)
                        painter.setBrush(glow)
                        painter.drawEllipse(rect.adjusted(-1.2, -1.2, 1.2, 1.2))
                    painter.setBrush(QColor(r, g, b))
                    if is_dots:
                        painter.drawEllipse(rect)
                    else:
                        painter.drawRect(rect)

        painter.end()
