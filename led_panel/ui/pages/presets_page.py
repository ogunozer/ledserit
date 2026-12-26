"""Preset Library Manager Page with edit, duplicate, rename, delete, and JSON import/export."""

from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional, Tuple

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QWidget,
)

from ...core.ble_engine import BLEEngine
from ...core.config import ConfigManager
from ..widgets import Card
from .base import StudioPage

TYPE_NAMES = {
    "all": "Tum Turler",
    "text": "Metin",
    "clock": "Saat",
    "pixel_art": "Pixel Art / Gorsel",
    "animation": "Animasyon",
}


class PresetsPage(StudioPage):
    page_id = "presets"
    title = "Preset Yoneticisi"
    subtitle = "Olusturdugunuz metin, saat, pixel art ve animasyonlari yonetin, duzenleyin veya JSON olarak yedekleyin."

    run_preset_requested = Signal(dict)
    preview_preset_requested = Signal(dict)
    edit_preset_requested = Signal(dict)

    def __init__(
        self,
        ble: BLEEngine,
        config: ConfigManager,
        get_canvas_size: Callable[[], Tuple[int, int]],
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(ble, config, get_canvas_size, parent)
        self._presets_cache: List[Dict[str, Any]] = []

        # Filter + Import/Export row
        top_card = Card("Kutuphane Islemleri")
        frow = QHBoxLayout()
        frow.addWidget(QLabel("Filtre:"))
        self.filter_combo = QComboBox()
        for key, lbl in TYPE_NAMES.items():
            self.filter_combo.addItem(lbl, key)
        self.filter_combo.currentIndexChanged.connect(self.refresh_list)
        frow.addWidget(self.filter_combo)

        frow.addStretch()

        imp_btn = QPushButton("JSON Ice Aktar")
        imp_btn.clicked.connect(self._import_json)
        frow.addWidget(imp_btn)

        exp_btn = QPushButton("JSON Disa Aktar")
        exp_btn.clicked.connect(self._export_json)
        frow.addWidget(exp_btn)
        top_card.add_layout(frow)
        self.content_layout().addWidget(top_card)

        # List card
        list_card = Card("Kayitli Presetler")
        self.list_widget = QListWidget()
        self.list_widget.setMinimumHeight(260)
        self.list_widget.currentRowChanged.connect(self._on_selected)
        self.list_widget.itemDoubleClicked.connect(lambda _it: self._run_selected())
        list_card.add_widget(self.list_widget)

        arow = QHBoxLayout()
        self.run_btn = QPushButton("Panele Gonder")
        self.run_btn.setObjectName("PrimaryButton")
        self.run_btn.clicked.connect(self._run_selected)
        arow.addWidget(self.run_btn)

        prev_btn = QPushButton("Onizle")
        prev_btn.clicked.connect(self._preview_selected)
        arow.addWidget(prev_btn)

        edit_btn = QPushButton("Duzenle")
        edit_btn.clicked.connect(self._edit_selected)
        arow.addWidget(edit_btn)

        ren_btn = QPushButton("Yeniden Adlandir")
        ren_btn.clicked.connect(self._rename_selected)
        arow.addWidget(ren_btn)

        dup_btn = QPushButton("Cogalt")
        dup_btn.clicked.connect(self._duplicate_selected)
        arow.addWidget(dup_btn)

        del_btn = QPushButton("Sil")
        del_btn.setObjectName("DangerButton")
        del_btn.clicked.connect(self._delete_selected)
        arow.addWidget(del_btn)
        arow.addStretch()
        list_card.add_layout(arow)

        self.content_layout().addWidget(list_card)
        self.finish_layout()

        self.refresh_list()
        self.on_connection_changed(self._ble.is_connected)

    def refresh_list(self) -> None:
        flt = self.filter_combo.currentData() or "all"
        all_presets = self._config.get_presets()
        self._presets_cache = [
            p for p in all_presets if flt == "all" or p.get("type") == flt
        ]
        self.list_widget.clear()
        for p in self._presets_cache:
            tlabel = TYPE_NAMES.get(p.get("type", ""), p.get("type", ""))
            item = QListWidgetItem(f"[{tlabel}]  {p.get('name', 'Adsiz')}")
            self.list_widget.addItem(item)

    def _current_preset(self) -> Optional[Dict[str, Any]]:
        row = self.list_widget.currentRow()
        if 0 <= row < len(self._presets_cache):
            return self._presets_cache[row]
        return None

    def _on_selected(self, row: int) -> None:
        if 0 <= row < len(self._presets_cache):
            self.preview_preset_requested.emit(self._presets_cache[row])

    def _run_selected(self) -> None:
        p = self._current_preset()
        if p:
            self.run_preset_requested.emit(p)

    def _preview_selected(self) -> None:
        p = self._current_preset()
        if p:
            self.preview_preset_requested.emit(p)

    def _edit_selected(self) -> None:
        p = self._current_preset()
        if p:
            self.edit_preset_requested.emit(p)

    def _rename_selected(self) -> None:
        p = self._current_preset()
        if not p:
            return
        name, ok = QInputDialog.getText(
            self, "Yeniden Adlandir", "Yeni preset adi:", text=p.get("name", "")
        )
        if ok and name.strip():
            self._config.rename_preset(p["id"], name.strip())
            self.refresh_list()
            self.presets_changed.emit()

    def _duplicate_selected(self) -> None:
        p = self._current_preset()
        if not p:
            return
        self._config.duplicate_preset(p["id"])
        self.refresh_list()
        self.presets_changed.emit()

    def _delete_selected(self) -> None:
        p = self._current_preset()
        if not p:
            return
        ans = QMessageBox.question(
            self, "Preset Sil", f"'{p.get('name')}' preseti silinsin mi?"
        )
        if ans == QMessageBox.StandardButton.Yes:
            self._config.delete_preset(p["id"])
            self.refresh_list()
            self.presets_changed.emit()

    def _export_json(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, "Presetleri JSON Disa Aktar", "panel_presets.json", "JSON (*.json)"
        )
        if not path:
            return
        try:
            cnt = self._config.export_presets_json(path)
            self.status_message.emit(f"{cnt} preset JSON olarak kaydedildi.", "ok")
        except Exception as exc:
            self.status_message.emit(f"Disa aktarma hatasi: {exc}", "error")

    def _import_json(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Preset JSON Ice Aktar", "", "JSON (*.json);;Tum Dosyalar (*.*)"
        )
        if not path:
            return
        try:
            cnt = self._config.import_presets_json(path, merge=True)
            self.refresh_list()
            self.presets_changed.emit()
            self.status_message.emit(f"{cnt} preset ice aktarildi.", "ok")
        except Exception as exc:
            self.status_message.emit(f"Ice aktarma hatasi: {exc}", "error")

    def on_shown(self) -> None:
        self.refresh_list()

    def on_connection_changed(self, connected: bool) -> None:
        self.run_btn.setEnabled(connected)
