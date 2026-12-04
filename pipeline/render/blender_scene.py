"""The Blender side of Stage 8's Blender clips. Runs inside Blender's Python.

This file is executed by a *separate* interpreter - a Python with the `bpy`
module (`pip install bpy==5.3.0`, Python 3.13) or the Blender binary with
`-b -P` - never imported by the pipeline, whose Python cannot load `bpy`. So it
imports nothing from `pipeline/`: the pipeline works out everything that needs
its own code (panel boxes, fonts, colours, the measured duration) and hands it
over as one JSON spec. See `render/blender.py` for that side, and
`spikes/blender_figure_tour.py` for the measurements that justified it.

    python blender_scene.py --spec spec.json

Writes `frame_0000.png` ... into `spec["frames_dir"]`, exactly
`round(duration * fps)` of them, and nothing else. Encoding, the frame count
check and every fallback live on the pipeline side.

Three kinds. `figure`: the paper figure on a card in a lit set. With panel
boxes it is the D50 tour (orient, then a move and a drifting hold per panel,
the rest dimmed, an accent outline); without, a slow push-in on the whole
figure. Timing constants are `render/camera.py`'s, so the two read alike.
`chapter`: a paper's title card (D50) with the slab and number built in 3D.
`opener`: the series title (D51) over its artwork, with the papers in 3D.
"""

from __future__ import annotations

import json
import math
import os
import random
import sys

import bpy
import mathutils

ORIENT_SECONDS = 1.1
MOVE_SECONDS = 0.9
DRIFT = 0.025
MAX_NATIVE_ZOOM = 1.8
# How far a lit panel's surroundings sink toward the ground. Mixed in linear
# light, so 0.9 still reads mid-grey; this is what reads as "dimmed".
DIM = 0.97

FIG_W = 1.6  # metres; only ratios matter
LENS_MM = 50.0
SENSOR_MM = 36.0


def lin(c, a: float = 1.0) -> tuple[float, float, float, float]:
	"""sRGB 0-255 to linear floats. With the view transform on Standard this
	round-trips, so the palette lands on screen as the slides draw it."""

	def ch(v: float) -> float:
		v /= 255.0
		return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4

	return (ch(c[0]), ch(c[1]), ch(c[2]), a)


# --- building blocks ----------------------------------------------------------


def emission(name: str, colour) -> bpy.types.Material:
	m = bpy.data.materials.new(name)
	nt = m.node_tree
	nt.nodes.clear()
	e = nt.nodes.new("ShaderNodeEmission")
	e.inputs["Color"].default_value = colour
	o = nt.nodes.new("ShaderNodeOutputMaterial")
	nt.links.new(e.outputs[0], o.inputs["Surface"])
	return m


def principled(name: str, colour, rough: float) -> bpy.types.Material:
	m = bpy.data.materials.new(name)
	b = m.node_tree.nodes.get("Principled BSDF")
	b.inputs["Base Color"].default_value = colour
	b.inputs["Roughness"].default_value = rough
	return m


def upright_plane(name: str, w: float, h: float, loc, mat) -> bpy.types.Object:
	"""A plane standing in the XZ plane, facing the camera at -Y."""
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
	if font and os.path.exists(font):  # else Blender's built-in face
		cu.font = bpy.data.fonts.load(font)
	cu.align_x = "LEFT"
	cu.align_y = "TOP"
	o = bpy.data.objects.new(name, cu)
	o.location = loc
	o.rotation_euler = (math.pi / 2, 0, 0)
	o.data.materials.append(mat)
	bpy.context.collection.objects.link(o)
	return o


def figure_material(path: str, ground) -> tuple[bpy.types.Material, dict]:
	"""The figure, unlit, with everything outside a lit rectangle pulled toward
	the ground by `dim`. The rectangle and `dim` are Value nodes in the same
	tree, so they keyframe like anything else. Unlit so no light greys an axis."""
	m = bpy.data.materials.new("figure")
	nt = m.node_tree
	nt.nodes.clear()
	n, ln = nt.nodes, nt.links
	values = {}
	for k, v0 in (("u0", 0.0), ("v0", 0.0), ("u1", 1.0), ("v1", 1.0), ("dim", 0.0)):
		v = n.new("ShaderNodeValue")
		v.name = k
		v.outputs[0].default_value = v0
		values[k] = v.outputs[0]

	tex = n.new("ShaderNodeTexImage")
	tex.image = bpy.data.images.load(os.path.abspath(path))
	tex.interpolation = "Cubic"
	uv = n.new("ShaderNodeTexCoord")
	sep = n.new("ShaderNodeSeparateXYZ")
	ln.new(uv.outputs["UV"], sep.inputs[0])

	def op(kind, a, b):
		node = n.new("ShaderNodeMath")
		node.operation = kind
		ln.new(a, node.inputs[0])
		ln.new(b, node.inputs[1])
		return node.outputs[0]

	inside_u = op(
		"MULTIPLY",
		op("GREATER_THAN", sep.outputs["X"], values["u0"]),
		op("LESS_THAN", sep.outputs["X"], values["u1"]),
	)
	inside_v = op(
		"MULTIPLY",
		op("GREATER_THAN", sep.outputs["Y"], values["v0"]),
		op("LESS_THAN", sep.outputs["Y"], values["v1"]),
	)
	outside = n.new("ShaderNodeMath")
	outside.operation = "SUBTRACT"
	outside.inputs[0].default_value = 1.0
	ln.new(op("MULTIPLY", inside_u, inside_v), outside.inputs[1])
	fac = op("MULTIPLY", outside.outputs[0], values["dim"])

	mix = n.new("ShaderNodeMix")
	mix.data_type = "RGBA"
	ln.new(fac, mix.inputs[0])
	ln.new(tex.outputs["Color"], mix.inputs[6])
	mix.inputs[7].default_value = ground
	em = n.new("ShaderNodeEmission")
	ln.new(mix.outputs[2], em.inputs["Color"])
	out = n.new("ShaderNodeOutputMaterial")
	ln.new(em.outputs[0], out.inputs["Surface"])
	return m, values


def fcurves(action):
	"""Blender 5 keeps F-curves in layered action channelbags; 4.x on the action."""
	if len(getattr(action, "fcurves", []) or []):
		return list(action.fcurves)
	found = []
	for layer in getattr(action, "layers", []):
		for strip in layer.strips:
			for bag in getattr(strip, "channelbags", []):
				found.extend(bag.fcurves)
	return found


def ease(ad) -> None:
	"""Bezier with clamped handles: eased moves that never overshoot a hold."""
	if ad is None or ad.action is None:
		return
	for fc in fcurves(ad.action):
		for kp in fc.keyframe_points:
			kp.interpolation = "BEZIER"
			kp.handle_left_type = kp.handle_right_type = "AUTO_CLAMPED"


# --- scene setup ----------------------------------------------------------------


def setup(spec: dict) -> bpy.types.Scene:
	bpy.ops.wm.read_factory_settings(use_empty=True)
	sc = bpy.context.scene
	sc.render.resolution_x, sc.render.resolution_y = spec["width"], spec["height"]
	sc.render.resolution_percentage = 100
	sc.render.fps = spec["fps"]
	# Standard, not AgX: the palette's contrast ratios (D36, D50) are measured in
	# sRGB, and AgX would quietly desaturate every accent.
	sc.view_settings.view_transform = "Standard"
	sc.view_settings.look = "None"
	sc.render.engine = "BLENDER_EEVEE"
	sc.eevee.taa_render_samples = spec.get("samples", 16)
	sc.eevee.use_raytracing = True
	world = bpy.data.worlds.new("ground")
	sc.world = world
	world.node_tree.nodes["Background"].inputs["Color"].default_value = lin(spec["palette"]["bg"])
	return sc


def set_and_lights(spec: dict, card_h: float, accent) -> None:
	"""A slightly lifted back wall with a soft pool of the chapter colour, and a
	glossy floor the card reflects in. This is what a slide cannot do."""
	bg = spec["palette"]["bg"]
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
	ramp.color_ramp.elements[0].color = lin(bg)
	ramp.color_ramp.elements[1].color = lin([bg[i] * 0.82 + accent[i] * 0.18 for i in range(3)])
	ramp.color_ramp.elements[1].position = 0.9
	nt.links.new(g.outputs[0], ramp.inputs[0])
	em = nt.nodes.new("ShaderNodeEmission")
	nt.links.new(ramp.outputs[0], em.inputs[0])
	o = nt.nodes.new("ShaderNodeOutputMaterial")
	nt.links.new(em.outputs[0], o.inputs["Surface"])
	upright_plane("wall", 14, 8, (0, 2.6, 0.6), wall)

	bpy.ops.mesh.primitive_plane_add(size=30, location=(0, 0, -card_h / 2 - 0.32))
	bpy.context.object.data.materials.append(principled("floor", lin((14, 16, 21)), 0.28))

	key = bpy.data.lights.new("key", "AREA")
	key.energy = 120
	key.size = 3
	lo = bpy.data.objects.new("key", key)
	lo.location = (0.6, -2.0, 2.2)
	lo.rotation_euler = (math.radians(55), 0, math.radians(15))
	bpy.context.scene.collection.objects.link(lo)


def camera_rig(sc):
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
	return cam, target


# --- the figure scene -----------------------------------------------------------


def build_figure(spec: dict) -> int:
	sc = setup(spec)
	pal = spec["palette"]
	accent = spec["accent"]
	W, H = spec["figure_px"]
	boxes = [tuple(b) for b in spec.get("boxes", [])]
	fps, duration = spec["fps"], spec["duration"]
	rx, ry = spec["width"], spec["height"]

	fw, fh = FIG_W, FIG_W * H / W
	pad = 0.06
	card_w, card_h = fw + 2 * pad, fh + 2 * pad
	set_and_lights(spec, card_h, accent)

	# The card: a thin lit slab, so it casts a shadow and has an edge, with the
	# figure unlit on its face.
	bpy.ops.mesh.primitive_cube_add(size=1, location=(0, 0.012, 0))
	slab = bpy.context.object
	slab.scale = (card_w, 0.02, card_h)
	slab.data.materials.append(principled("card", lin(pal["card"]), 0.6))
	upright_plane(
		"card_face", card_w, card_h, (0, -0.0001, 0), emission("card_face", lin(pal["card"]))
	)
	fig_mat, values = figure_material(spec["figure"], lin(pal["bg"]))
	upright_plane("figure", fw, fh, (0, -0.0003, 0), fig_mat)

	accent_m = emission("accent", lin(accent))
	if spec.get("title"):
		text(
			"title",
			spec["title"],
			0.085,
			(-card_w / 2, -0.0003, card_h / 2 + 0.16),
			emission("type", lin(pal["fg"])),
			spec["fonts"]["bold"],
		)
		bpy.ops.mesh.primitive_plane_add(
			size=1,
			location=(-card_w / 2 + 0.05, -0.0003, card_h / 2 + 0.035),
			rotation=(math.pi / 2, 0, 0),
		)
		rule = bpy.context.object
		rule.scale = (0.1, 0.006, 1)
		rule.data.materials.append(accent_m)
	if spec.get("attribution"):
		text(
			"attribution",
			spec["attribution"],
			0.034,
			(-card_w / 2, -0.0003, -card_h / 2 - 0.05),
			emission("muted", lin(pal["muted"])),
			spec["fonts"]["regular"],
		)

	bars = []
	for i in range(4):
		bpy.ops.mesh.primitive_plane_add(size=1, rotation=(math.pi / 2, 0, 0))
		b = bpy.context.object
		b.name = f"outline_{i}"
		b.data.materials.append(accent_m)
		bars.append(b)

	cam, target = camera_rig(sc)
	frames = max(round(duration * fps), 1)
	sc.frame_start, sc.frame_end = 0, frames - 1
	last = frames - 1

	def world_box(b):
		x0, y0, x1, y1 = b
		return ((x0 / W - 0.5) * fw, (0.5 - y1 / H) * fh, (x1 / W - 0.5) * fw, (0.5 - y0 / H) * fh)

	# Never wider than the figure's own pixels allow: the Pillow tour's cap.
	min_view_w = rx * fw / (W * MAX_NATIVE_ZOOM)

	def shot(b):
		x0, z0, x1, z1 = world_box(b)
		m = 0.05
		w = max((x1 - x0 + 2 * m) * 1.2, (z1 - z0 + 2 * m) * 1.2 * rx / ry, min_view_w)
		return ((x0 + x1) / 2, (z0 + z1) / 2, w)

	wide = (0.0, 0.07, card_w + 0.3)

	def key_cam(f, cx, cz, w, ox=0.0, oz=0.0):
		target.location = (cx, 0, cz)
		target.keyframe_insert("location", frame=f)
		cam.location = (cx + ox, -w * LENS_MM / SENSOR_MM, cz + oz)
		cam.keyframe_insert("location", frame=f)

	def key_lit(f, b, dim):
		if b is None:
			u0, v0, u1, v1 = 0, 0, 1, 1
			x0, z0, x1, z1 = -fw / 2, -fh / 2, fw / 2, fh / 2
		else:
			u0, u1, v0, v1 = b[0] / W, b[2] / W, 1 - b[3] / H, 1 - b[1] / H
			x0, z0, x1, z1 = world_box(b)
		for k, val in (("u0", u0), ("v0", v0), ("u1", u1), ("v1", v1), ("dim", dim)):
			values[k].default_value = val
			values[k].keyframe_insert("default_value", frame=f)
		m, t = 0.012, (0.0045 if dim > 0 else 0.000001)
		edges = [
			((x0 + x1) / 2, z1 + m, x1 - x0 + 2 * m + t, t),
			((x0 + x1) / 2, z0 - m, x1 - x0 + 2 * m + t, t),
			(x0 - m, (z0 + z1) / 2, t, z1 - z0 + 2 * m + t),
			(x1 + m, (z0 + z1) / 2, t, z1 - z0 + 2 * m + t),
		]
		for bar, (bx, bz, sw, sh) in zip(bars, edges, strict=True):
			bar.location = (bx, -0.0006, bz)
			bar.scale = (sw, sh, 1)
			bar.keyframe_insert("location", frame=f)
			bar.keyframe_insert("scale", frame=f)

	# Orient: a slow push from a three-quarter angle, square-on by the time the
	# first move starts so the figure reads flat.
	orient = min(ORIENT_SECONDS, duration * 0.2)
	key_cam(0, wide[0], wide[1], wide[2] * 1.12, ox=-0.55, oz=0.18)
	key_lit(0, None, 0.0)
	f_orient = min(round(orient * fps), last)
	key_cam(f_orient, *wide)
	key_lit(f_orient, None, 0.0)

	if boxes:
		leg = (duration - orient) / len(boxes)
		move = min(MOVE_SECONDS, leg * 0.45)
		if leg < move + 0.6:
			boxes = boxes[:1]
			leg = duration - orient
			move = min(MOVE_SECONDS, leg * 0.45)
		for i, b in enumerate(boxes):
			cx, cz, w = shot(b)
			f_move = min(round((orient + i * leg + move) * fps), last)
			f_end = min(round((orient + (i + 1) * leg) * fps), last)
			key_cam(f_move, cx, cz, w)
			key_lit(f_move, b, DIM)
			if f_end > f_move:
				key_cam(f_end, cx, cz, w * (1 - DRIFT))
				key_lit(f_end, b, DIM)
	elif last > f_orient:
		# No panel to visit: keep drifting in on the whole figure.
		key_cam(last, wide[0], wide[1], wide[2] * 0.9)

	for o in (cam, target, *bars):
		ease(o.animation_data)
	ease(fig_mat.node_tree.animation_data)
	return frames


# --- the chapter card -----------------------------------------------------------

CHAPTER_W = 3.2  # metres across the frame when the camera is square-on
SLAB_FRAC = 0.30  # of the frame, as the Pillow chapter card (D50)
TYPE_IN = 0.35  # seconds: when the title starts to rise in
TYPE_RISE = 0.5


def fading(name: str, colour) -> tuple[bpy.types.Material, bpy.types.NodeSocket]:
	"""Unlit colour whose opacity is a keyframable Value node."""
	m = bpy.data.materials.new(name)
	if hasattr(m, "surface_render_method"):
		m.surface_render_method = "BLENDED"
	nt = m.node_tree
	nt.nodes.clear()
	a = nt.nodes.new("ShaderNodeValue")
	a.outputs[0].default_value = 1.0
	e = nt.nodes.new("ShaderNodeEmission")
	e.inputs["Color"].default_value = colour
	t = nt.nodes.new("ShaderNodeBsdfTransparent")
	mx = nt.nodes.new("ShaderNodeMixShader")
	nt.links.new(a.outputs[0], mx.inputs[0])
	nt.links.new(t.outputs[0], mx.inputs[1])
	nt.links.new(e.outputs[0], mx.inputs[2])
	o = nt.nodes.new("ShaderNodeOutputMaterial")
	nt.links.new(mx.outputs[0], o.inputs["Surface"])
	return m, a.outputs[0]


def fit(o: bpy.types.Object, max_w: float, max_h: float) -> None:
	"""Shrink a text object until it fits a box. Its text box wraps the lines,
	so only the height needs checking once the width is set."""
	cu = o.data
	for _ in range(40):
		# The box is in world units whatever `size` is. `dimensions` is in the
		# object's own axes, and the text stands upright, so its height is y.
		cu.text_boxes[0].width = max_w
		bpy.context.view_layer.update()
		if o.dimensions.y <= max_h and o.dimensions.x <= max_w * 1.001:
			return
		cu.size *= 0.92


def build_chapter(spec: dict) -> int:
	"""A paper's chapter card (D50), built rather than drawn.

	The slab of the paper's colour is a real block, the chapter number is cut
	out of it in relief and catches the key light as the camera swings round
	square-on, and the title rises in beside it. Ends on the same composition
	as the Pillow card, so the cut to the first content scene reads the same.
	"""
	sc = setup(spec)
	pal = spec["palette"]
	accent = spec["accent"]
	fps, duration = spec["fps"], spec["duration"]
	rx, ry = spec["width"], spec["height"]
	fw, fh = CHAPTER_W, CHAPTER_W * ry / rx
	left = -fw / 2

	sc.world.node_tree.nodes["Background"].inputs["Color"].default_value = lin(pal["bg"])
	wall = upright_plane("wall", fw * 4, fh * 4, (0, 0.4, 0), emission("wall", lin(pal["bg"])))
	wall.name = "wall"
	bpy.ops.mesh.primitive_plane_add(size=30, location=(0, 0, -fh / 2 - 0.15))
	bpy.context.object.data.materials.append(principled("floor", lin((14, 16, 21)), 0.25))

	# The slab runs off the left of frame and stands a little proud of the wall.
	slab_w = fw * SLAB_FRAC
	depth = 0.35
	bpy.ops.mesh.primitive_cube_add(size=1)
	slab = bpy.context.object
	slab.name = "slab"
	slab.scale = (slab_w + 2.0, depth, fh + 0.75)
	slab.location = (left + slab_w - (slab_w + 2.0) / 2, 0.4 - depth / 2, 0.3 - 0.15)
	slab.data.materials.append(principled("slab", lin(accent), 0.55))
	slab_front = 0.4 - depth

	ink = [accent[i] * 0.18 + pal["bg"][i] * 0.82 for i in range(3)]
	ink_m = principled("ink", lin(ink), 0.35)
	num = text(
		"number",
		spec.get("number", "01"),
		fh * 0.42,
		(left + slab_w * 0.1, slab_front, -fh / 2 + fh * 0.48),
		ink_m,
		spec["fonts"]["bold"],
	)
	num.data.extrude = 0.03
	num.data.bevel_depth = 0.006
	num.data.bevel_resolution = 3
	num.location.y = slab_front - 0.03
	bpy.context.view_layer.update()
	# Centre it across the slab, the way the card does.
	num.location.x = left + (slab_w - num.dimensions.x) / 2
	# A TOP-aligned line box starts above the glyphs; measure the digits' own top.
	ink_top = max((num.matrix_world @ mathutils.Vector(c)).z for c in num.bound_box)
	kick = text(
		"kicker",
		spec.get("kicker", "PAPER"),
		fh * 0.032,
		(num.location.x + 0.02, slab_front - 0.001, ink_top + fh * 0.06),
		emission("kicker", lin(ink)),
		spec["fonts"]["bold"],
	)
	kick.data.space_character = 1.5

	margin = fw * 0.06
	x0 = left + slab_w + fw * 0.05
	box_w = fw / 2 - margin - x0
	title_m, title_a = fading("title", lin(pal["fg"]))
	title = text(
		"title", spec.get("title", ""), fh * 0.13, (x0, -0.001, 0), title_m, spec["fonts"]["bold"]
	)
	title.data.space_line = 0.92
	fit(title, box_w, fh * 0.5)
	bpy.context.view_layer.update()
	th = title.dimensions.y
	sub = None
	sh = 0.0
	if spec.get("subtitle"):
		sub_m, sub_a = fading("subtitle", lin(pal["muted"]))
		sub = text(
			"subtitle",
			spec["subtitle"],
			fh * 0.042,
			(x0, -0.001, 0),
			sub_m,
			spec["fonts"]["regular"],
		)
		fit(sub, box_w, fh * 0.1)
		bpy.context.view_layer.update()
		sh = sub.dimensions.y + fh * 0.04
	top = (th + sh) / 2 + fh * 0.02
	title.location.z = top
	if sub is not None:
		sub.location.z = top - th - fh * 0.04

	key = bpy.data.lights.new("key", "AREA")
	key.energy = 90
	key.size = 2.5
	lo = bpy.data.objects.new("key", key)
	lo.location = (1.4, -2.2, 1.6)
	lo.rotation_euler = (math.radians(60), 0, math.radians(35))
	sc.collection.objects.link(lo)
	rim = bpy.data.lights.new("rim", "AREA")
	rim.energy = 40
	rim.size = 1.0
	ro = bpy.data.objects.new("rim", rim)
	ro.location = (left + slab_w + 0.6, -0.8, 1.2)
	ro.rotation_euler = (math.radians(70), 0, math.radians(60))
	sc.collection.objects.link(ro)

	cam, target = camera_rig(sc)
	cam.data.dof.aperture_fstop = 4.0
	frames = max(round(duration * fps), 1)
	sc.frame_start, sc.frame_end = 0, frames - 1
	last = frames - 1
	dist = fw * LENS_MM / SENSOR_MM

	def key_cam(f, cx, cz, d, ox=0.0, oz=0.0, tx=None):
		target.location = (cx if tx is None else tx, 0, cz)
		target.keyframe_insert("location", frame=f)
		cam.location = (cx + ox, -d, cz + oz)
		cam.keyframe_insert("location", frame=f)

	settle = min(1.4, duration * 0.4)
	f_settle = min(round(settle * fps), last)
	# From low and to the left, looking along the slab at the number's relief.
	key_cam(0, left + slab_w * 0.5, -fh * 0.05, dist * 0.72, ox=-0.9, oz=-0.25)
	key_cam(f_settle, 0, 0, dist)
	if last > f_settle:
		key_cam(last, 0, 0, dist * 0.97)

	def key_type(o, a, start):
		z = o.location.z
		f0 = min(round(start * fps), last)
		f1 = min(round((start + TYPE_RISE) * fps), last)
		a.default_value = 0.0
		a.keyframe_insert("default_value", frame=f0)
		o.location.z = z - fh * 0.03
		o.keyframe_insert("location", frame=f0)
		a.default_value = 1.0
		a.keyframe_insert("default_value", frame=max(f1, f0))
		o.location.z = z
		o.keyframe_insert("location", frame=max(f1, f0))

	key_type(title, title_a, TYPE_IN)
	if sub is not None:
		key_type(sub, sub_a, TYPE_IN + 0.3)

	for o in (cam, target, title, *([sub] if sub else [])):
		ease(o.animation_data)
	for m in (title_m, *([sub.data.materials[0]] if sub else [])):
		ease(m.node_tree.animation_data)
	return frames


# --- the opener -----------------------------------------------------------------

PAPERS = 170  # sheets in the swirl
OPENER_FADE = 0.45  # seconds up from black, as `render/opener.py`


def linear(ad) -> None:
	if ad is None or ad.action is None:
		return
	for fc in fcurves(ad.action):
		for kp in fc.keyframe_points:
			kp.interpolation = "LINEAR"


def build_opener(spec: dict) -> int:
	"""The series opener (D51), with the artwork's storm of papers made real.

	The generated artwork stays as the far backdrop, and in front of it a few
	hundred sheets spiral out of a bright core, so the camera's push gives true
	parallax instead of a zoom on a still. The title lands on the dark left the
	way the Pillow opener's does: line by line, then the accent rule and kicker.
	"""
	sc = setup(spec)
	pal = spec["palette"]
	accent = spec["accent"]
	fps, duration = spec["fps"], spec["duration"]
	rx, ry = spec["width"], spec["height"]
	fw, fh = CHAPTER_W, CHAPTER_W * ry / rx
	left = -fw / 2
	dist = fw * LENS_MM / SENSOR_MM
	frames = max(round(duration * fps), 1)
	sc.frame_start, sc.frame_end = 0, frames - 1
	last = frames - 1
	sc.world.node_tree.nodes["Background"].inputs["Color"].default_value = (0, 0, 0, 1)

	# The artwork, far back: covers the frame at its depth with room to push.
	art_y = 4.0
	if spec.get("artwork") and os.path.exists(spec["artwork"]):
		aw, ah = spec.get("artwork_px", [16, 9])
		cover = (dist + art_y) * SENSOR_MM / LENS_MM * 1.12
		w, h = (
			(cover, cover * ah / aw)
			if aw / ah <= rx / ry
			else (cover * ry / rx * aw / ah, cover * ry / rx)
		)
		w, h = max(w, cover), max(h, cover * ry / rx)
		m = bpy.data.materials.new("artwork")
		nt = m.node_tree
		nt.nodes.clear()
		tex = nt.nodes.new("ShaderNodeTexImage")
		tex.image = bpy.data.images.load(os.path.abspath(spec["artwork"]))
		em = nt.nodes.new("ShaderNodeEmission")
		em.inputs["Strength"].default_value = 0.55
		nt.links.new(tex.outputs["Color"], em.inputs["Color"])
		o = nt.nodes.new("ShaderNodeOutputMaterial")
		nt.links.new(em.outputs[0], o.inputs["Surface"])
		upright_plane("artwork", w, h, (fw * 0.12, art_y, 0), m)

	# The core: where the papers come from, on the artwork's own bright point.
	core = mathutils.Vector((fw * 0.26, 1.6, 0.02))
	glow = bpy.data.lights.new("glow", "POINT")
	glow.energy = 60
	glow.color = lin(accent)[:3]
	go = bpy.data.objects.new("glow", glow)
	go.location = core
	sc.collection.objects.link(go)

	rng = random.Random(51)
	sheet = principled("sheet", lin((236, 238, 245)), 0.45)
	b = sheet.node_tree.nodes.get("Principled BSDF")
	b.inputs["Emission Color"].default_value = lin((150, 170, 255))
	b.inputs["Emission Strength"].default_value = 0.25
	bpy.ops.mesh.primitive_plane_add(size=1)
	proto = bpy.context.object
	proto.scale = (0.085, 0.11, 1)
	proto.data.materials.append(sheet)
	papers = []
	for i in range(PAPERS):
		o = proto if i == 0 else proto.copy()
		if i:
			sc.collection.objects.link(o)
		ang = rng.uniform(-math.pi * 0.85, math.pi * 0.85)  # mostly away from the type
		toward = rng.uniform(0.0, 1.0)
		r0 = rng.uniform(0.08, 1.9)
		speed = rng.uniform(0.25, 0.75)
		swirl = rng.uniform(0.25, 0.6)

		def at(t, ang=ang, toward=toward, r0=r0, speed=speed, swirl=swirl):
			r = r0 + speed * t
			a = ang + swirl * t
			return core + mathutils.Vector(
				(math.cos(a) * r, -toward * r * 0.9, math.sin(a) * r * 0.62)
			)

		rot0 = [rng.uniform(-math.pi, math.pi) for _ in range(3)]
		spin = [rng.uniform(-1.4, 1.4) for _ in range(3)]
		for f, t in ((0, 0.0), (last, duration)):
			o.location = at(t)
			o.rotation_euler = [r + sp * t for r, sp in zip(rot0, spin, strict=True)]
			o.keyframe_insert("location", frame=f)
			o.keyframe_insert("rotation_euler", frame=f)
		papers.append(o)

	# The title: lit, extruded type on the dark left.
	words = (spec.get("title") or "ML Papers of the Day").split()
	cut = words.index("of") if "of" in words[1:] else max(len(words) // 2, 1)
	lines = [" ".join(words[:cut]), " ".join(words[cut:])]
	size = fh * 0.15
	lead = size * 1.05
	x0 = left + fw * 0.085  # the push widens the frame's left margin away
	z_top = (lead * len(lines)) / 2 + fh * 0.05
	type_objs = []
	for i, line in enumerate(lines):
		# Unlit, like every other piece of type in the set: lit type read grey.
		m, alpha = fading(f"type_{i}", lin(pal["fg"]))
		t = text(f"line_{i}", line, size, (x0, -0.02, z_top - i * lead), m, spec["fonts"]["bold"])
		t0 = 0.35 + 0.3 * i
		f0, f1 = min(round(t0 * fps), last), min(round((t0 + 0.35) * fps), last)
		z = t.location.z
		alpha.default_value = 0.0
		alpha.keyframe_insert("default_value", frame=f0)
		t.location.z = z - fh * 0.022
		t.keyframe_insert("location", frame=f0)
		alpha.default_value = 1.0
		alpha.keyframe_insert("default_value", frame=max(f1, f0))
		t.location.z = z
		t.keyframe_insert("location", frame=max(f1, f0))
		type_objs.append((t, m))

	# The rule wipes in under the title, then the kicker.
	rule_z = z_top - lead * len(lines) - fh * 0.03
	rule_w = fw * 0.115
	bpy.ops.mesh.primitive_plane_add(size=1, rotation=(math.pi / 2, 0, 0))
	rule = bpy.context.object
	rule.data.materials.append(emission("rule", lin(accent)))
	fr0, fr1 = min(round(1.0 * fps), last), min(round(1.4 * fps), last)
	for f, w in ((fr0, 0.0001), (max(fr1, fr0), rule_w)):
		rule.scale = (w, fh * 0.0093, 1)
		rule.location = (x0 + w / 2, -0.02, rule_z)
		rule.keyframe_insert("scale", frame=f)
		rule.keyframe_insert("location", frame=f)
	kick_m = None
	if spec.get("kicker"):
		kick_m, kick_a = fading("kicker", lin(accent))
		k = text(
			"kicker",
			spec["kicker"].upper(),
			fh * 0.03,
			(x0, -0.02, rule_z - fh * 0.04),
			kick_m,
			spec["fonts"]["bold"],
		)
		k.data.space_character = 1.4
		kick_a.default_value = 0.0
		kick_a.keyframe_insert("default_value", frame=fr0)
		kick_a.default_value = 1.0
		kick_a.keyframe_insert("default_value", frame=max(fr1, fr0))

	key = bpy.data.lights.new("key", "AREA")
	key.energy = 70
	key.size = 3
	lo = bpy.data.objects.new("key", key)
	lo.location = (-0.6, -2.4, 1.6)
	lo.rotation_euler = (math.radians(58), 0, math.radians(-12))
	sc.collection.objects.link(lo)

	cam, target = camera_rig(sc)
	cam.data.dof.aperture_fstop = 5.6
	target.location = (0, 0, 0)
	for f, d, x in ((0, dist * 1.03, -0.02), (last, dist * 0.95, 0.05)):
		cam.location = (x, -d, 0.03)
		target.location = (x * 0.6, 0, 0)
		cam.keyframe_insert("location", frame=f)
		target.keyframe_insert("location", frame=f)

	# Up from black: a sheet in front of the lens that fades out.
	veil_m, veil_a = fading("veil", (0, 0, 0, 1))
	bpy.ops.mesh.primitive_plane_add(size=1)
	veil = bpy.context.object
	veil.data.materials.append(veil_m)
	veil.parent = cam
	veil.location = (0, 0, -0.2)
	veil.scale = (1, 1, 1)
	fv = min(round(OPENER_FADE * fps), last)
	veil_a.default_value = 1.0
	veil_a.keyframe_insert("default_value", frame=0)
	veil_a.default_value = 0.0
	veil_a.keyframe_insert("default_value", frame=max(fv, 1) if last >= 1 else 0)

	for o in papers:
		linear(o.animation_data)
	ease(cam.animation_data)
	ease(target.animation_data)
	for t, m in type_objs:
		ease(t.animation_data)
		ease(m.node_tree.animation_data)
	ease(rule.animation_data)
	if kick_m is not None:
		ease(kick_m.node_tree.animation_data)
	ease(veil_m.node_tree.animation_data)
	return frames


KINDS = {"figure": build_figure, "chapter": build_chapter, "opener": build_opener}


def main() -> None:
	argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else sys.argv[1:]
	with open(argv[argv.index("--spec") + 1]) as f:
		spec = json.load(f)
	frames = KINDS[spec["kind"]](spec)
	sc = bpy.context.scene
	os.makedirs(spec["frames_dir"], exist_ok=True)
	sc.render.image_settings.file_format = "PNG"
	sc.render.filepath = os.path.join(spec["frames_dir"], "frame_")
	bpy.ops.render.render(animation=True)
	print(json.dumps({"frames": frames}))


if __name__ == "__main__":
	main()
