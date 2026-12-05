"""Paper-to-paper transition: the current title card tips back like a page on a
desk, the next one slides in. Only the text changes per episode."""
import math, sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from blc import *  # noqa

a = args()
DUR = 2.0
sc = reset()
bloom(sc)
plane("desk", 40, 40, (0, 0, -0.02), mat("desk", "#10131A", rough=0.5), rot=(0, 0, 0))

def card(name, title, sub, accent):
    pivot = empty(name, (0, 0, 0))
    face = mat(name + "f", "#1E2430", rough=0.55)
    b = box(name + "b", (4.6, 0.06, 2.6), (0, 0, 1.3), face, bevel=0.03); b.parent = pivot
    edge = box(name + "e", (4.6, 0.02, 0.06), (0, -0.04, 2.45), mat(name + "a", "#000000", emit=2.5, emit_color=accent))
    edge.parent = pivot
    t = text(name + "t", title, (0, -0.05, 1.45), 0.36, mat(name + "tm", FG, emit=1.2)); t.parent = pivot
    s = text(name + "s", sub, (0, -0.05, 0.95), 0.17, mat(name + "sm", DIM, emit=0.6), regular=True); s.parent = pivot
    return pivot

c1 = card("c1", a.title1, a.sub1, BLUE)
c2 = card("c2", a.title2, a.sub2, AMBER)
# card 1 tips back on its bottom edge and slides away
key(c1, "rotation_euler", 0.25, (0, 0, 0)); key(c1, "rotation_euler", 1.05, (math.radians(-88), 0, 0))
key(c1, "location", 0.25, (0, 0, 0)); key(c1, "location", 1.2, (0, 2.6, 0))
# card 2 slides in from the right
key(c2, "location", 0, (7.5, -0.3, 0)); key(c2, "location", 0.55, (7.5, -0.3, 0)); key(c2, "location", 1.35, (0, 0, 0))
key(c2, "rotation_euler", 0.55, (0, 0, math.radians(-12))); key(c2, "rotation_euler", 1.35, (0, 0, 0))

light("AREA", (0, -5, 5), 600, size=7, rot=(math.radians(45), 0, 0), name="key")
light("AREA", (-4, 2, 3), 200, color=BLUE, size=4, rot=(math.radians(-60), math.radians(-40), 0), name="rim")
cam, tg = camera((0, -6.4, 2.4), (0, 0, 1.25), lens=33)
key(cam, "location", 0, (0.15, -6.5, 2.45)); key(cam, "location", DUR, (-0.1, -6.2, 2.35))
render(a, DUR)
