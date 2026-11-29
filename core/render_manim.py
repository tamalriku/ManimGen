"""Manim clip renderer decoupled from Gradio UI."""

import os
import re
import shutil
import subprocess
import sys
import tempfile
from typing import Any, Callable

from core.cache import compute_cache_key, find_cached_clip, get_cached_clip_path
from core.config import RESOLUTION_MAP
from core.latex_fallback import get_latex_polyfill_header
from core.media_utils import create_gradient_image, get_video_duration
from core.security import check_denylist


class RenderError(Exception):
    """Raised when scene validation or Manim execution fails."""
    pass


def render_manim_clip(
    code: str,
    scene_name: str,
    settings: dict[str, Any],
    project_id: str | None = None,
    progress_callback: Callable[[float, str], None] | None = None,
) -> tuple[str, str, bool]:
    """
    Render a Manim scene to a video clip file.

    Args:
        code: Python source code containing the scene.
        scene_name: Name of the Scene class to render.
        settings: Dictionary with aspect_ratio, resolution, fps, bg_mode,
                  solid_color, grad_start, grad_end, grad_dir.
        project_id: Target project ID (defaults to 'default').
        progress_callback: Optional callback func(progress_ratio: float, description: str).

    Returns:
        tuple of (clip_path: str, log_output: str, is_cached: bool)
    """
    # 1. Validation
    if not scene_name:
        raise RenderError("No Scene class specified. Please select or provide a Scene class.")

    denied = check_denylist(code)
    if denied:
        raise RenderError(
            f"Security Warning: Detected potentially dangerous pattern(s): {', '.join(denied)}. Rendering blocked."
        )

    aspect_ratio = settings.get("aspect_ratio", "16:9")
    resolution = settings.get("resolution", "1080p")
    fps = settings.get("fps", 30)
    bg_mode = settings.get("bg_mode", "Solid Color")
    solid_color = settings.get("solid_color", "#000000")
    grad_start = settings.get("grad_start", "#1a1a2e")
    grad_end = settings.get("grad_end", "#16213e")
    grad_dir = settings.get("grad_dir", "Vertical")

    if aspect_ratio not in RESOLUTION_MAP or resolution not in RESOLUTION_MAP[aspect_ratio]:
        raise RenderError(f"Unsupported aspect ratio or resolution: {aspect_ratio} {resolution}")

    width, height = RESOLUTION_MAP[aspect_ratio][resolution]
    final_ext = ".mov" if bg_mode == "Transparent" else ".mp4"

    # 2. Check Cache
    cached_path = find_cached_clip(code, scene_name, settings, final_ext, project_id)
    if cached_path:
        if progress_callback:
            progress_callback(1.0, "Cache hit! Loaded existing clip.")
        return cached_path, "Loaded from cache (render skipped).", True

    if progress_callback:
        progress_callback(0.05, "Preparing scene...")

    # 3. Setup Temporary Directory
    temp_dir = tempfile.mkdtemp(prefix="manim_render_")
    try:
        code_path = os.path.join(temp_dir, "scene.py")

        # Inject polyfill if needed & background config
        header = get_latex_polyfill_header()
        if bg_mode == "Solid Color":
            header += f'from manim import config\nconfig.background_color = "{solid_color}"\n'

        processed_code = header + code
        with open(code_path, "w", encoding="utf-8") as f:
            f.write(processed_code)

        output_filename = "output.mov" if bg_mode == "Transparent" else "output.mp4"
        if bg_mode == "Gradient":
            output_filename = "transparent.mov"

        # Use sys.executable -m manim so it works reliably in any virtualenv on Windows
        manim_cmd = [
            sys.executable, "-m", "manim", "render",
            "-r", f"{width},{height}",
            "--fps", str(fps),
            "-o", output_filename,
            code_path,
            scene_name,
        ]

        if bg_mode in ["Transparent", "Gradient"]:
            manim_cmd.append("-t")

        if progress_callback:
            progress_callback(0.15, "Rendering scene with Manim...")

        # 4. Execute Manim process and stream stdout/stderr for progress
        # Using universal_newlines with line-buffered reading
        process = subprocess.Popen(
            manim_cmd,
            cwd=temp_dir,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
            encoding="utf-8",
            errors="replace",
        )

        log_lines: list[str] = []
        # Pattern matching Manim animation progress: Animation X: Y%|...| A/B
        anim_pattern = re.compile(r"Animation\s+(\d+):\s+(\d+)%")

        if process.stdout:
            for line in process.stdout:
                log_lines.append(line)
                match = anim_pattern.search(line)
                if match and progress_callback:
                    anim_num, pct = int(match.group(1)), int(match.group(2))
                    # Map animation percent into progress 0.15 - 0.85
                    ratio = 0.15 + (pct / 100.0) * 0.70
                    progress_callback(min(ratio, 0.85), f"Rendering Animation {anim_num}: {pct}%")

        process.wait()
        log_output = "".join(log_lines)

        if process.returncode != 0:
            if "tex_to_svg_file" in log_output or "latex" in log_output.lower() or "dvisvgm" in log_output.lower():
                log_output += (
                    "\n\n"
                    "===========================================================\n"
                    "💡 LATEX NOT INSTALLED NOTICE:\n"
                    "Your scene uses MathTex or Tex, which requires LaTeX (MiKTeX/TeX Live).\n"
                    "Options:\n"
                    "1. Install MiKTeX on Windows: run 'winget install MiKTeX.MiKTeX' in CMD.\n"
                    "2. Or replace MathTex(r'...') with standard Text('...') which works out-of-the-box!\n"
                    "===========================================================\n"
                )
            raise RenderError(f"Manim Error (exit code {process.returncode}):\n{log_output}")

        # Locate output file inside temp_dir
        generated_file = None
        for root, _, files in os.walk(temp_dir):
            if output_filename in files:
                generated_file = os.path.join(root, output_filename)
                break

        if not generated_file or not os.path.exists(generated_file):
            raise RenderError(f"Error: Output file '{output_filename}' not found.\nLog:\n{log_output}")

        # 5. Handle Gradient Compositing if needed
        final_file = generated_file
        if bg_mode == "Gradient":
            if progress_callback:
                progress_callback(0.85, "Compositing gradient background...")
            duration = get_video_duration(generated_file)
            grad_img_path = os.path.join(temp_dir, "gradient.png")
            grad_img = create_gradient_image(width, height, grad_start, grad_end, grad_dir)
            grad_img.save(grad_img_path)

            composited_file = os.path.join(temp_dir, "final_output.mp4")
            ffmpeg_cmd = [
                "ffmpeg", "-y",
                "-loop", "1", "-i", grad_img_path,
                "-i", generated_file,
                "-filter_complex", "[0:v][1:v]overlay=0:0:shortest=1",
                "-c:v", "libx264",
                "-pix_fmt", "yuv420p",
                "-t", str(duration),
                composited_file,
            ]

            ff_result = subprocess.run(ffmpeg_cmd, capture_output=True, text=True)
            if ff_result.returncode != 0:
                raise RenderError(f"FFmpeg Error:\n{ff_result.stderr}")
            final_file = composited_file

        # 6. Save to cache directory
        cache_key = compute_cache_key(code, scene_name, settings)
        dest_path = get_cached_clip_path(cache_key, final_ext, project_id)
        shutil.copy2(final_file, dest_path)

        if progress_callback:
            progress_callback(1.0, "Rendering complete!")

        return dest_path, log_output, False

    finally:
        try:
            shutil.rmtree(temp_dir, ignore_errors=True)
        except Exception:
            pass
