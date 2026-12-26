"""Top BLE connection & quick hardware control bar."""

from __future__ import annotations

from typing import List, Optional

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QWidget,
)

from ...core.ble_engine import BLEEngine, ConnectedDeviceInfo, DiscoveredDevice


class ConnectionBar(QFrame):
    """Compact header bar for BLE scan, connect/disconnect, power, and brightness."""

    brightness_changed = Signal(int)

    def __init__(
        self,
        ble: BLEEngine,
        initial_brightness: int = 75,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("TopBar")
        self._ble = ble
        self._power_on = True

        # Debounce brightness writes so dragging the slider doesn't spam BLE
        self._bright_timer = QTimer(self)
        self._bright_timer.setSingleShot(True)
        self._bright_timer.setInterval(180)
        self._bright_timer.timeout.connect(self._flush_brightness)

        row = QHBoxLayout(self)
        row.setContentsMargins(14, 8, 14, 8)
        row.setSpacing(8)

        # Status dot + text
        self.status_dot = QLabel("●")
        self.status_dot.setStyleSheet("color:#b6b6b9; font-size:14px;")
        row.addWidget(self.status_dot)

        self.status_text = QLabel("Bagli degil")
        self.status_text.setStyleSheet("color:#b6b6b9; font-weight:600; min-width:110px;")
        row.addWidget(self.status_text)

        # Device picker (editable so user can also paste a MAC directly)
        self.device_combo = QComboBox()
        self.device_combo.setEditable(True)
        self.device_combo.setMinimumWidth(235)
        self.device_combo.lineEdit().setPlaceholderText("Cihaz secin veya MAC girin (C3:FE:...)")
        row.addWidget(self.device_combo, 1)

        self.all_ble_chk = QCheckBox("Tum BLE")
        self.all_ble_chk.setToolTip("Yalnizca LED panelleri yerine tum Bluetooth LE cihazlarini listele")
        row.addWidget(self.all_ble_chk)

        self.scan_btn = QPushButton("Tara")
        self.scan_btn.clicked.connect(self._on_scan)
        row.addWidget(self.scan_btn)

        self.connect_btn = QPushButton("Baglan")
        self.connect_btn.setObjectName("PrimaryButton")
        self.connect_btn.clicked.connect(self._on_connect_toggle)
        row.addWidget(self.connect_btn)

        # Separator
        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.VLine)
        sep.setStyleSheet("color:#39393b;")
        row.addWidget(sep)

        # Quick Power button
        self.power_btn = QPushButton("Ekran: Acik")
        self.power_btn.setObjectName("SuccessButton")
        self.power_btn.setEnabled(False)
        self.power_btn.clicked.connect(self._on_power_toggle)
        row.addWidget(self.power_btn)

        # Quick Brightness slider
        row.addWidget(QLabel("Parlaklik:"))
        self.bright_slider = QSlider(Qt.Orientation.Horizontal)
        self.bright_slider.setRange(1, 100)
        self.bright_slider.setValue(max(1, min(100, int(initial_brightness))))
        self.bright_slider.setFixedWidth(95)
        self.bright_slider.setEnabled(False)
        self.bright_slider.valueChanged.connect(self._on_bright_changed)
        row.addWidget(self.bright_slider)

        self.bright_val = QLabel(f"{self.bright_slider.value()}%")
        self.bright_val.setFixedWidth(34)
        self.bright_val.setStyleSheet("color:#b6b6b9;")
        row.addWidget(self.bright_val)

        # Wire BLE signals
        self._ble.scan_started.connect(self._on_scan_started)
        self._ble.scan_finished.connect(self._on_scan_finished)
        self._ble.scan_failed.connect(self._on_scan_failed)
        self._ble.connecting.connect(self._on_connecting)
        self._ble.connected.connect(self._on_connected)
        self._ble.disconnected.connect(self._on_disconnected)
        self._ble.connection_failed.connect(self._on_connection_failed)
        self._ble.reconnecting.connect(self._on_reconnecting)

    def add_saved_device(self, address: str, name: str = "") -> None:
        if not address:
            return
        label = f"{name or 'Son Cihaz'} ({address})"
        idx = self.device_combo.findData(address)
        if idx < 0:
            self.device_combo.addItem(label, address)
            idx = self.device_combo.count() - 1
        self.device_combo.setCurrentIndex(idx)

    def set_brightness_ui(self, val: int) -> None:
        self.bright_slider.blockSignals(True)
        self.bright_slider.setValue(max(1, min(100, int(val))))
        self.bright_slider.blockSignals(False)
        self.bright_val.setText(f"{self.bright_slider.value()}%")

    # --------------------------------------------------------------- actions
    def _on_scan(self) -> None:
        self._ble.scan(timeout=5.0, include_all=self.all_ble_chk.isChecked())

    def _on_connect_toggle(self) -> None:
        if self._ble.is_connected:
            self._ble.disconnect_device(manual=True)
            return
        idx = self.device_combo.currentIndex()
        addr = self.device_combo.itemData(idx) if idx >= 0 else None
        text = self.device_combo.currentText().strip()
        if not addr or (text and addr not in text):
            # User typed a raw MAC address directly
            addr = text
            name = ""
        else:
            name = text.split(" (")[0].strip()
        if addr:
            self._ble.connect_device(str(addr), name=name)

    def _on_power_toggle(self) -> None:
        if not self._ble.is_connected:
            return
        self._power_on = not self._power_on
        self._ble.set_power(self._power_on)
        self._update_power_btn()

    def set_power_state(self, on: bool) -> None:
        self._power_on = bool(on)
        self._update_power_btn()

    def _update_power_btn(self) -> None:
        if self._power_on:
            self.power_btn.setText("Ekran: Acik")
            self.power_btn.setObjectName("SuccessButton")
        else:
            self.power_btn.setText("Ekran: Kapali")
            self.power_btn.setObjectName("DangerButton")
        self.power_btn.style().unpolish(self.power_btn)
        self.power_btn.style().polish(self.power_btn)

    def _on_bright_changed(self, value: int) -> None:
        self.bright_val.setText(f"{value}%")
        self.brightness_changed.emit(value)
        if self._ble.is_connected:
            self._bright_timer.start()

    def _flush_brightness(self) -> None:
        if self._ble.is_connected:
            self._ble.set_brightness(self.bright_slider.value())

    # ------------------------------------------------------------ ble events
    def _on_scan_started(self) -> None:
        self.scan_btn.setEnabled(False)
        self.scan_btn.setText("Taraniyor...")

    def _on_scan_finished(self, devices: List[DiscoveredDevice]) -> None:
        self.scan_btn.setEnabled(True)
        self.scan_btn.setText("Tara")
        prev_addr = self.device_combo.currentData()
        self.device_combo.clear()
        for dev in devices:
            self.device_combo.addItem(dev.display_label, dev.address)
        if prev_addr:
            idx = self.device_combo.findData(prev_addr)
            if idx >= 0:
                self.device_combo.setCurrentIndex(idx)

    def _on_scan_failed(self, _err: str) -> None:
        self.scan_btn.setEnabled(True)
        self.scan_btn.setText("Tara")

    def _on_connecting(self, address: str) -> None:
        self.status_dot.setStyleSheet("color:#d29922; font-size:14px;")
        self.status_text.setText("Baglaniyor...")
        self.status_text.setStyleSheet("color:#d29922; font-weight:600;")
        self.connect_btn.setEnabled(False)
        self.connect_btn.setText("Baglaniyor...")

    def _on_reconnecting(self, address: str, attempt: int) -> None:
        self.status_dot.setStyleSheet("color:#d29922; font-size:14px;")
        self.status_text.setText(f"Yeniden bagl. (#{attempt})")
        self.status_text.setStyleSheet("color:#d29922; font-weight:600;")

    def _on_connected(self, info: ConnectedDeviceInfo) -> None:
        self.status_dot.setStyleSheet("color:#3fb950; font-size:14px;")
        self.status_text.setText(f"Bagli ({info.width}x{info.height})")
        self.status_text.setStyleSheet("color:#3fb950; font-weight:600;")
        self.connect_btn.setEnabled(True)
        self.connect_btn.setText("Kes")
        self.connect_btn.setObjectName("DangerButton")
        self.connect_btn.style().unpolish(self.connect_btn)
        self.connect_btn.style().polish(self.connect_btn)
        self.power_btn.setEnabled(True)
        self.bright_slider.setEnabled(True)
        self._power_on = True
        self._update_power_btn()

    def _on_disconnected(self, _reason: str) -> None:
        self.status_dot.setStyleSheet("color:#b6b6b9; font-size:14px;")
        self.status_text.setText("Bagli degil")
        self.status_text.setStyleSheet("color:#b6b6b9; font-weight:600;")
        self.connect_btn.setEnabled(True)
        self.connect_btn.setText("Baglan")
        self.connect_btn.setObjectName("PrimaryButton")
        self.connect_btn.style().unpolish(self.connect_btn)
        self.connect_btn.style().polish(self.connect_btn)
        self.power_btn.setEnabled(False)
        self.bright_slider.setEnabled(False)

    def _on_connection_failed(self, _err: str) -> None:
        self._on_disconnected("failed")
        self.status_dot.setStyleSheet("color:#f85149; font-size:14px;")
        self.status_text.setText("Baglanti hatasi")
        self.status_text.setStyleSheet("color:#f85149; font-weight:600;")
