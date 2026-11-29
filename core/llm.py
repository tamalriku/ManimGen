"""LLM integration for LM Studio server mode with prompt loading and robust parsing."""

import json
import os
import re
from typing import Any, Literal
from openai import OpenAI
from pydantic import BaseModel, Field, ValidationError

CONFIG_FILE = os.path.abspath("llm_settings.json")
PROMPTS_DIR = os.path.abspath("prompts")


class LLMSettings(BaseModel):
    base_url: str = "http://localhost:1234/v1"
    model: str = "local-model"
    temperature: float = 0.7
    max_tokens: int = 2048


class PlannedScene(BaseModel):
    id: str = Field(description="Unique scene identifier like scene_1_intro")
    title: str = Field(description="Short concise scene title")
    narration: str = Field(description="Description and narration for what happens visually")
    type: Literal["manim", "hyperframes"] = "manim"


class VideoPlan(BaseModel):
    scenes: list[PlannedScene] = Field(description="List of planned scenes")


def load_llm_settings() -> LLMSettings:
    """Load settings from llm_settings.json or return defaults."""
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            return LLMSettings.model_validate(data)
        except Exception:
            pass
    settings = LLMSettings()
    save_llm_settings(settings)
    return settings


def save_llm_settings(settings: LLMSettings) -> str:
    """Save settings to llm_settings.json."""
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        f.write(settings.model_dump_json(indent=2))
    return CONFIG_FILE


def get_llm_client(settings: LLMSettings | None = None) -> OpenAI:
    """Create an OpenAI client pointing to the local LM Studio instance."""
    s = settings or load_llm_settings()
    return OpenAI(base_url=s.base_url, api_key="lm-studio")


def test_connection(settings: LLMSettings | None = None) -> tuple[bool, str, list[str]]:
    """
    Test connection to LM Studio and list available models.
    Returns: (success: bool, message: str, models: list[str])
    """
    client = get_llm_client(settings)
    try:
        model_list = client.models.list()
        models = [m.id for m in model_list.data]
        if not models:
            return True, "Connected to LM Studio, but no models are currently loaded.", []
        return True, f"Connected to LM Studio successfully! Found {len(models)} model(s).", models
    except Exception as e:
        err_msg = str(e)
        if "Connection refused" in err_msg or "Failed to connect" in err_msg or "ConnectError" in err_msg:
            return False, f"Server not running at {settings.base_url if settings else 'localhost:1234'}. Please start LM Studio in Server mode.", []
        return False, f"Connection failed: {err_msg}", []


def load_prompt_template(filename: str) -> str:
    """Load prompt template from prompts directory."""
    path = os.path.join(PROMPTS_DIR, filename)
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            return f.read()
    raise FileNotFoundError(f"Prompt file not found at {path}")


def extract_html_code(text: str) -> str:
    """Extract HTML code from markdown fences ```html ... ``` or raw text."""
    pattern = r"```(?:html)?\s*([\s\S]*?)```"
    matches = re.findall(pattern, text, re.IGNORECASE)
    if matches:
        for m in matches:
            code = m.strip()
            if "<html" in code or "<div" in code or "data-composition-id" in code:
                return code
        return matches[0].strip()
    return text.strip()


def write_hf_scene(
    scene: PlannedScene,
    duration: float = 4.0,
    width: int = 1280,
    height: int = 720,
    settings: LLMSettings | None = None,
    client: OpenAI | None = None,
) -> str:
    """
    Generate self-contained HyperFrames HTML code for a scene.
    """
    s = settings or load_llm_settings()
    c = client or get_llm_client(s)

    template = load_prompt_template("hyperframes_code.txt")
    prompt = template.format(
        title=scene.title,
        narration=scene.narration,
        duration=duration,
        width=width,
        height=height,
    )

    try:
        response = c.chat.completions.create(
            model=s.model,
            messages=[
                {"role": "system", "content": "You are an expert HyperFrames web motion designer. Output only valid HTML inside a ```html ``` block."},
                {"role": "user", "content": prompt},
            ],
            temperature=s.temperature,
            max_tokens=s.max_tokens,
        )
        content = response.choices[0].message.content or ""
        return extract_html_code(content)
    except Exception as e:
        err_str = str(e)
        if "Connection refused" in err_str or "ConnectError" in err_str:
            raise ConnectionError(f"LM Studio server is not running at {s.base_url}.")
        raise RuntimeError(f"HyperFrames code generation failed for {scene.id}: {e}")


def extract_python_code(text: str) -> str:
    """
    Robustly extract Python code from markdown fenced blocks or raw text.
    Handles ```python ... ```, ``` ... ```, or plain code fallback.
    """
    # 1. Search for ```python ... ``` block
    pattern = r"```(?:python|py)?\s*([\s\S]*?)```"
    matches = re.findall(pattern, text, re.IGNORECASE)
    if matches:
        # Choose the block containing Scene or from manim
        for m in matches:
            code = m.strip()
            if "Scene" in code or "from manim" in code:
                return code
        return matches[0].strip()

    # 2. Fallback: Check if raw text contains from manim import *
    if "class " in text and "Scene" in text:
        return text.strip()

    return text.strip()


def plan(topic: str, num_scenes: int, settings: LLMSettings | None = None, client: OpenAI | None = None) -> VideoPlan:
    """
    Generate video plan with structured output, retrying once if JSON is malformed.
    """
    s = settings or load_llm_settings()
    c = client or get_llm_client(s)

    template = load_prompt_template("plan.txt")
    prompt = template.format(topic=topic, num_scenes=num_scenes)

    system_instruction = (
        "You are an AI assistant that plans educational videos. "
        "You must respond with valid JSON matching the VideoPlan schema."
    )

    schema = {
        "type": "json_schema",
        "json_schema": {
            "name": "VideoPlan",
            "schema": VideoPlan.model_json_schema(),
            "strict": True,
        },
    }

    last_error = ""
    for attempt in range(2):
        messages = [
            {"role": "system", "content": system_instruction},
            {"role": "user", "content": prompt},
        ]
        if attempt > 0:
            messages.append({"role": "assistant", "content": last_error})
            messages.append({"role": "user", "content": f"The previous response failed schema validation: {last_error}. Please provide strictly valid JSON."})

        try:
            response = c.chat.completions.create(
                model=s.model,
                messages=messages,
                temperature=s.temperature,
                max_tokens=s.max_tokens,
                response_format=schema,
            )
            raw_content = response.choices[0].message.content or "{}"
            # Clean possible markdown wrapping if the model wrapped JSON
            cleaned_json = raw_content.strip()
            if cleaned_json.startswith("```"):
                cleaned_json = re.sub(r"^```(?:json)?\s*", "", cleaned_json)
                cleaned_json = re.sub(r"\s*```$", "", cleaned_json)

            data = json.loads(cleaned_json)
            return VideoPlan.model_validate(data)
        except (json.JSONDecodeError, ValidationError) as err:
            last_error = str(err)
        except Exception as e:
            err_str = str(e)
            if "Connection refused" in err_str or "ConnectError" in err_str:
                raise ConnectionError(f"LM Studio server is not running at {s.base_url}. Please ensure LM Studio is open and server mode is started.")
            raise RuntimeError(f"Plan generation failed: {e}")

    raise ValueError(f"Invalid plan JSON returned by model after 2 attempts. Last error: {last_error}")


def write_scene_code(
    scene: PlannedScene,
    style_notes: str = "",
    class_name: str | None = None,
    settings: LLMSettings | None = None,
    client: OpenAI | None = None,
) -> str:
    """
    Generate Python Manim code for a single scene.
    """
    s = settings or load_llm_settings()
    c = client or get_llm_client(s)

    template = load_prompt_template("manim_code.txt")
    cname = class_name or f"Scene_{re.sub(r'[^a-zA-Z0-9]', '', scene.id.title())}"
    prompt = template.format(
        title=scene.title,
        narration=scene.narration,
        style_notes=style_notes or "Clean, clear educational animations",
        class_name=cname,
    )

    try:
        response = c.chat.completions.create(
            model=s.model,
            messages=[
                {"role": "system", "content": "You are an expert Manim animator. Output only valid Python inside a ```python ``` block."},
                {"role": "user", "content": prompt},
            ],
            temperature=s.temperature,
            max_tokens=s.max_tokens,
        )
        content = response.choices[0].message.content or ""
        return extract_python_code(content)
    except Exception as e:
        err_str = str(e)
        if "Connection refused" in err_str or "ConnectError" in err_str:
            raise ConnectionError(f"LM Studio server is not running at {s.base_url}.")
        raise RuntimeError(f"Scene code generation failed for {scene.id}: {e}")


def repair(
    code: str,
    error_log: str,
    settings: LLMSettings | None = None,
    client: OpenAI | None = None,
) -> str:
    """
    Ask the LLM to fix code that failed compilation or rendering.
    """
    s = settings or load_llm_settings()
    c = client or get_llm_client(s)

    template = load_prompt_template("repair.txt")
    prompt = template.format(
        code=code,
        error_log=error_log[-2000:],  # Provide last 2000 characters of traceback
    )

    try:
        response = c.chat.completions.create(
            model=s.model,
            messages=[
                {"role": "system", "content": "You fix broken Manim code. Output only the complete corrected Python code in a ```python ``` block."},
                {"role": "user", "content": prompt},
            ],
            temperature=0.2,  # Lower temperature for repair/debugging
            max_tokens=s.max_tokens,
        )
        content = response.choices[0].message.content or ""
        return extract_python_code(content)
    except Exception as e:
        err_str = str(e)
        if "Connection refused" in err_str or "ConnectError" in err_str:
            raise ConnectionError(f"LM Studio server is not running at {s.base_url}.")
        raise RuntimeError(f"Repair request failed: {e}")
