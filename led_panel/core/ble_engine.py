"""Bluetooth Low Energy engine wrapping pypixelcolor + bleak.

Preserves the proven pypixelcolor protocol (iPixel / Autoware / LED_BLE panels)
while fixing concurrency hazards:
- Single dedicated asyncio event loop thread (no nested Client loops)
- asyncio.Lock serializes every BLE write so commands never race
- Latest-frame-wins slot for live image streaming (prevents queue backlog & timeouts)
- Immediate disconnect detection + safe auto-reconnect backoff
- Thread-safe Qt signal emission for seamless PySide6 integration
"""

from __future__ import annotations

import asyncio
import logging
import threading
import time
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from PIL import Image
from PySide6.QtCore import QObject, QTimer, Signal

from ..constants import BLE_KNOWN_KEYWORDS, PANEL_HEIGHT, PANEL_WIDTH
from .paths import get_temp_dir

logger = logging.getLogger("led_panel.ble")


@dataclass
class DiscoveredDevice:
    name: str
    address: str
    rssi: int = -100
    is_known_led: bool = True

    @property
    def display_label(self) -> str:
        name = self.name or "Unknown BLE"
        rssi_str = f" [{self.rssi} dBm]" if self.rssi > -100 else ""
        return f"{name} ({self.address}){rssi_str}"


@dataclass
class ConnectedDeviceInfo:
    address: str
    name: str = ""
    width: int = PANEL_WIDTH
    height: int = PANEL_HEIGHT
    led_type: int = 0
    mcu_version: str = ""
    wifi_version: str = ""


class BLEEngine(QObject):
    """Thread-safe Qt-signal BLE controller built directly on pypixelcolor.AsyncClient."""

    # Discovery signals
    scan_started = Signal()
    scan_finished = Signal(list)          # List[DiscoveredDevice]
    scan_failed = Signal(str)

    # Connection lifecycle signals
    connecting = Signal(str)              # address
    connected = Signal(object)            # ConnectedDeviceInfo
    disconnected = Signal(str)            # reason
    connection_failed = Signal(str)
    reconnecting = Signal(str, int)       # address, attempt

    # Command status signals
    command_succeeded = Signal(str)       # command name
    command_failed = Signal(str, str)     # command name, error message
    busy_changed = Signal(bool)

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._thread: Optional[threading.Thread] = None
        self._cmd_lock: Optional[asyncio.Lock] = None

        self._client: Any = None  # pypixelcolor.AsyncClient
        self._device_info: Optional[ConnectedDeviceInfo] = None
        self._target_address: Optional[str] = None
        self._target_name: str = ""
        self._connected_flag: bool = False
        self._manual_disconnect: bool = False
        self._is_connecting: bool = False
        self._shutdown_done: bool = False

        # Auto-reconnect settings
        self._auto_reconnect: bool = True
        self._reconnect_attempt: int = 0
        self._reconnect_timer = QTimer(self)
        self._reconnect_timer.setSingleShot(True)
        self._reconnect_timer.timeout.connect(self._trigger_reconnect)

        # Link health monitor (catches silent BLE drops)
        self._health_timer = QTimer(self)
        self._health_timer.setInterval(2500)
        self._health_timer.timeout.connect(self._check_link_health)

        # Frame transforms & output sizing
        self._override_size: Optional[Tuple[int, int]] = None
        self._software_flip_180: bool = False

        # Latest-frame coalescing for streaming (prevents BLE pileup)
        self._frame_lock = threading.Lock()
        self._pending_frame_path: Optional[str] = None
        self._frame_worker_running: bool = False
        self._consecutive_errors: int = 0

        self._discovered: List[DiscoveredDevice] = []
        self._start_loop()

    # ------------------------------------------------------------------ loop
    def _start_loop(self) -> None:
        ready = threading.Event()

        def _run() -> None:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            self._loop = loop
            self._cmd_lock = asyncio.Lock()
            ready.set()
            loop.run_forever()

        self._thread = threading.Thread(target=_run, daemon=True, name="PanelBLELoop")
        self._thread.start()
        ready.wait(timeout=3.0)

    def shutdown(self) -> None:
        """Cleanly disconnect and stop the background asyncio loop."""
        if self._shutdown_done:
            return
        self._shutdown_done = True
        self._auto_reconnect = False
        self._manual_disconnect = True
        self._reconnect_timer.stop()
        self._health_timer.stop()
        if self._loop and self._loop.is_running():
            try:
                fut = asyncio.run_coroutine_threadsafe(self._async_disconnect("shutdown"), self._loop)
                fut.result(timeout=4.0)
            except Exception:
                pass
            try:
                self._loop.call_soon_threadsafe(self._loop.stop)
            except Exception:
                pass

    def _submit(self, coro) -> Optional[asyncio.Future]:
        if not self._loop or not self._loop.is_running():
            return None
        return asyncio.run_coroutine_threadsafe(coro, self._loop)

    # ----------------------------------------------------------------- state
    @property
    def is_connected(self) -> bool:
        return self._connected_flag and self._device_info is not None

    @property
    def device_info(self) -> Optional[ConnectedDeviceInfo]:
        return self._device_info

    @property
    def discovered_devices(self) -> List[DiscoveredDevice]:
        return list(self._discovered)

    @property
    def auto_reconnect(self) -> bool:
        return self._auto_reconnect

    def set_auto_reconnect(self, enabled: bool) -> None:
        self._auto_reconnect = bool(enabled)
        if not self._auto_reconnect:
            self._reconnect_timer.stop()

    def set_output_override(self, size: Optional[Tuple[int, int]]) -> None:
        """Override target panel output dimensions (None = auto from device_info)."""
        self._override_size = size

    def set_software_flip_180(self, enabled: bool) -> None:
        self._software_flip_180 = bool(enabled)

    def get_effective_output_size(self) -> Tuple[int, int]:
        if self._override_size is not None:
            return self._override_size
        if self._device_info is not None:
            return (self._device_info.width, self._device_info.height)
        return (PANEL_WIDTH, PANEL_HEIGHT)

    # -------------------------------------------------------------- scanning
    def scan(self, timeout: float = 5.0, include_all: bool = False) -> None:
        """Scan for nearby Bluetooth LE LED panels."""
        self.scan_started.emit()
        self._submit(self._async_scan(timeout=timeout, include_all=include_all))

    async def _async_scan(self, timeout: float, include_all: bool) -> None:
        try:
            from bleak import BleakScanner

            logger.info("BLE tarama baslatildi (%.1fs, tumu=%s)...", timeout, include_all)
            discovered_raw = await BleakScanner.discover(timeout=timeout, return_adv=True)

            results: List[DiscoveredDevice] = []
            for _addr, (dev, adv) in discovered_raw.items():
                name = (dev.name or getattr(adv, "local_name", None) or "").strip()
                rssi = getattr(adv, "rssi", -100)
                if rssi is None:
                    rssi = -100
                upper = name.upper()
                is_known = bool(name) and any(k.upper() in upper for k in BLE_KNOWN_KEYWORDS)
                if is_known or include_all:
                    results.append(
                        DiscoveredDevice(
                            name=name or "Adsiz BLE Cihazi",
                            address=dev.address,
                            rssi=int(rssi),
                            is_known_led=is_known,
                        )
                    )

            # Sort: known LED panels first, then strongest RSSI
            results.sort(key=lambda d: (not d.is_known_led, -d.rssi))
            self._discovered = results
            logger.info("BLE tarama tamamlandi: %d cihaz bulundu.", len(results))
            self.scan_finished.emit(results)
        except Exception as exc:
            logger.exception("BLE tarama hatasi")
            self.scan_failed.emit(self._friendly_error(exc))

    # ------------------------------------------------------------ connection
    def connect_device(self, address: str, name: str = "") -> None:
        """Connect to a BLE LED panel by MAC address."""
        address = address.strip().upper()
        if not address:
            self.connection_failed.emit("Gecersiz Bluetooth adresi.")
            return
        self._manual_disconnect = False
        self._reconnect_timer.stop()
        self._target_address = address
        if name:
            self._target_name = name
        self._submit(self._async_connect(address, name or self._target_name))

    async def _async_connect(self, address: str, name: str) -> None:
        if self._cmd_lock is None:
            return
        async with self._cmd_lock:
            if self._is_connecting:
                return
            self._is_connecting = True
            self.connecting.emit(address)
            self.busy_changed.emit(True)
            try:
                # Disconnect any existing session cleanly first
                if self._client is not None:
                    try:
                        await self._client.disconnect()
                    except Exception:
                        pass
                    self._client = None
                    self._connected_flag = False
                    self._device_info = None

                from bleak import BleakScanner
                from pypixelcolor import AsyncClient

                # Warm up Windows WinRT BLE cache so cold/auto-connect succeeds immediately
                try:
                    found = await BleakScanner.find_device_by_address(address, timeout=4.5)
                    if found and getattr(found, "name", None) and not name:
                        name = found.name
                except Exception:
                    pass

                logger.info("Cihaza baglaniliyor: %s (%s)", address, name or "LED Panel")
                client = AsyncClient(address)
                await asyncio.wait_for(client.connect(), timeout=18.0)

                raw_info = None
                try:
                    raw_info = client.get_device_info()
                except Exception:
                    raw_info = getattr(getattr(client, "_session", None), "device_info", None)

                info = ConnectedDeviceInfo(
                    address=address,
                    name=name or address,
                    width=int(getattr(raw_info, "width", PANEL_WIDTH) or PANEL_WIDTH),
                    height=int(getattr(raw_info, "height", PANEL_HEIGHT) or PANEL_HEIGHT),
                    led_type=int(getattr(raw_info, "led_type", 0) or 0),
                    mcu_version=str(getattr(raw_info, "mcu_version", "") or ""),
                    wifi_version=str(getattr(raw_info, "wifi_version", "") or ""),
                )

                self._client = client
                self._device_info = info
                self._connected_flag = True
                self._reconnect_attempt = 0
                self._consecutive_errors = 0

                # Start link health watcher on Qt thread
                QTimer.singleShot(0, self._health_timer.start)

                logger.info(
                    "Baglanti basarili: %s (%dx%d, tip=%d)",
                    info.address, info.width, info.height, info.led_type,
                )
                self.connected.emit(info)
            except Exception as exc:
                self._client = None
                self._device_info = None
                self._connected_flag = False
                msg = self._friendly_error(exc)
                logger.error("Baglanti basarisiz (%s): %s", address, msg)
                self.connection_failed.emit(msg)
                self._schedule_reconnect_if_allowed()
            finally:
                self._is_connecting = False
                self.busy_changed.emit(False)

    def disconnect_device(self, manual: bool = True) -> None:
        """Disconnect from the current BLE panel."""
        if manual:
            self._manual_disconnect = True
            self._reconnect_timer.stop()
        self._health_timer.stop()
        self._clear_pending_frame()
        self._submit(self._async_disconnect("manual" if manual else "link_lost"))

    async def _async_disconnect(self, reason: str) -> None:
        if self._cmd_lock is None:
            return
        async with self._cmd_lock:
            client = self._client
            self._client = None
            self._device_info = None
            was_connected = self._connected_flag
            self._connected_flag = False
            if client is not None:
                try:
                    await asyncio.wait_for(client.disconnect(), timeout=5.0)
                except Exception as exc:
                    logger.debug("Disconnect sirasinda hata yoksayildi: %s", exc)
            if was_connected or reason == "manual":
                logger.info("Baglanti kesildi (neden=%s)", reason)
                self.disconnected.emit(reason)
            if reason == "link_lost":
                self._schedule_reconnect_if_allowed()

    def _check_link_health(self) -> None:
        if not self._connected_flag or self._client is None:
            self._health_timer.stop()
            return
        session = getattr(self._client, "_session", None)
        bleak_client = getattr(session, "_client", None) if session else None
        still_up = True
        if session is not None and not getattr(session, "is_connected", True):
            still_up = False
        if bleak_client is not None and not getattr(bleak_client, "is_connected", True):
            still_up = False
        if not still_up:
            logger.warning("BLE baglanti kopmasi algilandi!")
            self.disconnect_device(manual=False)

    def _schedule_reconnect_if_allowed(self) -> None:
        if not self._auto_reconnect or self._manual_disconnect or not self._target_address:
            return
        self._reconnect_attempt += 1
        delay_ms = min(20000, 4000 * min(self._reconnect_attempt, 5))
        logger.info(
            "Otomatik yeniden baglanma planlandi: %s (deneme #%d, %.1fs sonra)",
            self._target_address, self._reconnect_attempt, delay_ms / 1000.0,
        )
        QTimer.singleShot(0, lambda: self._reconnect_timer.start(delay_ms))

    def _trigger_reconnect(self) -> None:
        if self._manual_disconnect or not self._auto_reconnect or self._connected_flag:
            return
        if not self._target_address:
            return
        self.reconnecting.emit(self._target_address, self._reconnect_attempt)
        self._submit(self._async_connect(self._target_address, self._target_name))

    # --------------------------------------------------------------- commands
    def _run_command(self, name: str, coro_factory) -> None:
        if not self.is_connected:
            self.command_failed.emit(name, "Cihaz bagli degil.")
            return
        self._submit(self._execute_serialized(name, coro_factory))

    async def _execute_serialized(self, name: str, coro_factory) -> None:
        if self._cmd_lock is None:
            return
        async with self._cmd_lock:
            if not self._connected_flag or self._client is None:
                self.command_failed.emit(name, "Cihaz bagli degil.")
                return
            try:
                res = coro_factory(self._client)
                if asyncio.iscoroutine(res):
                    await asyncio.wait_for(res, timeout=25.0)
                self._consecutive_errors = 0
                self.command_succeeded.emit(name)
            except Exception as exc:
                msg = self._friendly_error(exc)
                logger.warning("Komut hatasi [%s]: %s", name, msg)
                self.command_failed.emit(name, msg)
                self._handle_runtime_error(msg)

    def _handle_runtime_error(self, msg: str) -> None:
        low = msg.lower()
        link_dead = any(
            tok in low
            for tok in ("no ack", "no_answer", "no answer", "timeout", "disconnect", "not connected", "unreachable")
        )
        if link_dead:
            self._consecutive_errors += 1
            if self._consecutive_errors >= 2:
                logger.warning("Arka arkaya %d baglanti hatasi — baglanti yenilenecek.", self._consecutive_errors)
                self._consecutive_errors = 0
                QTimer.singleShot(0, lambda: self.disconnect_device(manual=False))
        else:
            self._consecutive_errors = 0

    # --- Public Hardware Commands (all backed by pypixelcolor) ---

    def set_brightness(self, level: int) -> None:
        val = max(0, min(100, int(level)))
        self._run_command("set_brightness", lambda c: c.set_brightness(val))

    def set_power(self, on: bool) -> None:
        state = bool(on)

        async def _call(c):
            if hasattr(c, "set_power"):
                await c.set_power(state)
            elif state and hasattr(c, "power_on"):
                await c.power_on()
            elif not state and hasattr(c, "power_off"):
                await c.power_off()
            else:
                raise RuntimeError("Guc komutu pypixelcolor icinde bulunamadi.")

        self._run_command("set_power", _call)

    def set_orientation(self, orientation: int) -> None:
        val = max(0, min(3, int(orientation)))
        self._run_command("set_orientation", lambda c: c.set_orientation(val))

    def set_clock_mode(
        self,
        style: int = 1,
        show_date: bool = True,
        format_24: bool = True,
        date: str = "",
    ) -> None:
        style = max(0, min(8, int(style)))
        self._run_command(
            "set_clock_mode",
            lambda c: c.set_clock_mode(
                style=style, date=date, show_date=show_date, format_24=format_24
            ),
        )

    def set_time(
        self,
        hour: Optional[int] = None,
        minute: Optional[int] = None,
        second: Optional[int] = None,
    ) -> None:
        """Sync device RTC time without triggering cur12k_no_answer ack timeout."""
        async def _sync(c):
            session = getattr(c, "_session", None)
            if hour is None and minute is None and second is None and session and hasattr(session, "_fetch_device_info"):
                await session._fetch_device_info()
                return
            from datetime import datetime
            from pypixelcolor.lib.transport.send_plan import send_plan, single_window_plan

            now = datetime.now()
            h = now.hour if hour is None else int(hour)
            m = now.minute if minute is None else int(minute)
            s = now.second if second is None else int(second)
            cmd = bytes([8, 0, 1, 0x80, h, m, s, 0])
            plan = single_window_plan("set_time", cmd, requires_ack=False)
            await send_plan(session._client, plan, session._ack_mgr)

        self._run_command("set_time", _sync)

    def set_fun_mode(self, enable: bool) -> None:
        self._run_command("set_fun_mode", lambda c: c.set_fun_mode(bool(enable)))

    def set_pixel(self, x: int, y: int, hex_color: str) -> None:
        clean = hex_color.lstrip("#")
        self._run_command("set_pixel", lambda c: c.set_pixel(int(x), int(y), clean))

    def clear_rom(self) -> None:
        self._run_command("clear", lambda c: c.clear())

    def set_scores(self, score_p1: int, score_p2: int) -> None:
        p1 = max(0, min(99, int(score_p1)))
        p2 = max(0, min(99, int(score_p2)))
        self._run_command("set_scores", lambda c: c.set_scores(p1, p2))

    def set_timer(self, action: str) -> None:
        """Hardware stopwatch: 'start', 'pause', or 'stop'."""
        self._run_command("set_timer", lambda c: c.set_timer(action))

    def set_rhythm_mode_2(self, style: int = 0, level: int = 4) -> None:
        st = max(0, min(1, int(style)))
        lv = max(0, min(7, int(level)))
        self._run_command("set_rhythm_mode_2", lambda c: c.set_rhythm_mode_2(style=st, t=lv))

    def set_schedule(
        self,
        hour: int,
        minute: int,
        on: bool,
        days: Optional[List[str]] = None,
        slot: int = 0,
    ) -> None:
        self._run_command(
            "set_schedule",
            lambda c: c.set_schedule(
                hour=int(hour), minute=int(minute), on=bool(on), days=days, slot=int(slot)
            ),
        )

    def show_slot(self, slot: int) -> None:
        self._run_command("show_slot", lambda c: c.show_slot(int(slot)))

    def send_text(
        self,
        text: str,
        color: str = "FFFFFF",
        bg_color: Optional[str] = None,
        animation: int = 0,
        speed: int = 80,
        rainbow_mode: int = 0,
        char_height: Optional[int] = None,
        save_slot: int = 0,
    ) -> None:
        """Send text using the panel's native firmware text renderer."""
        clean_color = color.lstrip("#")
        clean_bg = bg_color.lstrip("#") if bg_color else None
        kwargs: Dict[str, Any] = {
            "color": clean_color,
            "animation": int(animation),
            "speed": max(0, min(100, int(speed))),
            "rainbow_mode": max(0, min(9, int(rainbow_mode))),
            "save_slot": int(save_slot),
        }
        if clean_bg is not None:
            kwargs["bg_color"] = clean_bg
        if char_height is not None:
            kwargs["char_height"] = int(char_height)
        self._run_command("send_text", lambda c: c.send_text(text, **kwargs))

    def send_image_file(
        self,
        path: str | Path,
        resize_method: str = "fit",
        save_slot: int = 0,
    ) -> None:
        """Send a PNG/JPG/BMP/GIF file to the panel (GIF plays natively on panel!)."""
        p = str(path)

        async def _send(c):
            session = getattr(c, "_session", None)
            dev_info = getattr(session, "_device_info", None) if session else None
            orig_dims = None
            if dev_info is not None and self._override_size is not None:
                orig_dims = (dev_info.width, dev_info.height)
                dev_info.width, dev_info.height = self._override_size
            try:
                await c.send_image(p, resize_method=resize_method, save_slot=int(save_slot))
            finally:
                if dev_info is not None and orig_dims is not None:
                    dev_info.width, dev_info.height = orig_dims

        self._run_command("send_image", _send)

    def send_pil_image(
        self,
        img: Image.Image,
        save_slot: int = 0,
        temp_name: str = "panel_frame.png",
        coalesce: bool = False,
    ) -> None:
        """Send a PIL Image to the panel.

        If ``coalesce=True``, uses the latest-frame-wins stream slot so rapid
        updates (e.g., live clock or drawing strokes) never overflow BLE.
        """
        if not self.is_connected:
            if not coalesce:
                self.command_failed.emit("send_image", "Cihaz bagli degil.")
            return

        rgb = img.convert("RGB")
        if self._software_flip_180:
            rgb = rgb.rotate(180)
        target_w, target_h = self.get_effective_output_size()
        if rgb.size != (target_w, target_h):
            rgb = rgb.resize((target_w, target_h), Image.Resampling.NEAREST)

        out_path = get_temp_dir() / temp_name
        rgb.save(out_path, format="PNG", optimize=True)

        if coalesce:
            self._enqueue_latest_frame(str(out_path))
        else:
            self.send_image_file(out_path, resize_method="fit", save_slot=save_slot)

    @staticmethod
    def _encode_compact_gif_bytes(
        frames: List[Image.Image],
        durations_ms: List[int] | int,
        target_w: int,
        target_h: int,
        flip_180: bool = False,
        max_bytes: int = 11500,
    ) -> bytes:
        """Encode frames into a hardware-safe compact GIF (preferring <11.5KB = 1 BLE window).

        Avoids panel GIF RAM overflow / freezes on multi-color gradients & animations.
        """
        rgb_frames: List[Image.Image] = []
        for f in frames:
            rgb = f.convert("RGB")
            if flip_180:
                rgb = rgb.rotate(180)
            if rgb.size != (target_w, target_h):
                rgb = rgb.resize((target_w, target_h), Image.Resampling.NEAREST)
            rgb_frames.append(rgb)

        if isinstance(durations_ms, int):
            durs = [max(25, int(durations_ms))] * len(rgb_frames)
        else:
            durs = [max(25, int(d)) for d in durations_ms]
            while len(durs) < len(rgb_frames):
                durs.append(100)

        def _encode_pass(f_list: List[Image.Image], d_list: List[int], colors: int) -> bytes:
            # Build a shared palette from a composite strip so GIF frames compress tightly
            sample_step = max(1, len(f_list) // 10)
            samples = f_list[::sample_step]
            strip = Image.new("RGB", (target_w, target_h * len(samples)))
            for idx, sf in enumerate(samples):
                strip.paste(sf, (0, idx * target_h))
            master_p = strip.convert("P", palette=Image.Palette.ADAPTIVE, colors=colors)
            p_frames = [
                rf.quantize(palette=master_p, dither=Image.Dither.NONE) for rf in f_list
            ]
            buf = BytesIO()
            if len(p_frames) == 1:
                p_frames[0].save(buf, format="GIF", optimize=False)
            else:
                # Keep optimize=False so every frame stays full-canvas (required by iPixel firmware GIF decoder)
                p_frames[0].save(
                    buf,
                    format="GIF",
                    save_all=True,
                    append_images=p_frames[1:],
                    duration=d_list,
                    loop=0,
                    disposal=2,
                    optimize=False,
                )
            return buf.getvalue()

        # Pass 1: crisp 64 colors -> Pass 2: 32 colors -> Pass 3: 16 colors
        best = b""
        for color_budget in (64, 32, 16):
            data = _encode_pass(rgb_frames, durs, color_budget)
            best = data
            if len(data) <= max_bytes:
                return data

        # Pass 4: gently stride frames if still above panel single-window budget
        if len(rgb_frames) > 16:
            strided_f = rgb_frames[::2]
            strided_d = [min(250, d * 2) for d in durs[::2]]
            data = _encode_pass(strided_f, strided_d, 32)
            if len(data) < len(best):
                best = data
        return best

    def send_gif_frames(
        self,
        frames: List[Image.Image],
        durations_ms: List[int] | int = 100,
        save_slot: int = 0,
        temp_name: str = "panel_anim.gif",
    ) -> Optional[Path]:
        """Encode PIL frames into a compact optimized GIF and upload directly via pypixelcolor plan.

        Bypasses pypixelcolor's unoptimized re-encoder (`optimize=False`) so multi-color
        gradient scrolling & seamless animations fit inside a single 12KB BLE window
        and never freeze the panel.
        """
        if not frames:
            self.command_failed.emit("send_gif", "Gonderilecek kare yok.")
            return None
        target_w, target_h = self.get_effective_output_size()
        gif_bytes = self._encode_compact_gif_bytes(
            frames=frames,
            durations_ms=durations_ms,
            target_w=target_w,
            target_h=target_h,
            flip_180=self._software_flip_180,
        )
        out_path = get_temp_dir() / temp_name
        out_path.write_bytes(gif_bytes)
        logger.info("Optimize GIF hazir: %d kare, %.2f KB (%dx%d)", len(frames), len(gif_bytes) / 1024.0, target_w, target_h)

        async def _send_raw_gif(c):
            from pypixelcolor.commands.send_image import _build_send_plan
            from pypixelcolor.lib.transport.send_plan import send_plan

            session = getattr(c, "_session", None)
            if session is None or session._client is None or session._ack_mgr is None:
                await c.send_image(str(out_path), resize_method="fit", save_slot=int(save_slot))
                return
            plan = _build_send_plan(gif_bytes, is_gif=True, plan_name="send_image", save_slot=int(save_slot))
            await send_plan(session._client, plan, session._ack_mgr)

        self._run_command("send_image", _send_raw_gif)
        return out_path

    # -------------------------------------------- latest-frame-wins streamer
    def _enqueue_latest_frame(self, path: str) -> None:
        with self._frame_lock:
            self._pending_frame_path = path
            if self._frame_worker_running:
                return
            self._frame_worker_running = True
        self._submit(self._drain_frame_slot())

    def _clear_pending_frame(self) -> None:
        with self._frame_lock:
            self._pending_frame_path = None

    async def _drain_frame_slot(self) -> None:
        while True:
            with self._frame_lock:
                path = self._pending_frame_path
                self._pending_frame_path = None
                if path is None:
                    self._frame_worker_running = False
                    return
            if not self._connected_flag or self._client is None:
                with self._frame_lock:
                    self._frame_worker_running = False
                    self._pending_frame_path = None
                return
            async def _send_coalesced(c, p=path):
                session = getattr(c, "_session", None)
                dev_info = getattr(session, "_device_info", None) if session else None
                orig_dims = None
                if dev_info is not None and self._override_size is not None:
                    orig_dims = (dev_info.width, dev_info.height)
                    dev_info.width, dev_info.height = self._override_size
                try:
                    await c.send_image(p, resize_method="fit", save_slot=0)
                finally:
                    if dev_info is not None and orig_dims is not None:
                        dev_info.width, dev_info.height = orig_dims

            await self._execute_serialized("send_frame", _send_coalesced)
            # Small breather so panel firmware processes ACK cleanly
            await asyncio.sleep(0.03)

    # --------------------------------------------------------------- helpers
    @staticmethod
    def _friendly_error(exc: Exception) -> str:
        text = str(exc).strip() or exc.__class__.__name__
        low = text.lower()
        if "timeout" in low or isinstance(exc, asyncio.TimeoutError):
            return f"Zaman asimi: Cihaz yanit vermedi ({text})"
        if "not found" in low or "device with address" in low:
            return f"Cihaz bulunamadi — panelin acik ve yakinda oldugundan emin olun ({text})"
        if "bluetooth" in low and ("off" in low or "disabled" in low or "radio" in low):
            return f"Bluetooth kapali veya kullanilamiyor ({text})"
        return text
