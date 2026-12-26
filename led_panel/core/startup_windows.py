"""Windows 11 startup registration via HKCU Run registry key."""

from __future__ import annotations

import logging
import sys
from pathlib import Path

from .paths import get_app_dir, is_frozen

logger = logging.getLogger("led_panel.startup")

RUN_KEY_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
APP_REG_NAME = "LEDPanelController"


def _build_launch_command(minimized: bool = True) -> str:
    flag = " --minimized" if minimized else ""
    if is_frozen():
        return f'"{Path(sys.executable).resolve()}"{flag}'
    py_exe = Path(sys.executable).resolve()
    pyw = py_exe.with_name("pythonw.exe")
    runner = pyw if pyw.exists() else py_exe
    main_py = get_app_dir() / "main.py"
    return f'"{runner}" "{main_py}"{flag}'


def is_startup_enabled() -> bool:
    if sys.platform != "win32":
        return False
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY_PATH, 0, winreg.KEY_READ) as key:
            val, _ = winreg.QueryValueEx(key, APP_REG_NAME)
            return bool(val)
    except FileNotFoundError:
        return False
    except Exception as exc:
        logger.debug("Baslangic anahtari okunamadi: %s", exc)
        return False


def set_startup_enabled(enabled: bool, minimized: bool = True) -> tuple[bool, str]:
    """Enable or disable launching LED Panel Controller on Windows sign-in."""
    if sys.platform != "win32":
        return False, "Windows baslangic ayari yalnizca Windows'ta desteklenir."
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY_PATH, 0, winreg.KEY_SET_VALUE) as key:
            if enabled:
                cmd = _build_launch_command(minimized=minimized)
                winreg.SetValueEx(key, APP_REG_NAME, 0, winreg.REG_SZ, cmd)
                logger.info("Windows baslangicina eklendi: %s", cmd)
                return True, "Windows baslangicinda otomatik calistirma etkinlestirildi."
            else:
                try:
                    winreg.DeleteValue(key, APP_REG_NAME)
                except FileNotFoundError:
                    pass
                logger.info("Windows baslangicindan kaldirildi.")
                return True, "Windows baslangicindan kaldirildi."
    except Exception as exc:
        logger.error("Windows baslangic ayari guncellenemedi: %s", exc)
        return False, f"Kayit defteri guncellenemedi: {exc}"
