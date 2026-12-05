"""A1 · Lumine 2 · what they did. Monitor of neon frames, a day counter, frames
streaming into keyboard + mouse, pull back to reveal the one GPU under both."""
import math, random, sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from blc import *  # noqa

a = args()
T = timing("A1")
AN = {x["word"]: x["t"] for x in T["anchors"]}
T_CLOCK, T_OUT, T_GPU = AN["23.7"], AN["out"], AN["running the game"]
DUR = T["duration"] + 0.6  # storyboard pause on the full pull-back
random.seed(7)

sc = reset()
bloom(sc)

floor = plane("floor", 40, 40, (0, 0, -1.25), mat("floor", "#10131A", rough=0.35), rot=(0, 0, 0))

# monitor
dark = mat("bezel", "#0C0F14", rough=0.3, metal=0.4)
MZ = 1.6
box("bezel", (3.7, 0.12, 2.15), (0, 0, MZ), dark, bevel=0.03)
box("stand", (0.12, 0.12, 0.9), (0, 0.08, 0.3), dark)
cols, rows, tw, th, gap = 8, 5, 0.40, 0.36, 0.035
neon = [BLUE, BLUE, CYAN, CYAN, PURPLE, AMBER, "#3D59A1", "#2AC3DE"]
tiles = []
for r in range(rows):
    for c in range(cols):
        x = (c - (cols - 1) / 2) * (tw + gap)
        z = MZ + ((rows - 1) / 2 - r) * (th + gap)
        m = mat(f"tile{r}{c}", "#000000", emit=0.3, emit_color=random.choice(neon), rough=0.6)
        o = plane(f"tile{r}{c}", tw, th, (x, -0.07, z), m)
        tiles.append((o, m))
# 5 Hz flicker (the model sees 5 screenshots a second)
t = 0.0
while t < DUR:
    for o, m in tiles:
        if random.random() < 0.35 or t == 0.0:
            key_emit(m, t, random.choice([0.06, 0.15, 0.3, 0.55, 0.9]))
    t = round(t + 0.2, 3)

# day counter above the monitor
cm = mat("clock", FG, emit=2.0)
clock = text("clock", " 0.0 h", (0, -0.1, 3.08), 0.42, cm)
pop(clock, T_CLOCK - 0.25, 0.3)
def upd_clock(tt):
    p = min(max((tt - T_CLOCK) / 1.8, 0), 1)
    p = 1 - (1 - p) ** 3
    clock.data.body = f"{23.7 * p:4.1f} h"
on_frame(upd_clock)
cap = text("cap", "whole main story", (0, -0.1, 2.82), 0.13, mat("capm", DIM, emit=0.6), regular=True)
pop(cap, T_CLOCK + 1.6, 0.3)

# keyboard + mouse, low and in front
kb_m = mat("kb", "#1B202A", rough=0.4, metal=0.2)
box("kb", (2.1, 0.7, 0.07), (0, -1.4, 0.45), kb_m, bevel=0.02)
keys = []
for r in range(4):
    for c in range(14):
        m = mat(f"k{r}{c}", "#2A303C", emit=0.0, emit_color=BLUE, rough=0.5)
        o = box(f"k{r}{c}", (0.11, 0.11, 0.04), (-0.86 + c * 0.132, -1.62 + r * 0.145, 0.505), m, bevel=0.01)
        keys.append(m)
sphere("mouse", 0.16, (1.45, -1.4, 0.5), kb_m, scale=(0.75, 1.15, 0.45))
mouse_led = mat("mled", "#000000", emit=0.0, emit_color=BLUE)
box("mled", (0.02, 0.12, 0.01), (1.45, -1.38, 0.575), mouse_led)
for m in keys:
    key_emit(m, 0, 0.0)
key_emit(mouse_led, 0, 0.0); key_emit(mouse_led, T_OUT + 0.44, 0.0)
t = T_OUT + 0.45
while t < DUR:
    for m in random.sample(keys, 6):
        key_emit(m, t - 0.04, 0.0); key_emit(m, t, 2.0); key_emit(m, t + 0.18, 0.0)
    key_emit(mouse_led, t, 2.0 if random.random() < 0.5 else 0.3)
    t = round(t + 0.2, 3)

# frames peel off the screen and stream into the keyboard
picks = random.sample(range(len(tiles)), 12)
for i, idx in enumerate(picks):
    src, sm = tiles[idx]
    fm = mat(f"fly{i}", "#000000", emit=2.2, emit_color=random.choice(neon))
    o = plane(f"fly{i}", tw, th, src.location.copy() + Vector((0, -0.02, 0)), fm)
    t0 = T_OUT - 0.15 + i * 0.13
    start = o.location.copy()
    mid = Vector(((start.x + random.uniform(-0.6, 0.6)) * 0.5, -1.0, 1.0))
    end = Vector((random.uniform(-0.8, 1.4), -1.45, 0.55))
    key(o, "scale", 0, (0, 0, 0)); key(o, "scale", t0 - 0.01, (0, 0, 0)); key(o, "scale", t0 + 0.05, (1, 1, 1))
    key(o, "location", t0, start); key(o, "location", t0 + 0.35, mid); key(o, "location", t0 + 0.7, end)
    key(o, "rotation_euler", t0, (math.pi / 2, 0, 0)); key(o, "rotation_euler", t0 + 0.7, (math.pi / 2 + 1.2, 0, random.uniform(-0.6, 0.6)))
    key(o, "scale", t0 + 0.45, (0.8, 0.8, 0.8)); key(o, "scale", t0 + 0.72, (0, 0, 0))

# the one GPU, out of frame below until the pull-back
gpu_m = mat("gpu", "#20252F", rough=0.35, metal=0.6)
gpu = empty("gpu", (0, -0.5, -0.95))
parts = [box("gpu_body", (1.9, 0.8, 0.16), (0, -0.5, -0.95), gpu_m, bevel=0.03)]
ring = mat("ring", "#000000", emit=0.0, emit_color=BLUE)
for x in (-0.48, 0.48):
    parts.append(cyl("fan", 0.31, 0.04, (x, -0.5, -0.86), mat("fanm", "#0E1117", rough=0.6), verts=48))
    bpy.ops.mesh.primitive_torus_add(location=(x, -0.5, -0.84), major_radius=0.32, minor_radius=0.018)
    tor = bpy.context.object; assign(tor, ring); parts.append(tor)
key_emit(ring, 0, 0.0); key_emit(ring, T_GPU - 0.05, 0.0); key_emit(ring, T_GPU + 0.4, 1.8)
glab = text("glab", "one consumer GPU: the model and the game", (0, -1.5, -1.12), 0.17, mat("glm", AMBER_T, emit=1.2), regular=True)
pop(glab, T_GPU + 0.5, 0.35)
# feeds: GPU -> screen, GPU -> keyboard
feed = mat("feed", "#000000", emit=4.0, emit_color=BLUE)
for (x, y, z0, z1) in ((-1.25, -0.2, -0.87, 0.65), (1.25, -1.0, -0.87, 0.4)):
    o = cyl("feed", 0.018, z1 - z0, (x, y, (z0 + z1) / 2), feed, verts=12)
    key(o, "scale", 0, (1, 1, 0)); key(o, "scale", T_GPU + 0.15, (1, 1, 0)); key(o, "scale", T_GPU + 0.6, (1, 1, 1))

# light
light("AREA", (0, -4, 5), 600, size=6, rot=(math.radians(40), 0, 0), name="key")
light("AREA", (-4, 3, 3), 300, color=BLUE, size=4, rot=(math.radians(-60), math.radians(-40), 0), name="rimL")
light("AREA", (4, 3, 3), 200, color=AMBER, size=4, rot=(math.radians(-60), math.radians(40), 0), name="rimR")

cam, tg = camera((0.4, -6.6, 2.2), (0, 0, 1.55))
key(cam, "location", 0, (0.4, -6.6, 2.2)); key(cam, "location", T_GPU - 0.1, (0.1, -6.2, 2.1))
key(cam, "location", T_GPU + 1.1, (0, -8.6, 1.4))
key(tg, "location", 0, (0, 0, 1.55)); key(tg, "location", T_GPU - 0.1, (0, -0.2, 1.65))
key(tg, "location", T_GPU + 1.1, (0, -0.6, 0.8))

render(a, DUR)
