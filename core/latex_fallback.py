"""LaTeX polyfill when system LaTeX (MiKTeX/TeX Live) is not installed."""

import shutil

TEX_POLYFILL_HEADER = r"""# Automatic Safe Fallback for MathTex / Tex when LaTeX is not installed
import os
import re
import shutil
import manim

def _clean_tex_to_text(tex_str: str) -> str:
    s = str(tex_str)
    s = re.sub(r'\\\\text\{([^}]+)\}', r'\\1', s)
    s = re.sub(r'\\\\frac\{([^}]+)\}\{([^}]+)\}', r'(\\1 / \\2)', s)
    replacements = {
        '\\\\times': '×', '\\\\div': '÷', '\\\\%': '%', '\\\\approx': '≈',
        '\\\\neq': '≠', '\\\\leq': '≤', '\\\\geq': '≥', '\\\\infty': '∞',
        '\\\\pi': 'π', '\\\\theta': 'θ', '\\\\alpha': 'α', '\\\\beta': 'β',
        '\\\\gamma': 'γ', '\\\\delta': 'δ', '\\\\sigma': 'σ', '\\\\omega': 'ω',
        '\\\\,': ' ', '\\\\;': ' ', '\\\\quad': '  ', '\\\\{': '{', '\\\\}': '}',
        '\\\\cdot': '·', '\\\\pm': '±', '\\\\mp': '∓', '\\\\sqrt': '√'
    }
    for k, v in replacements.items():
        s = s.replace(k, v)
    s = re.sub(r'\\\\([a-zA-Z]+)', r'\\1', s)
    return s.strip()

if shutil.which("latex") is None and shutil.which("xelatex") is None:
    class SafeMathTex(manim.Text):
        def __init__(self, *tex_strings, font_size=48, color=None, **kwargs):
            kwargs.pop("tex_environment", None)
            kwargs.pop("tex_template", None)
            kwargs.pop("substrings_to_isolate", None)
            kwargs.pop("arg_separator", None)
            cleaned = [_clean_tex_to_text(s) for s in tex_strings]
            text_val = " ".join(cleaned) if cleaned else ""
            if not text_val:
                text_val = " "
            super().__init__(text_val, font_size=font_size, color=color, **kwargs)

    manim.MathTex = SafeMathTex
    manim.Tex = SafeMathTex
"""


def is_latex_available() -> bool:
    """Check if latex or xelatex is present on PATH."""
    return shutil.which("latex") is not None or shutil.which("xelatex") is not None


def get_latex_polyfill_header() -> str:
    """Return polyfill header string if LaTeX is missing, otherwise empty string."""
    if not is_latex_available():
        return TEX_POLYFILL_HEADER + "\n"
    return ""
