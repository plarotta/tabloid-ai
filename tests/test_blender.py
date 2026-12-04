"""`render.visual_style: blender`: the spec, the fallbacks, and the frame count.

Blender itself is not a test dependency. The plumbing is tested against a fake
interpreter that writes frames the way `blender_scene.py` does; the real scene
runs only when TABLOID_BLENDER_PYTHON names a Python that can `import bpy`.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys

import pytest
from PIL import Image, ImageDraw

from pipeline.config import RenderConfig
from pipeline.render import blender
from pipeline.render.panels import lettered_panels
from pipeline.render.slides import SlideContext

HAS_FFMPEG = shutil.which("ffmpeg") is not None
REAL = os.environ.get("TABLOID_BLENDER_PYTHON", "")


def _figure(path, cols: int = 3, w: int = 900, h: int = 300):
	img = Image.new("RGB", (w, h), "white")
	d = ImageDraw.Draw(img)
	pw = w // cols
	for c in range(cols):
		x0 = c * pw + 20
		d.rectangle([x0, 20, x0 + pw - 40, h - 20], outline="black", width=3)
		d.line([x0 + 10, h - 40, x0 + pw - 60, 30], fill=(200, 40, 40), width=4)
	img.save(path)
	return path


def _ctx(w: int = 320, h: int = 180) -> SlideContext:
	return SlideContext(width=w, height=h, arxiv_id="2601.00001", paper_index=1)


def _frames(path) -> int:
	out = subprocess.run(
		[
			"ffprobe",
			"-v",
			"error",
			"-count_frames",
			"-select_streams",
			"v:0",
			"-show_entries",
			"stream=nb_read_frames",
			"-of",
			"csv=p=0",
			str(path),
		],
		capture_output=True,
		text=True,
		check=True,
	)
	return int(out.stdout.strip())


# --- the spec ----------------------------------------------------------------


def test_the_spec_visits_the_panels_the_pillow_tour_would(tmp_path):
	fig = _figure(tmp_path / "f.png")
	caption = "(a) one (b) two (c) three"
	spec = blender.figure_spec(_ctx(), fig, caption, ["c", "z", "a"], "T", "Figure 1", 4.0, 30, 16)
	panels = lettered_panels(Image.open(fig).convert("RGB"), caption)
	# An unbacked letter is dropped, the order is the script's.
	assert spec["boxes"] == [list(panels["c"].box), list(panels["a"].box)]
	assert spec["figure_px"] == [900, 300]
	assert spec["accent"] == list(_ctx().accent)
	assert spec["duration"] == 4.0 and spec["fps"] == 30


def test_no_focus_is_a_push_in_not_a_failure(tmp_path):
	spec = blender.figure_spec(_ctx(), _figure(tmp_path / "f.png"), "", [], "", "", 3.0, 30, 16)
	assert spec is not None and spec["boxes"] == []


def test_a_figure_that_will_not_open_declines(tmp_path):
	bad = tmp_path / "f.png"
	bad.write_bytes(b"not a png")
	assert blender.figure_spec(_ctx(), bad, "", [], "", "", 3.0, 30, 16) is None


def test_a_chapter_card_carries_the_papers_number_and_colour():
	ctx = SlideContext(width=320, height=180, paper_index=1, eyebrow="Paper 2 of 3")
	spec = blender.chapter_spec(ctx, "A title", 4.0, 30, 16)
	assert spec["kind"] == "chapter" and spec["number"] == "02"
	assert spec["accent"] == list(ctx.accent) and spec["subtitle"] == "Paper 2 of 3"


def test_the_wrapper_has_no_chapter_card():
	assert blender.chapter_spec(_ctx_wrapper(), "ML Papers of the Day", 3.0, 30, 16) is None


def _ctx_wrapper() -> SlideContext:
	return SlideContext(width=320, height=180, paper_index=None)


def test_the_opener_carries_its_artwork(tmp_path):
	art = _figure(tmp_path / "art.png", w=640, h=360)
	spec = blender.opener_spec(_ctx(), "ML Papers of the Day", "Three new papers", art, 3, 30, 16)
	assert spec["kind"] == "opener" and spec["artwork_px"] == [640, 360]
	missing = blender.opener_spec(_ctx(), "T", "", tmp_path / "none.png", 3, 30, 16)
	assert missing["artwork"] == ""  # the papers and title still play on black


# --- the interpreter -----------------------------------------------------------


def test_no_interpreter_means_classic(tmp_path):
	assert blender.command("") is None
	assert blender.command(str(tmp_path / "nope")) is None
	spec = blender.figure_spec(_ctx(), _figure(tmp_path / "f.png"), "", [], "", "", 1.0, 10, 16)
	assert blender.render_clip(spec, "", tmp_path / "c.mp4") is None


def test_a_blender_binary_is_run_in_background_mode(tmp_path):
	exe = tmp_path / "blender"
	exe.write_text("#!/bin/sh\n")
	exe.chmod(0o755)
	cmd = blender.command(str(exe))
	assert cmd[:3] == [str(exe), "-b", "--factory-startup"]
	assert cmd[-1] == "--"


def test_the_config_accepts_the_style():
	cfg = RenderConfig(visual_style="blender", blender_python="/opt/bl/bin/python")
	assert cfg.visual_style == "blender" and cfg.blender_samples == 16


# --- the frame count ------------------------------------------------------------

_FAKE = """
import json, os, sys
spec = json.load(open(sys.argv[sys.argv.index("--spec") + 1]))
os.makedirs(spec["frames_dir"], exist_ok=True)
n = round(spec["duration"] * spec["fps"]) + int(os.environ.get("FAKE_SHORT", "0"))
from PIL import Image
for i in range(n):
	Image.new("RGB", (spec["width"], spec["height"]), (i * 7 % 255, 40, 90)).save(
		os.path.join(spec["frames_dir"], f"frame_{i:04d}.png"))
"""


@pytest.fixture
def fake_scene(tmp_path, monkeypatch):
	script = tmp_path / "fake_scene.py"
	script.write_text(_FAKE)
	monkeypatch.setattr(blender, "SCENE_SCRIPT", script)
	return sys.executable


@pytest.mark.skipif(not HAS_FFMPEG, reason="needs ffmpeg")
def test_a_clip_has_exactly_its_duration_in_frames(tmp_path, fake_scene):
	spec = blender.figure_spec(_ctx(), _figure(tmp_path / "f.png"), "", [], "", "", 2.35, 30, 16)
	out = blender.render_clip(spec, fake_scene, tmp_path / "c.mp4")
	assert out is not None
	assert _frames(out) == round(2.35 * 30)


@pytest.mark.skipif(not HAS_FFMPEG, reason="needs ffmpeg")
def test_a_short_clip_falls_back_rather_than_drift(tmp_path, fake_scene, monkeypatch):
	monkeypatch.setenv("FAKE_SHORT", "-1")
	spec = blender.figure_spec(_ctx(), _figure(tmp_path / "f.png"), "", [], "", "", 1.0, 10, 16)
	assert blender.render_clip(spec, fake_scene, tmp_path / "c.mp4") is None


def test_a_crash_falls_back(tmp_path, monkeypatch):
	script = tmp_path / "crash.py"
	script.write_text("raise SystemExit(3)\n")
	monkeypatch.setattr(blender, "SCENE_SCRIPT", script)
	spec = blender.figure_spec(_ctx(), _figure(tmp_path / "f.png"), "", [], "", "", 1.0, 10, 16)
	assert blender.render_clip(spec, sys.executable, tmp_path / "c.mp4") is None


# --- the real scene -------------------------------------------------------------


@pytest.mark.skipif(
	not (REAL and HAS_FFMPEG), reason="set TABLOID_BLENDER_PYTHON to a Python with bpy"
)
def test_the_real_scene_renders_frame_exact(tmp_path):
	fig = _figure(tmp_path / "f.png")
	spec = blender.figure_spec(
		_ctx(160, 90), fig, "(a) one (b) two (c) three", ["b"], "T", "Figure 1", 0.5, 10, 1
	)
	out = blender.render_clip(spec, REAL, tmp_path / "c.mp4", timeout=900)
	assert out is not None
	assert _frames(out) == 5


@pytest.mark.skipif(
	not (REAL and HAS_FFMPEG), reason="set TABLOID_BLENDER_PYTHON to a Python with bpy"
)
def test_the_real_chapter_card_renders_frame_exact(tmp_path):
	ctx = SlideContext(width=160, height=90, paper_index=0, eyebrow="Paper 1 of 3")
	spec = blender.chapter_spec(ctx, "Small models check their own proofs", 0.5, 10, 1)
	out = blender.render_clip(spec, REAL, tmp_path / "c.mp4", timeout=900)
	assert out is not None
	assert _frames(out) == 5


@pytest.mark.skipif(
	not (REAL and HAS_FFMPEG), reason="set TABLOID_BLENDER_PYTHON to a Python with bpy"
)
def test_the_real_opener_renders_frame_exact(tmp_path):
	art = _figure(tmp_path / "art.png", w=640, h=360)
	spec = blender.opener_spec(_ctx(160, 90), "ML Papers of the Day", "Three", art, 0.5, 10, 1)
	out = blender.render_clip(spec, REAL, tmp_path / "c.mp4", timeout=900)
	assert out is not None
	assert _frames(out) == 5
