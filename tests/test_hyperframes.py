"""Tests for HyperFrames rendering, lint failure repair, and mixed Manim+HyperFrames composition."""

import json
import os
import time
from unittest.mock import MagicMock, patch
import pytest

from core.compose import compose_project
from core.generate import generate_video_project
from core.media_utils import get_video_duration
from core.project import Clip, Project, RenderSettings
from core.render_hyperframes import (
    HyperFramesError,
    check_hyperframes_prerequisites,
    compute_hf_cache_key,
    render_hyperframes_clip,
)
from core.render_manim import render_manim_clip

MINIMAL_VALID_HF_HTML = """<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8">
  <script src="https://cdnjs.cloudflare.com/ajax/libs/gsap/3.12.5/gsap.min.js"></script>
  <style>
    body { margin: 0; background: #000; font-family: sans-serif; }
    #root { width: 1280px; height: 720px; display: flex; align-items: center; justify-content: center; }
    h1 { color: #38bdf8; font-size: 48px; }
  </style>
</head>
<body>
  <div id="root" data-composition-id="main" data-start="0" data-duration="2" data-width="1280" data-height="720">
    <div id="title" class="clip" data-start="0" data-duration="2">
      <h1>HyperFrames Intro</h1>
    </div>
  </div>
  <script>
    const tl = gsap.timeline({ paused: true });
    tl.fromTo("#title", { opacity: 0 }, { opacity: 1, duration: 1 }, 0);
    window.__timelines = window.__timelines || {};
    window.__timelines["main"] = tl;
  </script>
</body>
</html>
"""

MANIM_SCENE_CODE = """from manim import *

class ManimSquareScene(Scene):
    def construct(self):
        s = Square(color=GREEN)
        self.play(Create(s), run_time=1)
        self.wait(1)
"""


def test_prerequisites_check():
    is_ok, msg = check_hyperframes_prerequisites()
    assert is_ok is True, f"Prerequisites check failed: {msg}"


def test_hf_render_and_cache(tmp_path):
    settings = {
        "aspect_ratio": "16:9",
        "resolution": "720p",
        "fps": 30,
        "bg_mode": "Solid Color",
    }
    project_id = f"hf_test_{int(time.time())}"

    # Mocking subprocess for npx hyperframes CLI in CI/offline testing
    with patch("subprocess.run") as mock_run:
        # Mock lint and render
        mock_run.return_value = MagicMock(returncode=0, stdout='{"ok": true}', stderr="")

        # Create simulated output file in work_dir
        def side_effect(cmd, **kwargs):
            cwd = kwargs.get("cwd", "")
            if "render" in cmd:
                out_path = os.path.join(cwd, "render_raw.mp4")
                with open(out_path, "wb") as f:
                    f.write(b"\x00" * 1024)
            return MagicMock(returncode=0, stdout='{"ok": true}', stderr="")

        mock_run.side_effect = side_effect

        clip_path, log_out, is_cached = render_hyperframes_clip(
            html=MINIMAL_VALID_HF_HTML,
            settings=settings,
            project_id=project_id,
        )

        assert is_cached is False
        assert os.path.exists(clip_path)

        # 2. Second run: cache hit
        clip_path_2, log_out_2, is_cached_2 = render_hyperframes_clip(
            html=MINIMAL_VALID_HF_HTML,
            settings=settings,
            project_id=project_id,
        )
        assert is_cached_2 is True
        assert clip_path_2 == clip_path


def test_hf_lint_failure_triggers_repair():
    mock_client = MagicMock()

    plan_json = {
        "scenes": [
            {
                "id": "scene_hf",
                "title": "HyperFrames Scene",
                "narration": "Motion graphics",
                "type": "hyperframes",
            }
        ]
    }
    plan_resp = MagicMock()
    plan_resp.choices = [MagicMock(message=MagicMock(content=json.dumps(plan_json)))]

    # First attempt has invalid HTML that fails lint
    bad_html = "```html\n<div>Missing root composition</div>\n```"
    bad_resp = MagicMock()
    bad_resp.choices = [MagicMock(message=MagicMock(content=bad_html))]

    # Repaired attempt
    good_html = f"```html\n{MINIMAL_VALID_HF_HTML}\n```"
    repaired_resp = MagicMock()
    repaired_resp.choices = [MagicMock(message=MagicMock(content=good_html))]

    mock_client.chat.completions.create.side_effect = [
        plan_resp,      # plan
        bad_resp,       # write_hf_scene
        repaired_resp,  # repair
    ]

    with patch("core.generate.render_hyperframes_clip") as mock_render:
        # First call fails, second call succeeds
        mock_render.side_effect = [
            HyperFramesError("HyperFrames Lint Error: missing data-composition-id"),
            ("path/to/repaired_clip.mp4", "ok", False),
        ]
        with patch("core.generate.get_video_duration", return_value=3.0):
            proj, codes = generate_video_project(
                topic="Test Repair",
                num_scenes=1,
                project_id="test_hf_repair",
                client=mock_client,
                max_repair_retries=3,
            )

            assert len(proj.clips) == 1
            assert proj.clips[0].type == "hyperframes"
            assert mock_client.chat.completions.create.call_count == 3


def test_mixed_composition_manim_and_hyperframes(tmp_path):
    project_id = f"mixed_test_{int(time.time())}"
    settings = {
        "aspect_ratio": "16:9",
        "resolution": "720p",
        "fps": 30,
        "bg_mode": "Solid Color",
        "solid_color": "#000000",
    }

    # 1. Render actual Manim Scene
    manim_clip, _, _ = render_manim_clip(
        code=MANIM_SCENE_CODE,
        scene_name="ManimSquareScene",
        settings=settings,
        project_id=project_id,
    )
    dur_manim = get_video_duration(manim_clip)
    assert dur_manim > 0

    # 2. Mock HyperFrames clip output file (with real video container)
    # Using ffmpeg to generate a 2-second valid MP4 clip for HyperFrames
    import subprocess
    hf_clip = os.path.join(tmp_path, "hf_clip.mp4")
    subprocess.run([
        "ffmpeg", "-y",
        "-f", "lavfi", "-i", "color=c=blue:s=1280x720:r=30:d=2.0",
        "-c:v", "libx264", "-pix_fmt", "yuv420p",
        hf_clip
    ], check=True, capture_output=True)

    dur_hf = get_video_duration(hf_clip)
    assert dur_hf > 0

    # 3. Create Project with 1 HyperFrames clip (intro) followed by 1 Manim clip
    proj = Project(
        id=project_id,
        name="Mixed Project",
        settings=RenderSettings(**settings),
        clips=[
            Clip(id="clip_1_hf", type="hyperframes", track=0, start=0.0, duration=dur_hf, source=hf_clip),
            Clip(id="clip_2_manim", type="manim", track=0, start=dur_hf, duration=dur_manim, source=manim_clip),
        ],
    )
    proj.save()

    # 4. Compose project into final video
    composed_path = compose_project(proj)
    assert os.path.exists(composed_path)
    assert os.path.getsize(composed_path) > 0

    total_dur = get_video_duration(composed_path)
    expected_dur = dur_hf + dur_manim
    assert abs(total_dur - expected_dur) < 0.5
