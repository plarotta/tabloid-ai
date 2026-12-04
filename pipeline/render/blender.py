"""Stage 8 clips drawn by Blender (`render.visual_style: blender`).

Blender is driven exactly the way manim is (D36, D37): as a subprocess with a
timeout, handed a fully worked-out spec, producing one clip per scene at the
scene's measured duration, and declining back to the classic slide on anything
missing, failing or slow. A Blender clip therefore slots into the cross-dissolve
timeline as any other animated slide does, and sync-by-construction (D20)
survives: the spike measured 286 of 286 frames for a 9.55s scene.

The interpreter is configured, not imported: `render.blender_python` names a
Python that can `import bpy` (the `bpy` wheel needs Python 3.13, this project
pins 3.12) or a `blender` binary. EEVEE needs a GPU to be practical - 0.22s a
1080p frame on an RTX 3090 against 31s on four CPU cores, where software EEVEE
also crashed mid-clip - so this is meant for a GPU box; on a laptop without one
leave `visual_style` on `classic`.

The scene itself lives in `blender_scene.py`, which runs inside Blender and
imports nothing from here. Everything that needs the pipeline's own code -
panel boxes, palette, fonts - is computed on this side and passed in the spec.
"""

from __future__ import annotations

import json
import logging
import shutil
import subprocess
import tempfile
from pathlib import Path

from PIL import Image

from . import camera
from .panels import lettered_panels
from .slides import BG, CARD, FG, SERIES_ACCENT, SlideContext

log = logging.getLogger(__name__)

SCENE_SCRIPT = Path(__file__).with_name("blender_scene.py")

MUTED = (150, 158, 170)

# Inter is what the rest of the set is drawn in when it is installed; DejaVu is
# on every Linux runner. Blender falls back to its own face if neither is.
_FONTS = {
	"bold": [
		"/usr/share/fonts/opentype/inter/Inter-SemiBold.otf",
		"/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
		"/System/Library/Fonts/Supplemental/Arial Bold.ttf",
	],
	"regular": [
		"/usr/share/fonts/opentype/inter/Inter-Regular.otf",
		"/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
		"/System/Library/Fonts/Supplemental/Arial.ttf",
	],
}


def _first(paths: list[str]) -> str:
	return next((p for p in paths if Path(p).exists()), "")


def command(interpreter: str) -> list[str] | None:
	"""How to run `blender_scene.py`, or None when Blender is not available.

	A `blender` binary takes the script after `-b -P` and its arguments after
	`--`; a Python with `bpy` runs it directly.
	"""
	if not interpreter:
		return None
	exe = shutil.which(interpreter) or (interpreter if Path(interpreter).exists() else None)
	if exe is None:
		return None
	if Path(exe).name.startswith("blender"):
		return [exe, "-b", "--factory-startup", "-P", str(SCENE_SCRIPT), "--"]
	return [exe, str(SCENE_SCRIPT)]


def figure_spec(
	ctx: SlideContext,
	figure_path: Path,
	caption: str,
	focus: list[str],
	title: str,
	attribution: str,
	duration: float,
	fps: int,
	samples: int,
) -> dict | None:
	"""Everything the figure scene needs, or None when the figure will not open.

	Panels are the ones the Pillow tour would visit (`camera.plan` over
	`lettered_panels`), so a focus the caption does not back is dropped here,
	and an empty focus is a push-in on the whole figure rather than a failure.
	"""
	try:
		with Image.open(figure_path) as im:
			src = im.convert("RGB")
	except Exception as e:
		log.warning("Blender: cannot open %s: %s", figure_path, e)
		return None
	stops = camera.plan(focus, lettered_panels(src, caption)) if focus else []
	return {
		"kind": "figure",
		"figure": str(Path(figure_path).resolve()),
		"figure_px": list(src.size),
		"boxes": [list(p.box) for p in stops],
		"title": title,
		"attribution": attribution,
		"accent": list(ctx.accent),
		"palette": {"bg": list(BG), "fg": list(FG), "card": list(CARD), "muted": list(MUTED)},
		"fonts": {k: _first(v) for k, v in _FONTS.items()},
		"duration": duration,
		"fps": fps,
		"width": ctx.width,
		"height": ctx.height,
		"samples": samples,
	}


def chapter_spec(
	ctx: SlideContext, title: str, duration: float, fps: int, samples: int
) -> dict | None:
	"""A paper's chapter card (D50): the slab, its number and the title.

	None for the wrapper's title cards, which are not chapters and keep their
	own drawing (the opener, or a card over a generated backdrop).
	"""
	if ctx.paper_index is None:
		return None
	return {
		"kind": "chapter",
		"number": f"{ctx.paper_index + 1:02d}",
		"kicker": "PAPER",
		"title": title,
		"subtitle": ctx.eyebrow,
		"accent": list(ctx.accent),
		"palette": {"bg": list(BG), "fg": list(FG), "card": list(CARD), "muted": list(MUTED)},
		"fonts": {k: _first(v) for k, v in _FONTS.items()},
		"duration": duration,
		"fps": fps,
		"width": ctx.width,
		"height": ctx.height,
		"samples": samples,
	}


def opener_spec(
	ctx: SlideContext,
	title: str,
	kicker: str,
	artwork: Path,
	duration: float,
	fps: int,
	samples: int,
) -> dict:
	"""The series opener (D51): the title over its artwork, papers in 3D."""
	try:
		with Image.open(artwork) as im:
			art_px = list(im.size)
	except Exception:
		art_px = None
	return {
		"kind": "opener",
		"title": title,
		"kicker": kicker,
		"artwork": str(Path(artwork).resolve()) if art_px else "",
		"artwork_px": art_px or [16, 9],
		"accent": list(SERIES_ACCENT),
		"palette": {"bg": list(BG), "fg": list(FG), "card": list(CARD), "muted": list(MUTED)},
		"fonts": {k: _first(v) for k, v in _FONTS.items()},
		"duration": duration,
		"fps": fps,
		"width": ctx.width,
		"height": ctx.height,
		"samples": samples,
	}


def render_clip(spec: dict, interpreter: str, out: Path, timeout: int = 600) -> Path | None:
	"""Render `spec` to `out` at exactly `round(duration * fps)` frames, or None.

	None on every failure - no interpreter, a crash, a timeout, a short frame
	count, an encode error - so the caller keeps the slide it would have drawn.
	"""
	cmd = command(interpreter)
	if cmd is None or shutil.which("ffmpeg") is None:
		return None
	want = max(round(spec["duration"] * spec["fps"]), 1)
	with tempfile.TemporaryDirectory(prefix="blender_") as tmp:
		frames_dir = Path(tmp) / "frames"
		spec = {**spec, "frames_dir": str(frames_dir)}
		spec_path = Path(tmp) / "spec.json"
		spec_path.write_text(json.dumps(spec))
		try:
			subprocess.run(
				[*cmd, "--spec", str(spec_path)],
				capture_output=True,
				text=True,
				timeout=timeout,
				check=True,
				stdin=subprocess.DEVNULL,
			)
		except subprocess.CalledProcessError as e:
			log.warning("Blender failed on %s: %s", out.name, (e.stderr or "").strip()[-400:])
			return None
		except (OSError, subprocess.SubprocessError) as e:
			log.warning("Blender did not finish %s: %s", out.name, e)
			return None
		got = len(list(frames_dir.glob("frame_*.png")))
		if got != want:
			# A short clip would drift the timeline; the still is better.
			log.warning("Blender drew %d of %d frames for %s; using the still", got, want, out.name)
			return None
		out.parent.mkdir(parents=True, exist_ok=True)
		try:
			subprocess.run(
				[
					"ffmpeg",
					"-nostdin",
					"-hide_banner",
					"-loglevel",
					"error",
					"-y",
					"-framerate",
					str(spec["fps"]),
					"-start_number",
					"0",
					"-i",
					str(frames_dir / "frame_%04d.png"),
					"-c:v",
					"libx264",
					"-preset",
					"medium",
					"-crf",
					"18",
					"-pix_fmt",
					"yuv420p",
					str(out),
				],
				capture_output=True,
				text=True,
				timeout=timeout,
				check=True,
			)
		except (OSError, subprocess.SubprocessError) as e:
			log.warning("Encoding the Blender clip %s failed: %s", out.name, e)
			return None
	log.info("  %s: Blender %s (%.1fs)", out.stem, spec["kind"], spec["duration"])
	return out
