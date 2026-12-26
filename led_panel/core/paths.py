"""Path resolution helpers supporting both dev and PyInstaller frozen builds."""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path


def is_frozen() -> bool:
    """Return True when running from a PyInstaller executable."""
    return bool(getattr(sys, "frozen", False))


def get_app_dir() -> Path:
    """Directory where the executable (or main.py) resides."""
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent.parent


def get_bundle_dir() -> Path:
    """Directory containing bundled read-only assets (_MEIPASS when onefile)."""
    if is_frozen() and hasattr(sys, "_MEIPASS"):
        return Path(getattr(sys, "_MEIPASS")).resolve()
    return get_app_dir()


def get_data_dir() -> Path:
    """Writable directory for settings, presets, playlists, and logs.

    Uses a local `data` folder beside the app when writable; otherwise falls
    back to `%LOCALAPPDATA%\\LEDPanelController`.
    """
    local_data = get_app_dir() / "data"
    try:
        local_data.mkdir(parents=True, exist_ok=True)
        probe = local_data / ".write_test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return local_data
    except OSError:
        base = Path(os.environ.get("LOCALAPPDATA", Path.home()))
        fallback = base / "LEDPanelController"
        fallback.mkdir(parents=True, exist_ok=True)
        return fallback


def get_logs_dir() -> Path:
    d = get_data_dir() / "logs"
    d.mkdir(parents=True, exist_ok=True)
    return d


def get_presets_assets_dir() -> Path:
    """Writable directory for saved pixel-art images/animations referenced by presets."""
    d = get_data_dir() / "media"
    d.mkdir(parents=True, exist_ok=True)
    return d


def get_temp_dir() -> Path:
    d = Path(tempfile.gettempdir()) / "LEDPanelController"
    d.mkdir(parents=True, exist_ok=True)
    return d


def resolve_asset_path(rel_or_abs: str) -> Path:
    """Resolve an asset path across absolute, data_dir, app_dir, and bundle_dir."""
    p = Path(rel_or_abs)
    if p.is_absolute() and p.exists():
        return p
    for root in (get_data_dir(), get_app_dir(), get_bundle_dir()):
        candidate = root / rel_or_abs
        if candidate.exists():
            return candidate
    return get_data_dir() / rel_or_abs
