"""Project schema and I/O using Pydantic models."""

import json
import os
import time
import uuid
from typing import Any, Literal
from pydantic import BaseModel, Field, ValidationError

from core.config import DEFAULT_PROJECTS_DIR, RESOLUTION_MAP


class RenderSettings(BaseModel):
    aspect_ratio: str = "16:9"
    resolution: str = "1080p"
    fps: int = 30
    bg_mode: Literal["Solid Color", "Gradient", "Transparent"] = "Solid Color"
    solid_color: str = "#000000"
    grad_start: str = "#1a1a2e"
    grad_end: str = "#16213e"
    grad_dir: Literal["Vertical", "Horizontal", "Diagonal"] = "Vertical"


class Clip(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4())[:8])
    type: Literal["manim", "hyperframes", "vo", "sfx"] = "manim"
    track: int = 0
    start: float = 0.0
    duration: float = 0.0
    source: str = ""  # file path relative or absolute, or cache key
    params: dict[str, Any] = Field(default_factory=dict)


class SceneItem(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4())[:8])
    title: str = "Scene"
    narration: str = ""
    sfx_cues: list[str] = Field(default_factory=list)


class Project(BaseModel):
    id: str = "default"
    name: str = "Untitled Project"
    created_at: float = Field(default_factory=time.time)
    updated_at: float = Field(default_factory=time.time)
    settings: RenderSettings = Field(default_factory=RenderSettings)
    clips: list[Clip] = Field(default_factory=list)
    scenes: list[SceneItem] = Field(default_factory=list)

    def get_project_dir(self, base_dir: str = DEFAULT_PROJECTS_DIR) -> str:
        pdir = os.path.join(base_dir, self.id)
        os.makedirs(os.path.join(pdir, "clips"), exist_ok=True)
        os.makedirs(os.path.join(pdir, "audio"), exist_ok=True)
        return pdir

    def save(self, base_dir: str = DEFAULT_PROJECTS_DIR) -> str:
        """Save project to projects/<id>/project.json and return file path."""
        pdir = self.get_project_dir(base_dir)
        self.updated_at = time.time()
        file_path = os.path.join(pdir, "project.json")
        with open(file_path, "w", encoding="utf-8") as f:
            f.write(self.model_dump_json(indent=2))
        return file_path


def load_project_from_dict(data: dict[str, Any]) -> Project:
    """Validate and parse a dictionary into a Project model."""
    try:
        return Project.model_validate(data)
    except ValidationError as e:
        raise ValueError(f"Invalid project schema: {e}")


def load_project_from_file(file_path: str) -> Project:
    """Load project from a JSON file path with validation."""
    if not os.path.exists(file_path):
        raise FileNotFoundError(f"Project file not found: {file_path}")
    with open(file_path, "r", encoding="utf-8") as f:
        try:
            data = json.load(f)
        except json.JSONDecodeError as jde:
            raise ValueError(f"Malformed JSON in project file: {jde}")
    return load_project_from_dict(data)


def load_project(project_id: str = "default", base_dir: str = DEFAULT_PROJECTS_DIR) -> Project:
    """Load an existing project or initialize a new one if it does not exist."""
    file_path = os.path.join(base_dir, project_id, "project.json")
    if os.path.exists(file_path):
        return load_project_from_file(file_path)
    proj = Project(id=project_id)
    proj.save(base_dir)
    return proj


def update_single_scene_project(
    clip_path: str,
    duration: float,
    settings_dict: dict[str, Any],
    scene_name: str,
    code: str,
    project_id: str = "default",
    base_dir: str = DEFAULT_PROJECTS_DIR,
) -> Project:
    """Update or create a single-scene project when rendering from the classic UI."""
    proj = load_project(project_id, base_dir)
    proj.settings = RenderSettings(**settings_dict)

    # Replace or set single clip
    new_clip = Clip(
        id=f"clip_{scene_name}",
        type="manim",
        track=0,
        start=0.0,
        duration=duration,
        source=clip_path,
        params={"scene_name": scene_name, "code": code},
    )
    proj.clips = [new_clip]

    if not proj.scenes:
        proj.scenes = [SceneItem(id=f"scene_{scene_name}", title=scene_name)]
    else:
        proj.scenes[0].title = scene_name

    proj.save(base_dir)
    return proj
