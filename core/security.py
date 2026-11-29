"""Security guard for user-provided Manim code."""

import re

# Soft-guard denylist: blocks obviously dangerous patterns.
# This is a basic filter for dangerous patterns and not a substitute for a full sandbox.
DENYLIST_PATTERNS = [
    r"\bos\.system\s*\(",
    r"\bsubprocess\b",
    r"\bsocket\b",
    r"\beval\s*\(",
    r"\bexec\s*\(",
    r"\b__import__\s*\(",
    r"\bimportlib\b",
    r"\bshutil\.rmtree\b",
]


def check_denylist(code: str) -> list[str]:
    """Soft guard check against dangerous imports/calls (regex-based)."""
    found = []
    for pattern in DENYLIST_PATTERNS:
        if re.search(pattern, code):
            label = pattern.replace(r"\b", "").replace(r"\s*\(", "()").replace(r"\(", "()")
            label = re.sub(r"\(\?<!.*?\)", "", label)
            found.append(label)
    return found
