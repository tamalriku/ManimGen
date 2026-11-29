"""
Manim Render Studio — A local desktop Manim animation renderer & compositor.

Run locally on your Windows PC to render Manim scenes and compose multi-track
timeline projects with unlimited render lengths and zero timeouts.
"""

import json
import os
import gradio as gr

from core.config import DEFAULT_CODE, DEFAULT_PROJECTS_DIR, RESOLUTION_MAP
from core.compose import ComposeError, compose_project
from core.media_utils import get_video_duration
from core.parser import extract_scenes
from core.project import (
    Project,
    load_project,
    load_project_from_file,
    update_single_scene_project,
)
from core.render_manim import RenderError, render_manim_clip


def update_scene_dropdown(code: str):
    """Update dropdown choices based on parsed scenes in the code."""
    scenes = extract_scenes(code)
    if not scenes:
        return gr.update(choices=[], value=None)
    val = scenes[0] if len(scenes) == 1 else scenes[0]
    return gr.update(choices=scenes, value=val)


def handle_file_upload(file_path):
    """Read uploaded .py file and populate the code editor."""
    if file_path is None:
        return gr.update()
    path = file_path if isinstance(file_path, str) else file_path.name
    with open(path, "r", encoding="utf-8") as f:
        content = f.read()
    return content


def toggle_bg_options(bg_mode):
    """Show/hide background-specific options."""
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
    """Gradio handler: builds settings, calls render_manim_clip, and updates project.json."""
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

        # Single-scene project synchronization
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


def on_compose_click(project_json_text: str, project_id: str, progress=gr.Progress()):
    """Compose the project into a final video."""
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
    """Export project.json file path for download."""
    pid = project_id.strip() if project_id and project_id.strip() else "default"
    proj = load_project(pid)
    path = proj.save()
    return path, proj.model_dump_json(indent=2)


def on_import_project(file_obj):
    """Import and load a project.json file."""
    if file_obj is None:
        return gr.update(), gr.update(), "No file uploaded."
    path = file_obj if isinstance(file_obj, str) else file_obj.name
    try:
        proj = load_project_from_file(path)
        proj.save()
        return proj.id, proj.model_dump_json(indent=2), f"Loaded project: {proj.id} ({len(proj.clips)} clips)"
    except Exception as e:
        return gr.update(), gr.update(), f"Import failed: {e}"


CUSTOM_CSS = """
/* Cap code input container height and enable internal scrolling */
.gr-code {
    max-height: 440px !important;
    overflow-y: auto !important;
}
.monaco-editor-container {
    max-height: 420px !important;
}
"""

with gr.Blocks(title="Manim Render Studio", css=CUSTOM_CSS) as demo:
    gr.Markdown("# 🎬 Manim Render Studio\nWrite or upload Manim Python code to render animations and compose multi-track video projects!")
    gr.Markdown("*Local desktop execution • Zero timeouts • Multi-track timeline & compositor*")

    with gr.Row():
        # LEFT COLUMN: Code Input & Controls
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
                label="Manim Code",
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
                render_btn = gr.Button("🚀 Render Video", variant="primary", scale=1)

            file_upload = gr.File(
                label="Or Upload .py File",
                file_types=[".py"],
            )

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
                        value="1080p",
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

                # Solid Color settings
                solid_color = gr.ColorPicker(label="Background Color", value="#000000", visible=True)

                # Gradient settings
                grad_start = gr.ColorPicker(label="Start Color", value="#1a1a2e", visible=False)
                grad_end = gr.ColorPicker(label="End Color", value="#16213e", visible=False)
                grad_dir = gr.Dropdown(
                    label="Gradient Direction",
                    choices=["Vertical", "Horizontal", "Diagonal"],
                    value="Vertical",
                    visible=False,
                )

        # RIGHT COLUMN: Output & Composition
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

    # ---------------------------------------------------------------------
    # EVENT BINDING
    # ---------------------------------------------------------------------

    # When file uploaded, update code editor
    file_upload.upload(fn=handle_file_upload, inputs=file_upload, outputs=code_input)

    # When code changes, parse classes and update scene dropdown
    code_input.change(fn=update_scene_dropdown, inputs=code_input, outputs=scene_dropdown)

    # When background mode changes, toggle options
    bg_mode.change(
        fn=toggle_bg_options,
        inputs=bg_mode,
        outputs=[solid_color, grad_start, grad_end, grad_dir],
    )

    # Render button
    render_btn.click(
        fn=on_render_click,
        inputs=[
            code_input, scene_dropdown, aspect_ratio, resolution, bg_mode,
            solid_color, grad_start, grad_end, grad_dir, fps, project_id_input,
        ],
        outputs=[video_out, file_out, project_json_view, project_file_download, log_out],
    )

    # Compose button
    compose_btn.click(
        fn=on_compose_click,
        inputs=[project_json_view, project_id_input],
        outputs=[composed_video_out, composed_file_out, log_out],
    )

    # Export project JSON button
    export_proj_btn.click(
        fn=on_export_project,
        inputs=[project_id_input],
        outputs=[project_file_download, project_json_view],
    )

    # Import project JSON
    import_file_upload.upload(
        fn=on_import_project,
        inputs=[import_file_upload],
        outputs=[project_id_input, project_json_view, log_out],
    )

if __name__ == "__main__":
    os.makedirs(DEFAULT_PROJECTS_DIR, exist_ok=True)
    demo.queue().launch(
        server_name="127.0.0.1",
        server_port=7860,
        allowed_paths=[DEFAULT_PROJECTS_DIR],
    )
