"""Dashboard / Home overview page with quick preset launcher and live device card."""

from __future__ import annotations

from typing import Any, Callable, Dict, Optional, Tuple

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ...core.ble_engine import BLEEngine
from ...core.config import ConfigManager
from ...core.playlist_engine import PlaylistPlayer
from ..widgets import Card
from .base import StudioPage

TYPE_BADGES = {
    "text": "METIN",
    "clock": "SAAT",
    "pixel_art": "PIXEL ART",
    "animation": "ANIMASYON",
}


class DashboardPage(StudioPage):
    page_id = "dashboard"
    title = "Kontrol Merkezi"
    subtitle = "Kayitli presetlere tek tikla ulasin, playlist baslatin veya hizli araclara gecin."

    run_preset_requested = Signal(dict)
    navigate_requested = Signal(str)

    def __init__(
        self,
        ble: BLEEngine,
        config: ConfigManager,
        playlist_player: PlaylistPlayer,
        get_canvas_size: Callable[[], Tuple[int, int]],
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(ble, config, get_canvas_size, parent)
        self._player = playlist_player

        # --- Quick status / shortcuts row ---
        top_row = QHBoxLayout()
        top_row.setSpacing(12)

        dev_card = Card("Cihaz Ozeti")
        self.dev_summary_lbl = QLabel("Bagli cihaz yok. Yukaridaki 'Tara' butonuyla paneli bulun.")
        self.dev_summary_lbl.setWordWrap(True)
        self.dev_summary_lbl.setStyleSheet("color:#b6b6b9;")
        dev_card.add_widget(self.dev_summary_lbl)

        qrow = QHBoxLayout()
        for pid, label in (
            ("text", "+ Metin"),
            ("clock", "+ Saat"),
            ("pixel_art", "+ Pixel Art"),
            ("animation", "+ Ambiyans"),
        ):
            b = QPushButton(label)
            b.clicked.connect(lambda _=False, target=pid: self.navigate_requested.emit(target))
            qrow.addWidget(b)
        qrow.addStretch()
        dev_card.add_layout(qrow)
        top_row.addWidget(dev_card, 1)

        pl_card = Card("Playlist Durumu")
        self.pl_status_lbl = QLabel("Aktif playlist yok.")
        self.pl_status_lbl.setStyleSheet("color:#b6b6b9;")
        pl_card.add_widget(self.pl_status_lbl)

        prow = QHBoxLayout()
        self.quick_pl_btn = QPushButton("Varsayilan Playlisti Baslat")
        self.quick_pl_btn.setObjectName("PrimaryButton")
        self.quick_pl_btn.clicked.connect(self._toggle_default_playlist)
        prow.addWidget(self.quick_pl_btn)

        open_pl_btn = QPushButton("Playlistleri Duzenle")
        open_pl_btn.clicked.connect(lambda: self.navigate_requested.emit("playlist"))
        prow.addWidget(open_pl_btn)
        prow.addStretch()
        pl_card.add_layout(prow)
        top_row.addWidget(pl_card, 1)

        self.content_layout().addLayout(top_row)

        # --- Quick Preset Grid ---
        self._preset_card = Card("Hizli Presetler")
        self._preset_grid_holder = QWidget()
        self._preset_grid_holder.setObjectName("PresetGrid")
        self._preset_grid_holder.setStyleSheet("#PresetGrid { background: transparent; }")
        self._preset_grid = QGridLayout(self._preset_grid_holder)
        self._preset_grid.setSpacing(8)
        self._preset_grid.setContentsMargins(0, 0, 0, 0)
        self._preset_card.add_widget(self._preset_grid_holder)
        self.content_layout().addWidget(self._preset_card)

        self.finish_layout()

        # Wire playlist status signals
        self._player.started.connect(self._on_pl_started)
        self._player.stopped.connect(self._on_pl_stopped)
        self._player.item_changed.connect(self._on_pl_item)
        self._player.waiting_schedule.connect(lambda msg: self.pl_status_lbl.setText(msg))

        self.refresh_presets()
        self.on_connection_changed(self._ble.is_connected)

    def refresh_presets(self) -> None:
        while self._preset_grid.count():
            item = self._preset_grid.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

        presets = self._config.get_presets()
        if not presets:
            lbl = QLabel("Henuz kayitli preset yok. Metin, Saat, Pixel Art veya Animasyon olusturup kaydedin.")
            lbl.setStyleSheet("color:#b6b6b9;")
            self._preset_grid.addWidget(lbl, 0, 0)
            return

        cols = 3
        for idx, preset in enumerate(presets):
            tile = QWidget()
            tile.setObjectName("PresetTile")
            tile.setStyleSheet(
                "QWidget#PresetTile { background:#1b1b1c; border:1px solid #39393b; border-radius:4px; }"
                "QWidget#PresetTile:hover { border-color:#808085; }"
            )
            tv = QVBoxLayout(tile)
            tv.setContentsMargins(10, 8, 10, 8)
            tv.setSpacing(6)

            badge = TYPE_BADGES.get(preset.get("type", ""), "PRESET")
            b_lbl = QLabel(badge)
            b_lbl.setStyleSheet(
                "color:#e6e6e6; font-size:10px; font-weight:700; border:none; background:transparent;"
            )
            tv.addWidget(b_lbl)

            n_lbl = QLabel(preset.get("name", "Adsiz"))
            n_lbl.setStyleSheet(
                "color:#f5f5f4; font-weight:600; font-size:13px; border:none; background:transparent;"
            )
            n_lbl.setWordWrap(True)
            tv.addWidget(n_lbl)

            btn_row = QHBoxLayout()
            run_btn = QPushButton("Goster")
            run_btn.setObjectName("PrimaryButton")
            run_btn.clicked.connect(lambda _=False, p=preset: self.run_preset_requested.emit(p))
            btn_row.addWidget(run_btn)
            btn_row.addStretch()
            tv.addLayout(btn_row)

            self._preset_grid.addWidget(tile, idx // cols, idx % cols)

    def _toggle_default_playlist(self) -> None:
        if self._player.is_running:
            self._player.stop()
            return
        pls = self._config.get_playlists()
        if not pls:
            self.status_message.emit("Once Playlist sekmesinden bir playlist olusturun.", "warn")
            return
        if not self._ble.is_connected:
            self.status_message.emit("Playlist calistirmak icin once cihaza baglanin.", "warn")
            return
        self._player.start(pls[0])

    def _on_pl_started(self, name: str) -> None:
        self.pl_status_lbl.setText(f"Caliniyor: {name}")
        self.pl_status_lbl.setStyleSheet("color:#3fb950; font-weight:600;")
        self.quick_pl_btn.setText("Playlisti Durdur")
        self.quick_pl_btn.setObjectName("DangerButton")
        self.quick_pl_btn.style().unpolish(self.quick_pl_btn)
        self.quick_pl_btn.style().polish(self.quick_pl_btn)

    def _on_pl_stopped(self) -> None:
        self.pl_status_lbl.setText("Aktif playlist yok.")
        self.pl_status_lbl.setStyleSheet("color:#b6b6b9;")
        self.quick_pl_btn.setText("Varsayilan Playlisti Baslat")
        self.quick_pl_btn.setObjectName("PrimaryButton")
        self.quick_pl_btn.style().unpolish(self.quick_pl_btn)
        self.quick_pl_btn.style().polish(self.quick_pl_btn)

    def _on_pl_item(self, idx: int, pname: str, dur: int) -> None:
        self.pl_status_lbl.setText(f"Oge #{idx + 1}: {pname} ({dur} sn)")

    def on_connection_changed(self, connected: bool) -> None:
        info = self._ble.device_info
        if connected and info:
            eff_w, eff_h = self._ble.get_effective_output_size()
            self.dev_summary_lbl.setText(
                f"Bagli: {info.name} ({info.address})\n"
                f"Donanim Algilanan: {info.width}x{info.height} (Tip {info.led_type}) | "
                f"Aktif Cikti: {eff_w}x{eff_h}"
            )
            self.dev_summary_lbl.setStyleSheet("color:#3fb950;")
        else:
            self.dev_summary_lbl.setText("Bagli cihaz yok. Yukaridaki 'Tara' butonuyla paneli bulun.")
            self.dev_summary_lbl.setStyleSheet("color:#b6b6b9;")

    def on_shown(self) -> None:
        self.refresh_presets()
        self.on_connection_changed(self._ble.is_connected)
