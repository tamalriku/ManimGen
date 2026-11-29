"""Media and video utilities (gradients, color conversion, video duration)."""

import json
import shutil
import subprocess
import numpy as np
from PIL import Image


def hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    """Convert hex color string to RGB tuple."""
    hex_color = hex_color.lstrip("#")
    if len(hex_color) == 3:
        hex_color = "".join(c + c for c in hex_color)
    return tuple(int(hex_color[i:i + 2], 16) for i in (0, 2, 4))


def create_gradient_image(
    width: int, height: int, start_color: str, end_color: str, direction: str
) -> Image.Image:
    """Generate a gradient image using numpy and PIL."""
    start_rgb = np.array(hex_to_rgb(start_color), dtype=np.float64)
    end_rgb = np.array(hex_to_rgb(end_color), dtype=np.float64)

    if direction == "Vertical":
        t = np.linspace(0, 1, height).reshape(height, 1, 1)
        gradient = (1 - t) * start_rgb + t * end_rgb
        gradient = np.broadcast_to(gradient, (height, width, 3))
    elif direction == "Horizontal":
        t = np.linspace(0, 1, width).reshape(1, width, 1)
        gradient = (1 - t) * start_rgb + t * end_rgb
        gradient = np.broadcast_to(gradient, (height, width, 3))
    else:  # Diagonal
        tx = np.linspace(0, 1, width)
        ty = np.linspace(0, 1, height)
        xx, yy = np.meshgrid(tx, ty)
        t = ((xx + yy) / 2.0)[:, :, np.newaxis]
        gradient = (1 - t) * start_rgb + t * end_rgb

    return Image.fromarray(np.clip(gradient, 0, 255).astype(np.uint8))


def get_video_duration(video_path: str) -> float:
    """Get the duration of a video using ffprobe, with fallback to ffmpeg."""
    ffprobe_bin = shutil.which("ffprobe")
    if ffprobe_bin:
        cmd = [
            ffprobe_bin,
            "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            video_path,
        ]
        try:
            result = subprocess.run(cmd, capture_output=True, text=True)
            if result.returncode == 0:
                val = result.stdout.strip()
                if val:
                    return float(val)
        except Exception:
            pass

    # Fallback using ffmpeg if ffprobe is not present or failed
    ffmpeg_bin = shutil.which("ffmpeg")
    if ffmpeg_bin:
        cmd = [ffmpeg_bin, "-i", video_path]
        try:
            result = subprocess.run(cmd, capture_output=True, text=True)
            # Duration: 00:00:05.50, start: 0.000000
            import re
            m = re.search(r"Duration:\s*(\d+):(\d+):(\d+\.?\d*)", result.stderr)
            if m:
                hours, minutes, seconds = m.groups()
                return int(hours) * 3600 + int(minutes) * 60 + float(seconds)
        except Exception:
            pass

    return 0.0
