"""End-to-end test script for 2-scene video generation."""

import json
from unittest.mock import MagicMock
from core.compose import compose_project
from core.generate import generate_video_project
from core.media_utils import get_video_duration

def run_e2e_generation():
    print("=================================================================")
    print("       STARTING END-TO-END 2-SCENE AI GENERATION PIPELINE        ")
    print("=================================================================")

    # Setup mocked LLM client to simulate LM Studio generating 2 scenes
    client = MagicMock()

    plan_json = {
        "scenes": [
            {
                "id": "scene_circle",
                "title": "Circle Intro",
                "narration": "Introduces a smooth expanding blue circle",
                "type": "manim",
            },
            {
                "id": "scene_square",
                "title": "Square Transition",
                "narration": "Visualizes a rotating yellow square",
                "type": "manim",
            },
        ]
    }
    plan_resp = MagicMock()
    plan_resp.choices = [MagicMock(message=MagicMock(content=json.dumps(plan_json)))]

    code1 = """```python
from manim import *

class CircleIntroScene(Scene):
    def construct(self):
        title = Text("1. The Circle", font_size=40, color=BLUE)
        self.play(Write(title))
        self.play(title.animate.to_edge(UP))
        c = Circle(radius=1.5, color=BLUE)
        self.play(Create(c), run_time=1)
        self.wait(0.5)
```"""
    code1_resp = MagicMock()
    code1_resp.choices = [MagicMock(message=MagicMock(content=code1))]

    code2 = """```python
from manim import *

class SquareTransitionScene(Scene):
    def construct(self):
        title = Text("2. The Square", font_size=40, color=YELLOW)
        self.play(Write(title))
        self.play(title.animate.to_edge(UP))
        s = Square(side_length=2.5, color=YELLOW)
        self.play(Create(s), run_time=1)
        self.play(Rotate(s, angle=PI/2), run_time=1)
        self.wait(0.5)
```"""
    code2_resp = MagicMock()
    code2_resp.choices = [MagicMock(message=MagicMock(content=code2))]

    client.chat.completions.create.side_effect = [plan_resp, code1_resp, code2_resp]

    proj, scene_codes = generate_video_project(
        topic="Geometry Foundations: Circles and Squares",
        num_scenes=2,
        project_id="e2e_2scene_test",
        render_settings={
            "aspect_ratio": "16:9",
            "resolution": "720p",
            "fps": 30,
            "bg_mode": "Solid Color",
            "solid_color": "#000000",
        },
        client=client,
        log_callback=print,
    )

    print("\n-----------------------------------------------------------------")
    print("                COMPOSING FINAL MULTI-SCENE VIDEO                ")
    print("-----------------------------------------------------------------")
    composed_path = compose_project(proj)
    total_dur = get_video_duration(composed_path)

    print(f"\n✅ All done!")
    print(f"Project File : {proj.get_project_dir()}/project.json")
    print(f"Clips Count  : {len(proj.clips)}")
    print(f"Final Output : {composed_path}")
    print(f"Total Length : {total_dur:.2f}s")

if __name__ == "__main__":
    run_e2e_generation()
