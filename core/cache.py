"""Clip caching mechanism for rendered Manim clips."""

import hashlib
import json
import os
import shutil
from typing import Any
from core.config import DEFAULT_PROJECTS_DIR


def get_clips_dir(project_id: str | None = None) -> str:
    """Return the clips directory for a specific project or default project."""
    pid = project_id if project_id else "default"
    clips_dir = os.path.join(DEFAULT_PROJECTS_DIR, pid, "clips")
    os.makedirs(clips_dir, exist_ok=True)
    return clips_dir


def compute_cache_key(code: str, scene_name: str, settings: dict[str, Any]) -> str:
    """Compute a deterministic SHA256 hash for (code, scene_name, settings)."""
    # Sort settings keys to ensure determinism
    normalized_settings = json.dumps(settings, sort_keys=True)
    hasher = hashlib.sha256()
    hasher.update(code.encode("utf-8"))
    hasher.update(scene_name.encode("utf-8"))
    hasher.update(normalized_settings.encode("utf-8"))
    return hasher.hexdigest()[:16]


def get_cached_clip_path(
    cache_key: str, ext: str, project_id: str | None = None
) -> str:
    """Get the expected path for a cached clip."""
    clips_dir = get_clips_dir(project_id)
    safe_ext = ext if ext.startswith(".") else f".{ext}"
    return os.path.join(clips_dir, f"{cache_key}{safe_ext}")


def find_cached_clip(
    code: str, scene_name: str, settings: dict[str, Any], ext: str, project_id: str | None = None
) -> str | None:
    """Return path to existing clip if it already exists and is non-empty, else None."""
    cache_key = compute_cache_key(code, scene_name, settings)
    candidate = get_cached_clip_path(cache_key, ext, project_id)
    if os.path.exists(candidate) and os.path.getsize(candidate) > 0:
        return candidate
    return None
