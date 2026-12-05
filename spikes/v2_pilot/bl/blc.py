"""Shared helpers for the pilot's Blender shots (bpy 5.3). Each shot script builds a
scene, registers per-frame callbacks for text that changes, and calls render()."""
import argparse, json, math, os, random, subprocess, sys
import bpy
from mathutils import Vector

FPS = 30
HERE = os.path.dirname(os.path.abspath(__file__))
FONT_PATH = "/usr/share/fonts/opentype/inter/Inter-SemiBold.otf"
FONT_PATH_REG = "/usr/share/fonts/opentype/inter/Inter-Regular.otf"

BG = "#161A21"; FG = "#E9EDF3"; DIM = "#929CAA"; BLUE = "#7AA2F7"; AMBER = "#C98B3F"
AMBER_T = "#E8C79A"; RED = "#F7768E"; PURPLE = "#BB9AF7"; CYAN = "#7DCFFF"

_callbacks = []


def lin(h):
    h = h.lstrip("#")
    return tuple(((int(h[i:i + 2], 16) / 255) ** 2.2) for i in (0, 2, 4)) + (1.0,)


def f_(t):
    """seconds -> frame number (scene starts at frame 1)."""
    return int(round(t * FPS)) + 1


def args():
    p = argparse.ArgumentParser()
    p.add_argument("--out", required=True)
    p.add_argument("--scale", type=int, default=100, help="resolution percent")
    p.add_argument("--samples", type=int, default=16)
    p.add_argument("--frames", default="", help="comma list of seconds to render as stills (preview)")
    p.add_argument("--title1", default=""); p.add_argument("--sub1", default="")
    p.add_argument("--title2", default=""); p.add_argument("--sub2", default="")
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    return p.parse_args(argv)


def timing(beat):
    return json.load(open(os.path.join(HERE, "..", "timing.json")))[beat]


def reset(bg=BG, world_strength=1.0):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    for eng in ("BLENDER_EEVEE", "BLENDER_EEVEE_NEXT"):
        try:
            sc.render.engine = eng
            break
        except TypeError:
            pass
    sc.render.fps = FPS
    sc.render.resolution_x, sc.render.resolution_y = 1920, 1080
    sc.view_settings.view_transform = "Standard"
    w = bpy.data.worlds.new("w"); sc.world = w
    w.use_nodes = True
    bgn = w.node_tree.nodes.get("Background")
    bgn.inputs[0].default_value = lin(bg)
    bgn.inputs[1].default_value = world_strength
    return sc


def bloom(sc):
    """Soft glow on emissive parts. Compositor API moved in 5.x; skip quietly if absent."""
    try:
        ng = bpy.data.node_groups.new("comp", "CompositorNodeTree")
        sc.compositing_node_group = ng
        ng.interface.new_socket("Image", in_out="OUTPUT", socket_type="NodeSocketColor")
        rl = ng.nodes.new("CompositorNodeRLayers")
        gl = ng.nodes.new("CompositorNodeGlare")
        out = ng.nodes.new("NodeGroupOutput")
        for name, val in (("Type", "Fog Glow"), ("Quality", "Medium")):
            if name in gl.inputs:
                gl.inputs[name].default_value = val
        for name, val in (("Threshold", 0.9), ("Strength", 0.6), ("Size", 0.5)):
            if name in gl.inputs:
                gl.inputs[name].default_value = val
        ng.links.new(rl.outputs["Image"], gl.inputs["Image"])
        ng.links.new(gl.outputs["Image"], out.inputs[0])
        print("bloom: on")
    except Exception as e:  # noqa
        print("bloom: off", e)


def mat(name, color, emit=0.0, rough=0.5, metal=0.0, emit_color=None):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes.get("Principled BSDF")
    b.inputs["Base Color"].default_value = lin(color)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    b.inputs["Emission Color"].default_value = lin(emit_color or color)
    b.inputs["Emission Strength"].default_value = emit
    return m


def emit_socket(m):
    return m.node_tree.nodes.get("Principled BSDF").inputs["Emission Strength"]


def key_emit(m, t, v):
    s = emit_socket(m); s.default_value = v
    s.keyframe_insert("default_value", frame=f_(t))


def assign(o, m):
    o.data.materials.clear(); o.data.materials.append(m)
    return o


def box(name, size, loc, m, bevel=0.0):
    bpy.ops.mesh.primitive_cube_add(size=1, location=loc)
    o = bpy.context.object; o.name = name; o.scale = size
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    if bevel:
        mod = o.modifiers.new("bev", "BEVEL"); mod.width = bevel; mod.segments = 3
    return assign(o, m)


def cyl(name, r, depth, loc, m, rot=(0, 0, 0), verts=32):
    bpy.ops.mesh.primitive_cylinder_add(radius=r, depth=depth, location=loc, rotation=rot, vertices=verts)
    o = bpy.context.object; o.name = name
    bpy.ops.object.shade_smooth()
    return assign(o, m)


def sphere(name, r, loc, m, scale=(1, 1, 1)):
    bpy.ops.mesh.primitive_uv_sphere_add(radius=r, location=loc, segments=32, ring_count=16)
    o = bpy.context.object; o.name = name; o.scale = scale
    bpy.ops.object.shade_smooth()
    return assign(o, m)


def plane(name, w, h, loc, m, rot=(math.pi / 2, 0, 0)):
    bpy.ops.mesh.primitive_plane_add(size=1, location=loc, rotation=rot)
    o = bpy.context.object; o.name = name; o.scale = (w, h, 1)
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    return assign(o, m)


_fonts = {}


def font(path=FONT_PATH):
    if path not in _fonts:
        _fonts[path] = bpy.data.fonts.load(path)
    return _fonts[path]


def text(name, body, loc, size, m, rot=(math.pi / 2, 0, 0), extrude=0.0, regular=False, align="CENTER"):
    cu = bpy.data.curves.new(name, "FONT")
    cu.body = body; cu.size = size; cu.extrude = extrude
    cu.font = font(FONT_PATH_REG if regular else FONT_PATH)
    cu.align_x = align; cu.align_y = "CENTER"
    o = bpy.data.objects.new(name, cu); bpy.context.collection.objects.link(o)
    o.location = loc; o.rotation_euler = rot
    o.data.materials.append(m)
    return o


def empty(name, loc=(0, 0, 0)):
    o = bpy.data.objects.new(name, None); bpy.context.collection.objects.link(o)
    o.location = loc
    return o


def key(o, path, t, value, interp=None):
    setattr(o, path, value)
    o.keyframe_insert(path, frame=f_(t))
    if interp and o.animation_data and o.animation_data.action:
        _set_interp(o, interp)


def _set_interp(o, interp):
    act = o.animation_data.action
    try:
        curves = act.fcurves
    except AttributeError:  # layered actions (4.4+)
        curves = [fc for layer in act.layers for strip in layer.strips
                  for bag in strip.channelbags for fc in bag.fcurves]
    for fc in curves:
        for kp in fc.keyframe_points:
            kp.interpolation = interp


def pop(o, t, dur=0.35, to=1.0):
    """hidden (scale 0) until t, then grows to `to`."""
    s = o.scale.copy() if to == 1.0 else Vector((to, to, to))
    key(o, "scale", 0, (0, 0, 0)); key(o, "scale", max(t - 0.001, 0), (0, 0, 0))
    key(o, "scale", t + dur, s)


def vanish(o, t, dur=0.3):
    key(o, "scale", t, o.scale.copy()); key(o, "scale", t + dur, (0, 0, 0))


def light(kind, loc, energy, color=FG, size=4, rot=(0, 0, 0), name="L"):
    d = bpy.data.lights.new(name, kind); d.energy = energy; d.color = lin(color)[:3]
    if kind == "AREA":
        d.size = size
    o = bpy.data.objects.new(name, d); bpy.context.collection.objects.link(o)
    o.location = loc; o.rotation_euler = rot
    return o


def aim(o, target):
    c = o.constraints.new("TRACK_TO"); c.target = target
    c.track_axis = "TRACK_NEGATIVE_Z"; c.up_axis = "UP_Y"


def camera(loc, target, lens=35):
    d = bpy.data.cameras.new("cam"); d.lens = lens
    o = bpy.data.objects.new("cam", d); bpy.context.collection.objects.link(o)
    o.location = loc; bpy.context.scene.camera = o
    tg = empty("cam_target", target); aim(o, tg)
    return o, tg


def on_frame(fn):
    _callbacks.append(fn)


def render(a, duration):
    sc = bpy.context.scene
    sc.render.resolution_percentage = a.scale
    try:
        sc.eevee.taa_render_samples = a.samples
    except AttributeError:
        pass
    sc.frame_start = 1
    n = int(round(duration * FPS))
    sc.frame_end = n
    sc.render.image_settings.file_format = "PNG"
    if a.frames:
        os.makedirs(a.out, exist_ok=True)
        frames = [f_(float(s)) for s in a.frames.split(",")]
    else:
        tmp = a.out + "_frames"; os.makedirs(tmp, exist_ok=True)
        frames = range(1, n + 1)
    for fr in frames:
        sc.frame_set(fr)
        t = (fr - 1) / FPS
        for fn in _callbacks:
            fn(t)
        sc.render.filepath = (os.path.join(a.out, f"t{t:05.2f}.png") if a.frames
                              else os.path.join(a.out + "_frames", f"{fr:05d}.png"))
        bpy.ops.render.render(write_still=True)
    if not a.frames:
        subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-framerate", str(FPS), "-i",
                        os.path.join(a.out + "_frames", "%05d.png"), "-c:v", "libx264", "-pix_fmt",
                        "yuv420p", "-crf", "16", a.out], check=True)
        print("wrote", a.out, n, "frames")
