"""Application-wide constants and defaults."""

APP_NAME = "LED Panel Controller"
APP_VERSION = "1.0.0"
ORG_NAME = "LEDPanel"

# Default panel dimensions for Autoware 64x16 RGB LED panel
PANEL_WIDTH = 64
PANEL_HEIGHT = 16

# BLE discovery filters (known iPixel / Autoware / BGLight / generic LED panel prefixes)
BLE_KNOWN_KEYWORDS = ("LED", "BLE", "iPixel", "BK", "BG", "PIXEL", "AUTOWARE")

# BLE protocol UUIDs (for reference / diagnostics; handled by pypixelcolor)
BLE_WRITE_UUID = "0000fa02-0000-1000-8000-00805f9b34fb"
BLE_NOTIFY_UUID = "0000fa03-0000-1000-8000-00805f9b34fb"

# Minimum safe interval (ms) between live full-frame BLE image writes
MIN_LIVE_FRAME_INTERVAL_MS = 280
DEFAULT_STREAM_FPS = 3

# Default dark theme palette
COLOR_BG_BASE = "#1b1b1c"
COLOR_BG_SURFACE = "#272728"
COLOR_BG_ELEVATED = "#313132"
COLOR_BORDER = "#49494b"
COLOR_ACCENT = "#e6e6e6"
COLOR_ACCENT_HOVER = "#ffffff"
COLOR_TEXT_PRIMARY = "#f5f5f4"
COLOR_TEXT_SECONDARY = "#b6b6b9"
COLOR_SUCCESS = "#3fb950"
COLOR_WARNING = "#d29922"
COLOR_ERROR = "#f85149"
