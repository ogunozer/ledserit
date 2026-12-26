"""Main window for LED Panel Controller: sidebar, connection bar, live preview, pages, and system tray."""

from __future__ import annotations

import logging
import time
from typing import Any, Dict, Optional, Tuple

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QPushButton,
    QStackedWidget,
    QStatusBar,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from ..constants import APP_NAME, APP_VERSION, PANEL_HEIGHT, PANEL_WIDTH
from ..core.ble_engine import BLEEngine, ConnectedDeviceInfo
from ..core.config import ConfigManager
from ..core.paths import resolve_asset_path
from ..core.playlist_engine import PlaylistPlayer
from .pages import (
    AnimationPage,
    ClockPage,
    DashboardPage,
    PixelArtPage,
    PlaylistPage,
    PresetsPage,
    SettingsPage,
    StudioPage,
    TextPage,
)
from .widgets import ConnectionBar, LedMatrixPreview

logger = logging.getLogger("led_panel.main")

NAV_ITEMS = [
    ("dashboard", "Kontrol Merkezi", "◈"),
    ("text", "Metin Editoru", "T"),
    ("clock", "Saat Tasarimcisi", "◷"),
    ("pixel_art", "Pixel Art & Gorsel", "▦"),
    ("animation", "Animasyon & Ambiyans", "✦"),
    ("presets", "Presetler", "★"),
    ("playlist", "Playlist & Zamanlama", "▶"),
    ("settings", "Ayarlar & Loglar", "⚙"),
]


def build_app_icon() -> QIcon:
    ico_path = resolve_asset_path("assets/app.ico")
    if ico_path.is_file():
        return QIcon(str(ico_path))
    # Fallback programmatically drawn crisp LED matrix icon
    pm = QPixmap(64, 64)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setBrush(QColor("#202123"))
    p.setPen(QColor("#626367"))
    p.drawRoundedRect(1, 1, 62, 62, 12, 12)
    p.setPen(Qt.PenStyle.NoPen)
    for x, height in enumerate((2, 4, 6, 3, 5, 2)):
        for y in range(6):
            color = "#414244" if y >= height else ("#FFE099" if y == height - 1 else "#FFAE36")
            p.setBrush(QColor(color))
            p.drawRoundedRect(8 + 8 * x, 49 - 8 * y, 6, 6, 1, 1)
    p.end()
    return QIcon(pm)


class MainWindow(QMainWindow):
    def __init__(self, config: ConfigManager, start_minimized: bool = False) -> None:
        super().__init__()
        self._config = config
        self._ble = BLEEngine(self)
        self._quitting = False
        self._last_err_text = ""
        self._last_err_time = 0.0
        self._restored_on_connect = False

        self._apply_ble_preferences()

        self.setWindowTitle(f"{APP_NAME} v{APP_VERSION}")
        self.setWindowIcon(build_app_icon())
        self.resize(1160, 780)
        self.setMinimumSize(980, 660)

        # Playlist engine
        self._playlist_player = PlaylistPlayer(
            resolve_preset=self._config.get_preset_by_id,
            run_preset=lambda p: self.execute_preset(p, send_to_panel=True, remember=False),
            parent=self,
        )

        # --- Central Layout ---
        central = QWidget()
        self.setCentralWidget(central)
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Left Sidebar
        self._nav_buttons: Dict[str, QPushButton] = {}
        root.addWidget(self._build_sidebar())

        # Right Column: Top BLE Bar + Persistent Live 64x16 LED Preview + Page Stack
        right_col = QVBoxLayout()
        right_col.setContentsMargins(0, 0, 0, 0)
        right_col.setSpacing(0)

        self.conn_bar = ConnectionBar(
            self._ble,
            initial_brightness=int(self._config.get("last_brightness", 75)),
        )
        self.conn_bar.brightness_changed.connect(
            lambda v: self._config.set("last_brightness", v)
        )
        right_col.addWidget(self.conn_bar)

        right_col.addWidget(self._build_preview_strip())

        self.stack = QStackedWidget()
        right_col.addWidget(self.stack, 1)

        right_holder = QWidget()
        right_holder.setLayout(right_col)
        root.addWidget(right_holder, 1)

        # Status Bar
        self._status_bar = QStatusBar()
        self._status_bar.setSizeGripEnabled(False)
        self._status_lbl = QLabel("Hazir — Canli 64x16 LED onizleme aktif.")
        self._status_lbl.setStyleSheet("color:#b6b6b9; padding-left:6px;")
        self._status_bar.addWidget(self._status_lbl, 1)
        self.setStatusBar(self._status_bar)

        self._status_clear_timer = QTimer(self)
        self._status_clear_timer.setSingleShot(True)
        self._status_clear_timer.timeout.connect(
            lambda: self.show_status("Hazir", "info", auto_clear=False)
        )

        # Pages
        self.pages: Dict[str, StudioPage] = {}
        self._build_pages()

        # System Tray
        self._tray: Optional[QSystemTrayIcon] = None
        self._setup_system_tray()

        # BLE signals
        self._ble.connected.connect(self._on_ble_connected)
        self._ble.disconnected.connect(self._on_ble_disconnected)
        self._ble.connection_failed.connect(
            lambda err: self.show_status(f"Baglanti hatasi: {err}", "error")
        )
        self._ble.scan_failed.connect(
            lambda err: self.show_status(f"Tarama hatasi: {err}", "error")
        )
        self._ble.scan_finished.connect(
            lambda devs: self.show_status(f"Tarama tamamlandi: {len(devs)} cihaz bulundu.", "ok" if devs else "warn")
        )
        self._ble.command_failed.connect(self._on_ble_command_failed)

        # Initial page
        self.navigate("dashboard")

        # Populate saved device & optional auto-connect
        last_addr = str(self._config.get("last_device_address", "") or "")
        last_name = str(self._config.get("last_device_name", "") or "")
        if last_addr:
            self.conn_bar.add_saved_device(last_addr, last_name)
            if self._config.get("auto_connect", True):
                QTimer.singleShot(700, lambda: self._ble.connect_device(last_addr, last_name))

        if start_minimized and self._tray is not None:
            QTimer.singleShot(100, self.hide)

    # --------------------------------------------------------------- builders
    def _build_sidebar(self) -> QFrame:
        sb = QFrame()
        sb.setObjectName("Sidebar")
        sb.setFixedWidth(212)

        v = QVBoxLayout(sb)
        v.setContentsMargins(12, 16, 12, 14)
        v.setSpacing(5)

        brand = QLabel("LED Panel Controller")
        brand.setObjectName("BrandTitle")
        sub = QLabel("Bluetooth LE")
        sub.setObjectName("BrandSubtitle")
        v.addWidget(brand)
        v.addWidget(sub)
        v.addSpacing(14)

        for key, label, icon_txt in NAV_ITEMS:
            if key == "settings":
                v.addStretch(1)
            btn = QPushButton(f"  {icon_txt}   {label}")
            btn.setObjectName("NavButton")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _=False, k=key: self.navigate(k))
            v.addWidget(btn)
            self._nav_buttons[key] = btn

        ver = QLabel(f"v{APP_VERSION}")
        ver.setStyleSheet("color:#808085; font-size:11px; padding-left:8px; padding-top:6px;")
        v.addWidget(ver)
        return sb

    def _build_preview_strip(self) -> QFrame:
        strip = QFrame()
        strip.setObjectName("PreviewStrip")
        v = QVBoxLayout(strip)
        v.setContentsMargins(14, 8, 14, 10)
        v.setSpacing(4)

        hdr = QHBoxLayout()
        title = QLabel("Canlı önizleme")
        title.setStyleSheet("color:#b6b6b9; font-size:11px; font-weight:600;")
        hdr.addWidget(title)

        self.preview_res_badge = QLabel("64 x 16 px")
        self.preview_res_badge.setStyleSheet(
            "color:#e6e6e6; background:#414143; border:1px solid #59595b; "
            "border-radius:4px; padding:1px 7px; font-size:11px; font-weight:600;"
        )
        hdr.addWidget(self.preview_res_badge)

        self.quick_res_combo = QComboBox()
        self.quick_res_combo.setFixedHeight(22)
        self.quick_res_combo.setStyleSheet("font-size:11px; padding:1px 6px;")
        self.quick_res_combo.addItem("Mod: Otomatik", "auto")
        self.quick_res_combo.addItem("Mod: 64x16", "64x16")
        self.quick_res_combo.addItem("Mod: 32x16", "32x16")
        qidx = self.quick_res_combo.findData(self._config.get("resolution_mode", "auto"))
        if qidx >= 0:
            self.quick_res_combo.setCurrentIndex(qidx)
        self.quick_res_combo.currentIndexChanged.connect(self._on_quick_res_changed)
        hdr.addWidget(self.quick_res_combo)

        hdr.addStretch()

        self.preview_hint_lbl = QLabel("Gondermeden once tasarimin gercek gorunumu")
        self.preview_hint_lbl.setStyleSheet("color:#6e7681; font-size:11px;")
        hdr.addWidget(self.preview_hint_lbl)
        v.addLayout(hdr)

        self.led_preview = LedMatrixPreview(
            width=PANEL_WIDTH,
            height=PANEL_HEIGHT,
            led_style=str(self._config.get("preview_led_style", "dots")),
            show_grid=bool(self._config.get("preview_show_grid", True)),
        )
        self.led_preview.setFixedHeight(104)
        v.addWidget(self.led_preview)
        return strip

    def _build_pages(self) -> None:
        get_size = self.get_canvas_size

        dash = DashboardPage(self._ble, self._config, self._playlist_player, get_size)
        dash.run_preset_requested.connect(
            lambda p: self.execute_preset(p, send_to_panel=True, remember=True)
        )
        dash.navigate_requested.connect(self.navigate)

        text_p = TextPage(self._ble, self._config, get_size)
        clock_p = ClockPage(self._ble, self._config, get_size)
        art_p = PixelArtPage(self._ble, self._config, get_size)
        anim_p = AnimationPage(self._ble, self._config, get_size)

        presets_p = PresetsPage(self._ble, self._config, get_size)
        presets_p.run_preset_requested.connect(
            lambda p: self.execute_preset(p, send_to_panel=True, remember=True)
        )
        presets_p.preview_preset_requested.connect(
            lambda p: self.execute_preset(p, send_to_panel=False, remember=False)
        )
        presets_p.edit_preset_requested.connect(self._edit_preset)

        playlist_p = PlaylistPage(self._ble, self._config, self._playlist_player, get_size)

        settings_p = SettingsPage(self._ble, self._config, get_size)
        settings_p.preview_style_changed.connect(self.led_preview.set_style)
        settings_p.resolution_mode_changed.connect(self._on_resolution_mode_changed)
        settings_p.brightness_applied.connect(self.conn_bar.set_brightness_ui)

        for page in (dash, text_p, clock_p, art_p, anim_p, presets_p, playlist_p, settings_p):
            self.pages[page.page_id] = page
            self.stack.addWidget(page)
            page.preview_frame_ready.connect(self.led_preview.set_frame)
            page.preview_animation_ready.connect(self.led_preview.set_animation)
            page.status_message.connect(self.show_status)
            page.presets_changed.connect(self._on_presets_changed)

    def _setup_system_tray(self) -> None:
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        tray = QSystemTrayIcon(build_app_icon(), self)
        tray.setToolTip(APP_NAME)
        menu = QMenu()

        act_show = QAction("Pencereyi Goster", self)
        act_show.triggered.connect(self._restore_from_tray)
        menu.addAction(act_show)
        menu.addSeparator()

        act_on = QAction("Paneli Ac", self)
        act_on.triggered.connect(lambda: self._ble.set_power(True))
        menu.addAction(act_on)

        act_off = QAction("Paneli Kapat", self)
        act_off.triggered.connect(lambda: self._ble.set_power(False))
        menu.addAction(act_off)

        bright_menu = menu.addMenu("Parlaklik")
        for pct in (25, 50, 75, 100):
            a = QAction(f"%{pct}", self)
            a.triggered.connect(lambda _=False, v=pct: self._tray_set_brightness(v))
            bright_menu.addAction(a)

        menu.addSeparator()
        act_quit = QAction("Cikis", self)
        act_quit.triggered.connect(self.quit_application)
        menu.addAction(act_quit)

        tray.setContextMenu(menu)
        tray.activated.connect(self._on_tray_activated)
        tray.show()
        self._tray = tray

    def _tray_set_brightness(self, pct: int) -> None:
        self._config.set("last_brightness", pct)
        self.conn_bar.set_brightness_ui(pct)
        if self._ble.is_connected:
            self._ble.set_brightness(pct)

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            if self.isVisible():
                self.hide()
            else:
                self._restore_from_tray()

    def _restore_from_tray(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    # --------------------------------------------------------- resolution/ble
    def _apply_ble_preferences(self) -> None:
        self._ble.set_auto_reconnect(bool(self._config.get("auto_reconnect", True)))
        self._ble.set_software_flip_180(bool(self._config.get("software_flip_180", False)))
        mode = str(self._config.get("resolution_mode", "auto"))
        if mode == "64x16":
            self._ble.set_output_override((64, 16))
        elif mode == "32x16":
            self._ble.set_output_override((32, 16))
        else:
            self._ble.set_output_override(None)

    def get_canvas_size(self) -> Tuple[int, int]:
        """Canvas size for editors & preview (default 64x16, or 32x16 if selected)."""
        mode = str(self._config.get("resolution_mode", "auto"))
        if mode == "32x16":
            return (32, 16)
        if mode == "64x16":
            return (64, 16)
        # Auto mode: keep 64x16 preview/design standard unless user explicitly switches to 32x16
        return (PANEL_WIDTH, PANEL_HEIGHT)

    def _on_quick_res_changed(self) -> None:
        mode = self.quick_res_combo.currentData() or "auto"
        self._config.set("resolution_mode", mode)
        self._on_resolution_mode_changed(mode)

    def _on_resolution_mode_changed(self, mode: str) -> None:
        self._apply_ble_preferences()
        qidx = self.quick_res_combo.findData(mode)
        if qidx >= 0 and self.quick_res_combo.currentIndex() != qidx:
            self.quick_res_combo.blockSignals(True)
            self.quick_res_combo.setCurrentIndex(qidx)
            self.quick_res_combo.blockSignals(False)
        w, h = self.get_canvas_size()
        eff_w, eff_h = self._ble.get_effective_output_size()
        self.preview_res_badge.setText(f"Tuval: {w}x{h} | Cikti: {eff_w}x{eff_h}")
        cur = self.stack.currentWidget()
        if isinstance(cur, StudioPage):
            cur.on_shown()

    # ------------------------------------------------------------ navigation
    def navigate(self, page_id: str) -> None:
        target = self.pages.get(page_id)
        if target is None:
            return
        cur = self.stack.currentWidget()
        if isinstance(cur, StudioPage) and cur is not target:
            cur.on_hidden()
        self.stack.setCurrentWidget(target)
        for key, btn in self._nav_buttons.items():
            btn.setProperty("active", key == page_id)
            btn.style().unpolish(btn)
            btn.style().polish(btn)
        target.on_shown()

    def _stop_other_live_outputs(self, keep_page_id: Optional[str] = None) -> None:
        for pid, page in self.pages.items():
            if pid != keep_page_id:
                page.stop_active_output()

    # --------------------------------------------------------------- presets
    def _on_presets_changed(self) -> None:
        dash = self.pages.get("dashboard")
        if isinstance(dash, DashboardPage):
            dash.refresh_presets()
        pr = self.pages.get("presets")
        if isinstance(pr, PresetsPage):
            pr.refresh_list()
        pl = self.pages.get("playlist")
        if isinstance(pl, PlaylistPage):
            pl.refresh_all()

    def _edit_preset(self, preset: Dict[str, Any]) -> None:
        ptype = preset.get("type", "")
        page = self.pages.get(ptype)
        if page is not None:
            self.navigate(ptype)
            page.load_preset_for_edit(preset)
            self.show_status(f"Duzenleniyor: {preset.get('name')}", "info")

    def execute_preset(
        self,
        preset: Dict[str, Any],
        send_to_panel: bool = True,
        remember: bool = True,
    ) -> bool:
        ptype = preset.get("type", "")
        page = self.pages.get(ptype)
        if page is None:
            return False
        if send_to_panel:
            self._stop_other_live_outputs(keep_page_id=ptype)
            if remember and preset.get("id"):
                self._config.set("last_preset_id", preset["id"])
        return page.execute_preset(preset, send_to_panel=send_to_panel)

    # ------------------------------------------------------------- ble hooks
    def _on_ble_connected(self, info: ConnectedDeviceInfo) -> None:
        self._config.set("last_device_address", info.address)
        if info.name and info.name != info.address:
            self._config.set("last_device_name", info.name)

        eff_w, eff_h = self._ble.get_effective_output_size()
        cw, ch = self.get_canvas_size()
        self.preview_res_badge.setText(f"Tuval: {cw}x{ch} | Panel: {eff_w}x{eff_h}")

        for p in self.pages.values():
            p.on_connection_changed(True)

        self.show_status(
            f"Baglandi: {info.name} ({info.address}) — Donanim {info.width}x{info.height}", "ok"
        )

        # Apply saved brightness & optionally restore last content
        br = int(self._config.get("last_brightness", 75))
        QTimer.singleShot(250, lambda: self._ble.set_brightness(br) if self._ble.is_connected else None)

        if self._config.get("restore_last_content", True) and not self._restored_on_connect:
            last_pid = str(self._config.get("last_preset_id", "") or "")
            if last_pid:
                preset = self._config.get_preset_by_id(last_pid)
                if preset:
                    self._restored_on_connect = True
                    QTimer.singleShot(
                        700,
                        lambda pr=preset: self.execute_preset(pr, send_to_panel=True, remember=False)
                        if self._ble.is_connected
                        else None,
                    )

    def _on_ble_disconnected(self, reason: str) -> None:
        self._playlist_player.stop()
        self._stop_other_live_outputs(keep_page_id=None)
        for p in self.pages.values():
            p.on_connection_changed(False)
        msg = "Baglanti kesildi." if reason == "manual" else "Baglanti koptu — otomatik yeniden baglanma bekleniyor."
        self.show_status(msg, "warn")

    def _on_ble_command_failed(self, cmd: str, err: str) -> None:
        now = time.monotonic()
        if err == self._last_err_text and (now - self._last_err_time) < 1.2:
            return
        self._last_err_text = err
        self._last_err_time = now
        self.show_status(f"Komut hatasi ({cmd}): {err}", "error")

    # ------------------------------------------------------------ status bar
    def show_status(self, text: str, level: str = "info", auto_clear: bool = True) -> None:
        col = {
            "info": "#8b949e",
            "ok": "#3fb950",
            "warn": "#d29922",
            "error": "#f85149",
        }.get(level, "#8b949e")
        self._status_lbl.setStyleSheet(f"color:{col}; padding-left:6px;")
        self._status_lbl.setText(text)
        if auto_clear:
            self._status_clear_timer.start(7000 if level == "error" else 4000)

    # --------------------------------------------------------------- closing
    def closeEvent(self, event) -> None:
        if not self._quitting and self._tray is not None and self._config.get("minimize_to_tray", True):
            event.ignore()
            self.hide()
            self._tray.showMessage(
                APP_NAME,
                "Uygulama sistem tepsisinde calismaya devam ediyor.",
                QSystemTrayIcon.MessageIcon.Information,
                2500,
            )
            return
        self._cleanup_and_exit()
        event.accept()

    def quit_application(self) -> None:
        self._quitting = True
        self._cleanup_and_exit()
        QApplication.quit()

    def _cleanup_and_exit(self) -> None:
        self._playlist_player.stop()
        self._stop_other_live_outputs(keep_page_id=None)
        self.led_preview.stop_animation()
        self._ble.shutdown()
        if self._tray is not None:
            self._tray.hide()
