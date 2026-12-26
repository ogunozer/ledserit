"""Base class for all LED Panel Controller studio pages."""

from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional, Tuple

from PIL import Image
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QLabel,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ...constants import PANEL_HEIGHT, PANEL_WIDTH
from ...core.ble_engine import BLEEngine
from ...core.config import ConfigManager


class StudioPage(QWidget):
    """Scrollable page base with shared BLE, Config, Preview, and Preset hooks."""

    preview_frame_ready = Signal(object)             # PIL.Image
    preview_animation_ready = Signal(list, object)   # List[PIL.Image], int | List[int]
    status_message = Signal(str, str)                # text, level ("info"|"ok"|"warn"|"error")
    presets_changed = Signal()
    playlists_changed = Signal()

    page_id: str = ""
    title: str = ""
    subtitle: str = ""

    def __init__(
        self,
        ble: BLEEngine,
        config: ConfigManager,
        get_canvas_size: Callable[[], Tuple[int, int]],
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._ble = ble
        self._config = config
        self._get_canvas_size = get_canvas_size

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)

        container = QWidget()
        self._content = QVBoxLayout(container)
        self._content.setContentsMargins(18, 14, 18, 18)
        self._content.setSpacing(12)

        if self.title:
            t_lbl = QLabel(self.title)
            t_lbl.setObjectName("PageTitle")
            self._content.addWidget(t_lbl)
        if self.subtitle:
            s_lbl = QLabel(self.subtitle)
            s_lbl.setObjectName("PageSubtitle")
            s_lbl.setWordWrap(True)
            self._content.addWidget(s_lbl)

        self._scroll.setWidget(container)
        outer.addWidget(self._scroll)

    def content_layout(self) -> QVBoxLayout:
        return self._content

    def finish_layout(self) -> None:
        self._content.addStretch(1)

    def canvas_size(self) -> Tuple[int, int]:
        try:
            return self._get_canvas_size()
        except Exception:
            return (PANEL_WIDTH, PANEL_HEIGHT)

    # Lifecycle hooks overridden by subclasses
    def on_connection_changed(self, connected: bool) -> None:
        pass

    def on_shown(self) -> None:
        pass

    def on_hidden(self) -> None:
        pass

    def stop_active_output(self) -> None:
        """Stop any background BLE timers driven by this page."""
        pass

    def load_preset_for_edit(self, preset: Dict[str, Any]) -> None:
        pass

    def execute_preset(self, preset: Dict[str, Any], send_to_panel: bool = True) -> bool:
        return False
