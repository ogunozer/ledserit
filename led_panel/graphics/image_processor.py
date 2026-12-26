"""Image & GIF import/scaling/transparency handling and PNG/GIF export utilities."""

from __future__ import annotations

from pathlib import Path
from typing import List, Tuple

from PIL import Image, ImageSequence

from .text_renderer import hex_to_rgb


def composite_rgba(img: Image.Image, bg_hex: str = "#000000") -> Image.Image:
    """Flatten transparent PNG/GIF frames onto a solid RGB background."""
    bg = hex_to_rgb(bg_hex, (0, 0, 0))
    rgba = img.convert("RGBA")
    backdrop = Image.new("RGBA", rgba.size, bg + (255,))
    return Image.alpha_composite(backdrop, rgba).convert("RGB")


def scale_frame(
    img: Image.Image,
    target_w: int,
    target_h: int,
    mode: str = "fit",
    resample_mode: str = "nearest",
    bg_hex: str = "#000000",
) -> Image.Image:
    """Scale any PIL image to exact (target_w, target_h) RGB.

    mode: "fit" (letterbox), "crop" (fill + center crop), "stretch"
    resample_mode: "nearest" (crisp pixel art) | "lanczos" (smooth photos)
    """
    rgb = composite_rgba(img, bg_hex)
    if rgb.size == (target_w, target_h):
        return rgb

    resampler = (
        Image.Resampling.NEAREST
        if resample_mode == "nearest"
        else Image.Resampling.LANCZOS
    )
    bg = hex_to_rgb(bg_hex, (0, 0, 0))

    if mode == "stretch":
        return rgb.resize((target_w, target_h), resampler)

    src_aspect = rgb.width / max(1, rgb.height)
    dst_aspect = target_w / max(1, target_h)

    if mode == "crop":
        if src_aspect > dst_aspect:
            nh = target_h
            nw = max(target_w, int(round(nh * src_aspect)))
        else:
            nw = target_w
            nh = max(target_h, int(round(nw / max(0.001, src_aspect))))
        resized = rgb.resize((nw, nh), resampler)
        left = (nw - target_w) // 2
        top = (nh - target_h) // 2
        return resized.crop((left, top, left + target_w, top + target_h))

    # Default: fit with background padding
    if src_aspect > dst_aspect:
        nw = target_w
        nh = max(1, int(round(nw / max(0.001, src_aspect))))
    else:
        nh = target_h
        nw = max(1, int(round(nh * src_aspect)))
    resized = rgb.resize((nw, nh), resampler)
    canvas = Image.new("RGB", (target_w, target_h), bg)
    canvas.paste(resized, ((target_w - nw) // 2, (target_h - nh) // 2))
    return canvas


def load_media_frames(
    path: str | Path,
    target_w: int = 64,
    target_h: int = 16,
    scale_mode: str = "fit",
    resample_mode: str = "nearest",
    bg_hex: str = "#000000",
    max_frames: int = 80,
) -> Tuple[List[Image.Image], List[int]]:
    """Load PNG/JPG/BMP/WEBP/GIF as a list of scaled RGB frames + per-frame durations (ms)."""
    img = Image.open(path)
    frames: List[Image.Image] = []
    durations: List[int] = []

    is_animated = bool(getattr(img, "is_animated", False)) and getattr(img, "n_frames", 1) > 1
    if is_animated:
        for idx, frame in enumerate(ImageSequence.Iterator(img)):
            if idx >= max_frames:
                break
            dur = int(frame.info.get("duration", img.info.get("duration", 100)) or 100)
            durations.append(max(30, dur))
            frames.append(
                scale_frame(frame.copy(), target_w, target_h, scale_mode, resample_mode, bg_hex)
            )
    else:
        frames.append(scale_frame(img, target_w, target_h, scale_mode, resample_mode, bg_hex))
        durations.append(100)

    return frames, durations


def export_png(frame: Image.Image, path: str | Path, upscale: int = 1) -> None:
    """Save a PIL frame as PNG (optional integer upscale for crisp preview export)."""
    rgb = frame.convert("RGB")
    if upscale > 1:
        rgb = rgb.resize((rgb.width * upscale, rgb.height * upscale), Image.Resampling.NEAREST)
    rgb.save(path, format="PNG")


def export_gif(
    frames: List[Image.Image],
    path: str | Path,
    durations_ms: List[int] | int = 100,
    upscale: int = 1,
) -> None:
    """Export one or more PIL frames as a looping animated GIF."""
    if not frames:
        raise ValueError("Disa aktarilacak kare yok.")
    prepared: List[Image.Image] = []
    for f in frames:
        rgb = f.convert("RGB")
        if upscale > 1:
            rgb = rgb.resize((rgb.width * upscale, rgb.height * upscale), Image.Resampling.NEAREST)
        prepared.append(rgb.convert("P", palette=Image.Palette.ADAPTIVE, colors=256))

    if isinstance(durations_ms, int):
        dur_arg = max(20, durations_ms)
    else:
        dur_arg = [max(20, int(d)) for d in durations_ms]
        if len(dur_arg) == 1:
            dur_arg = dur_arg[0]

    if len(prepared) == 1:
        prepared[0].save(path, format="GIF")
    else:
        prepared[0].save(
            path,
            format="GIF",
            save_all=True,
            append_images=prepared[1:],
            duration=dur_arg,
            loop=0,
            disposal=2,
            optimize=False,
        )
