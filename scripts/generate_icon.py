"""Generate a crisp multi-size Windows .ico icon for LED Panel Controller."""

from __future__ import annotations

from pathlib import Path
from PIL import Image, ImageDraw


def generate_icon(out_path: Path) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    size = 256
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Graphite panel with an amber LED pulse.
    draw.rounded_rectangle((4, 4, 251, 251), radius=47, fill="#202123", outline="#626367", width=6)
    heights = (2, 4, 6, 3, 5, 2)
    for x, height in enumerate(heights):
        for y in range(6):
            left, top = 30 + 34 * x, 30 + 34 * y
            color = "#414244" if y >= height else ("#FFE099" if y == height - 1 else "#FFAE36")
            draw.rounded_rectangle((left, 230 - top, left + 25, 255 - top), radius=6, fill=color)

    img.save(out_path, format="ICO", sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    print(f"Icon saved: {out_path}")


if __name__ == "__main__":
    root = Path(__file__).resolve().parent.parent
    generate_icon(root / "assets" / "app.ico")
