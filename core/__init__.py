"""Core package initialization."""

from core.config import RESOLUTION_MAP, DEFAULT_CODE
from core.security import check_denylist
from core.parser import extract_scenes
from core.media_utils import hex_to_rgb, create_gradient_image, get_video_duration
from core.latex_fallback import get_latex_polyfill_header, is_latex_available

__all__ = [
    "RESOLUTION_MAP",
    "DEFAULT_CODE",
    "check_denylist",
    "extract_scenes",
    "hex_to_rgb",
    "create_gradient_image",
    "get_video_duration",
    "get_latex_polyfill_header",
    "is_latex_available",
]
