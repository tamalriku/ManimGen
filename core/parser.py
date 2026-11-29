"""Scene parser helpers for extracting scene classes from code."""

import re


def extract_scenes(code: str) -> list[str]:
    """Auto-detect Scene class names using regex."""
    pattern = r"class\s+(\w+)\s*\(.*Scene.*\)"
    return re.findall(pattern, code)
