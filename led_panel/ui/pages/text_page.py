"""Advanced Text Editor Studio Page."""

from __future__ import annotations

from typing import Any, Callable, Dict, Optional, Tuple

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFormLayout,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QPushButton,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ...core.ble_engine import BLEEngine
from ...core.config import ConfigManager
from ...graphics.image_processor import export_gif, export_png
from ...graphics.pixel_fonts import discover_system_fonts, list_pixel_font_names
from ...graphics.text_renderer import (
    TextStyleConfig,
    render_static_text_frame,
    render_text_animation_frames,
)
from ..widgets import Card, ColorButton
from .base import StudioPage

ANIM_CHOICES = [
    ("static", "Sabit"),
    ("scroll_left", "Sola Kaydir"),
    ("scroll_right", "Saga Kaydir"),
    ("scroll_up", "Yukari Kaydir"),
    ("scroll_down", "Asagi Kaydir"),
    ("bounce", "Yansit (Bounce)"),
    ("blink", "Yanip Son (Blink)"),
]

COLOR_MODES = [
    ("solid", "Tek Renk (RGB)"),
    ("gradient", "Gradient (Iki Renk)"),
    ("rainbow", "Gokkusagi (Rainbow)"),
]

GRADIENT_DIRS = [
    ("horizontal", "Yatay"),
    ("vertical", "Dikey"),
    ("diagonal", "Capraz"),
]

SEND_MODES = [
    ("gif", "Piksel-Hassas GIF / PNG (Onerilen — Gradient & Ozel Font)"),
    ("hardware", "Panel Dahili Metin Komutu (send_text)"),
]


class TextPage(StudioPage):
    page_id = "text"
    title = "Metin Editoru"
    subtitle = "Ozel piksel fontlar, sistem fontlari, RGB gradient, konumlandirma ve kaydirma efektleri."

    def __init__(
        self,
        ble: BLEEngine,
        config: ConfigManager,
        get_canvas_size: Callable[[], Tuple[int, int]],
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(ble, config, get_canvas_size, parent)
        self._editing_preset_id: Optional[str] = None
        self._sys_fonts = discover_system_fonts()

        # Debounce preview generation so typing or dragging sliders never freezes the UI
        self._preview_debounce = QTimer(self)
        self._preview_debounce.setSingleShot(True)
        self._preview_debounce.setInterval(90)
        self._preview_debounce.timeout.connect(self._render_preview_now)

        # --- Message Card ---
        msg_card = Card("Metin Icerigi")
        self.text_edit = QLineEdit("HELLO LED")
        self.text_edit.setPlaceholderText("LED panelde gorunecek metni yazin...")
        self.text_edit.textChanged.connect(self._refresh_preview)
        msg_card.add_widget(self.text_edit)
        self.content_layout().addWidget(msg_card)

        # --- Two-column Grid for Font & Colors ---
        mid_row = QHBoxLayout()
        mid_row.setSpacing(12)

        # Left: Font & Layout
        font_card = Card("Font ve Konumlandirma")
        fform = QFormLayout()
        fform.setHorizontalSpacing(10)
        fform.setVerticalSpacing(8)

        self.font_type_combo = QComboBox()
        self.font_type_combo.addItem("Dahili Piksel Fontlar", "pixel")
        self.font_type_combo.addItem("Sistem Fontlari (TTF)", "ttf")
        self.font_type_combo.currentIndexChanged.connect(self._on_font_type_changed)
        fform.addRow("Font Turu", self.font_type_combo)

        self.font_name_combo = QComboBox()
        self.font_name_combo.currentIndexChanged.connect(self._refresh_preview)
        fform.addRow("Font", self.font_name_combo)

        size_row = QHBoxLayout()
        self.size_spin = QSpinBox()
        self.size_spin.setRange(1, 3)
        self.size_spin.setValue(1)
        self.size_spin.valueChanged.connect(self._refresh_preview)
        self.size_lbl = QLabel("Olcek (1-3x)")
        size_row.addWidget(self.size_spin)
        size_row.addWidget(self.size_lbl)
        size_row.addStretch()
        fform.addRow("Boyut", size_row)

        self.spacing_spin = QSpinBox()
        self.spacing_spin.setRange(-1, 8)
        self.spacing_spin.setValue(1)
        self.spacing_spin.setSuffix(" px")
        self.spacing_spin.valueChanged.connect(self._refresh_preview)
        fform.addRow("Karakter Araligi", self.spacing_spin)

        self.align_combo = QComboBox()
        self.align_combo.addItem("Ortala", "center")
        self.align_combo.addItem("Sola Yasla", "left")
        self.align_combo.addItem("Saga Yasla", "right")
        self.align_combo.currentIndexChanged.connect(self._refresh_preview)
        fform.addRow("Hizalama", self.align_combo)

        pos_row = QHBoxLayout()
        pos_row.addWidget(QLabel("X:"))
        self.offset_x_spin = QSpinBox()
        self.offset_x_spin.setRange(-64, 64)
        self.offset_x_spin.valueChanged.connect(self._refresh_preview)
        pos_row.addWidget(self.offset_x_spin)
        pos_row.addWidget(QLabel("Y:"))
        self.offset_y_spin = QSpinBox()
        self.offset_y_spin.setRange(-16, 16)
        self.offset_y_spin.valueChanged.connect(self._refresh_preview)
        pos_row.addWidget(self.offset_y_spin)
        reset_pos = QPushButton("Sifirla")
        reset_pos.clicked.connect(self._reset_offsets)
        pos_row.addWidget(reset_pos)
        fform.addRow("Konum", pos_row)

        font_card.add_layout(fform)
        mid_row.addWidget(font_card, 1)

        # Right: Colors & Animation
        style_card = Card("Renkler ve Kaydirma")
        sform = QFormLayout()
        sform.setHorizontalSpacing(10)
        sform.setVerticalSpacing(8)

        self.color_mode_combo = QComboBox()
        for key, lbl in COLOR_MODES:
            self.color_mode_combo.addItem(lbl, key)
        self.color_mode_combo.currentIndexChanged.connect(self._on_color_mode_changed)
        sform.addRow("Renk Modu", self.color_mode_combo)

        col_row = QHBoxLayout()
        col_row.addWidget(QLabel("Renk 1:"))
        self.color1_btn = ColorButton("#00D4FF")
        self.color1_btn.color_changed.connect(self._refresh_preview)
        col_row.addWidget(self.color1_btn)

        self.color2_lbl = QLabel("Renk 2:")
        col_row.addWidget(self.color2_lbl)
        self.color2_btn = ColorButton("#9500FF")
        self.color2_btn.color_changed.connect(self._refresh_preview)
        col_row.addWidget(self.color2_btn)
        col_row.addStretch()
        sform.addRow("Metin Rengi", col_row)

        self.grad_dir_combo = QComboBox()
        for key, lbl in GRADIENT_DIRS:
            self.grad_dir_combo.addItem(lbl, key)
        self.grad_dir_combo.currentIndexChanged.connect(self._refresh_preview)
        sform.addRow("Gradient Yonu", self.grad_dir_combo)

        bg_row = QHBoxLayout()
        self.bg_btn = ColorButton("#000000")
        self.bg_btn.color_changed.connect(self._refresh_preview)
        bg_row.addWidget(self.bg_btn)
        bg_row.addStretch()
        sform.addRow("Arka Plan", bg_row)

        self.anim_combo = QComboBox()
        for key, lbl in ANIM_CHOICES:
            self.anim_combo.addItem(lbl, key)
        self.anim_combo.currentIndexChanged.connect(self._refresh_preview)
        sform.addRow("Efekt / Yon", self.anim_combo)

        spd_row = QHBoxLayout()
        self.speed_slider = QSlider(Qt.Orientation.Horizontal)
        self.speed_slider.setRange(1, 100)
        self.speed_slider.setValue(60)
        self.speed_slider.valueChanged.connect(self._on_speed_changed)
        self.speed_lbl = QLabel("60")
        self.speed_lbl.setFixedWidth(28)
        spd_row.addWidget(self.speed_slider, 1)
        spd_row.addWidget(self.speed_lbl)
        sform.addRow("Hiz", spd_row)

        self.send_mode_combo = QComboBox()
        for key, lbl in SEND_MODES:
            self.send_mode_combo.addItem(lbl, key)
        sform.addRow("Gonderim Yolu", self.send_mode_combo)

        style_card.add_layout(sform)
        mid_row.addWidget(style_card, 1)

        self.content_layout().addLayout(mid_row)

        # --- Actions ---
        act_row = QHBoxLayout()
        self.send_btn = QPushButton("Panele Gonder")
        self.send_btn.setObjectName("PrimaryButton")
        self.send_btn.clicked.connect(self.send_to_panel)
        act_row.addWidget(self.send_btn)

        self.save_preset_btn = QPushButton("Preset Kaydet")
        self.save_preset_btn.clicked.connect(self._save_preset)
        act_row.addWidget(self.save_preset_btn)

        export_png_btn = QPushButton("PNG Disa Aktar")
        export_png_btn.clicked.connect(self._export_png)
        act_row.addWidget(export_png_btn)

        export_gif_btn = QPushButton("GIF Disa Aktar")
        export_gif_btn.clicked.connect(self._export_gif)
        act_row.addWidget(export_gif_btn)

        act_row.addStretch()
        self.content_layout().addLayout(act_row)
        self.finish_layout()

        self._populate_font_list("pixel")
        self._on_color_mode_changed()
        self.on_connection_changed(self._ble.is_connected)

    # ------------------------------------------------------------ ui helpers
    def _populate_font_list(self, font_type: str, select_name: str = "") -> None:
        self.font_name_combo.blockSignals(True)
        self.font_name_combo.clear()
        if font_type == "ttf":
            for name in self._sys_fonts.keys():
                self.font_name_combo.addItem(name, name)
            self.size_spin.blockSignals(True)
            self.size_spin.setRange(7, 18)
            self.size_spin.setValue(12)
            self.size_spin.blockSignals(False)
            self.size_lbl.setText("pt (7-18)")
        else:
            for name in list_pixel_font_names():
                self.font_name_combo.addItem(name, name)
            self.size_spin.blockSignals(True)
            self.size_spin.setRange(1, 3)
            self.size_spin.setValue(1)
            self.size_spin.blockSignals(False)
            self.size_lbl.setText("x piksel olcegi")
            if not select_name:
                select_name = "5x7 Classic"

        if select_name:
            idx = self.font_name_combo.findData(select_name)
            if idx >= 0:
                self.font_name_combo.setCurrentIndex(idx)
        self.font_name_combo.blockSignals(False)

    def _on_font_type_changed(self) -> None:
        ftype = self.font_type_combo.currentData()
        self._populate_font_list(ftype)
        self._refresh_preview()

    def _on_color_mode_changed(self) -> None:
        mode = self.color_mode_combo.currentData()
        is_grad = mode == "gradient"
        self.color2_lbl.setVisible(is_grad)
        self.color2_btn.setVisible(is_grad)
        self.grad_dir_combo.setEnabled(is_grad)
        self._refresh_preview()

    def _on_speed_changed(self, val: int) -> None:
        self.speed_lbl.setText(str(val))
        self._refresh_preview()

    def _reset_offsets(self) -> None:
        self.offset_x_spin.setValue(0)
        self.offset_y_spin.setValue(0)

    def _gather_config(self) -> TextStyleConfig:
        ftype = self.font_type_combo.currentData() or "pixel"
        return TextStyleConfig(
            text=self.text_edit.text() or " ",
            font_type=ftype,
            font_name=self.font_name_combo.currentData() or "5x7 Classic",
            font_size=self.size_spin.value() if ftype == "ttf" else 12,
            pixel_scale=self.size_spin.value() if ftype == "pixel" else 1,
            letter_spacing=self.spacing_spin.value(),
            offset_x=self.offset_x_spin.value(),
            offset_y=self.offset_y_spin.value(),
            align=self.align_combo.currentData() or "center",
            color_mode=self.color_mode_combo.currentData() or "solid",
            color1=self.color1_btn.color,
            color2=self.color2_btn.color,
            gradient_dir=self.grad_dir_combo.currentData() or "horizontal",
            bg_color=self.bg_btn.color,
            animation=self.anim_combo.currentData() or "static",
            speed=self.speed_slider.value(),
            send_mode=self.send_mode_combo.currentData() or "gif",
        )

    def _apply_config(self, cfg: TextStyleConfig) -> None:
        self.text_edit.blockSignals(True)
        self.text_edit.setText(cfg.text)
        self.text_edit.blockSignals(False)

        idx = self.font_type_combo.findData(cfg.font_type)
        if idx >= 0:
            self.font_type_combo.blockSignals(True)
            self.font_type_combo.setCurrentIndex(idx)
            self.font_type_combo.blockSignals(False)
        self._populate_font_list(cfg.font_type, cfg.font_name)

        self.size_spin.blockSignals(True)
        self.size_spin.setValue(cfg.font_size if cfg.font_type == "ttf" else cfg.pixel_scale)
        self.size_spin.blockSignals(False)

        self.spacing_spin.setValue(cfg.letter_spacing)
        self.offset_x_spin.setValue(cfg.offset_x)
        self.offset_y_spin.setValue(cfg.offset_y)

        for combo, val in (
            (self.align_combo, cfg.align),
            (self.color_mode_combo, cfg.color_mode),
            (self.grad_dir_combo, cfg.gradient_dir),
            (self.anim_combo, cfg.animation),
            (self.send_mode_combo, cfg.send_mode),
        ):
            i = combo.findData(val)
            if i >= 0:
                combo.setCurrentIndex(i)

        self.color1_btn.set_color(cfg.color1)
        self.color2_btn.set_color(cfg.color2)
        self.bg_btn.set_color(cfg.bg_color)
        self.speed_slider.setValue(cfg.speed)
        self._on_color_mode_changed()

    def _refresh_preview(self) -> None:
        self._preview_debounce.start()

    def _render_preview_now(self) -> None:
        cfg = self._gather_config()
        w, h = self.canvas_size()
        frames, dur = render_text_animation_frames(cfg, width=w, height=h)
        if len(frames) == 1:
            self.preview_frame_ready.emit(frames[0])
        else:
            self.preview_animation_ready.emit(frames, dur)

    # ------------------------------------------------------------ panel send
    def send_to_panel(self) -> bool:
        cfg = self._gather_config()
        w, h = self.canvas_size()
        frames, dur = render_text_animation_frames(cfg, width=w, height=h)
        if len(frames) == 1:
            self.preview_frame_ready.emit(frames[0])
        else:
            self.preview_animation_ready.emit(frames, dur)

        if not self._ble.is_connected:
            self.status_message.emit("Panele gondermek icin once Bluetooth baglantisi kurun.", "warn")
            return False

        if cfg.send_mode == "hardware":
            anim_map = {
                "static": 0,
                "scroll_left": 1,
                "scroll_right": 2,
                "blink": 5,
            }
            hw_anim = anim_map.get(cfg.animation, 1)
            self._ble.send_text(
                cfg.text.strip() or " ",
                color=cfg.color1,
                bg_color=cfg.bg_color if cfg.bg_color != "#000000" else None,
                animation=hw_anim,
                speed=cfg.speed,
                rainbow_mode=1 if cfg.color_mode == "rainbow" else 0,
                char_height=h,
            )
            self.status_message.emit("Metin panel dahili komutuyla gonderildi.", "ok")
            return True

        # Pixel-perfect PNG / panel-native GIF upload (zero ongoing BLE traffic!)
        if len(frames) == 1:
            self._ble.send_pil_image(frames[0], temp_name="panel_text.png")
            self.status_message.emit("Metin gorseli panele gonderildi.", "ok")
        else:
            self._ble.send_gif_frames(frames, durations_ms=dur, temp_name="panel_text.gif")
            self.status_message.emit(
                f"Animasyonlu metin ({len(frames)} kare GIF) panele yuklendi.", "ok"
            )
        return True

    # --------------------------------------------------------- export/preset
    def _export_png(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "PNG Kaydet", "panel_metin.png", "PNG (*.png)")
        if not path:
            return
        w, h = self.canvas_size()
        frame = render_static_text_frame(self._gather_config(), width=w, height=h)
        export_png(frame, path, upscale=1)
        self.status_message.emit(f"PNG kaydedildi: {path}", "ok")

    def _export_gif(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "GIF Kaydet", "panel_metin.gif", "GIF (*.gif)")
        if not path:
            return
        w, h = self.canvas_size()
        frames, dur = render_text_animation_frames(self._gather_config(), width=w, height=h)
        export_gif(frames, path, durations_ms=dur, upscale=1)
        self.status_message.emit(f"GIF kaydedildi ({len(frames)} kare): {path}", "ok")

    def _save_preset(self) -> None:
        cfg = self._gather_config()
        default_name = cfg.text.strip()[:24] or "Metin Preseti"
        name, ok = QInputDialog.getText(self, "Preset Kaydet", "Preset adi:", text=default_name)
        if not ok or not name.strip():
            return
        self._config.upsert_preset(
            name=name.strip(),
            preset_type="text",
            data=cfg.to_dict(),
            preset_id=self._editing_preset_id,
        )
        self._editing_preset_id = None
        self.presets_changed.emit()
        self.status_message.emit(f"Preset kaydedildi: {name.strip()}", "ok")

    # ------------------------------------------------------------- lifecycle
    def on_shown(self) -> None:
        self._refresh_preview()

    def on_connection_changed(self, connected: bool) -> None:
        self.send_btn.setEnabled(connected)

    def load_preset_for_edit(self, preset: Dict[str, Any]) -> None:
        self._editing_preset_id = preset.get("id")
        cfg = TextStyleConfig.from_dict(preset.get("data", {}))
        self._apply_config(cfg)
        self._refresh_preview()

    def execute_preset(self, preset: Dict[str, Any], send_to_panel: bool = True) -> bool:
        cfg = TextStyleConfig.from_dict(preset.get("data", {}))
        self._apply_config(cfg)
        if send_to_panel:
            return self.send_to_panel()
        self._refresh_preview()
        return True
