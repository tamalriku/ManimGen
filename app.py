"""
Manim Render Studio — A local desktop Manim & HyperFrames video creator and compositor.

Run locally on your Windows PC to render Manim scenes, HyperFrames web motion clips,
compose multi-track timeline projects, and generate scenes with local LLMs (LM Studio).
"""

import json
import os
import gradio as gr

from core.config import DEFAULT_CODE, DEFAULT_PROJECTS_DIR, RESOLUTION_MAP
from core.compose import ComposeError, compose_project
from core.generate import GenerationError, generate_video_project
from core.llm import LLMSettings, load_llm_settings, save_llm_settings, test_connection
from core.media_utils import get_video_duration
from core.parser import extract_scenes
from core.project import (
    Clip,
    Project,
    load_project,
    load_project_from_file,
    update_single_scene_project,
)
from core.render_hyperframes import (
    HyperFramesError,
    check_hyperframes_prerequisites,
    render_hyperframes_clip,
)
from core.render_manim import RenderError, render_manim_clip

DEFAULT_HF_HTML = """<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8">
  <script src="https://cdnjs.cloudflare.com/ajax/libs/gsap/3.12.5/gsap.min.js"></script>
  <style>
    body, html { margin: 0; padding: 0; width: 100%; height: 100%; overflow: hidden; background: transparent; font-family: 'Inter', sans-serif; }
    #root { position: relative; width: 1280px; height: 720px; display: flex; align-items: center; justify-content: center; }
    .card { background: rgba(15, 23, 42, 0.85); border: 2px solid #38bdf8; border-radius: 20px; padding: 40px 60px; text-align: center; box-shadow: 0 20px 40px rgba(0,0,0,0.5); }
    h1 { color: #f8fafc; font-size: 52px; margin: 0 0 16px 0; font-weight: 800; letter-spacing: -1px; }
    p { color: #94a3b8; font-size: 24px; margin: 0; }
  </style>
</head>
<body>
  <div id="root" data-composition-id="main" data-start="0" data-duration="4" data-width="1280" data-height="720">
    <div id="card" class="clip" data-start="0.3" data-duration="3.5">
      <div class="card">
        <h1>HyperFrames Motion</h1>
        <p>HTML & CSS rendered into high-fps video overlays</p>
      </div>
    </div>
  </div>
  <script>
    const tl = gsap.timeline({ paused: true });
    tl.fromTo("#card", { opacity: 0, scale: 0.8, y: 50 }, { opacity: 1, scale: 1, y: 0, duration: 1.0, ease: "back.out(1.7)" }, 0.3);
    window.__timelines = window.__timelines || {};
    window.__timelines["main"] = tl;
  </script>
</body>
</html>
"""


def update_scene_dropdown(code: str):
    scenes = extract_scenes(code)
    if not scenes:
        return gr.update(choices=[], value=None)
    val = scenes[0] if len(scenes) == 1 else scenes[0]
    return gr.update(choices=scenes, value=val)


def handle_file_upload(file_path):
    if file_path is None:
        return gr.update()
    path = file_path if isinstance(file_path, str) else file_path.name
    with open(path, "r", encoding="utf-8") as f:
        content = f.read()
    return content


def toggle_bg_options(bg_mode):
    if bg_mode == "Solid Color":
        return gr.update(visible=True), gr.update(visible=False), gr.update(visible=False), gr.update(visible=False)
    elif bg_mode == "Gradient":
        return gr.update(visible=False), gr.update(visible=True), gr.update(visible=True), gr.update(visible=True)
    else:  # Transparent
        return gr.update(visible=False), gr.update(visible=False), gr.update(visible=False), gr.update(visible=False)


def on_render_click(
    code: str,
    scene_name: str,
    aspect_ratio: str,
    resolution: str,
    bg_mode: str,
    solid_color: str,
    grad_start: str,
    grad_end: str,
    grad_dir: str,
    fps: str,
    project_id: str,
    progress=gr.Progress(),
):
    settings = {
        "aspect_ratio": aspect_ratio,
        "resolution": resolution,
        "bg_mode": bg_mode,
        "solid_color": solid_color,
        "grad_start": grad_start,
        "grad_end": grad_end,
        "grad_dir": grad_dir,
        "fps": int(fps),
    }

    pid = project_id.strip() if project_id and project_id.strip() else "default"

    def _ui_progress(ratio: float, desc: str):
        progress(ratio, desc=desc)

    try:
        clip_path, log_output, is_cached = render_manim_clip(
            code=code,
            scene_name=scene_name,
            settings=settings,
            project_id=pid,
            progress_callback=_ui_progress,
        )
        duration = get_video_duration(clip_path)

        proj = update_single_scene_project(
            clip_path=clip_path,
            duration=duration,
            settings_dict=settings,
            scene_name=scene_name,
            code=code,
            project_id=pid,
        )
        proj_json_str = proj.model_dump_json(indent=2)
        proj_file = os.path.join(proj.get_project_dir(), "project.json")

        status_msg = "⚡ (Loaded instantly from cache)" if is_cached else "✨ (Rendered successfully)"
        final_log = (
            f"{status_msg}\n"
            f"Clip saved at: {clip_path}\n"
            f"Duration: {duration:.2f}s\n"
            f"Project schema updated: {proj_file}\n\n"
            f"{log_output}"
        )
        return clip_path, clip_path, proj_json_str, proj_file, final_log
    except RenderError as re_err:
        return None, None, gr.update(), None, str(re_err)
    except Exception as e:
        return None, None, gr.update(), None, f"Unexpected error: {e}"


def on_render_hf_click(
    html: str,
    aspect_ratio: str,
    resolution: str,
    bg_mode: str,
    fps: str,
    project_id: str,
    progress=gr.Progress(),
):
    """Render HyperFrames HTML directly from the UI."""
    settings = {
        "aspect_ratio": aspect_ratio,
        "resolution": resolution,
        "bg_mode": bg_mode,
        "fps": int(fps),
    }
    pid = project_id.strip() if project_id and project_id.strip() else "default"

    def _ui_progress(ratio: float, desc: str):
        progress(ratio, desc=desc)

    try:
        clip_path, log_output, is_cached = render_hyperframes_clip(
            html=html,
            settings=settings,
            project_id=pid,
            progress_callback=_ui_progress,
        )
        duration = get_video_duration(clip_path)

        # Update project model with this HyperFrames clip
        proj = load_project(pid)
        hf_clip = Clip(
            id=f"clip_hf_{int(duration)}s",
            type="hyperframes",
            track=0,
            start=0.0,
            duration=duration,
            source=clip_path,
            params={"html": html},
        )
        proj.clips = [hf_clip]
        proj.save()

        status_msg = "⚡ (Loaded instantly from cache)" if is_cached else "✨ (Rendered successfully)"
        final_log = (
            f"{status_msg}\n"
            f"HyperFrames clip: {clip_path}\n"
            f"Duration: {duration:.2f}s\n\n"
            f"{log_output}"
        )
        return clip_path, clip_path, proj.model_dump_json(indent=2), final_log
    except HyperFramesError as hfe:
        return None, None, gr.update(), str(hfe)
    except Exception as e:
        return None, None, gr.update(), f"Unexpected error: {e}"


def on_compose_click(project_json_text: str, project_id: str, progress=gr.Progress()):
    pid = project_id.strip() if project_id and project_id.strip() else "default"

    def _ui_progress(ratio: float, desc: str):
        progress(ratio, desc=desc)

    try:
        if project_json_text and project_json_text.strip():
            from core.project import load_project_from_dict
            data = json.loads(project_json_text)
            proj = load_project_from_dict(data)
        else:
            proj = load_project(pid)

        out_path = compose_project(proj, progress_callback=_ui_progress)
        log_msg = f"✅ Project composed successfully!\nExported to: {out_path}"
        return out_path, out_path, log_msg
    except ComposeError as ce:
        return None, None, f"Composition Error: {ce}"
    except Exception as e:
        return None, None, f"Composition Failed: {e}"


def on_export_project(project_id: str):
    pid = project_id.strip() if project_id and project_id.strip() else "default"
    proj = load_project(pid)
    path = proj.save()
    return path, proj.model_dump_json(indent=2)


def on_import_project(file_obj):
    if file_obj is None:
        return gr.update(), gr.update(), "No file uploaded."
    path = file_obj if isinstance(file_obj, str) else file_obj.name
    try:
        proj = load_project_from_file(path)
        proj.save()
        return proj.id, proj.model_dump_json(indent=2), f"Loaded project: {proj.id} ({len(proj.clips)} clips)"
    except Exception as e:
        return gr.update(), gr.update(), f"Import failed: {e}"


def on_test_llm_connection(base_url: str, model: str):
    settings = LLMSettings(base_url=base_url, model=model)
    success, msg, models = test_connection(settings)
    if models:
        chosen = model if model in models else models[0]
        return msg, gr.update(choices=models, value=chosen)
    return msg, gr.update(choices=[model] if model else [], value=model)


def on_save_llm_settings(base_url: str, model: str, temperature: float, max_tokens: int):
    settings = LLMSettings(
        base_url=base_url,
        model=model,
        temperature=temperature,
        max_tokens=int(max_tokens),
    )
    save_llm_settings(settings)
    return "✅ Settings saved successfully to llm_settings.json!"


def on_generate_click(
    topic: str,
    num_scenes: int,
    project_id: str,
    aspect_ratio: str,
    resolution: str,
    bg_mode: str,
    solid_color: str,
    grad_start: str,
    grad_end: str,
    grad_dir: str,
    fps: str,
    progress=gr.Progress(),
):
    if not topic or not topic.strip():
        return None, None, gr.update(), "Error: Topic cannot be empty.", "", gr.update()

    r_settings = {
        "aspect_ratio": aspect_ratio,
        "resolution": resolution,
        "bg_mode": bg_mode,
        "solid_color": solid_color,
        "grad_start": grad_start,
        "grad_end": grad_end,
        "grad_dir": grad_dir,
        "fps": int(fps),
    }

    log_lines: list[str] = []

    def _ui_log(msg: str):
        log_lines.append(msg)

    def _ui_progress(ratio: float, desc: str):
        progress(ratio, desc=desc)

    try:
        proj, scene_codes = generate_video_project(
            topic=topic,
            num_scenes=int(num_scenes),
            project_id=project_id,
            render_settings=r_settings,
            log_callback=_ui_log,
            progress_callback=_ui_progress,
        )

        _ui_log("\n🎬 Composing all generated scenes into final video...")
        composed_path = compose_project(proj, progress_callback=_ui_progress)
        _ui_log(f"✅ Composition complete: {composed_path}")

        first_code = list(scene_codes.values())[0] if scene_codes else DEFAULT_CODE
        scenes_list = extract_scenes(first_code)
        selected_scene = scenes_list[0] if scenes_list else None

        status_md = f"### ✅ Generation Finished ({len(proj.clips)} scenes)\n"
        for clip in proj.clips:
            sc_title = clip.params.get("scene_name", clip.id)
            status_md += f"- **{sc_title}** [{clip.type.upper()}]: `{clip.duration:.2f}s` (`{os.path.basename(clip.source)}`)\n"

        return (
            composed_path,
            composed_path,
            proj.model_dump_json(indent=2),
            "\n".join(log_lines),
            status_md,
            first_code,
            gr.update(choices=scenes_list, value=selected_scene),
            proj.id,
        )
    except Exception as e:
        log_lines.append(f"\n❌ Error during generation: {e}")
        return None, None, gr.update(), "\n".join(log_lines), f"### ❌ Failed: {e}", gr.update(), gr.update(), project_id


CUSTOM_CSS = """
.gr-code {
    max-height: 440px !important;
    overflow-y: auto !important;
}
.monaco-editor-container {
    max-height: 420px !important;
}
"""

initial_llm_settings = load_llm_settings()

with gr.Blocks(title="Manim Render Studio", css=CUSTOM_CSS) as demo:
    gr.Markdown("# 🎬 Manim & HyperFrames Render Studio\nRender mathematical animations, HyperFrames web motion clips, compose multi-track timelines, and generate scenes with local LLMs!")

    # Startup Prerequisite Check Banner
    hf_ok, hf_msg = check_hyperframes_prerequisites()
    if not hf_ok:
        gr.Markdown(f"> [!WARNING]\n> **HyperFrames System Check**: {hf_msg}")

    with gr.Tabs():
        # TAB 1: Manim Studio & Code Editor
        with gr.Tab("🎬 Manim Studio"):
            with gr.Row():
                with gr.Column(scale=1):
                    with gr.Row():
                        project_id_input = gr.Textbox(
                            label="Project ID",
                            value="default",
                            placeholder="default",
                            scale=2,
                        )
                        export_proj_btn = gr.Button("💾 Export JSON", scale=1)

                    code_input = gr.Code(
                        value=DEFAULT_CODE,
                        language="python",
                        label="Manim Python Code",
                        lines=16,
                        max_lines=18,
                    )

                    with gr.Row():
                        scene_dropdown = gr.Dropdown(
                            label="Select Scene Class to Render",
                            choices=["ManimRenderStudio"],
                            value="ManimRenderStudio",
                            interactive=True,
                            scale=2,
                        )
                        render_btn = gr.Button("🚀 Render Manim Video", variant="primary", scale=1)

                    file_upload = gr.File(label="Or Upload .py File", file_types=[".py"])

                    with gr.Accordion("⚙️ Render Settings", open=True):
                        with gr.Row():
                            aspect_ratio = gr.Dropdown(
                                label="Aspect Ratio",
                                choices=list(RESOLUTION_MAP.keys()),
                                value="16:9",
                            )
                            resolution = gr.Dropdown(
                                label="Resolution",
                                choices=["720p", "1080p", "4K"],
                                value="720p",
                            )
                            fps = gr.Dropdown(
                                label="Frame Rate (fps)",
                                choices=["24", "30", "60"],
                                value="30",
                            )

                        bg_mode = gr.Radio(
                            label="Background Mode",
                            choices=["Solid Color", "Gradient", "Transparent"],
                            value="Solid Color",
                        )

                        solid_color = gr.ColorPicker(label="Background Color", value="#000000", visible=True)
                        grad_start = gr.ColorPicker(label="Start Color", value="#1a1a2e", visible=False)
                        grad_end = gr.ColorPicker(label="End Color", value="#16213e", visible=False)
                        grad_dir = gr.Dropdown(
                            label="Gradient Direction",
                            choices=["Vertical", "Horizontal", "Diagonal"],
                            value="Vertical",
                            visible=False,
                        )

                with gr.Column(scale=1):
                    with gr.Tabs():
                        with gr.Tab("🎬 Render Preview"):
                            video_out = gr.Video(label="Rendered Video", interactive=False)
                            file_out = gr.File(label="📥 Download Video File", interactive=False)

                        with gr.Tab("🎞️ Project & Compositor"):
                            gr.Markdown("### Project Timeline Schema (`project.json`)")
                            compose_btn = gr.Button("🎬 Compose Project Video", variant="secondary")
                            composed_video_out = gr.Video(label="Composed Project Video", interactive=False)
                            composed_file_out = gr.File(label="📥 Download Composed Video", interactive=False)

                            project_json_view = gr.Code(
                                label="Current project.json",
                                language="json",
                                lines=10,
                                max_lines=15,
                            )
                            with gr.Row():
                                project_file_download = gr.File(label="Exported project.json File", interactive=False)
                                import_file_upload = gr.File(label="Import project.json File", file_types=[".json"])

                    with gr.Accordion("📋 System & Render Log", open=False):
                        log_out = gr.Textbox(label="Console Output", lines=10, max_lines=20, interactive=False)

        # TAB 2: HyperFrames HTML Studio
        with gr.Tab("⚡ HyperFrames Studio"):
            with gr.Row():
                with gr.Column(scale=1):
                    gr.Markdown("### 🌐 HTML-to-Video Motion Studio\nWrite self-contained animated HTML & CSS driven by GSAP timelines.")
                    hf_html_input = gr.Code(
                        value=DEFAULT_HF_HTML,
                        language="html",
                        label="HyperFrames HTML Code",
                        lines=18,
                        max_lines=22,
                    )
                    render_hf_btn = gr.Button("🚀 Render HyperFrames Clip", variant="primary")

                with gr.Column(scale=1):
                    hf_video_out = gr.Video(label="HyperFrames Clip Preview", interactive=False)
                    hf_file_out = gr.File(label="📥 Download Clip", interactive=False)
                    hf_log_out = gr.Textbox(label="HyperFrames Log", lines=8, max_lines=14, interactive=False)

        # TAB 3: AI Multi-Scene Generator
        with gr.Tab("✨ AI Scene Generator"):
            with gr.Row():
                with gr.Column(scale=1):
                    gr.Markdown("### 🧠 Generate Multi-Scene Video from Topic\nMixed Manim math scenes and HyperFrames motion graphics.")
                    gen_topic = gr.Textbox(
                        label="Video Topic or Prompt",
                        placeholder="e.g. Explaining Gradient Descent with intro card and mathematical descent path",
                        lines=3,
                    )
                    with gr.Row():
                        gen_scenes_count = gr.Slider(
                            minimum=1,
                            maximum=5,
                            value=2,
                            step=1,
                            label="Number of Scenes",
                        )
                        gen_project_id = gr.Textbox(
                            label="Target Project ID",
                            value="ai_project",
                        )

                    gen_btn = gr.Button("🚀 Generate & Compose Scenes", variant="primary")
                    gen_status_box = gr.Markdown("Ready to generate.")

                with gr.Column(scale=1):
                    gen_video_out = gr.Video(label="Final Composed Video", interactive=False)
                    gen_file_out = gr.File(label="📥 Download Video", interactive=False)
                    gen_log_out = gr.Textbox(
                        label="AI Generation Log",
                        lines=14,
                        max_lines=20,
                        interactive=False,
                    )

        # TAB 4: LLM Settings
        with gr.Tab("⚙️ LLM Settings"):
            gr.Markdown("### 🔌 LM Studio Server Configuration")
            with gr.Row():
                llm_base_url = gr.Textbox(
                    label="LM Studio Base URL",
                    value=initial_llm_settings.base_url,
                    placeholder="http://localhost:1234/v1",
                )
                test_llm_btn = gr.Button("🔍 Test Connection & Fetch Models")

            llm_status_msg = gr.Markdown("Click 'Test Connection' to verify local LM Studio server status.")

            with gr.Row():
                llm_model = gr.Dropdown(
                    label="Select Model",
                    choices=[initial_llm_settings.model],
                    value=initial_llm_settings.model,
                    allow_custom_value=True,
                )
                llm_temperature = gr.Slider(
                    minimum=0.0,
                    maximum=1.5,
                    value=initial_llm_settings.temperature,
                    step=0.05,
                    label="Temperature",
                )
                llm_max_tokens = gr.Number(
                    label="Max Tokens",
                    value=initial_llm_settings.max_tokens,
                    precision=0,
                )

            save_llm_btn = gr.Button("💾 Save LLM Settings", variant="primary")
            llm_save_status = gr.Markdown("")

    # ---------------------------------------------------------------------
    # EVENT BINDING
    # ---------------------------------------------------------------------

    # Manim Studio Events
    file_upload.upload(fn=handle_file_upload, inputs=file_upload, outputs=code_input)
    code_input.change(fn=update_scene_dropdown, inputs=code_input, outputs=scene_dropdown)
    bg_mode.change(
        fn=toggle_bg_options,
        inputs=bg_mode,
        outputs=[solid_color, grad_start, grad_end, grad_dir],
    )
    render_btn.click(
        fn=on_render_click,
        inputs=[
            code_input, scene_dropdown, aspect_ratio, resolution, bg_mode,
            solid_color, grad_start, grad_end, grad_dir, fps, project_id_input,
        ],
        outputs=[video_out, file_out, project_json_view, project_file_download, log_out],
    )
    compose_btn.click(
        fn=on_compose_click,
        inputs=[project_json_view, project_id_input],
        outputs=[composed_video_out, composed_file_out, log_out],
    )
    export_proj_btn.click(
        fn=on_export_project,
        inputs=[project_id_input],
        outputs=[project_file_download, project_json_view],
    )
    import_file_upload.upload(
        fn=on_import_project,
        inputs=[import_file_upload],
        outputs=[project_id_input, project_json_view, log_out],
    )

    # HyperFrames Studio Events
    render_hf_btn.click(
        fn=on_render_hf_click,
        inputs=[hf_html_input, aspect_ratio, resolution, bg_mode, fps, project_id_input],
        outputs=[hf_video_out, hf_file_out, project_json_view, hf_log_out],
    )

    # LLM Settings Events
    test_llm_btn.click(
        fn=on_test_llm_connection,
        inputs=[llm_base_url, llm_model],
        outputs=[llm_status_msg, llm_model],
    )
    save_llm_btn.click(
        fn=on_save_llm_settings,
        inputs=[llm_base_url, llm_model, llm_temperature, llm_max_tokens],
        outputs=[llm_save_status],
    )

    # AI Generator Events
    gen_btn.click(
        fn=on_generate_click,
        inputs=[
            gen_topic, gen_scenes_count, gen_project_id,
            aspect_ratio, resolution, bg_mode, solid_color,
            grad_start, grad_end, grad_dir, fps,
        ],
        outputs=[
            gen_video_out, gen_file_out, project_json_view,
            gen_log_out, gen_status_box, code_input,
            scene_dropdown, project_id_input,
        ],
    )

if __name__ == "__main__":
    os.makedirs(DEFAULT_PROJECTS_DIR, exist_ok=True)
    demo.queue().launch(
        server_name="127.0.0.1",
        server_port=7860,
        allowed_paths=[DEFAULT_PROJECTS_DIR],
    )
