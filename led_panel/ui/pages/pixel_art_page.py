"""Native Pixel Art Editor + Image/Transparent PNG/GIF Studio Page."""

from __future__ import annotations

import uuid
from collections import deque
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from PIL import Image
from PySide6.QtCore import QPoint, QRect, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QMouseEvent, QPainter, QPen
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ...core.ble_engine import BLEEngine
from ...core.config import ConfigManager
from ...core.paths import get_presets_assets_dir, resolve_asset_path
from ...graphics.image_processor import export_gif, export_png, load_media_frames
from ...graphics.text_renderer import hex_to_rgb, rgb_to_hex
from ..widgets import Card, ColorButton
from .base import StudioPage


def _bresenham(x0: int, y0: int, x1: int, y1: int) -> List[Tuple[int, int]]:
    pts: List[Tuple[int, int]] = []
    dx = abs(x1 - x0)
    dy = -abs(y1 - y0)
    sx = 1 if x0 < x1 else -1
    sy = 1 if y0 < y1 else -1
    err = dx + dy
    x, y = x0, y0
    while True:
        pts.append((x, y))
        if x == x1 and y == y1:
            break
        e2 = 2 * err
        if e2 >= dy:
            err += dy
            x += sx
        if e2 <= dx:
            err += dx
            y += sy
    return pts


class PixelCanvasWidget(QWidget):
    """Zoomed interactive pixel-art drawing canvas with Undo/Redo & shape tools."""

    image_changed = Signal(object)      # PIL.Image
    color_picked = Signal(str)          # #RRGGBB
    cursor_moved = Signal(int, int)     # x, y

    def __init__(self, width: int = 64, height: int = 16, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._cols = width
        self._rows = height
        self._image = Image.new("RGB", (width, height), (0, 0, 0))
        self._tool = "pencil"  # pencil | eraser | fill | picker | line | rect
        self._fg_rgb: Tuple[int, int, int] = (0, 212, 255)
        self._drawing = False
        self._erase_btn = False
        self._start_pt: Optional[Tuple[int, int]] = None
        self._last_pt: Optional[Tuple[int, int]] = None
        self._shape_preview: Optional[Image.Image] = None

        self._undo_stack: List[Image.Image] = []
        self._redo_stack: List[Image.Image] = []

        self.setMouseTracking(True)
        self.setMinimumHeight(210)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def get_image(self) -> Image.Image:
        return self._image.copy()

    def set_image(self, img: Image.Image, push_undo: bool = False) -> None:
        if push_undo:
            self._push_undo()
        rgb = img.convert("RGB")
        self._cols, self._rows = rgb.size
        self._image = rgb.copy()
        self._shape_preview = None
        self.update()
        self.image_changed.emit(self._image.copy())

    def set_tool(self, tool: str) -> None:
        self._tool = tool

    def set_fg_color(self, hex_color: str) -> None:
        self._fg_rgb = hex_to_rgb(hex_color, (0, 212, 255))

    def _push_undo(self) -> None:
        self._undo_stack.append(self._image.copy())
        if len(self._undo_stack) > 40:
            self._undo_stack.pop(0)
        self._redo_stack.clear()

    def undo(self) -> None:
        if not self._undo_stack:
            return
        self._redo_stack.append(self._image.copy())
        self._image = self._undo_stack.pop()
        self._cols, self._rows = self._image.size
        self.update()
        self.image_changed.emit(self._image.copy())

    def redo(self) -> None:
        if not self._redo_stack:
            return
        self._undo_stack.append(self._image.copy())
        self._image = self._redo_stack.pop()
        self._cols, self._rows = self._image.size
        self.update()
        self.image_changed.emit(self._image.copy())

    def clear_canvas(self, bg_hex: str = "#000000") -> None:
        self._push_undo()
        self._image = Image.new("RGB", (self._cols, self._rows), hex_to_rgb(bg_hex, (0, 0, 0)))
        self.update()
        self.image_changed.emit(self._image.copy())

    def flip_horizontal(self) -> None:
        self._push_undo()
        self._image = self._image.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
        self.update()
        self.image_changed.emit(self._image.copy())

    def flip_vertical(self) -> None:
        self._push_undo()
        self._image = self._image.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
        self.update()
        self.image_changed.emit(self._image.copy())

    def shift(self, dx: int, dy: int) -> None:
        self._push_undo()
        out = Image.new("RGB", (self._cols, self._rows), (0, 0, 0))
        src = self._image.load()
        dst = out.load()
        for y in range(self._rows):
            for x in range(self._cols):
                dst[(x + dx) % self._cols, (y + dy) % self._rows] = src[x, y]
        self._image = out
        self.update()
        self.image_changed.emit(self._image.copy())

    # ------------------------------------------------------------ geometry
    def _board_metrics(self) -> Tuple[float, float, float]:
        pad = 6.0
        avail_w = max(1.0, self.width() - pad * 2)
        avail_h = max(1.0, self.height() - pad * 2)
        cell = min(avail_w / max(1, self._cols), avail_h / max(1, self._rows))
        ox = (self.width() - cell * self._cols) * 0.5
        oy = (self.height() - cell * self._rows) * 0.5
        return ox, oy, cell

    def _pos_to_pixel(self, pos: QPoint) -> Optional[Tuple[int, int]]:
        ox, oy, cell = self._board_metrics()
        if cell <= 0:
            return None
        gx = int((pos.x() - ox) // cell)
        gy = int((pos.y() - oy) // cell)
        if 0 <= gx < self._cols and 0 <= gy < self._rows:
            return gx, gy
        return None

    # ---------------------------------------------------------- paint/mouse
    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#090c10"))

        ox, oy, cell = self._board_metrics()
        img = self._shape_preview if self._shape_preview is not None else self._image
        px = img.load()

        for y in range(self._rows):
            ry = int(round(oy + y * cell))
            rh = max(1, int(round(oy + (y + 1) * cell)) - ry)
            for x in range(self._cols):
                rx = int(round(ox + x * cell))
                rw = max(1, int(round(ox + (x + 1) * cell)) - rx)
                r, g, b = px[x, y]
                col = QColor(r, g, b) if (r or g or b) else QColor(14, 18, 24)
                painter.fillRect(QRect(rx, ry, rw, rh), col)

        # Crisp grid lines
        if cell >= 4.0:
            painter.setPen(QPen(QColor(38, 44, 54), 1))
            bx1 = int(round(ox))
            bx2 = int(round(ox + self._cols * cell))
            by1 = int(round(oy))
            by2 = int(round(oy + self._rows * cell))
            for x in range(self._cols + 1):
                lx = int(round(ox + x * cell))
                painter.drawLine(lx, by1, lx, by2)
            for y in range(self._rows + 1):
                ly = int(round(oy + y * cell))
                painter.drawLine(bx1, ly, bx2, ly)

        painter.end()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        pt = self._pos_to_pixel(event.position().toPoint())
        if pt is None:
            return
        x, y = pt
        if event.button() == Qt.MouseButton.RightButton:
            self._push_undo()
            self._drawing = True
            self._erase_btn = True
            self._last_pt = pt
            self._image.putpixel((x, y), (0, 0, 0))
            self.update()
            self.image_changed.emit(self._image.copy())
            return

        if event.button() != Qt.MouseButton.LeftButton:
            return

        self._erase_btn = False
        if self._tool == "picker":
            rgb = self._image.getpixel((x, y))
            hx = rgb_to_hex(rgb)
            self._fg_rgb = rgb
            self.color_picked.emit(hx)
            return

        if self._tool == "fill":
            self._push_undo()
            self._flood_fill(x, y, self._fg_rgb)
            self.update()
            self.image_changed.emit(self._image.copy())
            return

        self._push_undo()
        self._drawing = True
        self._start_pt = pt
        self._last_pt = pt

        if self._tool in ("pencil", "eraser"):
            col = (0, 0, 0) if self._tool == "eraser" else self._fg_rgb
            self._image.putpixel((x, y), col)
            self.update()
            self.image_changed.emit(self._image.copy())

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        pt = self._pos_to_pixel(event.position().toPoint())
        if pt is None:
            return
        self.cursor_moved.emit(pt[0], pt[1])
        if not self._drawing:
            return

        if self._erase_btn or self._tool in ("pencil", "eraser"):
            col = (0, 0, 0) if (self._erase_btn or self._tool == "eraser") else self._fg_rgb
            x0, y0 = self._last_pt or pt
            for px, py in _bresenham(x0, y0, pt[0], pt[1]):
                self._image.putpixel((px, py), col)
            self._last_pt = pt
            self.update()
            self.image_changed.emit(self._image.copy())
        elif self._tool in ("line", "rect") and self._start_pt is not None:
            tmp = self._image.copy()
            self._draw_shape(tmp, self._start_pt, pt, self._fg_rgb)
            self._shape_preview = tmp
            self.update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if not self._drawing:
            return
        if self._shape_preview is not None:
            self._image = self._shape_preview
            self._shape_preview = None
            self.update()
            self.image_changed.emit(self._image.copy())
        self._drawing = False
        self._erase_btn = False
        self._start_pt = None
        self._last_pt = None

    def _draw_shape(
        self,
        img: Image.Image,
        p0: Tuple[int, int],
        p1: Tuple[int, int],
        col: Tuple[int, int, int],
    ) -> None:
        if self._tool == "line":
            for x, y in _bresenham(p0[0], p0[1], p1[0], p1[1]):
                if 0 <= x < self._cols and 0 <= y < self._rows:
                    img.putpixel((x, y), col)
        elif self._tool == "rect":
            x1, x2 = sorted((p0[0], p1[0]))
            y1, y2 = sorted((p0[1], p1[1]))
            for x in range(x1, x2 + 1):
                img.putpixel((x, y1), col)
                img.putpixel((x, y2), col)
            for y in range(y1, y2 + 1):
                img.putpixel((x1, y), col)
                img.putpixel((x2, y), col)

    def _flood_fill(self, sx: int, sy: int, new_col: Tuple[int, int, int]) -> None:
        px = self._image.load()
        target = px[sx, sy]
        if target == new_col:
            return
        q = deque([(sx, sy)])
        while q:
            x, y = q.popleft()
            if px[x, y] != target:
                continue
            px[x, y] = new_col
            for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                if 0 <= nx < self._cols and 0 <= ny < self._rows and px[nx, ny] == target:
                    q.append((nx, ny))


class PixelArtPage(StudioPage):
    page_id = "pixel_art"
    title = "Pixel Art & Gorsel Editoru"
    subtitle = "64x16 piksel cizim, renk paleti, seffaf PNG / GIF ice aktarma, kare zaman cizelgesi ve disa aktarma."

    def __init__(
        self,
        ble: BLEEngine,
        config: ConfigManager,
        get_canvas_size: Callable[[], Tuple[int, int]],
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(ble, config, get_canvas_size, parent)
        self._editing_preset_id: Optional[str] = None
        self._last_imported_path: Optional[str] = None

        w, h = self.canvas_size()
        self._frames: List[Image.Image] = [Image.new("RGB", (w, h), (0, 0, 0))]
        self._durations: List[int] = [120]
        self._current_idx: int = 0

        # --- Tools & Palette Card ---
        tool_card = Card("Cizim Araclari ve Palet")
        trow = QHBoxLayout()
        trow.setSpacing(6)

        self._tool_group = QButtonGroup(self)
        self._tool_group.setExclusive(True)
        for tid, label in (
            ("pencil", "Kalem"),
            ("eraser", "Silgi"),
            ("fill", "Boya Kovasi"),
            ("line", "Cizgi"),
            ("rect", "Dikdortgen"),
            ("picker", "Damlalik"),
        ):
            btn = QPushButton(label)
            btn.setObjectName("ToolButton")
            btn.setCheckable(True)
            btn.clicked.connect(lambda _=False, t=tid: self.canvas.set_tool(t))
            self._tool_group.addButton(btn)
            trow.addWidget(btn)
            if tid == "pencil":
                btn.setChecked(True)

        trow.addSpacing(8)
        self.fg_btn = ColorButton("#00D4FF")
        self.fg_btn.color_changed.connect(self._on_fg_changed)
        trow.addWidget(QLabel("Renk:"))
        trow.addWidget(self.fg_btn)

        trow.addStretch()

        for lbl, fn in (
            ("Geri Al", lambda: self.canvas.undo()),
            ("Yinele", lambda: self.canvas.redo()),
            ("Yatay Ayna", lambda: self.canvas.flip_horizontal()),
            ("Temizle", lambda: self.canvas.clear_canvas()),
        ):
            b = QPushButton(lbl)
            b.clicked.connect(fn)
            trow.addWidget(b)
        tool_card.add_layout(trow)

        # Palette row
        prow = QHBoxLayout()
        prow.setSpacing(5)
        prow.addWidget(QLabel("Palet:"))
        palette = self._config.get("custom_palette") or [
            "#FFFFFF", "#FF0000", "#FF7F00", "#FFFF00",
            "#00FF00", "#00D4FF", "#0055FF", "#9500FF",
            "#FF00AA", "#FF4D6D", "#3FB950", "#000000",
        ]
        for hx in palette:
            sw = QPushButton()
            sw.setFixedSize(22, 22)
            sw.setToolTip(hx)
            sw.setStyleSheet(
                f"QPushButton {{ background:{hx}; border:1px solid #808085; border-radius:4px; padding:0; }}"
                f"QPushButton:hover {{ border:2px solid #ffffff; }}"
            )
            sw.clicked.connect(lambda _=False, c=hx: self._select_palette_color(c))
            prow.addWidget(sw)

        prow.addSpacing(12)
        for lbl, dx, dy in (("◀", -1, 0), ("▶", 1, 0), ("▲", 0, -1), ("▼", 0, 1)):
            sb = QPushButton(lbl)
            sb.setFixedWidth(28)
            sb.setToolTip("Katmani kaydir")
            sb.clicked.connect(lambda _=False, x=dx, y=dy: self.canvas.shift(x, y))
            prow.addWidget(sb)

        prow.addStretch()
        self.coord_lbl = QLabel("X: 0  Y: 0")
        self.coord_lbl.setStyleSheet("color:#b6b6b9; font-family:Consolas,monospace;")
        prow.addWidget(self.coord_lbl)
        tool_card.add_layout(prow)
        self.content_layout().addWidget(tool_card)

        # --- Interactive Pixel Canvas ---
        canvas_card = Card("Piksel Tuvali (Sol Tik: Ciz | Sag Tik: Sil)")
        self.canvas = PixelCanvasWidget(w, h)
        self.canvas.image_changed.connect(self._on_canvas_edited)
        self.canvas.color_picked.connect(self._select_palette_color)
        self.canvas.cursor_moved.connect(lambda x, y: self.coord_lbl.setText(f"X: {x:2d}  Y: {y:2d}"))
        canvas_card.add_widget(self.canvas)

        # Multi-frame timeline bar
        frow = QHBoxLayout()
        self.frame_info_lbl = QLabel("Kare 1 / 1")
        self.frame_info_lbl.setStyleSheet("font-weight:600; color:#e6e6e6;")
        frow.addWidget(self.frame_info_lbl)

        for lbl, fn in (
            ("◀ Onceki", self._prev_frame),
            ("Sonraki ▶", self._next_frame),
            ("+ Bos Kare", self._add_blank_frame),
            ("+ Cogalt", self._duplicate_frame),
            ("Kareyi Sil", self._delete_frame),
        ):
            b = QPushButton(lbl)
            b.clicked.connect(fn)
            frow.addWidget(b)

        frow.addSpacing(8)
        frow.addWidget(QLabel("Sure:"))
        self.dur_spin = QSpinBox()
        self.dur_spin.setRange(30, 5000)
        self.dur_spin.setSingleStep(20)
        self.dur_spin.setValue(120)
        self.dur_spin.setSuffix(" ms")
        self.dur_spin.valueChanged.connect(self._on_duration_changed)
        frow.addWidget(self.dur_spin)

        self.play_preview_btn = QPushButton("Animasyonu Onizle")
        self.play_preview_btn.clicked.connect(self._preview_all_frames)
        frow.addWidget(self.play_preview_btn)
        frow.addStretch()
        canvas_card.add_layout(frow)
        self.content_layout().addWidget(canvas_card)

        # --- Image / Transparent PNG / GIF Import Card ---
        imp_card = Card("Gorsel / Seffaf PNG / GIF Ice Aktar")
        irow = QHBoxLayout()
        import_btn = QPushButton("Gorsel / GIF Ac...")
        import_btn.clicked.connect(self._import_media)
        irow.addWidget(import_btn)

        irow.addWidget(QLabel("Olcekleme:"))
        self.scale_mode_combo = QComboBox()
        self.scale_mode_combo.addItem("Tam Ekran Doldur (Crop)", "crop")
        self.scale_mode_combo.addItem("Tam Ekran Yay (Stretch)", "stretch")
        self.scale_mode_combo.addItem("Orantili Sigdir (Fit)", "fit")
        self.scale_mode_combo.currentIndexChanged.connect(self._reapply_last_import)
        irow.addWidget(self.scale_mode_combo)

        irow.addWidget(QLabel("Filtre:"))
        self.resample_combo = QComboBox()
        self.resample_combo.addItem("Piksel Keskin (Nearest)", "nearest")
        self.resample_combo.addItem("Yumusak (Lanczos)", "lanczos")
        self.resample_combo.currentIndexChanged.connect(self._reapply_last_import)
        irow.addWidget(self.resample_combo)

        irow.addWidget(QLabel("Seffaf Zemin:"))
        self.transp_bg_btn = ColorButton("#000000")
        self.transp_bg_btn.color_changed.connect(self._reapply_last_import)
        irow.addWidget(self.transp_bg_btn)
        irow.addStretch()
        imp_card.add_layout(irow)
        self.content_layout().addWidget(imp_card)

        # --- Actions ---
        act = QHBoxLayout()
        self.send_btn = QPushButton("Panele Gonder")
        self.send_btn.setObjectName("PrimaryButton")
        self.send_btn.clicked.connect(self.send_to_panel)
        act.addWidget(self.send_btn)

        self.live_paint_chk = QCheckBox("Canli Cizim (Cizerken Panele Gonder)")
        act.addWidget(self.live_paint_chk)

        save_preset_btn = QPushButton("Preset Kaydet")
        save_preset_btn.clicked.connect(self._save_preset)
        act.addWidget(save_preset_btn)

        exp_png_btn = QPushButton("PNG Kaydet")
        exp_png_btn.clicked.connect(self._export_png)
        act.addWidget(exp_png_btn)

        exp_gif_btn = QPushButton("GIF Kaydet")
        exp_gif_btn.clicked.connect(self._export_gif)
        act.addWidget(exp_gif_btn)
        act.addStretch()
        self.content_layout().addLayout(act)

        self.finish_layout()
        self.on_connection_changed(self._ble.is_connected)

    # --------------------------------------------------------------- helpers
    def _select_palette_color(self, hex_color: str) -> None:
        self.fg_btn.set_color(hex_color)
        self.canvas.set_fg_color(hex_color)

    def _on_fg_changed(self, hex_color: str) -> None:
        self.canvas.set_fg_color(hex_color)

    def _on_canvas_edited(self, img: Image.Image) -> None:
        self._frames[self._current_idx] = img.copy()
        self.preview_frame_ready.emit(img)
        if self.live_paint_chk.isChecked() and self._ble.is_connected:
            self._ble.send_pil_image(img, temp_name="panel_paint.png", coalesce=True)

    def _update_frame_ui(self) -> None:
        total = len(self._frames)
        self._current_idx = max(0, min(total - 1, self._current_idx))
        self.frame_info_lbl.setText(f"Kare {self._current_idx + 1} / {total}")
        self.dur_spin.blockSignals(True)
        self.dur_spin.setValue(self._durations[self._current_idx])
        self.dur_spin.blockSignals(False)
        self.canvas.set_image(self._frames[self._current_idx], push_undo=False)

    def _prev_frame(self) -> None:
        if len(self._frames) > 1:
            self._current_idx = (self._current_idx - 1) % len(self._frames)
            self._update_frame_ui()

    def _next_frame(self) -> None:
        if len(self._frames) > 1:
            self._current_idx = (self._current_idx + 1) % len(self._frames)
            self._update_frame_ui()

    def _add_blank_frame(self) -> None:
        w, h = self.canvas_size()
        self._frames.insert(self._current_idx + 1, Image.new("RGB", (w, h), (0, 0, 0)))
        self._durations.insert(self._current_idx + 1, self.dur_spin.value())
        self._current_idx += 1
        self._update_frame_ui()

    def _duplicate_frame(self) -> None:
        self._frames.insert(self._current_idx + 1, self._frames[self._current_idx].copy())
        self._durations.insert(self._current_idx + 1, self._durations[self._current_idx])
        self._current_idx += 1
        self._update_frame_ui()

    def _delete_frame(self) -> None:
        if len(self._frames) <= 1:
            self.canvas.clear_canvas()
            return
        self._frames.pop(self._current_idx)
        self._durations.pop(self._current_idx)
        self._current_idx = max(0, self._current_idx - 1)
        self._update_frame_ui()

    def _on_duration_changed(self, val: int) -> None:
        self._durations[self._current_idx] = val

    def _preview_all_frames(self) -> None:
        if len(self._frames) == 1:
            self.preview_frame_ready.emit(self._frames[0])
        else:
            self.preview_animation_ready.emit(list(self._frames), list(self._durations))

    # ------------------------------------------------------------ import/out
    def _load_import_file(self, path: str) -> None:
        try:
            w, h = self.canvas_size()
            frames, durs = load_media_frames(
                path,
                target_w=w,
                target_h=h,
                scale_mode=self.scale_mode_combo.currentData() or "crop",
                resample_mode=self.resample_combo.currentData() or "nearest",
                bg_hex=self.transp_bg_btn.color,
            )
            self._last_imported_path = path
            self._frames = frames
            self._durations = durs
            self._current_idx = 0
            self._update_frame_ui()
            if len(frames) > 1:
                self.preview_animation_ready.emit(list(frames), list(durs))
            self.status_message.emit(
                f"Ice aktarildi: {Path(path).name} ({len(frames)} kare, {w}x{h})", "ok"
            )
        except Exception as exc:
            self.status_message.emit(f"Gorsel yuklenemedi: {exc}", "error")

    def _reapply_last_import(self) -> None:
        if self._last_imported_path and Path(self._last_imported_path).is_file():
            self._load_import_file(self._last_imported_path)

    def _import_media(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Gorsel veya GIF Sec",
            "",
            "Gorseller (*.png *.gif *.jpg *.jpeg *.bmp *.webp);;Tum Dosyalar (*.*)",
        )
        if not path:
            return
        self._load_import_file(path)

    def send_to_panel(self) -> bool:
        if not self._ble.is_connected:
            self.status_message.emit("Once Bluetooth cihazina baglanin.", "warn")
            return False
        if len(self._frames) == 1:
            self.preview_frame_ready.emit(self._frames[0])
            self._ble.send_pil_image(self._frames[0], temp_name="panel_pixelart.png")
            self.status_message.emit("Pixel Art gorseli panele gonderildi.", "ok")
        else:
            self.preview_animation_ready.emit(list(self._frames), list(self._durations))
            self._ble.send_gif_frames(
                self._frames, durations_ms=self._durations, temp_name="panel_pixelart.gif"
            )
            self.status_message.emit(
                f"Animasyonlu Pixel Art ({len(self._frames)} kare GIF) panele yuklendi.", "ok"
            )
        return True

    def _export_png(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "PNG Kaydet", "panel_pixelart.png", "PNG (*.png)")
        if not path:
            return
        export_png(self._frames[self._current_idx], path)
        self.status_message.emit(f"PNG kaydedildi: {path}", "ok")

    def _export_gif(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "GIF Kaydet", "panel_pixelart.gif", "GIF (*.gif)")
        if not path:
            return
        export_gif(self._frames, path, durations_ms=self._durations)
        self.status_message.emit(f"GIF kaydedildi: {path}", "ok")

    def _save_preset(self) -> None:
        name, ok = QInputDialog.getText(
            self, "Preset Kaydet", "Preset adi:", text="Pixel Art Tasarim"
        )
        if not ok or not name.strip():
            return
        media_dir = get_presets_assets_dir()
        is_anim = len(self._frames) > 1
        ext = "gif" if is_anim else "png"
        fname = f"art_{uuid.uuid4().hex[:10]}.{ext}"
        dest = media_dir / fname
        if is_anim:
            export_gif(self._frames, dest, durations_ms=self._durations)
        else:
            export_png(self._frames[0], dest)

        self._config.upsert_preset(
            name=name.strip(),
            preset_type="pixel_art",
            data={"media_file": f"media/{fname}", "is_gif": is_anim},
            preset_id=self._editing_preset_id,
        )
        self._editing_preset_id = None
        self.presets_changed.emit()
        self.status_message.emit(f"Pixel Art preseti kaydedildi: {name.strip()}", "ok")

    # ------------------------------------------------------------- lifecycle
    def on_shown(self) -> None:
        w, h = self.canvas_size()
        if self._frames and self._frames[0].size != (w, h):
            if self._last_imported_path and Path(self._last_imported_path).is_file():
                self._reapply_last_import()
                return
            if len(self._frames) == 1 and self._frames[0].getbbox() is None:
                self._frames[0] = Image.new("RGB", (w, h), (0, 0, 0))
                self._update_frame_ui()
        self._preview_all_frames()

    def on_connection_changed(self, connected: bool) -> None:
        self.send_btn.setEnabled(connected)

    def _load_from_preset(self, preset: Dict[str, Any]) -> bool:
        data = preset.get("data", {})
        rel = data.get("media_file", "")
        if not rel:
            return False
        resolved = resolve_asset_path(rel)
        if not resolved.exists():
            self.status_message.emit(f"Preset dosyasi bulunamadi: {rel}", "error")
            return False
        w, h = self.canvas_size()
        frames, durs = load_media_frames(resolved, target_w=w, target_h=h, scale_mode="fit")
        self._frames = frames
        self._durations = durs
        self._current_idx = 0
        self._update_frame_ui()
        return True

    def load_preset_for_edit(self, preset: Dict[str, Any]) -> None:
        self._editing_preset_id = preset.get("id")
        self._load_from_preset(preset)

    def execute_preset(self, preset: Dict[str, Any], send_to_panel: bool = True) -> bool:
        if not self._load_from_preset(preset):
            return False
        if send_to_panel:
            return self.send_to_panel()
        self._preview_all_frames()
        return True
