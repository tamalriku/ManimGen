"""HyperFrames HTML-to-video clip renderer."""

import hashlib
import json
import os
import re
import shutil
import subprocess
from typing import Any, Callable

from core.cache import get_clips_dir
from core.config import DEFAULT_PROJECTS_DIR, RESOLUTION_MAP


class HyperFramesError(Exception):
    """Raised when HyperFrames verification, linting, or rendering fails."""
    pass


def check_hyperframes_prerequisites() -> tuple[bool, str]:
    """
    Verify Node.js (v22+) and FFmpeg are installed and accessible on PATH.
    Returns: (is_ok: bool, message: str)
    """
    # 1. Check Node
    node_bin = shutil.which("node")
    if not node_bin:
        return False, (
            "Node.js is not installed or not on system PATH.\n"
            "HyperFrames requires Node.js 22+.\n"
            "Download and install Node.js from https://nodejs.org/"
        )

    try:
        res = subprocess.run([node_bin, "-v"], capture_output=True, text=True, check=True)
        version_str = res.stdout.strip()  # e.g. "v24.14.1"
        match = re.search(r"v(\d+)", version_str)
        if match:
            major = int(match.group(1))
            if major < 22:
                return False, f"Found Node.js {version_str}, but HyperFrames requires Node.js 22 or higher."
    except Exception as e:
        return False, f"Failed to check Node.js version: {e}"

    # 2. Check FFmpeg
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        return False, (
            "FFmpeg is not installed or not on system PATH.\n"
            "Please ensure FFmpeg is available on your system."
        )

    return True, "Node.js and FFmpeg prerequisites met."


def compute_hf_cache_key(html: str, settings: dict[str, Any]) -> str:
    """Compute deterministic SHA256 hash for (html, settings)."""
    norm_settings = json.dumps(settings, sort_keys=True)
    hasher = hashlib.sha256()
    hasher.update(html.encode("utf-8"))
    hasher.update(norm_settings.encode("utf-8"))
    return hasher.hexdigest()[:16]


def run_hyperframes_lint(working_dir: str) -> tuple[bool, str]:
    """
    Run `npx hyperframes lint --json` in the working directory.
    Returns: (is_valid: bool, log_output: str)
    """
    try:
        # On Windows, run through shell or cmd to invoke npx.cmd
        cmd = ["npx", "hyperframes", "lint", "--json"]
        res = subprocess.run(
            cmd,
            cwd=working_dir,
            capture_output=True,
            text=True,
            shell=True,
        )
        combined = (res.stdout + "\n" + res.stderr).strip()

        # Try to parse json output if available
        try:
            data = json.loads(res.stdout)
            if isinstance(data, dict):
                errors = data.get("errors", [])
                if errors:
                    err_lines = [f"Lint Error: {e.get('message', str(e))}" for e in errors]
                    return False, "\n".join(err_lines)
        except Exception:
            pass

        if res.returncode != 0:
            return False, combined if combined else f"Lint failed with exit code {res.returncode}"

        return True, combined
    except Exception as e:
        return False, f"Failed to run hyperframes lint: {e}"


def render_hyperframes_clip(
    html: str,
    settings: dict[str, Any],
    project_id: str | None = None,
    progress_callback: Callable[[float, str], None] | None = None,
    skip_lint: bool = False,
) -> tuple[str, str, bool]:
    """
    Render a self-contained HyperFrames HTML document to a video clip.

    Args:
        html: Complete HTML string complying with HyperFrames contract.
        settings: Dict with aspect_ratio, resolution, fps, bg_mode.
        project_id: Target project id.
        progress_callback: Progress reporting callback.
        skip_lint: If True, skips the preliminary lint step.

    Returns:
        tuple: (clip_path: str, log_output: str, is_cached: bool)
    """
    # 1. Prerequisites check
    ok, msg = check_hyperframes_prerequisites()
    if not ok:
        raise HyperFramesError(msg)

    aspect_ratio = settings.get("aspect_ratio", "16:9")
    resolution = settings.get("resolution", "720p")
    fps = settings.get("fps", 30)
    bg_mode = settings.get("bg_mode", "Solid Color")

    # Match fps to HyperFrames supported values: 24, 25, 30, 60
    valid_fps = 30
    if fps in [24, 25, 30, 60]:
        valid_fps = fps
    elif int(fps) in [24, 25, 30, 60]:
        valid_fps = int(fps)

    # Output format: WebM/MOV for transparency, MP4 otherwise
    is_transparent = bg_mode in ["Transparent", "Gradient"]
    format_type = "mov" if is_transparent else "mp4"
    final_ext = f".{format_type}"

    # 2. Check Cache
    cache_key = compute_hf_cache_key(html, settings)
    clips_dir = get_clips_dir(project_id)
    cached_file = os.path.join(clips_dir, f"hf_{cache_key}{final_ext}")

    if os.path.exists(cached_file) and os.path.getsize(cached_file) > 0:
        if progress_callback:
            progress_callback(1.0, "Cache hit! Loaded existing HyperFrames clip.")
        return cached_file, "Loaded from cache (render skipped).", True

    if progress_callback:
        progress_callback(0.1, "Setting up HyperFrames workspace...")

    # 3. Setup Isolated Working Directory
    pid = project_id if project_id else "default"
    work_dir = os.path.join(DEFAULT_PROJECTS_DIR, pid, "hf_working", cache_key)
    os.makedirs(work_dir, exist_ok=True)
    html_file = os.path.join(work_dir, "index.html")

    with open(html_file, "w", encoding="utf-8") as f:
        f.write(html)

    # 4. Lint check
    if not skip_lint:
        if progress_callback:
            progress_callback(0.2, "Linting HyperFrames HTML...")
        lint_ok, lint_log = run_hyperframes_lint(work_dir)
        if not lint_ok:
            raise HyperFramesError(f"HyperFrames Lint Error:\n{lint_log}")

    # 5. Render execution
    if progress_callback:
        progress_callback(0.4, "Rendering HTML to video via HyperFrames CLI...")

    raw_output_name = f"render_raw{final_ext}"
    raw_output_path = os.path.join(work_dir, raw_output_name)

    render_cmd = [
        "npx", "hyperframes", "render",
        "--output", raw_output_path,
        "--fps", str(valid_fps),
        "--format", format_type,
        "--quality", "looks",
    ]

    try:
        proc = subprocess.run(
            render_cmd,
            cwd=work_dir,
            capture_output=True,
            text=True,
            shell=True,
        )
        log_output = (proc.stdout + "\n" + proc.stderr).strip()

        if proc.returncode != 0:
            raise HyperFramesError(f"HyperFrames render failed (exit code {proc.returncode}):\n{log_output}")

        if not os.path.exists(raw_output_path) or os.path.getsize(raw_output_path) == 0:
            raise HyperFramesError(f"HyperFrames did not produce expected output at {raw_output_path}.\nLog:\n{log_output}")

        # 6. Store in cache
        shutil.copy2(raw_output_path, cached_file)

        if progress_callback:
            progress_callback(1.0, "HyperFrames render complete!")

        return cached_file, log_output, False

    except Exception as e:
        if isinstance(e, HyperFramesError):
            raise
        raise HyperFramesError(f"Failed to execute HyperFrames CLI: {e}")
