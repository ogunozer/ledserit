"""Standalone BLE verification script for LED Panel Controller.

Tests:
1. BLE scanning via bleak (same stack as BLEEngine)
2. Connecting via pypixelcolor.AsyncClient (same stack as BLEEngine)
3. Fetching device_info (panel dimensions)
4. Sending basic commands (brightness, power on, test image) when panel is reachable
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

from PIL import Image, ImageDraw
from PySide6.QtCore import QCoreApplication, QTimer

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from led_panel.core.ble_engine import BLEEngine
from led_panel.core.logging_setup import setup_logging


def build_test_image() -> Image.Image:
    """Create a crisp 64x16 RGB test pattern."""
    img = Image.new("RGB", (64, 16), (0, 0, 0))
    draw = ImageDraw.Draw(img)
    # Border + color bars
    draw.rectangle([0, 0, 63, 15], outline=(0, 212, 255))
    draw.rectangle([3, 3, 14, 12], fill=(255, 0, 0))
    draw.rectangle([17, 3, 28, 12], fill=(0, 255, 0))
    draw.rectangle([31, 3, 42, 12], fill=(0, 120, 255))
    draw.rectangle([45, 3, 60, 12], fill=(255, 220, 0))
    return img


def main() -> int:
    setup_logging()
    app = QCoreApplication(sys.argv)
    engine = BLEEngine()
    engine.set_auto_reconnect(False)

    target_mac = sys.argv[1].strip() if len(sys.argv) > 1 else ""
    state = {"exit_code": 0, "done": False}

    def finish(code: int) -> None:
        if state["done"]:
            return
        state["done"] = True
        state["exit_code"] = code
        engine.shutdown()
        app.quit()

    def on_scan_finished(devices) -> None:
        print(f"SCAN_OK: Found {len(devices)} device(s)")
        for d in devices:
            print(f"  - {d.display_label} (known_led={d.is_known_led})")

        chosen = None
        if target_mac:
            chosen = target_mac
        else:
            known = [d for d in devices if d.is_known_led]
            if known:
                chosen = known[0].address

        if not chosen:
            print("NO_PANEL_FOUND: No LED panel advertising nearby.")
            finish(0)
            return

        print(f"CONNECTING: {chosen}")
        engine.connect_device(chosen)

    def on_scan_failed(err: str) -> None:
        print(f"SCAN_FAILED: {err}")
        finish(2)

    def on_connected(info) -> None:
        print(
            f"CONNECT_OK: {info.address} | {info.width}x{info.height} | "
            f"type={info.led_type} | mcu={info.mcu_version}"
        )
        # Test basic commands sequentially
        engine.set_power(True)
        engine.set_brightness(70)
        engine.send_pil_image(build_test_image(), temp_name="ble_verify_test.png")
        QTimer.singleShot(3500, lambda: finish(0))

    def on_connect_failed(err: str) -> None:
        print(f"CONNECT_FAILED: {err}")
        finish(1)

    def on_cmd_ok(name: str) -> None:
        print(f"CMD_OK: {name}")

    def on_cmd_fail(name: str, err: str) -> None:
        print(f"CMD_FAILED: {name} -> {err}")

    engine.scan_finished.connect(on_scan_finished)
    engine.scan_failed.connect(on_scan_failed)
    engine.connected.connect(on_connected)
    engine.connection_failed.connect(on_connect_failed)
    engine.command_succeeded.connect(on_cmd_ok)
    engine.command_failed.connect(on_cmd_fail)

    # Hard safety timeout
    QTimer.singleShot(28000, lambda: (print("TIMEOUT"), finish(3)))
    engine.scan(timeout=5.0, include_all=False)
    app.exec()
    return state["exit_code"]


if __name__ == "__main__":
    raise SystemExit(main())
