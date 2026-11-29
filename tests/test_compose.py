"""Test FFmpeg project compositor with multiple Manim clips."""

import os
import time
import pytest
from core.compose import compose_project
from core.config import DEFAULT_PROJECTS_DIR
from core.media_utils import get_video_duration
from core.project import Clip, Project, RenderSettings
from core.render_manim import render_manim_clip

SCENE_1_CODE = """from manim import *

class SceneOne(Scene):
    def construct(self):
        c = Circle(color=RED)
        self.play(Create(c), run_time=1)
        self.wait(0.5)
"""

SCENE_2_CODE = """from manim import *

class SceneTwo(Scene):
    def construct(self):
        s = Square(color=BLUE)
        self.play(Create(s), run_time=1)
        self.wait(0.5)
"""


def test_compose_two_manim_clips(tmp_path):
    project_id = f"test_compose_{int(time.time())}"
    settings = {
        "aspect_ratio": "16:9",
        "resolution": "720p",
        "fps": 30,
        "bg_mode": "Solid Color",
        "solid_color": "#000000",
    }

    # Render clip 1
    clip1_path, _, _ = render_manim_clip(
        code=SCENE_1_CODE,
        scene_name="SceneOne",
        settings=settings,
        project_id=project_id,
    )
    dur1 = get_video_duration(clip1_path)
    assert dur1 > 0, "Clip 1 duration must be greater than 0"

    # Render clip 2
    clip2_path, _, _ = render_manim_clip(
        code=SCENE_2_CODE,
        scene_name="SceneTwo",
        settings=settings,
        project_id=project_id,
    )
    dur2 = get_video_duration(clip2_path)
    assert dur2 > 0, "Clip 2 duration must be greater than 0"

    # Create multi-clip project (clip 2 sequenced immediately after clip 1)
    proj = Project(
        id=project_id,
        name="Two Clips Composition",
        settings=RenderSettings(**settings),
        clips=[
            Clip(id="c1", type="manim", track=0, start=0.0, duration=dur1, source=clip1_path),
            Clip(id="c2", type="manim", track=0, start=dur1, duration=dur2, source=clip2_path),
        ],
    )
    proj.save()

    # Compose project
    composed_output = compose_project(proj)
    assert os.path.exists(composed_output), f"Composed output not found at: {composed_output}"
    assert os.path.getsize(composed_output) > 0, "Composed output file is empty."

    total_dur = get_video_duration(composed_output)
    expected_dur = dur1 + dur2
    # Check that composed duration is approximately dur1 + dur2 (within 0.5s tolerance)
    assert abs(total_dur - expected_dur) < 0.5, (
        f"Composed duration {total_dur:.2f}s did not match expected {expected_dur:.2f}s"
    )
