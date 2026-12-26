"""Animations & Ambiance Studio Page (Procedural + Custom Keyframe Animator)."""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from PIL import Image
from PySide6.QtCore import Qt, QTime, QTimer
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListWidget,
    QPushButton,
    QSlider,
    QSpinBox,
    QTabWidget,
    QTimeEdit,
    QVBoxLayout,
    QWidget,
)

from ...core.ble_engine import BLEEngine
from ...core.config import ConfigManager
from ...core.paths import get_presets_assets_dir, resolve_asset_path
from ...graphics.animation_engine import (
    ANIMATION_TYPES,
    COLOR_SCHEMES,
    AnimationEngine,
    AnimationState,
)
from ...graphics.image_processor import export_gif, load_media_frames
from ..widgets import Card, ColorButton
from .base import StudioPage


class AnimationPage(StudioPage):
    page_id = "animation"
    title = "Animasyon ve Ambiyans"
    subtitle = "11 hazır efekt arasından seçim yapın veya kendi animasyonunuzu oluşturun."

    def __init__(
        self,
        ble: BLEEngine,
        config: ConfigManager,
        get_canvas_size: Callable[[], Tuple[int, int]],
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(ble, config, get_canvas_size, parent)
        self._editing_preset_id: Optional[str] = None
        w, h = self.canvas_size()
        self._engine = AnimationEngine(w, h)
        self._stream_state = AnimationState()
        self._streaming = False

        # Live BLE streaming timer (throttled safely)
        self._stream_timer = QTimer(self)
        self._stream_timer.timeout.connect(self._stream_tick)

        # Debounce preview generation on slider drags
        self._preview_debounce = QTimer(self)
        self._preview_debounce.setSingleShot(True)
        self._preview_debounce.setInterval(90)
        self._preview_debounce.timeout.connect(self._render_proc_preview_now)

        # Custom keyframe animation state
        self._custom_frames: List[Image.Image] = []
        self._custom_durs: List[int] = []

        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_procedural_tab(), "Prosedurel Ambiyans")
        self.tabs.addTab(self._build_custom_tab(), "Ozel Animasyon Olusturucu")
        self.tabs.addTab(self._build_native_tab(), "iPixel Dahili Modlar (Donanim)")
        self.tabs.currentChanged.connect(self._on_tab_changed)
        self.content_layout().addWidget(self.tabs)

        self.finish_layout()
        self.on_connection_changed(self._ble.is_connected)

    # -------------------------------------------------------- procedural tab
    def _build_procedural_tab(self) -> QWidget:
        tab = QWidget()
        v = QVBoxLayout(tab)
        v.setContentsMargins(12, 12, 12, 12)
        v.setSpacing(10)

        card = Card("Efekt ve Renk Ayarlari")
        f = QFormLayout()
        self.effect_form = f
        f.setHorizontalSpacing(12)
        f.setVerticalSpacing(8)

        self.anim_combo = QComboBox()
        for key, lbl in ANIMATION_TYPES:
            self.anim_combo.addItem(lbl, key)
        self.anim_combo.currentIndexChanged.connect(self._on_effect_changed)
        f.addRow("Animasyon", self.anim_combo)

        self.scheme_combo = QComboBox()
        for key, lbl in COLOR_SCHEMES:
            self.scheme_combo.addItem(lbl, key)
        self.scheme_combo.setCurrentIndex(1)  # green
        self.scheme_combo.currentIndexChanged.connect(self._preview_procedural)
        f.addRow("Renk Semasi", self.scheme_combo)

        crow = QHBoxLayout()
        crow.addWidget(QLabel("Renk 1:"))
        self.c1_btn = ColorButton("#00D4FF")
        self.c1_btn.color_changed.connect(self._preview_procedural)
        crow.addWidget(self.c1_btn)
        crow.addWidget(QLabel("Renk 2:"))
        self.c2_btn = ColorButton("#9500FF")
        self.c2_btn.color_changed.connect(self._preview_procedural)
        crow.addWidget(self.c2_btn)
        crow.addStretch()
        f.addRow("Ozel Renkler", crow)
        self.custom_colors_row = crow

        fps_row = QHBoxLayout()
        self.fps_slider = QSlider(Qt.Orientation.Horizontal)
        self.fps_slider.setRange(2, 20)
        self.fps_slider.setValue(10)
        self.fps_slider.valueChanged.connect(self._on_fps_changed)
        self.fps_lbl = QLabel("10 FPS")
        self.fps_lbl.setFixedWidth(54)
        fps_row.addWidget(self.fps_slider, 1)
        fps_row.addWidget(self.fps_lbl)
        f.addRow("Hiz (FPS)", fps_row)

        self.frames_spin = QSpinBox()
        self.frames_spin.setRange(12, 48)
        self.frames_spin.setValue(28)
        self.frames_spin.setSuffix(" kare (Kusursuz GIF dongusu)")
        f.addRow("GIF Kare Sayisi", self.frames_spin)

        dens_row = QHBoxLayout()
        self.density_slider = QSlider(Qt.Orientation.Horizontal)
        self.density_slider.setRange(10, 90)
        self.density_slider.setValue(35)
        self.density_slider.valueChanged.connect(lambda val: self.dens_lbl.setText(f"%{val}"))
        self.density_slider.valueChanged.connect(self._preview_pulse_density)
        self.dens_lbl = QLabel("%35")
        self.dens_lbl.setFixedWidth(36)
        dens_row.addWidget(self.density_slider, 1)
        dens_row.addWidget(self.dens_lbl)
        f.addRow("Yogunluk", dens_row)

        self.send_mode_combo = QComboBox()
        self.send_mode_combo.addItem("Panel Yerel GIF Yukleme (Onerilen — Sifir BLE Trafigi)", "gif")
        self.send_mode_combo.addItem("Canli BLE Kare Yayini (~3 FPS, Sonsuz)", "stream")
        f.addRow("Gonderim Modu", self.send_mode_combo)

        card.add_layout(f)
        v.addWidget(card)

        # Action buttons
        act = QHBoxLayout()
        prev_btn = QPushButton("Onizlemeyi Yenile")
        prev_btn.clicked.connect(self._preview_procedural)
        act.addWidget(prev_btn)

        self.send_proc_btn = QPushButton("Panele Gonder")
        self.send_proc_btn.setObjectName("PrimaryButton")
        self.send_proc_btn.clicked.connect(self.send_procedural_to_panel)
        act.addWidget(self.send_proc_btn)

        self.stop_stream_btn = QPushButton("Yayini Durdur")
        self.stop_stream_btn.setObjectName("DangerButton")
        self.stop_stream_btn.setEnabled(False)
        self.stop_stream_btn.clicked.connect(self.stop_active_output)
        act.addWidget(self.stop_stream_btn)

        save_btn = QPushButton("Preset Kaydet")
        save_btn.clicked.connect(self._save_procedural_preset)
        act.addWidget(save_btn)

        exp_btn = QPushButton("GIF Disa Aktar")
        exp_btn.clicked.connect(self._export_procedural_gif)
        act.addWidget(exp_btn)
        act.addStretch()
        v.addLayout(act)
        v.addStretch()
        return tab

    # ------------------------------------------------------------ custom tab
    def _build_custom_tab(self) -> QWidget:
        tab = QWidget()
        v = QVBoxLayout(tab)
        v.setContentsMargins(12, 12, 12, 12)
        v.setSpacing(10)

        card = Card("Kare Sirasi (Custom Keyframe Animasyon)")
        info = QLabel(
            "Birden fazla PNG/GIF karesi ekleyerek kendi animasyonunuzu olusturun, kare surelerini ayarlayin ve panele GIF olarak yukleyin."
        )
        info.setWordWrap(True)
        info.setStyleSheet("color:#b6b6b9;")
        card.add_widget(info)

        self.custom_list = QListWidget()
        self.custom_list.setMinimumHeight(140)
        self.custom_list.currentRowChanged.connect(self._on_custom_row_selected)
        card.add_widget(self.custom_list)

        brow = QHBoxLayout()
        add_files_btn = QPushButton("+ Gorsel/GIF Ekle...")
        add_files_btn.clicked.connect(self._custom_add_files)
        brow.addWidget(add_files_btn)

        add_proc_btn = QPushButton("+ Prosedurelden Kare Ekle")
        add_proc_btn.clicked.connect(self._custom_add_from_proc)
        brow.addWidget(add_proc_btn)

        dup_btn = QPushButton("Cogalt")
        dup_btn.clicked.connect(self._custom_dup)
        brow.addWidget(dup_btn)

        up_btn = QPushButton("▲")
        up_btn.setFixedWidth(30)
        up_btn.clicked.connect(lambda: self._custom_move(-1))
        brow.addWidget(up_btn)

        dn_btn = QPushButton("▼")
        dn_btn.setFixedWidth(30)
        dn_btn.clicked.connect(lambda: self._custom_move(1))
        brow.addWidget(dn_btn)

        del_btn = QPushButton("Sil")
        del_btn.clicked.connect(self._custom_del)
        brow.addWidget(del_btn)

        brow.addSpacing(10)
        brow.addWidget(QLabel("Sure:"))
        self.custom_dur_spin = QSpinBox()
        self.custom_dur_spin.setRange(40, 5000)
        self.custom_dur_spin.setSingleStep(20)
        self.custom_dur_spin.setValue(140)
        self.custom_dur_spin.setSuffix(" ms")
        self.custom_dur_spin.valueChanged.connect(self._on_custom_dur_changed)
        brow.addWidget(self.custom_dur_spin)
        brow.addStretch()
        card.add_layout(brow)
        v.addWidget(card)

        act = QHBoxLayout()
        prev_c = QPushButton("Onizle")
        prev_c.clicked.connect(self._preview_custom)
        act.addWidget(prev_c)

        self.send_custom_btn = QPushButton("Panele GIF Olarak Gonder")
        self.send_custom_btn.setObjectName("PrimaryButton")
        self.send_custom_btn.clicked.connect(self._send_custom)
        act.addWidget(self.send_custom_btn)

        save_c = QPushButton("Preset Kaydet")
        save_c.clicked.connect(self._save_custom_preset)
        act.addWidget(save_c)

        exp_c = QPushButton("GIF Kaydet")
        exp_c.clicked.connect(self._export_custom_gif)
        act.addWidget(exp_c)
        act.addStretch()
        v.addLayout(act)
        v.addStretch()
        return tab

    # ------------------------------------------------------------ native tab
    def _build_native_tab(self) -> QWidget:
        tab = QWidget()
        v = QVBoxLayout(tab)
        v.setContentsMargins(12, 12, 12, 12)
        v.setSpacing(10)

        note = QLabel(
            "Bu modlar dogrudan LED panelin kendi islemcisinde (iPixel Color donanim protokolunde) calisir. "
            "Not: Bazi modeller belirli donanim komutlarini desteklemeyebilir."
        )
        note.setWordWrap(True)
        note.setStyleSheet("color:#b6b6b9;")
        v.addWidget(note)

        # Scoreboard card
        sc_card = Card("Donanim Skor Tablosu (0–99)")
        srow = QHBoxLayout()
        srow.addWidget(QLabel("Takim 1:"))
        self.score1_spin = QSpinBox()
        self.score1_spin.setRange(0, 99)
        srow.addWidget(self.score1_spin)
        p1_inc = QPushButton("+1")
        p1_inc.setFixedWidth(36)
        p1_inc.clicked.connect(lambda: self._bump_score(1))
        srow.addWidget(p1_inc)

        srow.addSpacing(14)
        srow.addWidget(QLabel("Takim 2:"))
        self.score2_spin = QSpinBox()
        self.score2_spin.setRange(0, 99)
        srow.addWidget(self.score2_spin)
        p2_inc = QPushButton("+1")
        p2_inc.setFixedWidth(36)
        p2_inc.clicked.connect(lambda: self._bump_score(2))
        srow.addWidget(p2_inc)

        self.send_score_btn = QPushButton("Skoru Gonder")
        self.send_score_btn.setObjectName("PrimaryButton")
        self.send_score_btn.clicked.connect(self._send_scores)
        srow.addWidget(self.send_score_btn)
        srow.addStretch()
        sc_card.add_layout(srow)
        v.addWidget(sc_card)

        # Stopwatch + Rhythm row
        mid = QHBoxLayout()
        tm_card = Card("Donanim Kronometresi")
        trow = QHBoxLayout()
        self.tm_start_btn = QPushButton("Baslat")
        self.tm_start_btn.setObjectName("SuccessButton")
        self.tm_start_btn.clicked.connect(lambda: self._ble.set_timer("start"))
        self.tm_pause_btn = QPushButton("Duraklat")
        self.tm_pause_btn.clicked.connect(lambda: self._ble.set_timer("pause"))
        self.tm_stop_btn = QPushButton("Durdur / Sifirla")
        self.tm_stop_btn.setObjectName("DangerButton")
        self.tm_stop_btn.clicked.connect(lambda: self._ble.set_timer("stop"))
        trow.addWidget(self.tm_start_btn)
        trow.addWidget(self.tm_pause_btn)
        trow.addWidget(self.tm_stop_btn)
        trow.addStretch()
        tm_card.add_layout(trow)
        mid.addWidget(tm_card, 1)

        rh_card = Card("Dahili Ritim / Ekolayzer Modu")
        rrow = QHBoxLayout()
        self.rhythm_style = QComboBox()
        self.rhythm_style.addItem("Stil 0", 0)
        self.rhythm_style.addItem("Stil 1", 1)
        rrow.addWidget(self.rhythm_style)
        rrow.addWidget(QLabel("Seviye:"))
        self.rhythm_lvl = QSpinBox()
        self.rhythm_lvl.setRange(0, 7)
        self.rhythm_lvl.setValue(4)
        rrow.addWidget(self.rhythm_lvl)
        self.send_rhythm_btn = QPushButton("Uygula")
        self.send_rhythm_btn.setObjectName("PrimaryButton")
        self.send_rhythm_btn.clicked.connect(
            lambda: self._ble.set_rhythm_mode_2(
                int(self.rhythm_style.currentData() or 0), self.rhythm_lvl.value()
            )
        )
        rrow.addWidget(self.send_rhythm_btn)
        rrow.addStretch()
        rh_card.add_layout(rrow)
        mid.addWidget(rh_card, 1)
        v.addLayout(mid)

        # Hardware Power Schedule card
        sch_card = Card("Donanim Acma / Kapama Zamanlayicisi (Panel Ici)")
        sch_row = QHBoxLayout()
        self.hw_sched_time = QTimeEdit(QTime(23, 0))
        self.hw_sched_time.setDisplayFormat("HH:mm")
        sch_row.addWidget(QLabel("Saat:"))
        sch_row.addWidget(self.hw_sched_time)

        self.hw_sched_action = QComboBox()
        self.hw_sched_action.addItem("Paneli Ac", True)
        self.hw_sched_action.addItem("Paneli Kapat", False)
        sch_row.addWidget(self.hw_sched_action)

        sch_row.addWidget(QLabel("Slot:"))
        self.hw_sched_slot = QSpinBox()
        self.hw_sched_slot.setRange(0, 7)
        sch_row.addWidget(self.hw_sched_slot)

        self.send_sched_btn = QPushButton("Zamanlayiciyi Panele Yaz")
        self.send_sched_btn.clicked.connect(self._send_hw_schedule)
        sch_row.addWidget(self.send_sched_btn)
        sch_row.addStretch()
        sch_card.add_layout(sch_row)
        v.addWidget(sch_card)

        v.addStretch()
        return tab

    def _bump_score(self, team: int) -> None:
        sp = self.score1_spin if team == 1 else self.score2_spin
        sp.setValue(min(99, sp.value() + 1))
        if self._ble.is_connected:
            self._send_scores()

    def _send_scores(self) -> None:
        self._ble.set_scores(self.score1_spin.value(), self.score2_spin.value())
        self.status_message.emit(
            f"Skor gonderildi: {self.score1_spin.value()} - {self.score2_spin.value()}", "ok"
        )

    def _send_hw_schedule(self) -> None:
        t = self.hw_sched_time.time()
        on = bool(self.hw_sched_action.currentData())
        slot = self.hw_sched_slot.value()
        self._ble.set_schedule(hour=t.hour(), minute=t.minute(), on=on, days=None, slot=slot)
        self.status_message.emit(
            f"Donanim zamanlayici (Slot {slot}) yazildi: {t.toString('HH:mm')} -> {'Ac' if on else 'Kapat'}",
            "ok",
        )

    # ------------------------------------------------------ procedural logic
    def _on_fps_changed(self, val: int) -> None:
        self.fps_lbl.setText(f"{val} FPS")
        self._preview_procedural()

    def _on_tab_changed(self, idx: int) -> None:
        if idx == 0:
            self._preview_procedural()
        else:
            self._preview_custom()

    def _gather_procedural(self) -> Dict[str, Any]:
        return {
            "anim_type": self.anim_combo.currentData() or "matrix",
            "color_scheme": self.scheme_combo.currentData() or "green",
            "color1": self.c1_btn.color,
            "color2": self.c2_btn.color,
            "fps": self.fps_slider.value(),
            "frame_count": self.frames_spin.value(),
            "density": self.density_slider.value() / 100.0,
            "send_mode": self.send_mode_combo.currentData() or "gif",
        }

    def _apply_procedural(self, data: Dict[str, Any]) -> None:
        for combo, key in (
            (self.anim_combo, data.get("anim_type", "matrix")),
            (self.scheme_combo, data.get("color_scheme", "green")),
            (self.send_mode_combo, data.get("send_mode", "gif")),
        ):
            i = combo.findData(key)
            if i >= 0:
                combo.setCurrentIndex(i)
        self.c1_btn.set_color(data.get("color1", "#00D4FF"))
        self.c2_btn.set_color(data.get("color2", "#9500FF"))
        self.fps_slider.setValue(int(data.get("fps", 10)))
        self.frames_spin.setValue(int(data.get("frame_count", 36)))
        self.density_slider.setValue(int(float(data.get("density", 0.35)) * 100))

    def _generate_proc_frames(self, count: Optional[int] = None) -> Tuple[List[Image.Image], int]:
        d = self._gather_procedural()
        w, h = self.canvas_size()
        self._engine.resize(w, h)
        frames = self._engine.generate_sequence(
            anim_type=d["anim_type"],
            frame_count=count or d["frame_count"],
            color_scheme=d["color_scheme"],
            color1=d["color1"],
            color2=d["color2"],
            density=d["density"],
        )
        dur = max(40, int(1000 / max(1, d["fps"])))
        return frames, dur

    def _preview_pulse_density(self) -> None:
        if self.anim_combo.currentData() in ("pulse_red", "pulse_green"):
            self._preview_procedural()

    def _on_effect_changed(self) -> None:
        fixed_color = self.anim_combo.currentData() in ("pulse_red", "pulse_green")
        self.effect_form.setRowVisible(self.scheme_combo, not fixed_color)
        self.effect_form.setRowVisible(self.custom_colors_row, not fixed_color)
        self._preview_procedural()

    def _preview_procedural(self) -> None:
        self._preview_debounce.start()

    def _render_proc_preview_now(self) -> None:
        frames, dur = self._generate_proc_frames(count=min(28, self.frames_spin.value()))
        self.preview_animation_ready.emit(frames, dur)

    def send_procedural_to_panel(self) -> bool:
        if not self._ble.is_connected:
            self.status_message.emit("Once Bluetooth cihazina baglanin.", "warn")
            return False
        self.stop_active_output()
        d = self._gather_procedural()
        if d["send_mode"] == "stream":
            w, h = self.canvas_size()
            self._engine.resize(w, h)
            self._stream_state = AnimationState()
            self._streaming = True
            self.stop_stream_btn.setEnabled(True)
            # Safe ~3 FPS interval so BLE never stalls
            interval = max(320, int(1000 / max(1, min(4, d["fps"]))))
            self._stream_timer.start(interval)
            self._stream_tick()
            self.status_message.emit("Canli animasyon yayini baslatildi (~3 FPS).", "ok")
            return True

        frames, dur = self._generate_proc_frames()
        self.preview_animation_ready.emit(frames, dur)
        self._ble.send_gif_frames(frames, durations_ms=dur, temp_name="panel_anim.gif")
        self.status_message.emit(
            f"Animasyon ({len(frames)} kare GIF) panele yuklendi — panel yerel oynatiyor.", "ok"
        )
        return True

    def _stream_tick(self) -> None:
        if not self._streaming or not self._ble.is_connected:
            self.stop_active_output()
            return
        d = self._gather_procedural()
        frame = self._engine.generate_frame(
            anim_type=d["anim_type"],
            state=self._stream_state,
            color_scheme=d["color_scheme"],
            color1=d["color1"],
            color2=d["color2"],
            density=d["density"],
        )
        self.preview_frame_ready.emit(frame)
        self._ble.send_pil_image(frame, temp_name="panel_stream.png", coalesce=True)

    def stop_active_output(self) -> None:
        self._streaming = False
        self._stream_timer.stop()
        self.stop_stream_btn.setEnabled(False)

    def _export_procedural_gif(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Animasyon GIF Kaydet", "panel_anim.gif", "GIF (*.gif)")
        if not path:
            return
        frames, dur = self._generate_proc_frames()
        export_gif(frames, path, durations_ms=dur)
        self.status_message.emit(f"GIF kaydedildi ({len(frames)} kare): {path}", "ok")

    def _save_procedural_preset(self) -> None:
        d = self._gather_procedural()
        default = f"Animasyon - {self.anim_combo.currentText()}"
        name, ok = QInputDialog.getText(self, "Preset Kaydet", "Preset adi:", text=default)
        if not ok or not name.strip():
            return
        self._config.upsert_preset(
            name=name.strip(),
            preset_type="animation",
            data=d,
            preset_id=self._editing_preset_id,
        )
        self._editing_preset_id = None
        self.presets_changed.emit()
        self.status_message.emit(f"Animasyon preseti kaydedildi: {name.strip()}", "ok")

    # ---------------------------------------------------------- custom logic
    def _refresh_custom_list(self) -> None:
        row = self.custom_list.currentRow()
        self.custom_list.clear()
        for idx, dur in enumerate(self._custom_durs):
            self.custom_list.addItem(f"Kare #{idx + 1}  ({dur} ms)")
        if self._custom_frames:
            self.custom_list.setCurrentRow(max(0, min(row, len(self._custom_frames) - 1)))

    def _on_custom_row_selected(self, row: int) -> None:
        if 0 <= row < len(self._custom_frames):
            self.custom_dur_spin.blockSignals(True)
            self.custom_dur_spin.setValue(self._custom_durs[row])
            self.custom_dur_spin.blockSignals(False)
            self.preview_frame_ready.emit(self._custom_frames[row])

    def _on_custom_dur_changed(self, val: int) -> None:
        row = self.custom_list.currentRow()
        if 0 <= row < len(self._custom_durs):
            self._custom_durs[row] = val
            self.custom_list.item(row).setText(f"Kare #{row + 1}  ({val} ms)")

    def _custom_add_files(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            "Kare Gorselleri Sec",
            "",
            "Gorseller (*.png *.gif *.jpg *.jpeg *.bmp);;Tum Dosyalar (*.*)",
        )
        if not paths:
            return
        w, h = self.canvas_size()
        for p in paths:
            try:
                frames, durs = load_media_frames(p, target_w=w, target_h=h, scale_mode="fit")
                self._custom_frames.extend(frames)
                self._custom_durs.extend(durs)
            except Exception as exc:
                self.status_message.emit(f"{Path(p).name} okunamadi: {exc}", "warn")
        self._refresh_custom_list()
        self._preview_custom()

    def _custom_add_from_proc(self) -> None:
        frames, dur = self._generate_proc_frames(count=6)
        self._custom_frames.extend(frames)
        self._custom_durs.extend([dur] * len(frames))
        self._refresh_custom_list()
        self._preview_custom()

    def _custom_dup(self) -> None:
        row = self.custom_list.currentRow()
        if 0 <= row < len(self._custom_frames):
            self._custom_frames.insert(row + 1, self._custom_frames[row].copy())
            self._custom_durs.insert(row + 1, self._custom_durs[row])
            self._refresh_custom_list()
            self.custom_list.setCurrentRow(row + 1)

    def _custom_move(self, delta: int) -> None:
        row = self.custom_list.currentRow()
        new_row = row + delta
        if 0 <= row < len(self._custom_frames) and 0 <= new_row < len(self._custom_frames):
            self._custom_frames[row], self._custom_frames[new_row] = (
                self._custom_frames[new_row], self._custom_frames[row]
            )
            self._custom_durs[row], self._custom_durs[new_row] = (
                self._custom_durs[new_row], self._custom_durs[row]
            )
            self._refresh_custom_list()
            self.custom_list.setCurrentRow(new_row)

    def _custom_del(self) -> None:
        row = self.custom_list.currentRow()
        if 0 <= row < len(self._custom_frames):
            self._custom_frames.pop(row)
            self._custom_durs.pop(row)
            self._refresh_custom_list()

    def _preview_custom(self) -> None:
        if self._custom_frames:
            self.preview_animation_ready.emit(list(self._custom_frames), list(self._custom_durs))

    def _send_custom(self) -> None:
        if not self._ble.is_connected:
            self.status_message.emit("Once Bluetooth cihazina baglanin.", "warn")
            return
        if not self._custom_frames:
            self.status_message.emit("Once en az bir kare ekleyin.", "warn")
            return
        self.stop_active_output()
        self._preview_custom()
        self._ble.send_gif_frames(
            self._custom_frames, durations_ms=self._custom_durs, temp_name="panel_custom_anim.gif"
        )
        self.status_message.emit(
            f"Ozel animasyon ({len(self._custom_frames)} kare GIF) panele yuklendi.", "ok"
        )

    def _export_custom_gif(self) -> None:
        if not self._custom_frames:
            self.status_message.emit("Disa aktarilacak kare yok.", "warn")
            return
        path, _ = QFileDialog.getSaveFileName(self, "GIF Kaydet", "panel_ozel_anim.gif", "GIF (*.gif)")
        if not path:
            return
        export_gif(self._custom_frames, path, durations_ms=self._custom_durs)
        self.status_message.emit(f"Ozel GIF kaydedildi: {path}", "ok")

    def _save_custom_preset(self) -> None:
        if not self._custom_frames:
            self.status_message.emit("Kaydedilecek kare yok.", "warn")
            return
        name, ok = QInputDialog.getText(self, "Preset Kaydet", "Preset adi:", text="Ozel Animasyon")
        if not ok or not name.strip():
            return
        fname = f"custom_anim_{uuid.uuid4().hex[:10]}.gif"
        dest = get_presets_assets_dir() / fname
        export_gif(self._custom_frames, dest, durations_ms=self._custom_durs)
        self._config.upsert_preset(
            name=name.strip(),
            preset_type="animation",
            data={"custom_gif": f"media/{fname}"},
            preset_id=self._editing_preset_id,
        )
        self._editing_preset_id = None
        self.presets_changed.emit()
        self.status_message.emit(f"Ozel animasyon preseti kaydedildi: {name.strip()}", "ok")

    # ------------------------------------------------------------- lifecycle
    def on_shown(self) -> None:
        self._on_tab_changed(self.tabs.currentIndex())

    def on_connection_changed(self, connected: bool) -> None:
        for w in (
            self.send_proc_btn,
            self.send_custom_btn,
            self.send_score_btn,
            self.tm_start_btn,
            self.tm_pause_btn,
            self.tm_stop_btn,
            self.send_rhythm_btn,
            self.send_sched_btn,
        ):
            w.setEnabled(connected)
        if not connected and self._streaming:
            self.stop_active_output()

    def load_preset_for_edit(self, preset: Dict[str, Any]) -> None:
        self._editing_preset_id = preset.get("id")
        data = preset.get("data", {})
        if "custom_gif" in data:
            p = resolve_asset_path(data["custom_gif"])
            if p.exists():
                w, h = self.canvas_size()
                self._custom_frames, self._custom_durs = load_media_frames(p, target_w=w, target_h=h)
                self._refresh_custom_list()
                self.tabs.setCurrentIndex(1)
                self._preview_custom()
        else:
            self.tabs.setCurrentIndex(0)
            self._apply_procedural(data)
            self._preview_procedural()

    def execute_preset(self, preset: Dict[str, Any], send_to_panel: bool = True) -> bool:
        data = preset.get("data", {})
        if "custom_gif" in data:
            p = resolve_asset_path(data["custom_gif"])
            if not p.exists():
                return False
            w, h = self.canvas_size()
            self._custom_frames, self._custom_durs = load_media_frames(p, target_w=w, target_h=h)
            self._refresh_custom_list()
            if send_to_panel:
                self._send_custom()
            else:
                self._preview_custom()
            return True
        self._apply_procedural(data)
        if send_to_panel:
            return self.send_procedural_to_panel()
        self._preview_procedural()
        return True
