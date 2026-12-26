"""Playlist Editor & Scheduler Page."""

from __future__ import annotations

import copy
from typing import Any, Callable, Dict, List, Optional, Tuple

from PySide6.QtCore import QTime
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTimeEdit,
    QVBoxLayout,
    QWidget,
)

from ...core.ble_engine import BLEEngine
from ...core.config import ConfigManager
from ...core.playlist_engine import PlaylistPlayer
from ..widgets import Card
from .base import StudioPage

DAY_LABELS = ["Pzt", "Sal", "Car", "Per", "Cum", "Cmt", "Paz"]


class PlaylistPage(StudioPage):
    page_id = "playlist"
    title = "Playlist ve Zamanlama"
    subtitle = "Presetleri sira, sure, dongu ve saat/gun zamanlamasi ile otomatik olarak panelde oynatin."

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
        self._playlists: List[Dict[str, Any]] = []
        self._current_pl: Optional[Dict[str, Any]] = None

        split = QHBoxLayout()
        split.setSpacing(12)

        # Left: Playlist selector
        left_card = Card("Playlistler")
        self.pl_list = QListWidget()
        self.pl_list.setMinimumWidth(210)
        self.pl_list.setMinimumHeight(260)
        self.pl_list.currentRowChanged.connect(self._on_pl_selected)
        left_card.add_widget(self.pl_list)

        lbtns = QHBoxLayout()
        new_btn = QPushButton("+ Yeni")
        new_btn.clicked.connect(self._new_playlist)
        lbtns.addWidget(new_btn)

        del_btn = QPushButton("Sil")
        del_btn.setObjectName("DangerButton")
        del_btn.clicked.connect(self._delete_playlist)
        lbtns.addWidget(del_btn)
        left_card.add_layout(lbtns)

        io_btns = QHBoxLayout()
        imp_btn = QPushButton("JSON Al")
        imp_btn.clicked.connect(self._import_json)
        io_btns.addWidget(imp_btn)

        exp_btn = QPushButton("JSON Ver")
        exp_btn.clicked.connect(self._export_json)
        io_btns.addWidget(exp_btn)
        left_card.add_layout(io_btns)

        split.addWidget(left_card, 1)

        # Right: Playlist editor
        right_holder = QWidget()
        rv = QVBoxLayout(right_holder)
        rv.setContentsMargins(0, 0, 0, 0)
        rv.setSpacing(10)

        meta_card = Card("Playlist Ayarlari ve Zamanlama")
        mf = QFormLayout()
        mf.setSpacing(8)

        self.name_edit = QLineEdit()
        mf.addRow("Playlist Adi", self.name_edit)

        opt_row = QHBoxLayout()
        self.loop_chk = QCheckBox("Surekli Dongu (Loop)")
        self.loop_chk.setChecked(True)
        opt_row.addWidget(self.loop_chk)

        self.sched_chk = QCheckBox("Zamanlama Kullan")
        self.sched_chk.stateChanged.connect(self._toggle_schedule_controls)
        opt_row.addWidget(self.sched_chk)
        opt_row.addStretch()
        mf.addRow("Secenekler", opt_row)

        time_row = QHBoxLayout()
        time_row.addWidget(QLabel("Baslangic:"))
        self.start_time = QTimeEdit(QTime(8, 0))
        self.start_time.setDisplayFormat("HH:mm")
        time_row.addWidget(self.start_time)
        time_row.addWidget(QLabel("Bitis:"))
        self.end_time = QTimeEdit(QTime(23, 0))
        self.end_time.setDisplayFormat("HH:mm")
        time_row.addWidget(self.end_time)
        time_row.addStretch()
        mf.addRow("Saat Araligi", time_row)

        day_row = QHBoxLayout()
        self.day_checks: List[QCheckBox] = []
        for lbl in DAY_LABELS:
            chk = QCheckBox(lbl)
            chk.setChecked(True)
            self.day_checks.append(chk)
            day_row.addWidget(chk)
        day_row.addStretch()
        mf.addRow("Gunler", day_row)

        meta_card.add_layout(mf)
        rv.addWidget(meta_card)

        items_card = Card("Oynatma Sirasi")
        add_row = QHBoxLayout()
        self.preset_combo = QComboBox()
        add_row.addWidget(self.preset_combo, 1)

        add_row.addWidget(QLabel("Sure:"))
        self.dur_spin = QSpinBox()
        self.dur_spin.setRange(2, 3600)
        self.dur_spin.setValue(15)
        self.dur_spin.setSuffix(" sn")
        add_row.addWidget(self.dur_spin)

        add_item_btn = QPushButton("+ Ekle")
        add_item_btn.clicked.connect(self._add_item)
        add_row.addWidget(add_item_btn)
        items_card.add_layout(add_row)

        self.items_list = QListWidget()
        self.items_list.setMinimumHeight(140)
        items_card.add_widget(self.items_list)

        ord_row = QHBoxLayout()
        for lbl, fn in (
            ("▲ Yukari", lambda: self._move_item(-1)),
            ("▼ Asagi", lambda: self._move_item(1)),
            ("Sureyi Guncelle", self._update_item_duration),
            ("Ogeyi Kaldir", self._remove_item),
        ):
            b = QPushButton(lbl)
            b.clicked.connect(fn)
            ord_row.addWidget(b)
        ord_row.addStretch()
        items_card.add_layout(ord_row)
        rv.addWidget(items_card)

        # Playback controls
        ctrl_row = QHBoxLayout()
        save_btn = QPushButton("Degisiklikleri Kaydet")
        save_btn.clicked.connect(self._save_current)
        ctrl_row.addWidget(save_btn)

        self.play_btn = QPushButton("Oynat")
        self.play_btn.setObjectName("PrimaryButton")
        self.play_btn.clicked.connect(self._play_current)
        ctrl_row.addWidget(self.play_btn)

        self.next_btn = QPushButton("Sonraki ▶")
        self.next_btn.clicked.connect(self._player.next_item)
        ctrl_row.addWidget(self.next_btn)

        self.stop_btn = QPushButton("Durdur")
        self.stop_btn.setObjectName("DangerButton")
        self.stop_btn.clicked.connect(self._player.stop)
        ctrl_row.addWidget(self.stop_btn)

        self.live_lbl = QLabel("Durduruldu")
        self.live_lbl.setStyleSheet("color:#b6b6b9;")
        ctrl_row.addWidget(self.live_lbl, 1)
        rv.addLayout(ctrl_row)

        split.addWidget(right_holder, 2)
        self.content_layout().addLayout(split)
        self.finish_layout()

        self._player.started.connect(lambda n: self.live_lbl.setText(f"Caliniyor: {n}"))
        self._player.stopped.connect(lambda: self.live_lbl.setText("Durduruldu"))
        self._player.item_changed.connect(
            lambda idx, pn, dur: self.live_lbl.setText(f"Oge #{idx + 1}: {pn} ({dur} sn)")
        )
        self._player.waiting_schedule.connect(lambda m: self.live_lbl.setText(m))

        self.refresh_all()
        self.on_connection_changed(self._ble.is_connected)

    # --------------------------------------------------------------- helpers
    def refresh_all(self) -> None:
        self._refresh_preset_combo()
        self._playlists = self._config.get_playlists()
        prev_id = self._current_pl.get("id") if self._current_pl else None
        self.pl_list.blockSignals(True)
        self.pl_list.clear()
        sel_idx = 0
        for idx, pl in enumerate(self._playlists):
            self.pl_list.addItem(f"{pl.get('name', 'Adsiz')} ({len(pl.get('items', []))} oge)")
            if pl.get("id") == prev_id:
                sel_idx = idx
        self.pl_list.blockSignals(False)
        if self._playlists:
            self.pl_list.setCurrentRow(sel_idx)
            self._on_pl_selected(sel_idx)
        else:
            self._current_pl = None
            self.items_list.clear()

    def _refresh_preset_combo(self) -> None:
        self.preset_combo.clear()
        for p in self._config.get_presets():
            self.preset_combo.addItem(f"[{p.get('type')}] {p.get('name')}", p.get("id"))

    def _on_pl_selected(self, row: int) -> None:
        if not (0 <= row < len(self._playlists)):
            self._current_pl = None
            return
        pl = copy.deepcopy(self._playlists[row])
        self._current_pl = pl
        self.name_edit.setText(pl.get("name", ""))
        self.loop_chk.setChecked(bool(pl.get("loop", True)))
        self.sched_chk.setChecked(bool(pl.get("schedule_enabled", False)))

        st = str(pl.get("schedule_start", "08:00")).split(":")
        en = str(pl.get("schedule_end", "23:00")).split(":")
        if len(st) == 2:
            self.start_time.setTime(QTime(int(st[0]), int(st[1])))
        if len(en) == 2:
            self.end_time.setTime(QTime(int(en[0]), int(en[1])))

        days = set(pl.get("schedule_days", [0, 1, 2, 3, 4, 5, 6]))
        for idx, chk in enumerate(self.day_checks):
            chk.setChecked(idx in days)

        self._toggle_schedule_controls()
        self._refresh_items_list()

    def _toggle_schedule_controls(self) -> None:
        en = self.sched_chk.isChecked()
        self.start_time.setEnabled(en)
        self.end_time.setEnabled(en)
        for chk in self.day_checks:
            chk.setEnabled(en)

    def _refresh_items_list(self) -> None:
        self.items_list.clear()
        if not self._current_pl:
            return
        preset_map = {p["id"]: p.get("name", "?") for p in self._config.get_presets()}
        for idx, item in enumerate(self._current_pl.get("items", [])):
            pid = item.get("preset_id", "")
            pname = preset_map.get(pid, f"(Silinmis preset: {pid})")
            dur = int(item.get("duration_sec", 10))
            self.items_list.addItem(f"{idx + 1}. {pname}  —  {dur} sn")

    # ------------------------------------------------------------ operations
    def _new_playlist(self) -> None:
        name, ok = QInputDialog.getText(self, "Yeni Playlist", "Playlist adi:", text="Yeni Playlist")
        if not ok or not name.strip():
            return
        pl = {
            "name": name.strip(),
            "loop": True,
            "schedule_enabled": False,
            "schedule_start": "08:00",
            "schedule_end": "23:00",
            "schedule_days": [0, 1, 2, 3, 4, 5, 6],
            "items": [],
        }
        saved = self._config.upsert_playlist(pl)
        self._current_pl = saved
        self.refresh_all()
        self.playlists_changed.emit()

    def _delete_playlist(self) -> None:
        if not self._current_pl:
            return
        if QMessageBox.question(
            self, "Playlist Sil", f"'{self._current_pl.get('name')}' silinsin mi?"
        ) == QMessageBox.StandardButton.Yes:
            if self._player.current_playlist_id == self._current_pl.get("id"):
                self._player.stop()
            self._config.delete_playlist(self._current_pl["id"])
            self._current_pl = None
            self.refresh_all()
            self.playlists_changed.emit()

    def _add_item(self) -> None:
        if not self._current_pl:
            self._new_playlist()
            if not self._current_pl:
                return
        pid = self.preset_combo.currentData()
        if not pid:
            return
        self._current_pl.setdefault("items", []).append(
            {"preset_id": pid, "duration_sec": self.dur_spin.value()}
        )
        self._refresh_items_list()

    def _move_item(self, delta: int) -> None:
        if not self._current_pl:
            return
        items = self._current_pl.get("items", [])
        row = self.items_list.currentRow()
        new_row = row + delta
        if 0 <= row < len(items) and 0 <= new_row < len(items):
            items[row], items[new_row] = items[new_row], items[row]
            self._refresh_items_list()
            self.items_list.setCurrentRow(new_row)

    def _update_item_duration(self) -> None:
        if not self._current_pl:
            return
        row = self.items_list.currentRow()
        items = self._current_pl.get("items", [])
        if 0 <= row < len(items):
            items[row]["duration_sec"] = self.dur_spin.value()
            self._refresh_items_list()
            self.items_list.setCurrentRow(row)

    def _remove_item(self) -> None:
        if not self._current_pl:
            return
        row = self.items_list.currentRow()
        items = self._current_pl.get("items", [])
        if 0 <= row < len(items):
            items.pop(row)
            self._refresh_items_list()

    def _save_current(self) -> Optional[Dict[str, Any]]:
        if not self._current_pl:
            return None
        self._current_pl["name"] = self.name_edit.text().strip() or "Adsiz Playlist"
        self._current_pl["loop"] = self.loop_chk.isChecked()
        self._current_pl["schedule_enabled"] = self.sched_chk.isChecked()
        self._current_pl["schedule_start"] = self.start_time.time().toString("HH:mm")
        self._current_pl["schedule_end"] = self.end_time.time().toString("HH:mm")
        self._current_pl["schedule_days"] = [
            i for i, chk in enumerate(self.day_checks) if chk.isChecked()
        ]
        saved = self._config.upsert_playlist(self._current_pl)
        self._current_pl = saved
        self.refresh_all()
        self.playlists_changed.emit()
        self.status_message.emit(f"Playlist kaydedildi: {saved['name']}", "ok")
        return saved

    def _play_current(self) -> None:
        if not self._ble.is_connected:
            self.status_message.emit("Playlist baslatmak icin once cihaza baglanin.", "warn")
            return
        saved = self._save_current()
        if not saved or not saved.get("items"):
            self.status_message.emit("Playliste en az bir preset ekleyin.", "warn")
            return
        self._player.start(saved)

    def _export_json(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, "Playlistleri Disa Aktar", "panel_playlists.json", "JSON (*.json)"
        )
        if not path:
            return
        cnt = self._config.export_playlists_json(path)
        self.status_message.emit(f"{cnt} playlist JSON olarak kaydedildi.", "ok")

    def _import_json(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Playlist JSON Ice Aktar", "", "JSON (*.json)"
        )
        if not path:
            return
        try:
            cnt = self._config.import_playlists_json(path)
            self.refresh_all()
            self.status_message.emit(f"{cnt} playlist ice aktarildi.", "ok")
        except Exception as exc:
            self.status_message.emit(f"Playlist ice aktarma hatasi: {exc}", "error")

    def on_shown(self) -> None:
        self.refresh_all()

    def on_connection_changed(self, connected: bool) -> None:
        self.play_btn.setEnabled(connected)
