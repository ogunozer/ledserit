"""Advanced Clock Designer Page (Custom Software Clock + Panel Built-in Clock)."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Callable, Dict, List, Optional, Tuple

from PySide6.QtCore import QDate, Qt, QTimer
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDateEdit,
    QFileDialog,
    QFormLayout,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QPushButton,
    QRadioButton,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ...core.ble_engine import BLEEngine
from ...core.config import ConfigManager
from ...graphics.clock_renderer import (
    CLOCK_LAYOUTS,
    ClockDesignConfig,
    render_clock_frame,
)
from ...graphics.image_processor import export_png
from ...graphics.pixel_fonts import list_pixel_font_names
from ...graphics.text_renderer import (
    TextStyleConfig,
    render_text_animation_frames,
)
from ..widgets import Card, ColorButton
from .base import StudioPage

SEPARATORS = [
    (":", "Iki Nokta (:)"),
    (".", "Nokta (.)"),
    ("-", "Tire (-)"),
    ("/", "Egik Cizgi (/)"),
    (" ", "Bosluk ( )"),
]

CHAR_SLOT_LABELS = ["S1", "S2", "Ay1", "D1", "D2", "Ay2", "Sn1", "Sn2"]


class ClockPage(StudioPage):
    page_id = "clock"
    title = "Saat Tasarimcisi"
    subtitle = "Kompakt saat/tarih duzenleri, yanip sonen ayrac, karakter bazli RGB renkler veya panelin dahili saati."

    def __init__(
        self,
        ble: BLEEngine,
        config: ConfigManager,
        get_canvas_size: Callable[[], Tuple[int, int]],
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(ble, config, get_canvas_size, parent)
        self._editing_preset_id: Optional[str] = None
        self._blink_on: bool = True
        self._live_sending: bool = False
        self._last_sent_bytes: Optional[bytes] = None
        self._page_visible: bool = False

        # Preview timer (updates preview smoothly every 500ms while visible or live)
        self._clock_timer = QTimer(self)
        self._clock_timer.setInterval(500)
        self._clock_timer.timeout.connect(self._on_tick)

        # --- Mode selector ---
        mode_card = Card("Saat / Sayac Modu")
        mrow = QHBoxLayout()
        self.sw_radio = QRadioButton("Ozel Saat Tasarimcisi")
        self.hw_radio = QRadioButton("Panel Dahili Saati (0–8)")
        self.cnt_radio = QRadioButton("Gun Sayaci / Geri Sayim")
        mrow.addWidget(self.sw_radio)
        mrow.addWidget(self.hw_radio)
        mrow.addWidget(self.cnt_radio)
        mrow.addStretch()
        mode_card.add_layout(mrow)
        self.content_layout().addWidget(mode_card)

        # --- Stacked Views ---
        self._stack = QStackedWidget()
        self._stack.addWidget(self._build_software_panel())
        self._stack.addWidget(self._build_hardware_panel())
        self._stack.addWidget(self._build_counter_panel())
        self.content_layout().addWidget(self._stack)

        # --- Actions ---
        act = QHBoxLayout()
        self.send_live_btn = QPushButton("Canli Saati Panele Baslat")
        self.send_live_btn.setObjectName("PrimaryButton")
        self.send_live_btn.clicked.connect(self._toggle_live_clock)
        act.addWidget(self.send_live_btn)

        self.send_once_btn = QPushButton("Tek Kare Gonder")
        self.send_once_btn.clicked.connect(self._send_once)
        act.addWidget(self.send_once_btn)

        self.send_and_disc_btn = QPushButton("Gonder ve Baglantiyi Kes")
        self.send_and_disc_btn.setToolTip("O gunun metnini panele yazar, ardindan sifir yuk icin BLE baglantisini keser.")
        self.send_and_disc_btn.clicked.connect(self._send_counter_and_disconnect)
        self.send_and_disc_btn.setVisible(False)
        act.addWidget(self.send_and_disc_btn)

        save_btn = QPushButton("Preset Kaydet")
        save_btn.clicked.connect(self._save_preset)
        act.addWidget(save_btn)

        exp_btn = QPushButton("PNG Kaydet")
        exp_btn.clicked.connect(self._export_png)
        act.addWidget(exp_btn)
        act.addStretch()
        self.content_layout().addLayout(act)

        self.finish_layout()

        # Wire mode toggles AFTER widgets exist
        self.sw_radio.toggled.connect(self._on_mode_changed)
        self.hw_radio.toggled.connect(self._on_mode_changed)
        self.cnt_radio.toggled.connect(self._on_mode_changed)
        self.sw_radio.setChecked(True)
        self.on_connection_changed(self._ble.is_connected)

    # -------------------------------------------------------------- subviews
    def _build_software_panel(self) -> QWidget:
        holder = QWidget()
        v = QVBoxLayout(holder)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(10)

        top_row = QHBoxLayout()
        top_row.setSpacing(12)

        # Left: Format & Font
        fmt_card = Card("Format, Font ve Konum")
        ff = QFormLayout()
        ff.setHorizontalSpacing(10)
        ff.setVerticalSpacing(8)

        self.layout_combo = QComboBox()
        for key, lbl in CLOCK_LAYOUTS:
            self.layout_combo.addItem(lbl, key)
        self.layout_combo.setCurrentIndex(1)  # HH:mm:ss
        self.layout_combo.currentIndexChanged.connect(self._refresh_preview)
        ff.addRow("Duzen", self.layout_combo)

        sep_row = QHBoxLayout()
        self.sep_combo = QComboBox()
        for ch, lbl in SEPARATORS:
            self.sep_combo.addItem(lbl, ch)
        self.sep_combo.currentIndexChanged.connect(self._refresh_preview)
        sep_row.addWidget(self.sep_combo)

        self.blink_chk = QCheckBox("Yanip sonen ayrac")
        self.blink_chk.setChecked(True)
        self.blink_chk.stateChanged.connect(self._refresh_preview)
        sep_row.addWidget(self.blink_chk)
        ff.addRow("Ayrac", sep_row)

        self.font_combo = QComboBox()
        for fname in list_pixel_font_names():
            self.font_combo.addItem(fname, fname)
        idx_classic = self.font_combo.findData("5x7 Classic")
        if idx_classic >= 0:
            self.font_combo.setCurrentIndex(idx_classic)
        self.font_combo.currentIndexChanged.connect(self._refresh_preview)
        ff.addRow("Piksel Font", self.font_combo)

        sc_row = QHBoxLayout()
        sc_row.addWidget(QLabel("Olcek:"))
        self.scale_spin = QSpinBox()
        self.scale_spin.setRange(1, 2)
        self.scale_spin.setValue(1)
        self.scale_spin.valueChanged.connect(self._refresh_preview)
        sc_row.addWidget(self.scale_spin)
        sc_row.addWidget(QLabel("Aralik:"))
        self.spacing_spin = QSpinBox()
        self.spacing_spin.setRange(0, 4)
        self.spacing_spin.setValue(1)
        self.spacing_spin.valueChanged.connect(self._refresh_preview)
        sc_row.addWidget(self.spacing_spin)
        sc_row.addStretch()
        ff.addRow("Olcek/Aralik", sc_row)

        pos_row = QHBoxLayout()
        pos_row.addWidget(QLabel("X:"))
        self.ox_spin = QSpinBox()
        self.ox_spin.setRange(-32, 32)
        self.ox_spin.valueChanged.connect(self._refresh_preview)
        pos_row.addWidget(self.ox_spin)
        pos_row.addWidget(QLabel("Y:"))
        self.oy_spin = QSpinBox()
        self.oy_spin.setRange(-10, 10)
        self.oy_spin.valueChanged.connect(self._refresh_preview)
        pos_row.addWidget(self.oy_spin)
        pos_row.addStretch()
        ff.addRow("Konum", pos_row)

        fmt_card.add_layout(ff)
        top_row.addWidget(fmt_card, 1)

        # Right: Independent per-character RGB colors
        col_card = Card("Karakter Bazli RGB Renkler")
        cv = QVBoxLayout()
        cv.setSpacing(8)

        self.per_char_chk = QCheckBox("Her karakter icin bagimsiz renk kullan")
        self.per_char_chk.setChecked(True)
        self.per_char_chk.stateChanged.connect(self._refresh_preview)
        cv.addWidget(self.per_char_chk)

        base_row = QHBoxLayout()
        base_row.addWidget(QLabel("Ana:"))
        self.default_color_btn = ColorButton("#00D4FF")
        self.default_color_btn.color_changed.connect(self._refresh_preview)
        base_row.addWidget(self.default_color_btn)
        base_row.addWidget(QLabel("Tarih:"))
        self.date_color_btn = ColorButton("#A0B3C6")
        self.date_color_btn.color_changed.connect(self._refresh_preview)
        base_row.addWidget(self.date_color_btn)
        base_row.addWidget(QLabel("Zemin:"))
        self.bg_color_btn = ColorButton("#000000")
        self.bg_color_btn.color_changed.connect(self._refresh_preview)
        base_row.addWidget(self.bg_color_btn)
        base_row.addStretch()
        cv.addLayout(base_row)

        grid = QGridLayout()
        grid.setSpacing(6)
        defaults = [
            "#00D4FF", "#00D4FF", "#FFFFFF",
            "#00FF88", "#00FF88", "#FFFFFF",
            "#FFAA00", "#FFAA00",
        ]
        self.char_color_btns: List[ColorButton] = []
        for idx, (lbl_txt, def_hex) in enumerate(zip(CHAR_SLOT_LABELS, defaults)):
            lbl = QLabel(lbl_txt)
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl.setStyleSheet("color:#b6b6b9; font-size:11px;")
            btn = ColorButton(def_hex, compact=True)
            btn.color_changed.connect(self._refresh_preview)
            grid.addWidget(lbl, 0, idx, Qt.AlignmentFlag.AlignCenter)
            grid.addWidget(btn, 1, idx, Qt.AlignmentFlag.AlignCenter)
            self.char_color_btns.append(btn)
        cv.addLayout(grid)

        # Quick theme buttons
        theme_row = QHBoxLayout()
        for tname, palette in (
            ("Siber", ["#00D4FF", "#00D4FF", "#FFFFFF", "#00FF88", "#00FF88", "#FFFFFF", "#FFAA00", "#FFAA00"]),
            ("Ates", ["#FF2200", "#FF5500", "#FFFF00", "#FF8800", "#FFAA00", "#FFFF00", "#FFDD00", "#FFFFFF"]),
            ("Neon", ["#FF00AA", "#FF00AA", "#00D4FF", "#9500FF", "#9500FF", "#00D4FF", "#00FFCC", "#00FFCC"]),
            ("Beyaz", ["#FFFFFF"] * 8),
        ):
            b = QPushButton(tname)
            b.clicked.connect(lambda _=False, pal=palette: self._apply_char_palette(pal))
            theme_row.addWidget(b)
        theme_row.addStretch()
        cv.addLayout(theme_row)

        col_card.add_layout(cv)
        top_row.addWidget(col_card, 1)

        v.addLayout(top_row)
        return holder

    def _build_hardware_panel(self) -> QWidget:
        card = Card("Panel Dahili Donanim Saati (Stil 0–8)")
        f = QFormLayout()
        f.setHorizontalSpacing(12)
        f.setVerticalSpacing(10)

        self.hw_style_combo = QComboBox()
        for i in range(9):
            self.hw_style_combo.addItem(f"Donanim Saat Stili {i}", i)
        self.hw_style_combo.setCurrentIndex(1)
        f.addRow("Saat Stili", self.hw_style_combo)

        self.hw_24h_chk = QCheckBox("24 Saat Formati")
        self.hw_24h_chk.setChecked(True)
        f.addRow("", self.hw_24h_chk)

        self.hw_date_chk = QCheckBox("Tarihi Goster")
        self.hw_date_chk.setChecked(False)
        f.addRow("", self.hw_date_chk)

        sync_btn = QPushButton("Cihaz Saatini Bilgisayarla Senkronize Et")
        sync_btn.clicked.connect(lambda: self._ble.set_time())
        f.addRow("RTC Senkron", sync_btn)

        note = QLabel(
            "Not: Dahili saat panelin kendi islemcisinde calisir; baglanti kesilse bile panelde devam eder. "
            "Onizleme yalnizca ozel yazilimsal saat modunu birebir gosterir."
        )
        note.setWordWrap(True)
        note.setStyleSheet("color:#b6b6b9; font-size:12px;")
        f.addRow(note)

        card.add_layout(f)
        return card

    def _build_counter_panel(self) -> QWidget:
        card = Card("Gun Sayaci & Geri Sayim (Ask Day #1 -> #2 ... veya 99 -> 98 Gun)")
        f = QFormLayout()
        f.setHorizontalSpacing(12)
        f.setVerticalSpacing(8)

        self.cnt_dir_combo = QComboBox()
        self.cnt_dir_combo.addItem("Yukari Say (Gun Sayaci: #1, #2, #3...)", "count_up")
        self.cnt_dir_combo.addItem("Asagi Say (Geri Sayim: 99, 98, 97...)", "count_down")
        self.cnt_dir_combo.currentIndexChanged.connect(self._on_cnt_dir_changed)
        f.addRow("Sayac Turu", self.cnt_dir_combo)

        self.cnt_date_edit = QDateEdit(QDate.currentDate())
        self.cnt_date_edit.setCalendarPopup(True)
        self.cnt_date_edit.setDisplayFormat("yyyy-MM-dd")
        self.cnt_date_edit.dateChanged.connect(self._refresh_preview)
        f.addRow("Baslangic / Hedef Tarih", self.cnt_date_edit)

        self.cnt_template_edit = QLineEdit("Ask Day #{days}")
        self.cnt_template_edit.setPlaceholderText("Ornek: Ask Day #{days} veya {days} Gun Kaldi")
        self.cnt_template_edit.textChanged.connect(self._refresh_preview)
        f.addRow("Metin Sablonu", self.cnt_template_edit)

        self.cnt_result_lbl = QLabel("Bugunku cikti: Ask Day #1")
        self.cnt_result_lbl.setStyleSheet("color:#e6e6e6; font-weight:600;")
        f.addRow("Hesaplanan Metin", self.cnt_result_lbl)

        style_row = QHBoxLayout()
        self.cnt_font_combo = QComboBox()
        for fn in list_pixel_font_names():
            self.cnt_font_combo.addItem(fn, fn)
        idx5 = self.cnt_font_combo.findData("5x7 Classic")
        if idx5 >= 0:
            self.cnt_font_combo.setCurrentIndex(idx5)
        self.cnt_font_combo.currentIndexChanged.connect(self._refresh_preview)
        style_row.addWidget(self.cnt_font_combo)

        self.cnt_anim_combo = QComboBox()
        self.cnt_anim_combo.addItem("Sola Kaydir", "scroll_left")
        self.cnt_anim_combo.addItem("Sabit", "static")
        self.cnt_anim_combo.addItem("Yansit", "bounce")
        self.cnt_anim_combo.currentIndexChanged.connect(self._refresh_preview)
        style_row.addWidget(self.cnt_anim_combo)

        style_row.addWidget(QLabel("Renk:"))
        self.cnt_color1 = ColorButton("#FF4D6D")
        self.cnt_color1.color_changed.connect(self._refresh_preview)
        style_row.addWidget(self.cnt_color1)

        self.cnt_color2 = ColorButton("#00D4FF")
        self.cnt_color2.color_changed.connect(self._refresh_preview)
        style_row.addWidget(self.cnt_color2)

        self.cnt_grad_chk = QCheckBox("Gradient")
        self.cnt_grad_chk.setChecked(True)
        self.cnt_grad_chk.stateChanged.connect(self._refresh_preview)
        style_row.addWidget(self.cnt_grad_chk)
        style_row.addStretch()
        f.addRow("Gorunum", style_row)

        note = QLabel(
            "Ipucu: 'Gonder ve Baglantiyi Kes' ile bugunun metnini/kaydirmasini panele bir kez yukleyip BLE'yi "
            "kapatabilirsiniz. Preset olarak kaydederseniz bilgisayar her acildiginda o gunun sayisi otomatik guncellenir."
        )
        note.setWordWrap(True)
        note.setStyleSheet("color:#b6b6b9; font-size:12px;")
        f.addRow(note)

        card.add_layout(f)
        return card

    def _on_cnt_dir_changed(self) -> None:
        d = self.cnt_dir_combo.currentData()
        txt = self.cnt_template_edit.text().strip()
        if d == "count_down" and txt == "Ask Day #{days}":
            self.cnt_template_edit.setText("{days} Gun Kaldi")
            self.cnt_date_edit.setDate(QDate.currentDate().addDays(99))
        elif d == "count_up" and txt == "{days} Gun Kaldi":
            self.cnt_template_edit.setText("Ask Day #{days}")
            self.cnt_date_edit.setDate(QDate.currentDate())
        self._refresh_preview()

    def _compute_counter_text(self) -> str:
        qd = self.cnt_date_edit.date()
        ref = date(qd.year(), qd.month(), qd.day())
        today = date.today()
        mode = self.cnt_dir_combo.currentData() or "count_up"
        if mode == "count_up":
            days = max(1, (today - ref).days + 1)
        else:
            days = max(0, (ref - today).days)
        tpl = self.cnt_template_edit.text() or "Day #{days}"
        try:
            rendered = tpl.format(days=days)
        except Exception:
            rendered = f"{tpl} {days}"
        self.cnt_result_lbl.setText(f"Bugunku cikti: {rendered}")
        return rendered

    def _build_counter_text_cfg(self) -> TextStyleConfig:
        return TextStyleConfig(
            text=self._compute_counter_text(),
            font_type="pixel",
            font_name=self.cnt_font_combo.currentData() or "5x7 Classic",
            pixel_scale=1,
            letter_spacing=1,
            color_mode="gradient" if self.cnt_grad_chk.isChecked() else "solid",
            color1=self.cnt_color1.color,
            color2=self.cnt_color2.color,
            bg_color="#000000",
            animation=self.cnt_anim_combo.currentData() or "scroll_left",
            speed=60,
            send_mode="gif",
        )

    # --------------------------------------------------------------- helpers
    def _apply_char_palette(self, palette: List[str]) -> None:
        self.per_char_chk.setChecked(True)
        for btn, hx in zip(self.char_color_btns, palette):
            btn.set_color(hx)
        self._refresh_preview()

    def _on_mode_changed(self) -> None:
        is_sw = self.sw_radio.isChecked()
        is_hw = self.hw_radio.isChecked()
        is_cnt = self.cnt_radio.isChecked()
        self._stack.setCurrentIndex(0 if is_sw else (1 if is_hw else 2))
        if not is_sw and self._live_sending:
            self.stop_active_output()
        self.send_once_btn.setVisible(is_sw)
        self.send_and_disc_btn.setVisible(is_cnt)
        if is_sw:
            self.send_live_btn.setText(
                "Canli Saati Durdur" if self._live_sending else "Canli Saati Panele Baslat"
            )
        elif is_hw:
            self.send_live_btn.setText("Dahili Saati Panele Gonder")
        else:
            self.send_live_btn.setText("Gun Sayacini Panele Gonder")
        self._refresh_preview()

    def _gather_config(self) -> ClockDesignConfig:
        return ClockDesignConfig(
            mode="software" if self.sw_radio.isChecked() else "builtin",
            layout=self.layout_combo.currentData() or "hms",
            separator=self.sep_combo.currentData() or ":",
            blink_colon=self.blink_chk.isChecked(),
            font_name=self.font_combo.currentData() or "5x7 Classic",
            pixel_scale=self.scale_spin.value(),
            letter_spacing=self.spacing_spin.value(),
            offset_x=self.ox_spin.value(),
            offset_y=self.oy_spin.value(),
            bg_color=self.bg_color_btn.color,
            use_per_char_colors=self.per_char_chk.isChecked(),
            default_color=self.default_color_btn.color,
            char_colors=[b.color for b in self.char_color_btns],
            date_color=self.date_color_btn.color,
            builtin_style=int(self.hw_style_combo.currentData() or 1),
            builtin_show_date=self.hw_date_chk.isChecked(),
            builtin_format_24=self.hw_24h_chk.isChecked(),
        )

    def _apply_config(self, cfg: ClockDesignConfig) -> None:
        if cfg.mode == "builtin":
            self.hw_radio.setChecked(True)
        else:
            self.sw_radio.setChecked(True)
        for combo, val in (
            (self.layout_combo, cfg.layout),
            (self.sep_combo, cfg.separator),
            (self.font_combo, cfg.font_name),
            (self.hw_style_combo, cfg.builtin_style),
        ):
            i = combo.findData(val)
            if i >= 0:
                combo.setCurrentIndex(i)
        self.blink_chk.setChecked(cfg.blink_colon)
        self.scale_spin.setValue(cfg.pixel_scale)
        self.spacing_spin.setValue(cfg.letter_spacing)
        self.ox_spin.setValue(cfg.offset_x)
        self.oy_spin.setValue(cfg.offset_y)
        self.per_char_chk.setChecked(cfg.use_per_char_colors)
        self.default_color_btn.set_color(cfg.default_color)
        self.date_color_btn.set_color(cfg.date_color)
        self.bg_color_btn.set_color(cfg.bg_color)
        for btn, hx in zip(self.char_color_btns, cfg.char_colors):
            btn.set_color(hx)
        self.hw_date_chk.setChecked(cfg.builtin_show_date)
        self.hw_24h_chk.setChecked(cfg.builtin_format_24)

    def _render_now(self):
        cfg = self._gather_config()
        w, h = self.canvas_size()
        return render_clock_frame(cfg, width=w, height=h, now=datetime.now(), blink_on=self._blink_on)

    def _refresh_preview(self) -> None:
        if self.cnt_radio.isChecked():
            cfg = self._build_counter_text_cfg()
            w, h = self.canvas_size()
            frames, dur = render_text_animation_frames(cfg, width=w, height=h)
            if len(frames) == 1:
                self.preview_frame_ready.emit(frames[0])
            else:
                self.preview_animation_ready.emit(frames, dur)
            return
        if not self.sw_radio.isChecked():
            return
        frame = self._render_now()
        self.preview_frame_ready.emit(frame)

    def _on_tick(self) -> None:
        self._blink_on = not self._blink_on
        if not self.sw_radio.isChecked():
            return
        frame = self._render_now()
        if self._page_visible:
            self.preview_frame_ready.emit(frame)
        if self._live_sending and self._ble.is_connected:
            # Smart diff: only send BLE packet when frame pixels actually changed!
            raw = frame.tobytes()
            if raw != self._last_sent_bytes:
                self._last_sent_bytes = raw
                self._ble.send_pil_image(frame, temp_name="panel_clock.png", coalesce=True)

    # ------------------------------------------------------------ panel send
    def _send_counter_to_panel(self) -> bool:
        if not self._ble.is_connected:
            self.status_message.emit("Once Bluetooth cihazina baglanin.", "warn")
            return False
        cfg = self._build_counter_text_cfg()
        w, h = self.canvas_size()
        frames, dur = render_text_animation_frames(cfg, width=w, height=h)
        if len(frames) == 1:
            self.preview_frame_ready.emit(frames[0])
            self._ble.send_pil_image(frames[0], temp_name="panel_counter.png")
        else:
            self.preview_animation_ready.emit(frames, dur)
            self._ble.send_gif_frames(frames, durations_ms=dur, temp_name="panel_counter.gif")
        self.status_message.emit(f"Gun sayaci gonderildi: {cfg.text}", "ok")
        return True

    def _send_counter_and_disconnect(self) -> None:
        if self._send_counter_to_panel():
            # Wait briefly for BLE transfer ACK, then disconnect cleanly for zero load
            QTimer.singleShot(2500, lambda: self._ble.disconnect_device(manual=True))
            self.status_message.emit("Sayac yuklendi — 2.5 sn sonra BLE baglantisi otomatik kesilecek.", "ok")

    def _toggle_live_clock(self) -> None:
        if not self._ble.is_connected:
            self.status_message.emit("Once Bluetooth cihazina baglanin.", "warn")
            return
        if self.cnt_radio.isChecked():
            self._send_counter_to_panel()
            return
        if self.hw_radio.isChecked():
            cfg = self._gather_config()
            self._ble.set_clock_mode(
                style=cfg.builtin_style,
                show_date=cfg.builtin_show_date,
                format_24=cfg.builtin_format_24,
            )
            self.status_message.emit(f"Dahili saat (Stil {cfg.builtin_style}) panele gonderildi.", "ok")
            return

        if self._live_sending:
            self.stop_active_output()
            self.status_message.emit("Canli saat gonderimi durduruldu.", "info")
        else:
            self._start_live_clock()

    def _start_live_clock(self) -> None:
        self._live_sending = True
        self._last_sent_bytes = None
        self.send_live_btn.setText("Canli Saati Durdur")
        self.send_live_btn.setObjectName("DangerButton")
        self.send_live_btn.style().unpolish(self.send_live_btn)
        self.send_live_btn.style().polish(self.send_live_btn)
        # Update rate: 500ms if blinking or seconds shown, else 1000ms (low BLE traffic!)
        cfg = self._gather_config()
        interval = 500 if cfg.blink_colon else (1000 if cfg.layout == "hms" else 2000)
        self._clock_timer.setInterval(interval)
        self._clock_timer.start()
        self._on_tick()
        self.status_message.emit("Canli ozel saat panele aktariliyor.", "ok")

    def _send_once(self) -> None:
        if not self._ble.is_connected:
            self.status_message.emit("Once Bluetooth cihazina baglanin.", "warn")
            return
        frame = self._render_now()
        self.preview_frame_ready.emit(frame)
        self._ble.send_pil_image(frame, temp_name="panel_clock.png")
        self.status_message.emit("Saat karesi panele gonderildi.", "ok")

    def stop_active_output(self) -> None:
        self._live_sending = False
        self._last_sent_bytes = None
        if not self._page_visible:
            self._clock_timer.stop()
        self.send_live_btn.setText(
            "Canli Saati Panele Baslat" if self.sw_radio.isChecked() else "Dahili Saati Panele Gonder"
        )
        self.send_live_btn.setObjectName("PrimaryButton")
        self.send_live_btn.style().unpolish(self.send_live_btn)
        self.send_live_btn.style().polish(self.send_live_btn)

    # --------------------------------------------------------- preset/export
    def _export_png(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Saat PNG Kaydet", "panel_saat.png", "PNG (*.png)")
        if not path:
            return
        export_png(self._render_now(), path)
        self.status_message.emit(f"Saat gorseli kaydedildi: {path}", "ok")

    def _save_preset(self) -> None:
        if self.cnt_radio.isChecked():
            qd = self.cnt_date_edit.date()
            data = {
                "mode": "counter",
                "counter_dir": self.cnt_dir_combo.currentData() or "count_up",
                "counter_date": f"{qd.year():04d}-{qd.month():02d}-{qd.day():02d}",
                "counter_template": self.cnt_template_edit.text(),
                "counter_font": self.cnt_font_combo.currentData() or "5x7 Classic",
                "counter_anim": self.cnt_anim_combo.currentData() or "scroll_left",
                "counter_color1": self.cnt_color1.color,
                "counter_color2": self.cnt_color2.color,
                "counter_gradient": self.cnt_grad_chk.isChecked(),
            }
            default = f"Sayac - {self._compute_counter_text()[:18]}"
        else:
            cfg = self._gather_config()
            data = cfg.to_dict()
            default = f"Saat ({cfg.layout})" if cfg.mode == "software" else f"Dahili Saat Stil {cfg.builtin_style}"
        name, ok = QInputDialog.getText(self, "Preset Kaydet", "Preset adi:", text=default)
        if not ok or not name.strip():
            return
        self._config.upsert_preset(
            name=name.strip(),
            preset_type="clock",
            data=data,
            preset_id=self._editing_preset_id,
        )
        self._editing_preset_id = None
        self.presets_changed.emit()
        self.status_message.emit(f"Saat/Sayac preseti kaydedildi: {name.strip()}", "ok")

    def _apply_counter_dict(self, data: Dict[str, Any]) -> None:
        self.cnt_radio.setChecked(True)
        for combo, key in (
            (self.cnt_dir_combo, data.get("counter_dir", "count_up")),
            (self.cnt_font_combo, data.get("counter_font", "5x7 Classic")),
            (self.cnt_anim_combo, data.get("counter_anim", "scroll_left")),
        ):
            i = combo.findData(key)
            if i >= 0:
                combo.setCurrentIndex(i)
        dstr = str(data.get("counter_date", ""))
        parts = dstr.split("-")
        if len(parts) == 3:
            try:
                self.cnt_date_edit.setDate(QDate(int(parts[0]), int(parts[1]), int(parts[2])))
            except Exception:
                pass
        self.cnt_template_edit.setText(str(data.get("counter_template", "Ask Day #{days}")))
        self.cnt_color1.set_color(str(data.get("counter_color1", "#FF4D6D")))
        self.cnt_color2.set_color(str(data.get("counter_color2", "#00D4FF")))
        self.cnt_grad_chk.setChecked(bool(data.get("counter_gradient", True)))

    # ------------------------------------------------------------- lifecycle
    def on_shown(self) -> None:
        self._page_visible = True
        if not self._clock_timer.isActive():
            self._clock_timer.setInterval(500)
            self._clock_timer.start()
        self._refresh_preview()

    def on_hidden(self) -> None:
        self._page_visible = False
        if not self._live_sending:
            self._clock_timer.stop()

    def on_connection_changed(self, connected: bool) -> None:
        self.send_live_btn.setEnabled(connected)
        self.send_once_btn.setEnabled(connected)
        self.send_and_disc_btn.setEnabled(connected)
        if not connected and self._live_sending:
            self.stop_active_output()

    def load_preset_for_edit(self, preset: Dict[str, Any]) -> None:
        self._editing_preset_id = preset.get("id")
        data = preset.get("data", {})
        if data.get("mode") == "counter":
            self._apply_counter_dict(data)
        else:
            self._apply_config(ClockDesignConfig.from_dict(data))
        self._refresh_preview()

    def execute_preset(self, preset: Dict[str, Any], send_to_panel: bool = True) -> bool:
        data = preset.get("data", {})
        if data.get("mode") == "counter":
            self._apply_counter_dict(data)
            if send_to_panel:
                return self._send_counter_to_panel()
            self._refresh_preview()
            return True
        cfg = ClockDesignConfig.from_dict(data)
        self._apply_config(cfg)
        if not send_to_panel:
            self._refresh_preview()
            return True
        if not self._ble.is_connected:
            return False
        if cfg.mode == "builtin":
            self.stop_active_output()
            self._ble.set_clock_mode(
                style=cfg.builtin_style,
                show_date=cfg.builtin_show_date,
                format_24=cfg.builtin_format_24,
            )
            return True
        self._start_live_clock()
        return True
