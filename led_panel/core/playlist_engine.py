"""Playlist playback scheduler with loop and time-window/weekday support."""

from __future__ import annotations

import logging
from datetime import datetime, time as dt_time
from typing import Any, Callable, Dict, List, Optional

from PySide6.QtCore import QObject, QTimer, Signal

logger = logging.getLogger("led_panel.playlist")


def parse_hhmm(value: str, fallback: dt_time) -> dt_time:
    try:
        parts = value.strip().split(":")
        return dt_time(hour=int(parts[0]) % 24, minute=int(parts[1]) % 60)
    except Exception:
        return fallback


def is_within_schedule(playlist: Dict[str, Any], now: Optional[datetime] = None) -> bool:
    """Return True if playlist has no schedule or current time is inside window."""
    if not playlist.get("schedule_enabled", False):
        return True
    now = now or datetime.now()
    days = playlist.get("schedule_days", [0, 1, 2, 3, 4, 5, 6])
    if days and now.weekday() not in days:
        return False
    start_t = parse_hhmm(str(playlist.get("schedule_start", "08:00")), dt_time(8, 0))
    end_t = parse_hhmm(str(playlist.get("schedule_end", "23:00")), dt_time(23, 0))
    cur = now.time().replace(second=0, microsecond=0)
    if start_t <= end_t:
        return start_t <= cur <= end_t
    # Overnight window (e.g., 22:00 -> 06:00)
    return cur >= start_t or cur <= end_t


class PlaylistPlayer(QObject):
    """Plays an ordered sequence of presets with per-item durations, loop, and schedule."""

    started = Signal(str)                     # playlist name
    stopped = Signal()
    item_changed = Signal(int, str, int)      # index, preset_name, duration_sec
    waiting_schedule = Signal(str)            # message

    def __init__(
        self,
        resolve_preset: Callable[[str], Optional[Dict[str, Any]]],
        run_preset: Callable[[Dict[str, Any]], bool],
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._resolve_preset = resolve_preset
        self._run_preset = run_preset
        self._playlist: Optional[Dict[str, Any]] = None
        self._index: int = -1
        self._running: bool = False
        self._in_window: bool = False

        self._step_timer = QTimer(self)
        self._step_timer.setSingleShot(True)
        self._step_timer.timeout.connect(self._advance)

        self._schedule_timer = QTimer(self)
        self._schedule_timer.setInterval(15000)
        self._schedule_timer.timeout.connect(self._check_schedule)

    @property
    def is_running(self) -> bool:
        return self._running

    @property
    def current_playlist_id(self) -> Optional[str]:
        return self._playlist.get("id") if self._playlist else None

    def start(self, playlist: Dict[str, Any]) -> bool:
        items: List[Dict[str, Any]] = playlist.get("items", [])
        if not items:
            return False
        self.stop()
        self._playlist = playlist
        self._index = -1
        self._running = True
        self.started.emit(str(playlist.get("name", "Playlist")))
        logger.info("Playlist baslatildi: %s (%d oge)", playlist.get("name"), len(items))

        if playlist.get("schedule_enabled", False):
            self._schedule_timer.start()
            if not is_within_schedule(playlist):
                self._in_window = False
                self.waiting_schedule.emit(
                    f"Zamanlama bekleniyor ({playlist.get('schedule_start')} - {playlist.get('schedule_end')})"
                )
                return True

        self._in_window = True
        self._advance()
        return True

    def stop(self) -> None:
        was_running = self._running
        self._running = False
        self._in_window = False
        self._step_timer.stop()
        self._schedule_timer.stop()
        self._playlist = None
        self._index = -1
        if was_running:
            logger.info("Playlist durduruldu.")
            self.stopped.emit()

    def next_item(self) -> None:
        if self._running:
            self._step_timer.stop()
            self._advance()

    def _check_schedule(self) -> None:
        if not self._running or not self._playlist:
            return
        now_in = is_within_schedule(self._playlist)
        if now_in and not self._in_window:
            self._in_window = True
            self._advance()
        elif not now_in and self._in_window:
            self._in_window = False
            self._step_timer.stop()
            self.waiting_schedule.emit(
                f"Zamanlama disinda ({self._playlist.get('schedule_start')} - {self._playlist.get('schedule_end')})"
            )

    def _advance(self) -> None:
        if not self._running or not self._playlist:
            return
        if not is_within_schedule(self._playlist):
            self._in_window = False
            self.waiting_schedule.emit("Zamanlama araligi disinda — bekleniyor")
            return

        items = self._playlist.get("items", [])
        if not items:
            self.stop()
            return

        # Try up to len(items) to skip missing/deleted presets cleanly
        for _ in range(len(items)):
            self._index += 1
            if self._index >= len(items):
                if self._playlist.get("loop", True):
                    self._index = 0
                else:
                    self.stop()
                    return

            item = items[self._index]
            preset_id = item.get("preset_id", "")
            duration_sec = max(2, int(item.get("duration_sec", 10)))
            preset = self._resolve_preset(preset_id)
            if preset is None:
                logger.warning("Playlist ogesi bulunamadi (preset_id=%s), atlaniyor.", preset_id)
                continue

            ok = self._run_preset(preset)
            self.item_changed.emit(self._index, str(preset.get("name", "?")), duration_sec)
            if ok:
                self._step_timer.start(duration_sec * 1000)
                return

        # All presets missing or failed
        self.stop()
