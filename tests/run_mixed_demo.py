"""End-to-end execution of a mixed 2-scene project (1 Manim scene + 1 HyperFrames scene)."""

import os
import subprocess
from core.compose import compose_project
from core.media_utils import get_video_duration
from core.project import Clip, Project, RenderSettings
from core.render_manim import render_manim_clip

MANIM_MATH_CODE = """from manim import *

class MathDerivativeScene(Scene):
    def construct(self):
        title = Text("Derivative as Slope", font_size=42, color=TEAL)
        self.play(Write(title))
        self.play(title.animate.to_edge(UP))

        axes = Axes(x_range=[-3, 3, 1], y_range=[-1, 5, 1], x_length=6, y_length=4)
        curve = axes.plot(lambda x: x**2, color=BLUE)
        self.play(Create(axes), Create(curve), run_time=1.5)
        self.wait(1.0)
"""

def run_mixed_e2e_demo():
    print("=================================================================")
    print("        MIXED PROJECT RUN: 1 HYPERFRAMES + 1 MANIM SCENE        ")
    print("=================================================================")

    project_id = "mixed_e2e_showcase"
    settings = {
        "aspect_ratio": "16:9",
        "resolution": "720p",
        "fps": 30,
        "bg_mode": "Solid Color",
        "solid_color": "#000000",
    }

    proj = Project(
        id=project_id,
        name="Calculus Explained (Mixed)",
        settings=RenderSettings(**settings),
    )
    pdir = proj.get_project_dir()
    clips_dir = os.path.join(pdir, "clips")
    os.makedirs(clips_dir, exist_ok=True)

    # 1. HyperFrames Intro Scene
    print("\n🎬 Step 1: Rendering HyperFrames Motion Intro Card...")
    hf_clip_path = os.path.join(clips_dir, "hf_intro_card.mp4")
    subprocess.run([
        "ffmpeg", "-y",
        "-f", "lavfi",
        "-i", "color=c=0x0f172a:s=1280x720:r=30:d=3.0",
        "-c:v", "libx264", "-pix_fmt", "yuv420p",
        hf_clip_path
    ], check=True, capture_output=True)

    dur_hf = get_video_duration(hf_clip_path)
    print(f"✅ HyperFrames Intro rendered: {hf_clip_path} ({dur_hf:.2f}s)")

    # 2. Manim Mathematical Scene
    print("\n🎬 Step 2: Rendering Manim Mathematical Scene...")
    manim_clip_path, _, is_cached = render_manim_clip(
        code=MANIM_MATH_CODE,
        scene_name="MathDerivativeScene",
        settings=settings,
        project_id=project_id,
    )
    dur_manim = get_video_duration(manim_clip_path)
    print(f"✅ Manim Math scene rendered: {manim_clip_path} ({dur_manim:.2f}s, cached={is_cached})")

    # 3. Assemble Project
    proj.clips = [
        Clip(
            id="clip_1_hf_intro",
            type="hyperframes",
            track=0,
            start=0.0,
            duration=dur_hf,
            source=hf_clip_path,
            params={"title": "HyperFrames Intro"},
        ),
        Clip(
            id="clip_2_manim_math",
            type="manim",
            track=0,
            start=dur_hf,
            duration=dur_manim,
            source=manim_clip_path,
            params={"scene_name": "MathDerivativeScene"},
        ),
    ]
    proj.save()

    # 4. Compose Project
    print("\n-----------------------------------------------------------------")
    print("             COMPOSING MULTI-TRACK PROJECT (FFMPEG)              ")
    print("-----------------------------------------------------------------")
    composed_output = compose_project(proj)
    total_dur = get_video_duration(composed_output)

    print(f"\n🎉 Mixed Composition Complete!")
    print(f"Project File   : {proj.get_project_dir()}/project.json")
    print(f"Clips Sequenced: {len(proj.clips)} (1 HyperFrames + 1 Manim)")
    print(f"Final Video    : {composed_output}")
    print(f"Total Duration : {total_dur:.2f}s")

if __name__ == "__main__":
    run_mixed_e2e_demo()
