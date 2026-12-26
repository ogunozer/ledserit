"""LED Panel Controller — Application entry point."""

from __future__ import annotations

import logging
import sys

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from led_panel.constants import APP_NAME, ORG_NAME
from led_panel.core.config import ConfigManager
from led_panel.core.logging_setup import setup_logging
from led_panel.ui.main_window import MainWindow
from led_panel.ui.theme import DARK_THEME_QSS


def main() -> int:
    setup_logging(logging.INFO)
    logger = logging.getLogger("led_panel")
    logger.info("Starting %s", APP_NAME)

    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName(ORG_NAME)
    app.setQuitOnLastWindowClosed(False)
    app.setStyleSheet(DARK_THEME_QSS)

    config = ConfigManager()
    start_minimized = ("--minimized" in sys.argv) or bool(config.get("start_minimized", False))

    window = MainWindow(config=config, start_minimized=start_minimized)
    if not start_minimized:
        window.show()

    exit_code = app.exec()
    logger.info("Exiting %s with code %d", APP_NAME, exit_code)
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
