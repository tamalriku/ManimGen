"""Test Manim clip rendering and caching."""

import os
import time
import pytest
from core.config import DEFAULT_CODE
from core.render_manim import render_manim_clip
from core.cache import get_clips_dir


def test_render_default_scene_and_cache_hit(tmp_path):
    project_id = f"test_proj_{int(time.time())}"
    settings = {
        "aspect_ratio": "16:9",
        "resolution": "720p",
        "fps": 30,
        "bg_mode": "Solid Color",
        "solid_color": "#000000",
    }

    # 1. First render: should execute and produce an output file
    clip_path, log_output, is_cached = render_manim_clip(
        code=DEFAULT_CODE,
        scene_name="ManimRenderStudio",
        settings=settings,
        project_id=project_id,
    )

    assert is_cached is False, "First render should not be marked as cached."
    assert os.path.exists(clip_path), f"Rendered clip does not exist at {clip_path}"
    assert os.path.getsize(clip_path) > 0, "Rendered clip file is empty."
    assert clip_path.endswith(".mp4"), f"Expected .mp4 clip, got: {clip_path}"

    # 2. Second render with exact same parameters: must hit cache
    start_time = time.time()
    clip_path_2, log_output_2, is_cached_2 = render_manim_clip(
        code=DEFAULT_CODE,
        scene_name="ManimRenderStudio",
        settings=settings,
        project_id=project_id,
    )
    elapsed = time.time() - start_time

    assert is_cached_2 is True, "Second render must hit cache."
    assert clip_path_2 == clip_path, "Cached clip path must match original render path."
    assert elapsed < 1.0, f"Cache hit took {elapsed:.2f}s, expected < 1s."
    assert "cache" in log_output_2.lower()
