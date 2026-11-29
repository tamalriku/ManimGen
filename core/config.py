"""Configuration constants and environment discovery for Manim Render Studio."""

import os
import shutil

# Discover imageio-ffmpeg if system ffmpeg is missing
if shutil.which("ffmpeg") is None:
    try:
        import imageio_ffmpeg
        ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
        ffmpeg_dir = os.path.dirname(ffmpeg_exe)
        os.environ["PATH"] = ffmpeg_dir + os.path.pathsep + os.environ.get("PATH", "")
    except Exception:
        pass

# Discover MiKTeX / LaTeX path on Windows
MIKTEX_PATH = os.path.expanduser(r"~\AppData\Local\Programs\MiKTeX\miktex\bin\x64")
if os.path.exists(MIKTEX_PATH) and MIKTEX_PATH not in os.environ.get("PATH", ""):
    os.environ["PATH"] = MIKTEX_PATH + os.path.pathsep + os.environ.get("PATH", "")

RESOLUTION_MAP = {
    "16:9": {"720p": (1280, 720), "1080p": (1920, 1080), "4K": (3840, 2160)},
    "9:16": {"720p": (720, 1280), "1080p": (1080, 1920), "4K": (2160, 3840)},
    "1:1": {"720p": (720, 720), "1080p": (1080, 1080), "4K": (2160, 2160)},
    "3:2": {"720p": (1080, 720), "1080p": (1620, 1080), "4K": (3240, 2160)},
    "4:3": {"720p": (960, 720), "1080p": (1440, 1080), "4K": (2880, 2160)},
    "5:4": {"720p": (900, 720), "1080p": (1350, 1080), "4K": (2700, 2160)},
    "21:9": {"720p": (1680, 720), "1080p": (2520, 1080), "4K": (5040, 2160)},
}

DEFAULT_PROJECTS_DIR = os.path.abspath("projects")
DEFAULT_OUTPUT_DIR = os.path.abspath("output_renders")

DEFAULT_CODE = """from manim import *

class ManimRenderStudio(Scene):
    def construct(self):
        # Title
        title = Text("Manim Render Studio", font_size=48)
        title.set_color_by_gradient(BLUE, PURPLE)
        self.play(Write(title))
        self.wait(0.5)
        self.play(title.animate.to_edge(UP))

        # Animated circle
        circle = Circle(radius=1.5, color=BLUE, fill_opacity=0.3)
        self.play(Create(circle))
        self.play(circle.animate.set_fill(PURPLE, opacity=0.6))

        # Math equation (Text works on all systems without LaTeX)
        equation = Text("e^(iπ) + 1 = 0", font_size=54)
        equation.next_to(circle, DOWN, buff=0.5)
        self.play(Write(equation))
        self.wait(1)

        # Transform
        square = Square(side_length=3, color=YELLOW, fill_opacity=0.3)
        self.play(Transform(circle, square))
        self.wait(1)
"""
