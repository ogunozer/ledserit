"""Configuration, preset library, and playlist persistence with JSON import/export."""

from __future__ import annotations

import copy
import json
import logging
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from .paths import get_data_dir

logger = logging.getLogger("led_panel.config")

DEFAULT_SETTINGS: Dict[str, Any] = {
    "last_device_address": "",
    "last_device_name": "",
    "auto_connect": True,
    "auto_reconnect": True,
    "restore_last_content": True,
    "last_preset_id": "",
    "last_brightness": 75,
    "panel_orientation": 0,
    "software_flip_180": False,
    "resolution_mode": "auto",  # "auto" | "64x16" | "32x16"
    "minimize_to_tray": True,
    "start_minimized": False,
    "run_on_windows_startup": False,
    "preview_led_style": "dots",  # "dots" | "squares"
    "preview_show_grid": True,
    "sprite_fonts": [],
    "custom_palette": [
        "#FFFFFF", "#FF0000", "#FF7F00", "#FFFF00",
        "#00FF00", "#00D4FF", "#0055FF", "#9500FF",
        "#FF00AA", "#FF4D6D", "#3FB950", "#000000",
    ],
}


def default_presets() -> List[Dict[str, Any]]:
    """Built-in starter presets so the app is immediately useful offline."""
    return [
        {
            "id": "preset_welcome_text",
            "name": "Hoş Geldiniz",
            "type": "text",
            "data": {
                "text": "HELLO LED",
                "font_type": "pixel",
                "font_name": "5x7 Classic",
                "font_size": 12,
                "letter_spacing": 1,
                "offset_x": 0,
                "offset_y": 0,
                "color_mode": "gradient",
                "color1": "#00D4FF",
                "color2": "#9500FF",
                "gradient_dir": "horizontal",
                "bg_color": "#000000",
                "animation": "scroll_left",
                "speed": 60,
                "send_mode": "gif",
            },
        },
        {
            "id": "preset_compact_clock",
            "name": "Kompakt Saat (HH:mm:ss)",
            "type": "clock",
            "data": {
                "mode": "software",
                "layout": "hms",
                "separator": ":",
                "blink_colon": True,
                "font_name": "5x7 Classic",
                "letter_spacing": 1,
                "offset_x": 0,
                "offset_y": 0,
                "bg_color": "#000000",
                "use_per_char_colors": True,
                "default_color": "#00D4FF",
                "char_colors": [
                    "#00D4FF", "#00D4FF", "#FFFFFF",
                    "#00FF88", "#00FF88", "#FFFFFF",
                    "#FFAA00", "#FFAA00",
                ],
                "date_color": "#8B949E",
                "builtin_style": 1,
                "builtin_show_date": False,
                "builtin_format_24": True,
            },
        },
        {
            "id": "preset_matrix_anim",
            "name": "Matrix Yagmuru",
            "type": "animation",
            "data": {
                "anim_type": "matrix",
                "color_scheme": "green",
                "color1": "#00FF66",
                "color2": "#004411",
                "fps": 10,
                "frame_count": 36,
                "density": 0.35,
                "send_mode": "gif",
            },
        },
        {
            "id": "preset_fire_anim",
            "name": "Somine Atesi",
            "type": "animation",
            "data": {
                "anim_type": "fire",
                "color_scheme": "fire",
                "color1": "#FF3300",
                "color2": "#FFEE00",
                "fps": 12,
                "frame_count": 36,
                "density": 0.4,
                "send_mode": "gif",
            },
        },
    ]


class ConfigManager:
    """Manages persistent settings, presets, and playlists under `data/`."""

    def __init__(self, data_dir: Optional[Path] = None) -> None:
        self._dir = data_dir or get_data_dir()
        self._dir.mkdir(parents=True, exist_ok=True)
        self._settings_path = self._dir / "settings.json"
        self._presets_path = self._dir / "presets.json"
        self._playlists_path = self._dir / "playlists.json"

        self._settings: Dict[str, Any] = copy.deepcopy(DEFAULT_SETTINGS)
        self._presets: List[Dict[str, Any]] = []
        self._playlists: List[Dict[str, Any]] = []

        self.load_all()

    # ------------------------------------------------------------- load/save
    def load_all(self) -> None:
        self._load_settings()
        self._load_presets()
        self._load_playlists()

    def _load_settings(self) -> None:
        self._settings = copy.deepcopy(DEFAULT_SETTINGS)
        if self._settings_path.is_file():
            try:
                loaded = json.loads(self._settings_path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    self._settings.update(loaded)
            except Exception as exc:
                logger.warning("Ayarlar okunamadi, varsayilanlar kullaniliyor: %s", exc)
        else:
            self.save_settings()

    def save_settings(self) -> None:
        try:
            self._settings_path.write_text(
                json.dumps(self._settings, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
        except OSError as exc:
            logger.error("Ayarlar kaydedilemedi: %s", exc)

    def get(self, key: str, default: Any = None) -> Any:
        return self._settings.get(key, DEFAULT_SETTINGS.get(key, default))

    def set(self, key: str, value: Any, save: bool = True) -> None:
        self._settings[key] = value
        if save:
            self.save_settings()

    # --------------------------------------------------------------- presets
    def _load_presets(self) -> None:
        if self._presets_path.is_file():
            try:
                loaded = json.loads(self._presets_path.read_text(encoding="utf-8"))
                if isinstance(loaded, list):
                    self._presets = loaded
                    return
            except Exception as exc:
                logger.warning("Presetler okunamadi: %s", exc)
        self._presets = default_presets()
        self.save_presets()

    def save_presets(self) -> None:
        try:
            self._presets_path.write_text(
                json.dumps(self._presets, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
        except OSError as exc:
            logger.error("Presetler kaydedilemedi: %s", exc)

    def get_presets(self) -> List[Dict[str, Any]]:
        return copy.deepcopy(self._presets)

    def get_preset_by_id(self, preset_id: str) -> Optional[Dict[str, Any]]:
        for p in self._presets:
            if p.get("id") == preset_id:
                return copy.deepcopy(p)
        return None

    def upsert_preset(
        self,
        name: str,
        preset_type: str,
        data: Dict[str, Any],
        preset_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        pid = preset_id or f"preset_{uuid.uuid4().hex[:10]}"
        entry = {
            "id": pid,
            "name": name.strip() or "Adsiz Preset",
            "type": preset_type,
            "data": copy.deepcopy(data),
        }
        for idx, existing in enumerate(self._presets):
            if existing.get("id") == pid:
                self._presets[idx] = entry
                self.save_presets()
                return copy.deepcopy(entry)
        self._presets.append(entry)
        self.save_presets()
        return copy.deepcopy(entry)

    def rename_preset(self, preset_id: str, new_name: str) -> bool:
        for p in self._presets:
            if p.get("id") == preset_id:
                p["name"] = new_name.strip() or p["name"]
                self.save_presets()
                return True
        return False

    def duplicate_preset(self, preset_id: str) -> Optional[Dict[str, Any]]:
        orig = self.get_preset_by_id(preset_id)
        if not orig:
            return None
        return self.upsert_preset(
            name=f"{orig['name']} (Kopya)",
            preset_type=orig["type"],
            data=orig.get("data", {}),
        )

    def delete_preset(self, preset_id: str) -> bool:
        before = len(self._presets)
        self._presets = [p for p in self._presets if p.get("id") != preset_id]
        if len(self._presets) != before:
            self.save_presets()
            return True
        return False

    def export_presets_json(self, path: str | Path) -> int:
        payload = {
            "app": "LED Panel Controller",
            "format_version": 1,
            "presets": self._presets,
        }
        Path(path).write_text(
            json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        return len(self._presets)

    def import_presets_json(self, path: str | Path, merge: bool = True) -> int:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        if isinstance(raw, dict) and isinstance(raw.get("presets"), list):
            items = raw["presets"]
        elif isinstance(raw, list):
            items = raw
        else:
            raise ValueError("Gecersiz preset JSON formati.")

        imported = 0
        if not merge:
            self._presets = []
        existing_ids = {p.get("id") for p in self._presets}
        for item in items:
            if not isinstance(item, dict) or "type" not in item:
                continue
            pid = item.get("id") or f"preset_{uuid.uuid4().hex[:10]}"
            if pid in existing_ids:
                pid = f"preset_{uuid.uuid4().hex[:10]}"
            entry = {
                "id": pid,
                "name": str(item.get("name", "Ice Aktarilan Preset")),
                "type": str(item["type"]),
                "data": item.get("data", {}),
            }
            self._presets.append(entry)
            existing_ids.add(pid)
            imported += 1

        self.save_presets()
        return imported

    # ------------------------------------------------------------- playlists
    def _load_playlists(self) -> None:
        if self._playlists_path.is_file():
            try:
                loaded = json.loads(self._playlists_path.read_text(encoding="utf-8"))
                if isinstance(loaded, list):
                    self._playlists = loaded
                    return
            except Exception as exc:
                logger.warning("Playlistler okunamadi: %s", exc)
        self._playlists = [
            {
                "id": "playlist_default",
                "name": "Gunluk Dongu",
                "loop": True,
                "schedule_enabled": False,
                "schedule_start": "08:00",
                "schedule_end": "23:00",
                "schedule_days": [0, 1, 2, 3, 4, 5, 6],
                "items": [
                    {"preset_id": "preset_compact_clock", "duration_sec": 15},
                    {"preset_id": "preset_welcome_text", "duration_sec": 10},
                    {"preset_id": "preset_matrix_anim", "duration_sec": 12},
                ],
            }
        ]
        self.save_playlists()

    def save_playlists(self) -> None:
        try:
            self._playlists_path.write_text(
                json.dumps(self._playlists, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
        except OSError as exc:
            logger.error("Playlistler kaydedilemedi: %s", exc)

    def get_playlists(self) -> List[Dict[str, Any]]:
        return copy.deepcopy(self._playlists)

    def upsert_playlist(self, playlist: Dict[str, Any]) -> Dict[str, Any]:
        pl = copy.deepcopy(playlist)
        if not pl.get("id"):
            pl["id"] = f"playlist_{uuid.uuid4().hex[:8]}"
        for idx, existing in enumerate(self._playlists):
            if existing.get("id") == pl["id"]:
                self._playlists[idx] = pl
                self.save_playlists()
                return copy.deepcopy(pl)
        self._playlists.append(pl)
        self.save_playlists()
        return copy.deepcopy(pl)

    def delete_playlist(self, playlist_id: str) -> bool:
        before = len(self._playlists)
        self._playlists = [p for p in self._playlists if p.get("id") != playlist_id]
        if len(self._playlists) != before:
            self.save_playlists()
            return True
        return False

    def export_playlists_json(self, path: str | Path) -> int:
        payload = {
            "app": "LED Panel Controller",
            "format_version": 1,
            "playlists": self._playlists,
        }
        Path(path).write_text(
            json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        return len(self._playlists)

    def import_playlists_json(self, path: str | Path) -> int:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        if isinstance(raw, dict) and isinstance(raw.get("playlists"), list):
            items = raw["playlists"]
        elif isinstance(raw, list):
            items = raw
        else:
            raise ValueError("Gecersiz playlist JSON formati.")
        count = 0
        for pl in items:
            if isinstance(pl, dict) and "items" in pl:
                pl_copy = copy.deepcopy(pl)
                pl_copy["id"] = f"playlist_{uuid.uuid4().hex[:8]}"
                self._playlists.append(pl_copy)
                count += 1
        self.save_playlists()
        return count
