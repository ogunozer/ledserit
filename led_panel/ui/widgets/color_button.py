"""Self-contained dark RGB color picker dialog & swatch button.

Avoids Qt's native QColorDialog QSS cascade issues on Windows dark mode.
"""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

PRESET_SWATCHES = [
    "#FFFFFF", "#D0D7DE", "#8B949E", "#000000",
    "#FF0000", "#FF4D4D", "#FF7F00", "#FFAA00",
    "#FFFF00", "#AAFF00", "#00FF00", "#00FF88",
    "#00D4FF", "#0088FF", "#0033FF", "#6600FF",
    "#9500FF", "#CC00FF", "#FF00AA", "#FF0055",
]


class DarkColorDialog(QDialog):
    """Compact dark RGB color selector with swatch grid, RGB sliders, and hex entry."""

    def __init__(self, initial: str = "#00D4FF", parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Renk Sec")
        self.setModal(True)
        self.setFixedWidth(340)

        c = QColor(initial)
        if not c.isValid():
            c = QColor("#00D4FF")
        self._color = c

        root = QVBoxLayout(self)
        root.setSpacing(12)

        # Preview + Hex row
        top = QHBoxLayout()
        self._preview = QLabel()
        self._preview.setFixedSize(56, 36)
        top.addWidget(self._preview)

        self._hex_edit = QLineEdit(self._color.name().upper())
        self._hex_edit.setMaxLength(7)
        self._hex_edit.textEdited.connect(self._on_hex_edited)
        top.addWidget(QLabel("HEX:"))
        top.addWidget(self._hex_edit, 1)
        root.addLayout(top)

        # RGB Sliders
        self._sliders = {}
        self._labels = {}
        for ch_name, label, accent in (
            ("r", "R", "#ff5555"),
            ("g", "G", "#50fa7b"),
            ("b", "B", "#00d4ff"),
        ):
            row = QHBoxLayout()
            lbl = QLabel(label)
            lbl.setFixedWidth(16)
            lbl.setStyleSheet(f"color:{accent}; font-weight:700;")
            sl = QSlider(Qt.Orientation.Horizontal)
            sl.setRange(0, 255)
            val_lbl = QLabel("0")
            val_lbl.setFixedWidth(30)
            val_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            sl.valueChanged.connect(self._on_slider_changed)
            row.addWidget(lbl)
            row.addWidget(sl, 1)
            row.addWidget(val_lbl)
            root.addLayout(row)
            self._sliders[ch_name] = sl
            self._labels[ch_name] = val_lbl

        # Swatch palette
        grid = QGridLayout()
        grid.setSpacing(5)
        for idx, hx in enumerate(PRESET_SWATCHES):
            btn = QPushButton()
            btn.setFixedSize(26, 22)
            btn.setToolTip(hx)
            btn.setStyleSheet(
                f"QPushButton {{ background:{hx}; border:1px solid #808085; border-radius:4px; padding:0; }}"
                f"QPushButton:hover {{ border:2px solid #ffffff; }}"
            )
            btn.clicked.connect(lambda _=False, col=hx: self._set_qcolor(QColor(col)))
            grid.addWidget(btn, idx // 10, idx % 10)
        root.addLayout(grid)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

        self._sync_ui()

    def _set_qcolor(self, color: QColor) -> None:
        if color.isValid():
            self._color = color
            self._sync_ui()

    def _sync_ui(self) -> None:
        r, g, b = self._color.red(), self._color.green(), self._color.blue()
        for k, val in (("r", r), ("g", g), ("b", b)):
            self._sliders[k].blockSignals(True)
            self._sliders[k].setValue(val)
            self._sliders[k].blockSignals(False)
            self._labels[k].setText(str(val))
        hx = self._color.name().upper()
        if self._hex_edit.text().upper() != hx:
            self._hex_edit.blockSignals(True)
            self._hex_edit.setText(hx)
            self._hex_edit.blockSignals(False)
        self._preview.setStyleSheet(
            f"background:{hx}; border:1px solid #808085; border-radius:6px;"
        )

    def _on_slider_changed(self) -> None:
        self._color = QColor(
            self._sliders["r"].value(),
            self._sliders["g"].value(),
            self._sliders["b"].value(),
        )
        self._sync_ui()

    def _on_hex_edited(self, text: str) -> None:
        t = text.strip()
        if not t.startswith("#"):
            t = "#" + t
        if len(t) == 7:
            c = QColor(t)
            if c.isValid():
                self._color = c
                self._sync_ui()

    @property
    def selected_hex(self) -> str:
        return self._color.name().upper()


def pick_color(initial: str = "#00D4FF", parent: Optional[QWidget] = None) -> Optional[str]:
    dlg = DarkColorDialog(initial, parent=parent)
    if dlg.exec() == QDialog.DialogCode.Accepted:
        return dlg.selected_hex
    return None


class ColorButton(QPushButton):
    """Compact clickable color swatch button that emits color_changed(hex_str)."""

    color_changed = Signal(str)

    def __init__(
        self,
        initial: str = "#00D4FF",
        compact: bool = False,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("ColorButton")
        self._compact = compact
        self._hex = "#00D4FF"
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        if compact:
            self.setFixedSize(26, 26)
        else:
            self.setFixedSize(78, 28)
        self.clicked.connect(self._open_picker)
        self.set_color(initial, emit=False)

    @property
    def color(self) -> str:
        return self._hex

    def set_color(self, hex_color: str, emit: bool = False) -> None:
        c = QColor(hex_color)
        if not c.isValid():
            return
        self._hex = c.name().upper()
        lum = 0.299 * c.red() + 0.587 * c.green() + 0.114 * c.blue()
        fg = "#0d1117" if lum > 155 else "#f0f6fc"
        self.setText("" if self._compact else self._hex)
        self.setToolTip(self._hex)
        # Strictly scoped to QPushButton#ColorButton so it NEVER leaks into child dialogs
        self.setStyleSheet(
            f"QPushButton#ColorButton {{"
            f"  background-color: {self._hex};"
            f"  color: {fg};"
            f"  border: 1px solid #808085;"
            f"  border-radius: 5px;"
            f"  font-family: Consolas, monospace;"
            f"  font-size: 11px;"
            f"  font-weight: 700;"
            f"  padding: 2px 4px;"
            f"}}"
            f"QPushButton#ColorButton:hover {{ border: 2px solid #e6e6e6; }}"
        )
        if emit:
            self.color_changed.emit(self._hex)

    def _open_picker(self) -> None:
        picked = pick_color(self._hex, parent=self.window())
        if picked and picked != self._hex:
            self.set_color(picked, emit=True)
