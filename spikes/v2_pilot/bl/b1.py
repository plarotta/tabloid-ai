"""B1 · Taught Alike · what they did. Twelve model pieces answer 48, the answer-key
tablet says 56, the standard cracks it to 48, then 63 cracked tablets fill the floor."""
import math, random, sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from blc import *  # noqa

a = args()
T = timing("B1")
AN = {x["word"]: x["t"] for x in T["anchors"]}
T48, T56, TSTD, T63 = AN["48 bits"], AN["56"], AN["48"], AN["63 times out of 63"]
DUR = T["duration"] + 0.6
random.seed(3)

sc = reset()
bloom(sc)
plane("floor", 60, 60, (0, 0, 0), mat("floor", "#10131A", rough=0.45), rot=(0, 0, 0))

# question, top of frame until the key speaks
q = text("q", "How long is each DES round key?", (0, 2.6, 2.55), 0.26, mat("qm", FG, emit=1.0))
pop(q, 0.6, 0.4); vanish(q, T56 - 0.3, 0.35)

# twelve model pieces in an arc
body = mat("piece", "#2B3445", rough=0.55)
head_m = mat("head", "#3A4760", rough=0.4, emit=0.15, emit_color=BLUE)
card_m = mat("card", FG, rough=0.6)
num_m = mat("num", "#161A21", rough=0.6)
redx = mat("redx", "#000000", emit=3.0, emit_color=RED)
tick = mat("tick", "#000000", emit=3.0, emit_color=BLUE)
N, R = 12, 4.2
pieces = []
for i in range(N):
    ang = math.radians(-62 + i * (124 / (N - 1)))
    x, y = R * math.sin(ang), -0.6 + R * math.cos(ang)
    root = empty(f"p{i}", (x, y, 0))
    b = cyl(f"b{i}", 0.2, 0.75, (x, y, 0.375), body)
    h = sphere(f"h{i}", 0.22, (x, y, 0.95), head_m)
    for o in (b, h):
        o.parent = root; o.location = o.location - root.location
    t_in = 0.3 + i * 0.07
    key(root, "location", 0, (x, y, -1.4)); key(root, "location", t_in, (x, y, -1.4)); key(root, "location", t_in + 0.5, (x, y, 0))
    # answer card "48"
    cz = 1.45
    card = plane(f"c{i}", 0.46, 0.3, (x, y - 0.02, cz), card_m)
    num = text(f"n{i}", "48", (x, y - 0.05, cz), 0.2, num_m)
    for o in (card, num):
        pop(o, T48 + i * 0.06, 0.25)
    # red cross over each, later swapped for a tick
    xg = empty(f"x{i}", (x, y - 0.05, 1.92))
    for s in (1, -1):
        bar = box(f"xb{i}{s}", (0.05, 0.02, 0.34), (x, y - 0.05, 1.92), redx)
        bar.rotation_euler = (0, s * math.pi / 4, 0)
        bar.parent = xg; bar.location = (0, 0, 0)
    pop(xg, T56 + 0.35 + i * 0.04, 0.2); vanish(xg, TSTD + 0.25 + i * 0.03, 0.2)
    tg_ = empty(f"t{i}", (x, y - 0.05, 1.92))
    t1 = box(f"ta{i}", (0.05, 0.02, 0.17), (0, 0, 0), tick); t1.parent = tg_
    t1.location = (-0.1, 0, -0.08); t1.rotation_euler = (0, math.radians(-45), 0)
    t2 = box(f"tb{i}", (0.05, 0.02, 0.36), (0, 0, 0), tick); t2.parent = tg_
    t2.location = (0.05, 0, 0.0); t2.rotation_euler = (0, math.radians(35), 0)
    pop(tg_, TSTD + 0.45 + i * 0.03, 0.22)

# the answer key, a stone tablet in front
stone = mat("stone", "#59606C", rough=0.9)
tab = empty("tablet", (0, -0.6, 0))
tb = box("tab", (1.3, 0.2, 1.6), (0, -0.6, 0.8), stone, bevel=0.06); tb.parent = tab; tb.location = (0, 0, 0.8)
lab = text("lab", "ANSWER KEY", (0, -0.71, 1.38), 0.13, mat("labm", "#2A2F38", rough=0.8)); lab.parent = tab; lab.location = (0, -0.11, 1.38)
key(tab, "location", 0, (0, -0.6, -2.0)); key(tab, "location", T56 - 0.45, (0, -0.6, -2.0)); key(tab, "location", T56, (0, -0.6, 0))
red56 = mat("r56", "#000000", emit=0.0, emit_color=RED)
n56 = text("n56", "56", (0, -0.72, 0.78), 0.62, red56, extrude=0.01)
key_emit(red56, 0, 0.0); key_emit(red56, T56 - 0.05, 0.0); key_emit(red56, T56 + 0.25, 4.0)
key(n56, "location", 0, (0, -0.72, -1.2)); key(n56, "location", T56 - 0.45, (0, -0.72, -1.2)); key(n56, "location", T56, (0, -0.72, 0.78))
# the standard: crack, 56 falls, 48 appears
crack_m = mat("crack", "#000000", emit=2.5, emit_color=AMBER_T)
cu = bpy.data.curves.new("crack", "CURVE"); cu.dimensions = "3D"; cu.bevel_depth = 0.018
sp = cu.splines.new("POLY")
pts = [(0.15, 1.6), (0.02, 1.35), (0.2, 1.1), (-0.05, 0.85), (0.12, 0.6), (-0.1, 0.35), (0.06, 0.0)]
sp.points.add(len(pts) - 1)
for p, (x, z) in zip(sp.points, pts):
    p.co = (x, -0.715, z, 1)
crack = bpy.data.objects.new("crack", cu); bpy.context.collection.objects.link(crack); crack.data.materials.append(crack_m)
cu.bevel_factor_end = 0.0; cu.keyframe_insert("bevel_factor_end", frame=f_(TSTD - 0.1))
cu.bevel_factor_end = 1.0; cu.keyframe_insert("bevel_factor_end", frame=f_(TSTD + 0.3))
cu.bevel_factor_end = 0.0; cu.keyframe_insert("bevel_factor_end", frame=1)
key(n56, "rotation_euler", TSTD + 0.2, (math.pi / 2, 0, 0))
key(n56, "location", TSTD + 0.2, (0, -0.72, 0.78))
key(n56, "location", TSTD + 0.9, (0.3, -1.1, -0.6)); key(n56, "rotation_euler", TSTD + 0.9, (math.pi / 2 + 0.9, 0.5, 0.4))
n48 = text("n48", "48", (0, -0.75, 0.78), 0.62, mat("b48", "#000000", emit=3.0, emit_color=BLUE), extrude=0.01)
pop(n48, TSTD + 0.55, 0.3)
std = text("std", "the DES standard: 48", (-1.85, -1.05, 0.95), 0.15, mat("stdm", AMBER_T, emit=1.5), regular=True)
stdbg = plane("stdbg", 2.2, 0.34, (-1.85, -1.0, 0.95), mat("stdbg", BG, rough=1.0))
pop(std, TSTD + 0.1, 0.3); pop(stdbg, TSTD + 0.1, 0.3)

# 63 cracked tablets fill the floor
small = mat("small", "#4A505B", rough=0.9)
sc_m = mat("scrack", "#000000", emit=4.0, emit_color=AMBER_T)
order = list(range(63)); random.shuffle(order)
for k in range(63):
    r, c = divmod(k, 9)
    x = (c - 4) * 0.95 + (0.25 if r % 2 else 0)
    y = 3.4 + r * 0.95
    g = empty(f"g{k}", (x, y, 0))
    s = box(f"s{k}", (0.42, 0.08, 0.55), (0, 0, 0), small, bevel=0.02); s.parent = g; s.location = (0, 0, 0.275)
    cr = box(f"cr{k}", (0.025, 0.02, 0.5), (0, 0, 0), sc_m); cr.parent = g
    cr.location = (0.02, -0.045, 0.28); cr.rotation_euler = (0, random.uniform(-0.35, 0.35), 0)
    g.rotation_euler = (0, 0, random.uniform(-0.25, 0.25))
    pop(g, T63 - 0.6 + order.index(k) * 0.022, 0.25)
big = text("big", "key wrong: 63 of 63", (0, 6.2, 2.2), 0.42, mat("bigm", FG, emit=1.6))
big.rotation_euler = (math.radians(70), 0, 0)
pop(big, T63 + 0.6, 0.35)

light("AREA", (0, -5, 6), 700, size=7, rot=(math.radians(40), 0, 0), name="key")
light("AREA", (-5, 4, 3), 250, color=BLUE, size=4, rot=(math.radians(-60), math.radians(-45), 0), name="rimL")
light("AREA", (5, 4, 3), 200, color=AMBER, size=4, rot=(math.radians(-60), math.radians(45), 0), name="rimR")
light("AREA", (0, 6, 7), 500, size=8, rot=(math.radians(-30), 0, 0), name="top")

cam, tg = camera((0.5, -7.2, 2.3), (0, 1.6, 1.1))
key(cam, "location", 0, (0.5, -7.2, 2.3)); key(cam, "location", T56 - 0.5, (0.2, -6.8, 2.1))
key(cam, "location", T56 + 0.4, (0, -6.0, 1.8)); key(cam, "location", T63 - 0.8, (-0.2, -5.6, 1.8))
key(cam, "location", T63 + 1.0, (0, -5.2, 7.2)); key(cam, "location", DUR, (0, -5.0, 7.4))
key(tg, "location", 0, (0, 1.6, 1.1)); key(tg, "location", T56 + 0.4, (0, 0.9, 1.0))
key(tg, "location", T63 - 0.8, (0, 0.9, 1.0)); key(tg, "location", T63 + 1.0, (0, 4.2, 0.4))

render(a, DUR)
