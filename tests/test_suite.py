"""Automated unit & GUI integration test suite for LED Panel Controller."""

from __future__ import annotations

import os
import sys
import tempfile
from datetime import datetime
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from led_panel.core.config import ConfigManager
from led_panel.core.playlist_engine import is_within_schedule
from led_panel.graphics.animation_engine import ANIMATION_TYPES, AnimationEngine, AnimationState
from led_panel.graphics.clock_renderer import (
    CLOCK_LAYOUTS,
    ClockDesignConfig,
    render_clock_frame,
)
from led_panel.graphics.image_processor import (
    export_gif,
    export_png,
    load_media_frames,
    scale_frame,
)
from led_panel.graphics.pixel_fonts import (
    BUILTIN_PIXEL_FONTS,
    discover_system_fonts,
    render_pixel_glyph_mask,
)
from led_panel.graphics.text_renderer import (
    TextStyleConfig,
    render_static_text_frame,
    render_text_animation_frames,
)


def test_pixel_fonts() -> None:
    assert len(BUILTIN_PIXEL_FONTS) >= 6
    for fname in BUILTIN_PIXEL_FONTS:
        for ch in "0123456789ABCÇDEFGĞHIİJKLMNOÖPRSŞTUÜVYZ:.-/":
            mask = render_pixel_glyph_mask(fname, ch)
            assert mask.width >= 1 and mask.height >= 5
    sys_fonts = discover_system_fonts()
    assert len(sys_fonts) > 0, "Expected at least one Windows system TTF font"
    print(f"[PASS] Pixel fonts ({len(BUILTIN_PIXEL_FONTS)} built-in, {len(sys_fonts)} system TTF)")


def test_text_renderer() -> None:
    for anim in ("static", "scroll_left", "scroll_right", "scroll_up", "scroll_down", "bounce", "blink"):
        for cmode in ("solid", "gradient", "rainbow"):
            cfg = TextStyleConfig(
                text="İŞIK ŞĞÜÖÇ 64x16",
                font_type="pixel",
                font_name="5x7 Classic",
                color_mode=cmode,
                animation=anim,
                speed=70,
            )
            frames, dur = render_text_animation_frames(cfg, 64, 16)
            assert len(frames) >= 1 and dur >= 35
            assert frames[0].size == (64, 16)
            assert frames[0].mode == "RGB"

    # Also test TTF rendering
    sys_fonts = discover_system_fonts()
    first_ttf = next(iter(sys_fonts.keys()))
    cfg_ttf = TextStyleConfig(text="Merhaba", font_type="ttf", font_name=first_ttf, font_size=12)
    f = render_static_text_frame(cfg_ttf, 64, 16)
    assert f.size == (64, 16)
    print("[PASS] Text renderer (pixel + TTF, gradients, rainbow, all 7 scroll/effect modes)")


def test_clock_renderer() -> None:
    now = datetime(2026, 12, 11, 21, 45, 38)
    for key, _lbl in CLOCK_LAYOUTS:
        cfg = ClockDesignConfig(layout=key, blink_colon=True, use_per_char_colors=True)
        f_on = render_clock_frame(cfg, 64, 16, now=now, blink_on=True)
        f_off = render_clock_frame(cfg, 64, 16, now=now, blink_on=False)
        assert f_on.size == (64, 16) and f_off.size == (64, 16)
        assert f_on.getbbox() is not None
        # Also verify 32x16 compact render
        f_32 = render_clock_frame(cfg, 32, 16, now=now, blink_on=True)
        assert f_32.size == (32, 16)
    print(f"[PASS] Clock renderer ({len(CLOCK_LAYOUTS)} layouts, blink, per-char RGB, 64x16 & 32x16)")


def test_animations() -> None:
    from led_panel.core.ble_engine import BLEEngine

    eng = AnimationEngine(64, 16)
    for atype, _lbl in ANIMATION_TYPES:
        frames = eng.generate_sequence(atype, frame_count=24, color_scheme="rainbow")
        assert len(frames) == 24
        assert frames[0].size == (64, 16)
        # Verify compact GIF fits inside 12KB single-window panel budget
        gif_bytes = BLEEngine._encode_compact_gif_bytes(frames, 100, 64, 16)
        assert len(gif_bytes) <= 12288, f"{atype} GIF too large: {len(gif_bytes)} bytes"

    for width in (32, 64):
        engine = AnimationEngine(width, 16)
        for effect in ("aurora", "fireflies", "pulse_red", "pulse_green"):
            state = AnimationState(total_frames=48, seed=42)
            loop = [engine.generate_frame(effect, state, "custom", density=0.9) for _ in range(49)]
            assert loop[0].getbbox() and loop[0].size == (width, 16)
            assert loop[0].tobytes() == loop[-1].tobytes()
            assert loop[0].tobytes() != loop[12].tobytes()
            if effect in ("pulse_red", "pulse_green"):
                peak = (255, 0, 0) if effect == "pulse_red" else (0, 255, 0)
                for frame in loop:
                    assert tuple(high for low, high in frame.getextrema()) == peak
                assert any(frame.getpixel((14, 1)) == peak for frame in loop)
                assert any(frame.getpixel((16, 14)) == peak for frame in loop)
            assert len(BLEEngine._encode_compact_gif_bytes(loop[:-1], 100, width, 16)) <= 12288

    # Verify gradient scroll_left text GIF also fits cleanly inside 12KB
    cfg = TextStyleConfig(
        text="LED PANEL GRADIENT SCROLL TEST",
        color_mode="gradient",
        color1="#00D4FF",
        color2="#FF00AA",
        animation="scroll_left",
        speed=65,
    )
    tframes, tdur = render_text_animation_frames(cfg, 64, 16)
    tgif = BLEEngine._encode_compact_gif_bytes(tframes, tdur, 64, 16)
    assert len(tgif) <= 12288, f"Gradient scroll GIF too large: {len(tgif)} bytes"
    print(f"[PASS] Animation engine ({len(ANIMATION_TYPES)} seamless loops) + compact GIF budget ({len(tgif)/1024:.2f} KB)")


def test_media_io() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)
        # Transparent RGBA PNG import
        rgba = Image.new("RGBA", (32, 32), (0, 0, 0, 0))
        for x in range(8, 24):
            for y in range(8, 24):
                rgba.putpixel((x, y), (0, 212, 255, 200))
        png_in = td / "transp.png"
        rgba.save(png_in)

        frames, durs = load_media_frames(png_in, 64, 16, scale_mode="fit", bg_hex="#101010")
        assert len(frames) == 1 and frames[0].size == (64, 16)
        assert frames[0].getpixel((0, 0)) == (16, 16, 16)

        # PNG & animated GIF export + re-import
        png_out = td / "out.png"
        export_png(frames[0], png_out)
        assert png_out.is_file()

        gif_frames = [
            scale_frame(rgba, 64, 16, mode="fit", bg_hex="#000000"),
            scale_frame(rgba, 64, 16, mode="crop", bg_hex="#200020"),
            scale_frame(rgba, 64, 16, mode="stretch", bg_hex="#000000"),
        ]
        gif_out = td / "out.gif"
        export_gif(gif_frames, gif_out, durations_ms=[80, 120, 100])
        assert gif_out.is_file()

        reloaded, rdurs = load_media_frames(gif_out, 64, 16)
        assert len(reloaded) == 3 and len(rdurs) == 3
    print("[PASS] Image/Transparent PNG/GIF import, scaling, and PNG/GIF export")


def test_config_and_playlists() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)
        cfg = ConfigManager(data_dir=td)
        assert len(cfg.get_presets()) >= 4

        created = cfg.upsert_preset("Test Preset", "text", {"text": "Deneme"})
        assert cfg.get_preset_by_id(created["id"]) is not None
        assert cfg.rename_preset(created["id"], "Test Renamed")
        dup = cfg.duplicate_preset(created["id"])
        assert dup is not None

        exp_file = td / "export_presets.json"
        cnt = cfg.export_presets_json(exp_file)
        assert cnt >= 6
        imported = cfg.import_presets_json(exp_file, merge=True)
        assert imported == cnt

        # Playlist schedule logic
        pl = {
            "schedule_enabled": True,
            "schedule_start": "09:00",
            "schedule_end": "18:00",
            "schedule_days": [0, 1, 2, 3, 4],
        }
        assert is_within_schedule(pl, datetime(2026, 12, 11, 12, 0))  # Friday 12:00
        assert not is_within_schedule(pl, datetime(2026, 12, 11, 22, 0))  # Friday 22:00
        assert not is_within_schedule(pl, datetime(2026, 12, 12, 12, 0))  # Saturday 12:00

        # Overnight schedule window
        pl_night = {
            "schedule_enabled": True,
            "schedule_start": "22:00",
            "schedule_end": "06:00",
            "schedule_days": [0, 1, 2, 3, 4, 5, 6],
        }
        assert is_within_schedule(pl_night, datetime(2026, 12, 11, 23, 30))
        assert is_within_schedule(pl_night, datetime(2026, 12, 11, 3, 0))
        assert not is_within_schedule(pl_night, datetime(2026, 12, 11, 14, 0))
    print("[PASS] Config, Presets CRUD, JSON import/export, Playlist schedule logic")


def test_gui_smoke() -> None:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    from led_panel.ui.main_window import MainWindow
    from led_panel.ui.theme import DARK_THEME_QSS

    with tempfile.TemporaryDirectory() as tmp:
        app = QApplication.instance() or QApplication([])
        app.setStyleSheet(DARK_THEME_QSS)
        cfg = ConfigManager(data_dir=Path(tmp))
        cfg.set("auto_connect", False)
        win = MainWindow(config=cfg, start_minimized=False)

        # Navigate across every single page & trigger preview rendering
        for pid in ("dashboard", "text", "clock", "pixel_art", "animation", "presets", "playlist", "settings"):
            win.navigate(pid)
            app.processEvents()

        # Preview a preset through MainWindow dispatcher
        for preset in cfg.get_presets():
            ok = win.execute_preset(preset, send_to_panel=False, remember=False)
            assert ok, f"Preset preview failed: {preset}"

        win._cleanup_and_exit()
        win.close()
    print("[PASS] GUI smoke test (MainWindow, all 8 pages, live LED preview, preset execution)")


if __name__ == "__main__":
    test_pixel_fonts()
    test_text_renderer()
    test_clock_renderer()
    test_animations()
    test_media_io()
    test_config_and_playlists()
    test_gui_smoke()
    print("\nALL TESTS PASSED!")
