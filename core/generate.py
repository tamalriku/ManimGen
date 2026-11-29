"""Orchestration pipeline: topic -> plan -> write code -> denylist -> render -> repair -> project.json (Manim & HyperFrames)"""

import time
from typing import Any, Callable
from openai import OpenAI

from core.config import RESOLUTION_MAP
from core.llm import (
    LLMSettings,
    PlannedScene,
    VideoPlan,
    load_llm_settings,
    plan,
    repair,
    write_hf_scene,
    write_scene_code,
)
from core.media_utils import get_video_duration
from core.parser import extract_scenes
from core.project import Clip, Project, RenderSettings, SceneItem, load_project
from core.render_hyperframes import HyperFramesError, render_hyperframes_clip
from core.render_manim import RenderError, render_manim_clip
from core.security import check_denylist


class GenerationError(Exception):
    """Raised when the generation pipeline encounters an unrecoverable error."""
    pass


def generate_video_project(
    topic: str,
    num_scenes: int,
    project_id: str | None = None,
    settings: LLMSettings | None = None,
    render_settings: dict[str, Any] | None = None,
    client: OpenAI | None = None,
    log_callback: Callable[[str], None] | None = None,
    progress_callback: Callable[[float, str], None] | None = None,
    max_repair_retries: int = 3,
) -> tuple[Project, dict[str, str]]:
    """
    Orchestrate full video generation for Manim and HyperFrames scenes.
    """
    pid = project_id if project_id and project_id.strip() else f"gen_{int(time.time())}"
    llm_conf = settings or load_llm_settings()
    r_settings = render_settings or {
        "aspect_ratio": "16:9",
        "resolution": "720p",
        "fps": 30,
        "bg_mode": "Solid Color",
        "solid_color": "#000000",
    }

    aspect = r_settings.get("aspect_ratio", "16:9")
    res = r_settings.get("resolution", "720p")
    width, height = RESOLUTION_MAP.get(aspect, {}).get(res, (1280, 720))

    def _log(msg: str):
        if log_callback:
            log_callback(msg)

    def _prog(val: float, desc: str):
        if progress_callback:
            progress_callback(val, desc)

    _log(f"🚀 Starting generation pipeline for topic: '{topic}' ({num_scenes} scenes)")
    _prog(0.05, f"Planning {num_scenes} scenes with LLM...")

    # Step 1: Generate Plan
    try:
        video_plan = plan(topic=topic, num_scenes=num_scenes, settings=llm_conf, client=client)
    except Exception as e:
        _log(f"❌ Planning failed: {e}")
        raise GenerationError(f"Planning failed: {e}")

    _log(f"📋 Generated plan with {len(video_plan.scenes)} scene(s):")
    for idx, sc in enumerate(video_plan.scenes, 1):
        _log(f"   Scene {idx} [{sc.id}] ({sc.type}): {sc.title} — {sc.narration}")

    proj = load_project(pid)
    proj.name = f"Generated: {topic[:30]}"
    proj.settings = RenderSettings(**r_settings)
    proj.clips = []
    proj.scenes = []

    scene_codes: dict[str, str] = {}
    current_time = 0.0

    total_scenes = len(video_plan.scenes)
    for i, scene in enumerate(video_plan.scenes):
        base_progress = 0.1 + (i / total_scenes) * 0.85
        _prog(base_progress, f"Scene {i+1}/{total_scenes}: Generating {scene.type} for '{scene.title}'...")
        _log(f"\n🎬 Processing Scene {i+1}/{total_scenes}: '{scene.title}' ({scene.id}) [{scene.type.upper()}]")

        # Step 2: Code Generation & Rendering per type
        if scene.type == "hyperframes":
            # HyperFrames Scene
            try:
                code = write_hf_scene(scene, duration=4.0, width=width, height=height, settings=llm_conf, client=client)
            except Exception as e:
                _log(f"❌ HyperFrames code generation failed for scene '{scene.id}': {e}")
                raise GenerationError(f"Failed to generate HyperFrames code for {scene.id}: {e}")

            render_success = False
            clip_path = ""
            retries = 0

            while not render_success and retries <= max_repair_retries:
                _log(f"⚙️ Rendering HyperFrames HTML clip (attempt {retries+1})...")
                try:
                    clip_path, log_out, is_cached = render_hyperframes_clip(
                        html=code,
                        settings=r_settings,
                        project_id=pid,
                    )
                    render_success = True
                    _log(f"✅ HyperFrames scene rendered successfully: {clip_path}")
                except HyperFramesError as hfe:
                    error_msg = str(hfe)
                    _log(f"❌ HyperFrames render/lint failed on attempt {retries+1}:\n{error_msg[-600:]}")
                    if retries >= max_repair_retries:
                        raise GenerationError(f"Scene {scene.id} failed HyperFrames rendering after {max_repair_retries} attempts:\n{error_msg}")
                    retries += 1
                    _log(f"🔄 Requesting LLM HTML repair (attempt {retries}/{max_repair_retries})...")
                    code = repair(code, error_msg, settings=llm_conf, client=client)

            scene_name = scene.id
        else:
            # Manim Scene
            try:
                code = write_scene_code(scene, settings=llm_conf, client=client)
            except Exception as e:
                _log(f"❌ Code generation failed for scene '{scene.id}': {e}")
                raise GenerationError(f"Failed to generate code for {scene.id}: {e}")

            render_success = False
            clip_path = ""
            scene_name = ""
            retries = 0

            while not render_success and retries <= max_repair_retries:
                denied = check_denylist(code)
                if denied:
                    error_msg = f"Denylist check failed: prohibited patterns {', '.join(denied)}"
                    _log(f"⚠️ Attempt {retries+1}: {error_msg}")
                    if retries >= max_repair_retries:
                        raise GenerationError(f"Scene {scene.id} failed denylist check after {max_repair_retries} retries: {error_msg}")
                    retries += 1
                    _log(f"🔄 Requesting repair (attempt {retries}/{max_repair_retries})...")
                    code = repair(code, error_msg, settings=llm_conf, client=client)
                    continue

                detected_classes = extract_scenes(code)
                if not detected_classes:
                    error_msg = "No Scene class inheriting from Scene found in generated code."
                    _log(f"⚠️ Attempt {retries+1}: {error_msg}")
                    if retries >= max_repair_retries:
                        raise GenerationError(f"Scene {scene.id} contains no valid Scene class after {max_repair_retries} retries.")
                    retries += 1
                    _log(f"🔄 Requesting repair (attempt {retries}/{max_repair_retries})...")
                    code = repair(code, error_msg, settings=llm_conf, client=client)
                    continue

                scene_name = detected_classes[0]

                _log(f"⚙️ Rendering scene class '{scene_name}' (attempt {retries+1})...")
                try:
                    clip_path, log_out, is_cached = render_manim_clip(
                        code=code,
                        scene_name=scene_name,
                        settings=r_settings,
                        project_id=pid,
                    )
                    render_success = True
                    _log(f"✅ Scene '{scene_name}' rendered successfully: {clip_path}")
                except RenderError as re_err:
                    error_msg = str(re_err)
                    _log(f"❌ Render failed on attempt {retries+1}:\n{error_msg[-600:]}")
                    if retries >= max_repair_retries:
                        raise GenerationError(f"Scene {scene.id} failed rendering after {max_repair_retries} repair attempts:\n{error_msg}")
                    retries += 1
                    _log(f"🔄 Requesting LLM code repair (attempt {retries}/{max_repair_retries})...")
                    code = repair(code, error_msg, settings=llm_conf, client=client)

        duration = get_video_duration(clip_path)
        scene_codes[scene.id] = code

        new_clip = Clip(
            id=f"clip_{scene.id}",
            type=scene.type,
            track=0,
            start=current_time,
            duration=duration,
            source=clip_path,
            params={"scene_name": scene_name, "code": code, "scene_id": scene.id},
        )
        proj.clips.append(new_clip)

        new_scene_item = SceneItem(
            id=scene.id,
            title=scene.title,
            narration=scene.narration,
            sfx_cues=[],
        )
        proj.scenes.append(new_scene_item)

        current_time += duration

    proj.save()
    _prog(1.0, f"Successfully generated and rendered all {total_scenes} scenes!")
    _log(f"\n🎉 Generation complete! Project saved to: {proj.get_project_dir()}/project.json (Total duration: {current_time:.2f}s)")

    return proj, scene_codes
