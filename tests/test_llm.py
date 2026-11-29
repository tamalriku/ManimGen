"""Test LLM planning, code generation, fence extraction, and repair loop with mocked client."""

import json
from unittest.mock import MagicMock
import pytest

from core.generate import GenerationError, generate_video_project
from core.llm import (
    LLMSettings,
    PlannedScene,
    VideoPlan,
    extract_python_code,
    plan,
    repair,
    write_scene_code,
)


def test_extract_python_code_various_formats():
    # 1. Standard python block
    md1 = "Here is the code:\n```python\nfrom manim import *\nclass MyScene(Scene):\n    pass\n```\nEnjoy!"
    assert extract_python_code(md1) == "from manim import *\nclass MyScene(Scene):\n    pass"

    # 2. Block without language tag
    md2 = "```\nfrom manim import *\nclass AnotherScene(Scene):\n    def construct(self):\n        pass\n```"
    assert "class AnotherScene" in extract_python_code(md2)

    # 3. Raw Python without fences
    raw = "from manim import *\nclass RawScene(Scene):\n    pass"
    assert extract_python_code(raw) == raw


def test_plan_parsing_and_retry():
    mock_client = MagicMock()

    # First call returns invalid JSON, second call returns valid JSON
    bad_resp = MagicMock()
    bad_resp.choices = [MagicMock(message=MagicMock(content="Invalid { json"))]

    good_plan = {
        "scenes": [
            {"id": "scene_1", "title": "Introduction", "narration": "Introductory concepts", "type": "manim"},
            {"id": "scene_2", "title": "Conclusion", "narration": "Summary concepts", "type": "manim"},
        ]
    }
    good_resp = MagicMock()
    good_resp.choices = [MagicMock(message=MagicMock(content=json.dumps(good_plan)))]

    mock_client.chat.completions.create.side_effect = [bad_resp, good_resp]

    settings = LLMSettings()
    result = plan("Sorting Algorithms", num_scenes=2, settings=settings, client=mock_client)

    assert len(result.scenes) == 2
    assert result.scenes[0].id == "scene_1"
    assert result.scenes[1].title == "Conclusion"
    assert mock_client.chat.completions.create.call_count == 2


def test_write_scene_code():
    mock_client = MagicMock()
    code_content = "```python\nfrom manim import *\nclass CircleScene(Scene):\n    def construct(self):\n        self.add(Circle())\n```"
    resp = MagicMock()
    resp.choices = [MagicMock(message=MagicMock(content=code_content))]
    mock_client.chat.completions.create.return_value = resp

    scene = PlannedScene(id="s1", title="Circle", narration="Draw a circle", type="manim")
    code = write_scene_code(scene, client=mock_client)

    assert "class CircleScene(Scene):" in code
    assert "from manim import *" in code


def test_repair_loop_stops_after_3_tries():
    mock_client = MagicMock()

    # Plan response
    plan_data = {
        "scenes": [
            {"id": "scene_broken", "title": "Broken", "narration": "Will trigger repair", "type": "manim"}
        ]
    }
    plan_resp = MagicMock()
    plan_resp.choices = [MagicMock(message=MagicMock(content=json.dumps(plan_data)))]

    # Code generation response returns forbidden pattern os.system (will trigger denylist)
    bad_code = "```python\nfrom manim import *\nimport os\nos.system('dir')\nclass BadScene(Scene):\n    pass\n```"
    code_resp = MagicMock()
    code_resp.choices = [MagicMock(message=MagicMock(content=bad_code))]

    # Repair responses also fail
    mock_client.chat.completions.create.side_effect = [
        plan_resp,   # plan
        code_resp,   # initial code
        code_resp,   # repair 1
        code_resp,   # repair 2
        code_resp,   # repair 3
        code_resp,   # repair 4 (should not be reached)
    ]

    with pytest.raises(GenerationError) as exc_info:
        generate_video_project(
            topic="Test Fail",
            num_scenes=1,
            project_id="test_repair_limit",
            client=mock_client,
            max_repair_retries=3,
        )

    assert "after 3 retries" in str(exc_info.value)
