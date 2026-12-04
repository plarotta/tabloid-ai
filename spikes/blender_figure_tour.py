"""Spike: the D50 figure tour, rebuilt as a Blender scene and rendered headless.

Throwaway, like `animated_callout.py`: kept for its measurements, not imported
by `pipeline/`. It answers four questions before anything is built for real:

  1. Does Blender run headless on a plain Linux box (no display, no GPU)?
  2. Does a scene come out at exactly the measured narration length, so D20's
     sync-by-construction survives?
  3. How long does a frame take, on CPU here and on a rented GPU?
  4. Does a paper figure stay legible inside a 3D set?

The panel boxes come from the pipeline's own `render/panels.py`, so the camera
goes where today's Pillow tour goes; only the drawing changes.

Run it with Blender as a Python module (`pip install bpy==5.3.0`, Python 3.13)
or with the Blender binary:

    python spikes/blender_figure_tour.py --figure fig.png \
        --caption "Figure 3: (a) Memory. (b) Accuracy. (c) Reward." \
        --focus b c --duration 9.55 --out tour.mp4

    blender -b -P spikes/blender_figure_tour.py -- --figure fig.png ...

Writes `<out>` and `<out>.json` with the timings.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import bpy

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
from PIL import Image  # noqa: E402

from pipeline.render.panels import lettered_panels  # noqa: E402

# The pipeline's palette (render/slides.py), in sRGB 0-255.
BG = (22, 26, 33)
FG = (233, 237, 243)
CARD = (250, 250, 248)
MUTED = (150, 158, 170)
PAPER_ACCENTS = [(88, 212, 172), (247, 126, 156), (170, 146, 255)]

# The tour's timing, from render/camera.py so the two are comparable.
ORIENT_SECONDS = 1.1
MOVE_SECONDS = 0.9
DRIFT = 0.025
MAX_STOPS = 3
MAX_NATIVE_ZOOM = 1.8

FONT_BOLD = "/usr/share/fonts/opentype/inter/Inter-SemiBold.otf"
FONT_REG = "/usr/share/fonts/opentype/inter/Inter-Regular.otf"

FIG_W = 1.6  # metres; the scale is arbitrary, only ratios matter
LENS_MM = 50.0
SENSOR_MM = 36.0


def lin(c: tuple[int, int, int], a: float = 1.0) -> tuple[float, float, float, float]:
	"""sRGB 0-255 to the linear floats Blender's shaders take. With the view
	transform on Standard this round-trips exactly, which is the point."""

	def ch(v: float) -> float:
		v /= 255.0
		return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4

	return (ch(c[0]), ch(c[1]), ch(c[2]), a)


def args() -> argparse.Namespace:
	argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else sys.argv[1:]
	p = argparse.ArgumentParser()
	p.add_argument("--figure", required=True)
	p.add_argument("--caption", required=True)
	p.add_argument("--focus", nargs="+", required=True)
	p.add_argument("--duration", type=float, required=True)
	p.add_argument("--out", required=True)
	p.add_argument("--title", default="Memory stays flat as the task grows")
	p.add_argument("--attribution", default="Figure 3, arXiv:2506.15841")
	p.add_argument("--accent", type=int, default=0, help="paper index into PAPER_ACCENTS")
	p.add_argument("--fps", type=int, default=30)
	p.add_argument("--res", default="1920x1080")
	p.add_argument("--engine", choices=["eevee", "cycles"], default="eevee")
	p.add_argument("--samples", type=int, default=16)
	p.add_argument("--frames", type=int, default=0, help="render only the first N frames (timing probe)")
	p.add_argument("--save-blend", default="")
	return p.parse_args(argv)


# --- building blocks ----------------------------------------------------------


def emission(name: str, colour, strength: float = 1.0) -> bpy.types.Material:
	m = bpy.data.materials.new(name)
	nt = m.node_tree
	nt.nodes.clear()
	e = nt.nodes.new("ShaderNodeEmission")
	e.inputs["Color"].default_value = colour
	e.inputs["Strength"].default_value = strength
	o = nt.nodes.new("ShaderNodeOutputMaterial")
	nt.links.new(e.outputs[0], o.inputs["Surface"])
	return m


def principled(name: str, colour, rough: float = 0.5) -> bpy.types.Material:
	m = bpy.data.materials.new(name)
	b = m.node_tree.nodes.get("Principled BSDF")
	b.inputs["Base Color"].default_value = colour
	b.inputs["Roughness"].default_value = rough
	return m


def plane(name: str, w: float, h: float, loc, mat) -> bpy.types.Object:
	bpy.ops.mesh.primitive_plane_add(size=1, location=loc, rotation=(math.pi / 2, 0, 0))
	o = bpy.context.object
	o.name = name
	o.scale = (w, h, 1)
	o.data.materials.append(mat)
	return o


def text(name: str, body: str, size: float, loc, mat, font: str) -> bpy.types.Object:
	cu = bpy.data.curves.new(name, "FONT")
	cu.body = body
	cu.size = size
	if os.path.exists(font):  # else Blender's built-in face
		cu.font = bpy.data.fonts.load(font)
	cu.align_x = "LEFT"
	cu.align_y = "TOP"
	o = bpy.data.objects.new(name, cu)
	o.location = loc
	o.rotation_euler = (math.pi / 2, 0, 0)
	o.data.materials.append(mat)
	bpy.context.collection.objects.link(o)
	return o


def figure_material(m: bpy.types.Material, path: str, rect_nodes: dict, dim_node) -> None:
	"""The figure, unlit, with everything outside the lit rectangle pulled
	toward the ground by `dim`. Unlit so lighting never greys a plot's axes."""
	nt = m.node_tree
	n, ln = nt.nodes, nt.links
	tex = n.new("ShaderNodeTexImage")
	tex.image = bpy.data.images.load(os.path.abspath(path))
	tex.interpolation = "Cubic"
	uv = n.new("ShaderNodeTexCoord")
	sep = n.new("ShaderNodeSeparateXYZ")
	ln.new(uv.outputs["UV"], sep.inputs[0])

	def cmp(op, a, b):
		m_ = n.new("ShaderNodeMath")
		m_.operation = op
		ln.new(a, m_.inputs[0])
		ln.new(b, m_.inputs[1])
		return m_.outputs[0]

	inside = cmp("MULTIPLY",
		cmp("MULTIPLY", cmp("GREATER_THAN", sep.outputs["X"], rect_nodes["u0"]),
			cmp("LESS_THAN", sep.outputs["X"], rect_nodes["u1"])),
		cmp("MULTIPLY", cmp("GREATER_THAN", sep.outputs["Y"], rect_nodes["v0"]),
			cmp("LESS_THAN", sep.outputs["Y"], rect_nodes["v1"])))  # fmt: skip
	outside = n.new("ShaderNodeMath")
	outside.operation = "SUBTRACT"
	outside.inputs[0].default_value = 1.0
	ln.new(inside, outside.inputs[1])
	fac = cmp("MULTIPLY", outside.outputs[0], dim_node)

	mix = n.new("ShaderNodeMix")
	mix.data_type = "RGBA"
	ln.new(fac, mix.inputs[0])
	ln.new(tex.outputs["Color"], mix.inputs[6])
	mix.inputs[7].default_value = lin(BG)
	em = n.new("ShaderNodeEmission")
	ln.new(mix.outputs[2], em.inputs["Color"])
	out = n.new("ShaderNodeOutputMaterial")
	ln.new(em.outputs[0], out.inputs["Surface"])


# --- the scene ----------------------------------------------------------------


def build(a: argparse.Namespace) -> dict:
	bpy.ops.wm.read_factory_settings(use_empty=True)
	sc = bpy.context.scene
	rx, ry = (int(v) for v in a.res.split("x"))
	sc.render.resolution_x, sc.render.resolution_y = rx, ry
	sc.render.fps = a.fps
	# Standard, not AgX: the palette's contrast ratios (D36, D50) are measured
	# in sRGB and AgX would quietly desaturate every accent.
	sc.view_settings.view_transform = "Standard"
	sc.view_settings.look = "None"

	if a.engine == "eevee":
		sc.render.engine = "BLENDER_EEVEE"
		sc.eevee.taa_render_samples = a.samples
		sc.eevee.use_raytracing = True
	else:
		sc.render.engine = "CYCLES"
		sc.cycles.samples = a.samples
		sc.cycles.use_denoising = True
		prefs = bpy.context.preferences.addons["cycles"].preferences
		for kind in ("OPTIX", "CUDA", "HIP", "METAL"):
			try:
				prefs.compute_device_type = kind
				prefs.get_devices()
				if any(d.type == kind for d in prefs.devices):
					for d in prefs.devices:
						d.use = True
					sc.cycles.device = "GPU"
					break
			except TypeError:
				continue

	world = bpy.data.worlds.new("ground")
	sc.world = world
	world.node_tree.nodes["Background"].inputs["Color"].default_value = lin(BG)
	world.node_tree.nodes["Background"].inputs["Strength"].default_value = 1.0

	accent = PAPER_ACCENTS[a.accent % len(PAPER_ACCENTS)]
	src = Image.open(a.figure).convert("RGB")
	W, H = src.size
	panels = lettered_panels(src, a.caption)
	stops = []
	for ref in a.focus[:MAX_STOPS]:
		p = panels.get(ref.strip().lower().strip("()"))
		if p is not None and p not in stops:
			stops.append(p)
	if not stops:
		raise SystemExit(f"none of {a.focus} is an offered panel; offered: {sorted(panels)}")

	fw, fh = FIG_W, FIG_W * H / W
	pad = 0.06
	card_w, card_h = fw + 2 * pad, fh + 2 * pad

	# The set: a slightly lifted back wall with a soft pool of light, and a
	# glossy floor the card reflects in. This is what a slide cannot do.
	wall = bpy.data.materials.new("wall")
	nt = wall.node_tree
	nt.nodes.clear()
	g = nt.nodes.new("ShaderNodeTexGradient")
	g.gradient_type = "SPHERICAL"
	mp = nt.nodes.new("ShaderNodeMapping")
	mp.inputs["Scale"].default_value = (0.22, 0.4, 1)
	tc = nt.nodes.new("ShaderNodeTexCoord")
	nt.links.new(tc.outputs["Object"], mp.inputs[0])
	nt.links.new(mp.outputs[0], g.inputs[0])
	ramp = nt.nodes.new("ShaderNodeValToRGB")
	ramp.color_ramp.elements[0].color = lin(BG)
	ramp.color_ramp.elements[1].color = lin(tuple(int(BG[i] * 0.82 + accent[i] * 0.18) for i in range(3)))
	ramp.color_ramp.elements[1].position = 0.9
	nt.links.new(g.outputs[0], ramp.inputs[0])
	em = nt.nodes.new("ShaderNodeEmission")
	nt.links.new(ramp.outputs[0], em.inputs[0])
	o = nt.nodes.new("ShaderNodeOutputMaterial")
	nt.links.new(em.outputs[0], o.inputs["Surface"])
	plane("wall", 14, 8, (0, 2.6, 0.6), wall)

	floor_z = -card_h / 2 - 0.32
	bpy.ops.mesh.primitive_plane_add(size=30, location=(0, 0, floor_z))
	bpy.context.object.data.materials.append(principled("floor", lin((14, 16, 21)), rough=0.28))

	# The card: a thin lit slab (so it casts a shadow and has an edge), with the
	# figure on its face as an unlit plane.
	bpy.ops.mesh.primitive_cube_add(size=1, location=(0, 0.012, 0))
	slab = bpy.context.object
	slab.scale = (card_w, 0.02, card_h)
	slab.data.materials.append(principled("card", lin(CARD), rough=0.6))
	plane("card_face", card_w, card_h, (0, -0.0001, 0), emission("card_face", lin(CARD)))

	# The lit rectangle and the dim amount are Value nodes in the figure's own
	# tree, so they can be keyframed like anything else.
	fig_mat = bpy.data.materials.new("figure")
	vt = fig_mat.node_tree
	vt.nodes.clear()
	values = {}
	for k, v0 in (("u0", 0.0), ("v0", 0.0), ("u1", 1.0), ("v1", 1.0), ("dim", 0.0)):
		v = vt.nodes.new("ShaderNodeValue")
		v.name = k
		v.outputs[0].default_value = v0
		values[k] = v
	figure_material(fig_mat, a.figure, {k: values[k].outputs[0] for k in ("u0", "v0", "u1", "v1")}, values["dim"].outputs[0])
	fig = plane("figure", fw, fh, (0, -0.0003, 0), fig_mat)

	white = emission("type", lin(FG))
	muted = emission("muted", lin(MUTED))
	accent_m = emission("accent", lin(accent), 1.0)
	text("title", a.title, 0.085, (-card_w / 2, -0.0003, card_h / 2 + 0.16), white, FONT_BOLD)
	text("attribution", a.attribution, 0.034, (-card_w / 2, -0.0003, -card_h / 2 - 0.05), muted, FONT_REG)
	bpy.ops.mesh.primitive_plane_add(size=1, location=(-card_w / 2 + 0.05, -0.0003, card_h / 2 + 0.035), rotation=(math.pi / 2, 0, 0))
	rule = bpy.context.object
	rule.scale = (0.1, 0.006, 1)
	rule.data.materials.append(accent_m)

	# The outline: four thin bars around the lit panel, hidden until the first move.
	bars = []
	for i in range(4):
		bpy.ops.mesh.primitive_plane_add(size=1, rotation=(math.pi / 2, 0, 0))
		b = bpy.context.object
		b.name = f"outline_{i}"
		b.data.materials.append(accent_m)
		bars.append(b)

	light_d = bpy.data.lights.new("key", "AREA")
	light_d.energy = 120
	light_d.size = 3
	lo = bpy.data.objects.new("key", light_d)
	lo.location = (0.6, -2.0, 2.2)
	lo.rotation_euler = (math.radians(55), 0, math.radians(15))
	sc.collection.objects.link(lo)

	target = bpy.data.objects.new("target", None)
	sc.collection.objects.link(target)
	cam_d = bpy.data.cameras.new("cam")
	cam_d.lens = LENS_MM
	cam_d.sensor_width = SENSOR_MM
	cam_d.dof.use_dof = True
	cam_d.dof.focus_object = target
	cam_d.dof.aperture_fstop = 2.0
	cam = bpy.data.objects.new("cam", cam_d)
	sc.collection.objects.link(cam)
	sc.camera = cam
	tr = cam.constraints.new("TRACK_TO")
	tr.target = target
	tr.track_axis = "TRACK_NEGATIVE_Z"
	tr.up_axis = "UP_Y"

	# --- timeline: the same orient / move / hold-with-drift as camera.py ------
	fps = a.fps
	frames = max(round(a.duration * fps), 1)
	sc.frame_start, sc.frame_end = 0, frames - 1
	aspect = rx / ry

	def dist_for(width: float) -> float:
		return width * LENS_MM / SENSOR_MM

	def world_box(p):
		x0, y0, x1, y1 = p.box
		return ((x0 / W - 0.5) * fw, (0.5 - y1 / H) * fh, (x1 / W - 0.5) * fw, (0.5 - y0 / H) * fh)

	# How wide a shot may get before the figure's pixels are magnified past
	# MAX_NATIVE_ZOOM on screen (the same cap as the Pillow tour).
	min_view_w = rx * fw / (W * MAX_NATIVE_ZOOM)

	def shot(p):
		x0, z0, x1, z1 = world_box(p)
		m = 0.05
		w = max((x1 - x0 + 2 * m) * 1.2, (z1 - z0 + 2 * m) * 1.2 * aspect, min_view_w)
		return ((x0 + x1) / 2, (z0 + z1) / 2, w)

	wide_w = (card_w + 0.3)
	wide = (0.0, 0.07, wide_w)

	def key_cam(f, cx, cz, w, ox=0.0, oz=0.0):
		target.location = (cx, 0, cz)
		target.keyframe_insert("location", frame=f)
		cam.location = (cx + ox, -dist_for(w), cz + oz)
		cam.keyframe_insert("location", frame=f)

	def key_rect(f, p, dim):
		if p is None:
			u0, v0, u1, v1 = 0, 0, 1, 1
		else:
			x0, y0, x1, y1 = p.box
			u0, u1, v0, v1 = x0 / W, x1 / W, 1 - y1 / H, 1 - y0 / H
		for k, val in (("u0", u0), ("v0", v0), ("u1", u1), ("v1", v1), ("dim", dim)):
			values[k].outputs[0].default_value = val
			values[k].outputs[0].keyframe_insert("default_value", frame=f)
		# Outline bars.
		if p is None:
			x0, z0, x1, z1 = -fw / 2, -fh / 2, fw / 2, fh / 2
		else:
			x0, z0, x1, z1 = world_box(p)
		m, t = 0.012, 0.0045 * (1 if dim > 0 else 0.0001)
		specs = [
			((x0 + x1) / 2, z1 + m, x1 - x0 + 2 * m + t, t),
			((x0 + x1) / 2, z0 - m, x1 - x0 + 2 * m + t, t),
			(x0 - m, (z0 + z1) / 2, t, z1 - z0 + 2 * m + t),
			(x1 + m, (z0 + z1) / 2, t, z1 - z0 + 2 * m + t),
		]
		for b, (bx, bz, sw, sh) in zip(bars, specs):
			b.location = (bx, -0.0006, bz)
			b.scale = (sw, sh, 1)
			b.keyframe_insert("location", frame=f)
			b.keyframe_insert("scale", frame=f)

	orient = min(ORIENT_SECONDS, a.duration * 0.2)
	leg = (a.duration - orient) / len(stops)
	move = min(MOVE_SECONDS, leg * 0.45)
	if leg < move + 0.6:
		stops = stops[:1]
		leg = a.duration - orient
		move = min(MOVE_SECONDS, leg * 0.45)

	# Orient: a slow push from a three-quarter angle onto the card, square-on
	# by the time the first move starts so the figure reads flat.
	key_cam(0, *wide[:2], wide[2] * 1.12, ox=-0.55, oz=0.18)
	key_rect(0, None, 0.0)
	f_orient = round(orient * fps)
	key_cam(f_orient, *wide)
	key_rect(f_orient, None, 0.0)
	for i, p in enumerate(stops):
		cx, cz, w = shot(p)
		f_move_end = round((orient + i * leg + move) * fps)
		f_leg_end = min(round((orient + (i + 1) * leg) * fps), frames - 1)
		key_cam(f_move_end, cx, cz, w)
		key_rect(f_move_end, p, 0.9)
		# The hold drifts in, and is pinned again just before the next move.
		key_cam(f_leg_end, cx, cz, w * (1 - DRIFT))
		key_rect(f_leg_end, p, 0.9)
	for o in (cam, target, *bars):
		_ease_all(o.animation_data)
	_ease_all(fig_mat.node_tree.animation_data)
	return {"frames": frames, "stops": len(stops), "panels": sorted(panels), "figure_px": [W, H]}


def _ease_all(ad) -> None:
	"""Bezier with clamped handles: eased moves that never overshoot a hold."""
	if ad is None or ad.action is None:
		return
	for fc in _fcurves(ad.action):
		for kp in fc.keyframe_points:
			kp.interpolation = "BEZIER"
			kp.handle_left_type = kp.handle_right_type = "AUTO_CLAMPED"


def _fcurves(action):
	"""Blender 5 keeps F-curves in layered action channelbags; 4.x on the action."""
	if hasattr(action, "fcurves") and len(getattr(action, "fcurves", [])):
		return list(action.fcurves)
	out = []
	for layer in getattr(action, "layers", []):
		for strip in layer.strips:
			for bag in getattr(strip, "channelbags", []):
				out.extend(bag.fcurves)
	return out


def main() -> None:
	a = args()
	t0 = time.time()
	info = build(a)
	t_build = time.time() - t0
	sc = bpy.context.scene
	if a.frames:
		sc.frame_end = min(sc.frame_end, a.frames - 1)
	if a.save_blend:
		bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(a.save_blend))

	tmp = Path(tempfile.mkdtemp(prefix="bltour_"))
	sc.render.image_settings.file_format = "PNG"
	sc.render.filepath = str(tmp / "f_")
	stamps: list[float] = []
	bpy.app.handlers.render_post.append(lambda *_: stamps.append(time.time()))
	t1 = time.time()
	bpy.ops.render.render(animation=True)
	t_render = time.time() - t1
	n = sc.frame_end - sc.frame_start + 1
	per = [b - a_ for a_, b in zip([t1, *stamps[:-1]], stamps)]

	out = Path(a.out)
	out.parent.mkdir(parents=True, exist_ok=True)
	subprocess.run(
		["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-framerate", str(a.fps),
		 "-start_number", "0", "-i", str(tmp / "f_%04d.png"),
		 "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p", str(out)],
		check=True,
	)  # fmt: skip
	probe = subprocess.run(
		["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_frames",
		 "-show_entries", "stream=nb_read_frames,duration", "-of", "json", str(out)],
		capture_output=True, text=True, check=True,
	)  # fmt: skip
	st = json.loads(probe.stdout)["streams"][0]
	shutil.rmtree(tmp, ignore_errors=True)
	report = {
		"blender": bpy.app.version_string,
		"engine": sc.render.engine,
		"device": sc.cycles.device if sc.render.engine == "CYCLES" else "gpu-api",
		"samples": a.samples,
		"resolution": a.res,
		"target_seconds": a.duration,
		"frames_target": info["frames"],
		"frames_rendered": n,
		"frames_in_file": int(st["nb_read_frames"]),
		"file_seconds": float(st["duration"]),
		"build_seconds": round(t_build, 2),
		"render_seconds": round(t_render, 2),
		"first_frame_seconds": round(per[0], 2) if per else None,
		"steady_seconds_per_frame": round(sum(per[1:]) / max(len(per) - 1, 1), 3) if len(per) > 1 else None,
		**{k: info[k] for k in ("stops", "panels", "figure_px")},
	}
	Path(str(out) + ".json").write_text(json.dumps(report, indent=2))
	print(json.dumps(report, indent=2))


if __name__ == "__main__":
	main()
