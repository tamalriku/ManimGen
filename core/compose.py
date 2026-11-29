"""FFmpeg compositor for multi-track video and audio project composition."""

import os
import shutil
import subprocess
from typing import Any, Callable

from core.config import RESOLUTION_MAP
from core.media_utils import get_video_duration
from core.project import Clip, Project


class ComposeError(Exception):
    """Raised when project composition fails."""
    pass


def resolve_clip_source(source: str, project_dir: str) -> str:
    """Resolve clip source path (absolute or relative to project_dir)."""
    if os.path.isabs(source) and os.path.exists(source):
        return source
    rel_path = os.path.join(project_dir, source)
    if os.path.exists(rel_path):
        return rel_path
    rel_clips = os.path.join(project_dir, "clips", source)
    if os.path.exists(rel_clips):
        return rel_clips
    rel_audio = os.path.join(project_dir, "audio", source)
    if os.path.exists(rel_audio):
        return rel_audio
    return source


def compose_project(
    project: Project,
    output_path: str | None = None,
    progress_callback: Callable[[float, str], None] | None = None,
) -> str:
    """
    Compose project clips (video, vo, sfx) into a single final MP4 video using FFmpeg.

    - Places video clips on their respective tracks starting at their start timestamps.
    - Mixes voiceover and SFX audio tracks, applying ducking if both are present.
    - Exports a high-quality H.264 MP4 with AAC audio.
    """
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        raise ComposeError("FFmpeg executable not found on system PATH.")

    project_dir = project.get_project_dir()
    if output_path is None:
        output_path = os.path.join(project_dir, "composed_output.mp4")

    # Separate video clips and audio clips
    video_clips: list[Clip] = []
    audio_clips: list[Clip] = []

    for clip in project.clips:
        resolved = resolve_clip_source(clip.source, project_dir)
        if not os.path.exists(resolved):
            raise ComposeError(f"Clip file not found: {clip.source} (resolved: {resolved})")
        clip.source = resolved

        if clip.type in ["manim", "hyperframes"]:
            video_clips.append(clip)
        elif clip.type in ["vo", "sfx"]:
            audio_clips.append(clip)

    if not video_clips and not audio_clips:
        raise ComposeError("Project contains no valid clips to compose.")

    aspect = project.settings.aspect_ratio
    res = project.settings.resolution
    fps = project.settings.fps
    width, height = RESOLUTION_MAP.get(aspect, {}).get(res, (1920, 1080))

    # Calculate overall total duration
    total_duration = 0.0
    for c in project.clips:
        dur = c.duration
        if dur <= 0:
            dur = get_video_duration(c.source)
        end_time = c.start + dur
        if end_time > total_duration:
            total_duration = end_time

    if total_duration <= 0.0:
        total_duration = 5.0  # Fallback duration if clips are zero-length

    if progress_callback:
        progress_callback(0.1, "Analyzing tracks and building FFmpeg filter graph...")

    # Build FFmpeg command inputs
    input_args: list[str] = []
    input_index = 0

    # Base background input [0:v]: a black canvas running for total_duration
    # We use color filter to generate base canvas
    filter_complex_lines: list[str] = [
        f"color=c=black:s={width}x{height}:r={fps}:d={total_duration}[canvas]"
    ]
    last_v = "[canvas]"

    # Sort video clips: primary order by track ascending, then start ascending
    video_clips.sort(key=lambda x: (x.track, x.start))

    # Add video clip inputs
    for idx, vclip in enumerate(video_clips):
        input_args.extend(["-i", vclip.source])
        current_input_idx = idx
        # Scale to canvas size keeping aspect ratio or fitting, and set pts offset
        pts_offset = int(vclip.start * 1000)
        # Use tpad / setpts for start offset, overlay on canvas
        # setpts=PTS-STARTPTS+start/TB
        scale_label = f"[v_scaled_{idx}]"
        filter_complex_lines.append(
            f"[{current_input_idx}:v]scale={width}:{height}:force_original_aspect_ratio=decrease,"
            f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1,setpts=PTS-STARTPTS+{vclip.start}/TB{scale_label}"
        )
        new_v = f"[v_comp_{idx}]"
        filter_complex_lines.append(
            f"{last_v}{scale_label}overlay=eof_action=pass:enable='gte(t,{vclip.start})'{new_v}"
        )
        last_v = new_v

    input_index = len(video_clips)

    # Process audio tracks
    vo_clips = [c for c in audio_clips if c.type == "vo"]
    sfx_clips = [c for c in audio_clips if c.type == "sfx"]
    has_audio = bool(audio_clips)

    audio_labels: list[str] = []

    # VO inputs
    for idx, voclip in enumerate(vo_clips):
        input_args.extend(["-i", voclip.source])
        in_idx = input_index
        input_index += 1
        label = f"[vo_{idx}]"
        filter_complex_lines.append(
            f"[{in_idx}:a]adelay={int(voclip.start * 1000)}|{int(voclip.start * 1000)}{label}"
        )
        audio_labels.append(label)

    # SFX inputs
    for idx, sfxclip in enumerate(sfx_clips):
        input_args.extend(["-i", sfxclip.source])
        in_idx = input_index
        input_index += 1
        label = f"[sfx_{idx}]"
        # If VO is present, lower SFX volume (ducking)
        sfx_vol = 0.3 if vo_clips else 0.8
        filter_complex_lines.append(
            f"[{in_idx}:a]volume={sfx_vol},adelay={int(sfxclip.start * 1000)}|{int(sfxclip.start * 1000)}{label}"
        )
        audio_labels.append(label)

    final_audio_label = ""
    if audio_labels:
        if len(audio_labels) == 1:
            final_audio_label = audio_labels[0]
        else:
            final_audio_label = "[a_mixed]"
            filter_complex_lines.append(
                f"{''.join(audio_labels)}amix=inputs={len(audio_labels)}:duration=longest:dropout_transition=2{final_audio_label}"
            )

    filter_complex_str = ";".join(filter_complex_lines)

    cmd = [ffmpeg_bin, "-y"]
    cmd.extend(input_args)
    cmd.extend(["-filter_complex", filter_complex_str])
    cmd.extend(["-map", last_v])

    if final_audio_label:
        cmd.extend(["-map", final_audio_label])
        cmd.extend(["-c:a", "aac", "-b:a", "192k"])

    cmd.extend([
        "-c:v", "libx264",
        "-pix_fmt", "yuv420p",
        "-r", str(fps),
        "-t", str(total_duration),
        output_path,
    ])

    if progress_callback:
        progress_callback(0.5, "Composing timeline with FFmpeg...")

    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise ComposeError(f"FFmpeg composition failed:\n{result.stderr}")

    if not os.path.exists(output_path) or os.path.getsize(output_path) == 0:
        raise ComposeError(f"Composition produced an empty or missing output at {output_path}")

    if progress_callback:
        progress_callback(1.0, "Composition complete!")

    return output_path
