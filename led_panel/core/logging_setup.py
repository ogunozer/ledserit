"""Application logging with rotating log files and in-memory UI buffer."""

from __future__ import annotations

import logging
from collections import deque
from logging.handlers import RotatingFileHandler
from typing import Callable, Deque, List, Optional

from .paths import get_logs_dir


class MemoryLogHandler(logging.Handler):
    """Stores recent formatted log lines for the in-app diagnostics panel."""

    def __init__(self, maxlen: int = 400) -> None:
        super().__init__()
        self._buffer: Deque[str] = deque(maxlen=maxlen)
        self._listeners: List[Callable[[str], None]] = []

    def emit(self, record: logging.LogRecord) -> None:
        try:
            msg = self.format(record)
            self._buffer.append(msg)
            for cb in list(self._listeners):
                try:
                    cb(msg)
                except Exception:
                    pass
        except Exception:
            pass

    def get_lines(self) -> List[str]:
        return list(self._buffer)

    def add_listener(self, cb: Callable[[str], None]) -> None:
        if cb not in self._listeners:
            self._listeners.append(cb)

    def remove_listener(self, cb: Callable[[str], None]) -> None:
        if cb in self._listeners:
            self._listeners.remove(cb)


_memory_handler: Optional[MemoryLogHandler] = None
_initialized = False


def setup_logging(level: int = logging.INFO) -> MemoryLogHandler:
    """Configure root logging with rotating file + memory buffer."""
    global _memory_handler, _initialized
    if _initialized and _memory_handler is not None:
        return _memory_handler

    fmt = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )

    root = logging.getLogger()
    root.setLevel(level)

    # Rotating file handler
    try:
        log_file = get_logs_dir() / "led_panel.log"
        fh = RotatingFileHandler(
            log_file, maxBytes=2 * 1024 * 1024, backupCount=3, encoding="utf-8"
        )
        fh.setLevel(logging.DEBUG)
        fh.setFormatter(fmt)
        root.addHandler(fh)
    except OSError:
        pass

    # Console handler (when console is attached)
    sh = logging.StreamHandler()
    sh.setLevel(level)
    sh.setFormatter(fmt)
    root.addHandler(sh)

    # Memory handler for Diagnostics UI
    _memory_handler = MemoryLogHandler(maxlen=500)
    _memory_handler.setLevel(logging.INFO)
    _memory_handler.setFormatter(fmt)
    root.addHandler(_memory_handler)

    # Quiet noisy third-party loggers slightly
    logging.getLogger("bleak").setLevel(logging.WARNING)
    logging.getLogger("PIL").setLevel(logging.WARNING)

    _initialized = True
    return _memory_handler


def get_memory_log_handler() -> Optional[MemoryLogHandler]:
    return _memory_handler
