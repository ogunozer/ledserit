"""Device Settings, Automation, Resolution & BLE Diagnostics Page."""

from __future__ import annotations

from typing import Callable, Optional, Tuple

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from ...core.ble_engine import BLEEngine
from ...core.config import ConfigManager
from ...core.logging_setup import get_memory_log_handler
from ...core.paths import get_data_dir, get_logs_dir
from ...core.startup_windows import is_startup_enabled, set_startup_enabled
from ..widgets import Card
from .base import StudioPage


class SettingsPage(StudioPage):
    page_id = "settings"
    title = "Cihaz Ayarlari ve Otomasyon"
    subtitle = "Donanim ayarlari, Windows 11 otomasyonu, cozunurluk yonetimi ve Bluetooth tanilama gunlukleri."

    preview_style_changed = Signal(str, bool)      # led_style, show_grid
    resolution_mode_changed = Signal(str)          # "auto" | "64x16" | "32x16"
    brightness_applied = Signal(int)

    def __init__(
        self,
        ble: BLEEngine,
        config: ConfigManager,
        get_canvas_size: Callable[[], Tuple[int, int]],
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(ble, config, get_canvas_size, parent)

        top_row = QHBoxLayout()
        top_row.setSpacing(12)

        # --- Hardware Settings Card ---
        hw_card = Card("Cihaz Donanim Ayarlari")
        hf = QFormLayout()
        hf.setSpacing(9)

        brow = QHBoxLayout()
        self.bright_slider = QSlider(Qt.Orientation.Horizontal)
        self.bright_slider.setRange(1, 100)
        self.bright_slider.setValue(int(config.get("last_brightness", 75)))
        self.bright_lbl = QLabel(f"{self.bright_slider.value()}%")
        self.bright_lbl.setFixedWidth(36)
        self.bright_slider.valueChanged.connect(lambda v: self.bright_lbl.setText(f"{v}%"))
        self.apply_bright_btn = QPushButton("Uygula")
        self.apply_bright_btn.setObjectName("PrimaryButton")
        self.apply_bright_btn.clicked.connect(self._apply_brightness)
        brow.addWidget(self.bright_slider, 1)
        brow.addWidget(self.bright_lbl)
        brow.addWidget(self.apply_bright_btn)
        hf.addRow("Parlaklik", brow)

        prow = QHBoxLayout()
        self.pwr_on_btn = QPushButton("Ekrani Ac")
        self.pwr_on_btn.setObjectName("SuccessButton")
        self.pwr_on_btn.clicked.connect(lambda: self._ble.set_power(True))
        self.pwr_off_btn = QPushButton("Ekrani Kapat")
        self.pwr_off_btn.setObjectName("DangerButton")
        self.pwr_off_btn.clicked.connect(lambda: self._ble.set_power(False))
        prow.addWidget(self.pwr_on_btn)
        prow.addWidget(self.pwr_off_btn)
        prow.addStretch()
        hf.addRow("Guc", prow)

        orow = QHBoxLayout()
        self.orient_combo = QComboBox()
        self.orient_combo.addItem("0° (Normal)", 0)
        self.orient_combo.addItem("90°", 1)
        self.orient_combo.addItem("180° (Ters)", 2)
        self.orient_combo.addItem("270°", 3)
        self.orient_combo.setCurrentIndex(int(config.get("panel_orientation", 0)))
        self.apply_orient_btn = QPushButton("Yonu Uygula")
        self.apply_orient_btn.clicked.connect(self._apply_orientation)
        orow.addWidget(self.orient_combo)
        orow.addWidget(self.apply_orient_btn)
        orow.addStretch()
        hf.addRow("Donanim Yonu", orow)

        self.sw_flip_chk = QCheckBox("Yazilimsal 180° Ters Cevir (Ters montaj icin tum kareleri cevirir)")
        self.sw_flip_chk.setChecked(bool(config.get("software_flip_180", False)))
        self.sw_flip_chk.stateChanged.connect(self._on_sw_flip)
        hf.addRow("", self.sw_flip_chk)

        self.res_combo = QComboBox()
        self.res_combo.addItem("Otomatik (Cihazdan Algilanan Boyut)", "auto")
        self.res_combo.addItem("64x16 Sabit (Zorla 64x16 Cikti)", "64x16")
        self.res_combo.addItem("32x16 Sabit", "32x16")
        idx_res = self.res_combo.findData(config.get("resolution_mode", "auto"))
        if idx_res >= 0:
            self.res_combo.setCurrentIndex(idx_res)
        self.res_combo.currentIndexChanged.connect(self._on_res_mode)
        hf.addRow("Panel Cozunurlugu", self.res_combo)

        extra_row = QHBoxLayout()
        self.sync_time_btn = QPushButton("Cihaz Saatini Senkronize Et")
        self.sync_time_btn.clicked.connect(lambda: self._ble.set_time())
        extra_row.addWidget(self.sync_time_btn)

        self.clear_rom_btn = QPushButton("Cihaz Hafizasini Temizle")
        self.clear_rom_btn.setObjectName("DangerButton")
        self.clear_rom_btn.clicked.connect(self._confirm_clear_rom)
        extra_row.addWidget(self.clear_rom_btn)
        extra_row.addStretch()
        hf.addRow("Ek Komutlar", extra_row)

        hw_card.add_layout(hf)
        top_row.addWidget(hw_card, 1)

        # --- Automation & Appearance Card ---
        auto_card = Card("Otomasyon ve Gorunum")
        af = QFormLayout()
        af.setSpacing(8)

        self.win_startup_chk = QCheckBox("Windows 11 acilisinda otomatik baslat")
        self.win_startup_chk.setChecked(is_startup_enabled())
        self.win_startup_chk.toggled.connect(self._on_win_startup)
        af.addRow("Baslangic", self.win_startup_chk)

        self.start_min_chk = QCheckBox("Sistem tepsisinde kucultulmus baslat")
        self.start_min_chk.setChecked(bool(config.get("start_minimized", False)))
        self.start_min_chk.toggled.connect(self._save_automation)
        af.addRow("", self.start_min_chk)

        self.min_tray_chk = QCheckBox("Kapatinca sistem tepsisine kucult (Arka planda calis)")
        self.min_tray_chk.setChecked(bool(config.get("minimize_to_tray", True)))
        self.min_tray_chk.toggled.connect(self._save_automation)
        af.addRow("Tepsi", self.min_tray_chk)

        self.auto_conn_chk = QCheckBox("Acilista son cihaza otomatik baglan")
        self.auto_conn_chk.setChecked(bool(config.get("auto_connect", True)))
        self.auto_conn_chk.toggled.connect(self._save_automation)
        af.addRow("Bluetooth", self.auto_conn_chk)

        self.auto_reconn_chk = QCheckBox("Baglanti koparsa otomatik yeniden baglan")
        self.auto_reconn_chk.setChecked(bool(config.get("auto_reconnect", True)))
        self.auto_reconn_chk.toggled.connect(self._save_automation)
        af.addRow("", self.auto_reconn_chk)

        self.restore_last_chk = QCheckBox("Baglaninca son kullanilan icerigi otomatik gonder")
        self.restore_last_chk.setChecked(bool(config.get("restore_last_content", True)))
        self.restore_last_chk.toggled.connect(self._save_automation)
        af.addRow("Hatirlama", self.restore_last_chk)

        # Preview style
        pstyle_row = QHBoxLayout()
        self.led_style_combo = QComboBox()
        self.led_style_combo.addItem("Yuvarlak LED Diyotlar", "dots")
        self.led_style_combo.addItem("Kare Pikseller", "squares")
        idx_st = self.led_style_combo.findData(config.get("preview_led_style", "dots"))
        if idx_st >= 0:
            self.led_style_combo.setCurrentIndex(idx_st)
        self.led_style_combo.currentIndexChanged.connect(self._on_preview_style)
        pstyle_row.addWidget(self.led_style_combo)

        self.grid_chk = QCheckBox("Izgara goster")
        self.grid_chk.setChecked(bool(config.get("preview_show_grid", True)))
        self.grid_chk.stateChanged.connect(self._on_preview_style)
        pstyle_row.addWidget(self.grid_chk)
        af.addRow("Onizleme", pstyle_row)

        data_lbl = QLabel(f"Veri Klasoru: {get_data_dir()}\nLog Klasoru: {get_logs_dir()}")
        data_lbl.setStyleSheet("color:#b6b6b9; font-size:11px;")
        data_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        af.addRow("Depolama", data_lbl)

        auto_card.add_layout(af)
        top_row.addWidget(auto_card, 1)

        self.content_layout().addLayout(top_row)

        # --- BLE Diagnostics & Logs Card ---
        log_card = Card("Bluetooth ve Uygulama Gunlukleri (Canli Log)")
        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setMinimumHeight(170)
        self.log_view.setStyleSheet("font-family:Consolas,monospace; font-size:11px;")
        log_card.add_widget(self.log_view)

        lrow = QHBoxLayout()
        ref_btn = QPushButton("Gunlukleri Yenile")
        ref_btn.clicked.connect(self._reload_logs)
        lrow.addWidget(ref_btn)
        clr_btn = QPushButton("Ekrani Temizle")
        clr_btn.clicked.connect(self.log_view.clear)
        lrow.addWidget(clr_btn)
        lrow.addStretch()
        log_card.add_layout(lrow)

        self.content_layout().addWidget(log_card)
        self.finish_layout()

        self._reload_logs()
        self.on_connection_changed(self._ble.is_connected)

    # --------------------------------------------------------------- actions
    def _apply_brightness(self) -> None:
        val = self.bright_slider.value()
        self._config.set("last_brightness", val)
        self.brightness_applied.emit(val)
        if self._ble.is_connected:
            self._ble.set_brightness(val)
            self.status_message.emit(f"Parlaklik %{val} olarak ayarlandi.", "ok")

    def _apply_orientation(self) -> None:
        ori = int(self.orient_combo.currentData() or 0)
        self._config.set("panel_orientation", ori)
        if self._ble.is_connected:
            self._ble.set_orientation(ori)
            self.status_message.emit(f"Donanim yonu uygulandi (mod {ori}).", "ok")

    def _on_sw_flip(self) -> None:
        val = self.sw_flip_chk.isChecked()
        self._config.set("software_flip_180", val)
        self._ble.set_software_flip_180(val)

    def _on_res_mode(self) -> None:
        mode = self.res_combo.currentData() or "auto"
        self._config.set("resolution_mode", mode)
        self.resolution_mode_changed.emit(mode)

    def _confirm_clear_rom(self) -> None:
        if not self._ble.is_connected:
            return
        ans = QMessageBox.warning(
            self,
            "Cihaz Hafizasini Temizle",
            "Bu islem LED panelin dahili ROM hafizasindaki tum kayitli icerikleri siler. Devam edilsin mi?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if ans == QMessageBox.StandardButton.Yes:
            self._ble.clear_rom()
            self.status_message.emit("Cihaz hafizasi temizleme komutu gonderildi.", "warn")

    def _on_win_startup(self, checked: bool) -> None:
        ok, msg = set_startup_enabled(checked, minimized=self.start_min_chk.isChecked())
        self._config.set("run_on_windows_startup", checked and ok)
        self.status_message.emit(msg, "ok" if ok else "error")

    def _save_automation(self) -> None:
        self._config.set("start_minimized", self.start_min_chk.isChecked())
        self._config.set("minimize_to_tray", self.min_tray_chk.isChecked())
        self._config.set("auto_connect", self.auto_conn_chk.isChecked())
        self._config.set("auto_reconnect", self.auto_reconn_chk.isChecked())
        self._config.set("restore_last_content", self.restore_last_chk.isChecked())
        self._ble.set_auto_reconnect(self.auto_reconn_chk.isChecked())
        # Refresh startup flag if startup is enabled
        if self.win_startup_chk.isChecked():
            set_startup_enabled(True, minimized=self.start_min_chk.isChecked())

    def _on_preview_style(self) -> None:
        style = self.led_style_combo.currentData() or "dots"
        grid = self.grid_chk.isChecked()
        self._config.set("preview_led_style", style)
        self._config.set("preview_show_grid", grid)
        self.preview_style_changed.emit(style, grid)

    def _reload_logs(self) -> None:
        handler = get_memory_log_handler()
        if handler:
            self.log_view.setPlainText("\n".join(handler.get_lines()))
            sb = self.log_view.verticalScrollBar()
            sb.setValue(sb.maximum())

    def on_shown(self) -> None:
        self._reload_logs()

    def on_connection_changed(self, connected: bool) -> None:
        for w in (
            self.apply_bright_btn,
            self.pwr_on_btn,
            self.pwr_off_btn,
            self.apply_orient_btn,
            self.sync_time_btn,
            self.clear_rom_btn,
        ):
            w.setEnabled(connected)
