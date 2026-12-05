"""Pilot Manim scenes for paper B (Taught Alike, Graded Alike)."""
import json, random
from manim import *

T = json.load(open("/tmp/pilot/timing.json"))
BG = "#161A21"; FG = "#E9EDF3"; DIM = "#929CAA"; BLUE = "#7AA2F7"; AMBER = "#C98B3F"; AMBER_T = "#E8C79A"; RED = "#E0605A"; GREEN = "#7FCB8A"
FONT = "Inter"
config.background_color = BG

def txt(s, size=30, color=FG, weight=NORMAL):
    return Text(s, font=FONT, font_size=size, color=color, weight=weight)

class Timed(Scene):
    beat = ""
    def setup(self):
        self.tm = T[self.beat]
        self.anch = {a["word"]: a["t"] for a in self.tm["anchors"]}
        self.clock = 0.0
    def at(self, k):
        t = self.anch[k] if isinstance(k, str) else k
        if t > self.clock:
            self.wait(t - self.clock); self.clock = t
    def play_(self, *a, run_time=0.6, **kw):
        self.play(*a, run_time=run_time, **kw); self.clock += run_time
    def finish(self):
        if self.tm["duration"] > self.clock:
            self.wait(self.tm["duration"] - self.clock); self.clock = self.tm["duration"]

P1, P2, PR = LEFT * 4.6 + UP * 1.0, RIGHT * 4.6 + UP * 1.0, UP * 2.8

def disc(label, color=BLUE):
    c = Circle(0.5, color=color, fill_color=color, fill_opacity=0.25, stroke_width=4)
    return VGroup(c, txt(label, 20, FG).next_to(c, DOWN, buff=0.12))

def refsq(label="reference"):
    s = Square(0.9, color=DIM, fill_color=DIM, fill_opacity=0.25, stroke_width=4)
    return VGroup(s, txt(label, 20, DIM).next_to(s, UP, buff=0.12))

def xmark(color=RED, s=0.22):
    return VGroup(Line(UL * s, DR * s, color=color, stroke_width=6), Line(UR * s, DL * s, color=color, stroke_width=6))


class B2(Timed):
    beat = "B2"
    def construct(self):
        m1, m2 = disc("Model 1").move_to(P1), disc("Model 2").move_to(P2)
        self.play_(FadeIn(m1), FadeIn(m2), run_time=0.5)
        self.at("think alike")
        x1, x2 = xmark().move_to(m1[0]), xmark().move_to(m2[0])
        q = txt("same questions missed", 24, DIM).move_to(UP * 1.0)
        self.play_(FadeIn(x1, scale=1.5), FadeIn(x2, scale=1.5), FadeIn(q), run_time=0.6)
        alike = txt("“great models think alike”", 26, FG).next_to(q, DOWN, buff=0.3)
        self.play_(FadeIn(alike), run_time=0.5)
        self.at("checks another")
        judge = disc("judge", AMBER).move_to(DOWN * 2.2)
        a1 = Arrow(judge[0].get_top(), m1[0].get_bottom(), color=AMBER, buff=0.15, stroke_width=4)
        a2 = Arrow(judge[0].get_top(), m2[0].get_bottom(), color=AMBER, buff=0.15, stroke_width=4)
        ok = txt("✓", 40, GREEN).next_to(judge[0], RIGHT, buff=0.2)
        self.play_(FadeIn(judge), GrowArrow(a1), GrowArrow(a2), FadeIn(ok), run_time=0.7)
        qq = txt("?", 40, DIM).move_to(ok)
        self.play_(Transform(ok, qq), run_time=0.5)
        self.at("really is")
        ref = refsq().move_to(PR)
        lines = VGroup(DashedLine(ref[0].get_bottom(), m1[0].get_top(), color=DIM), DashedLine(ref[0].get_bottom(), m2[0].get_top(), color=DIM))
        whose = txt("whose mistake?", 30, FG, BOLD).move_to(UP * 0.2)
        self.play_(FadeOut(VGroup(judge, a1, a2, ok, q, alike)), run_time=0.35)
        self.play_(FadeIn(ref, shift=DOWN * 0.5), Create(lines), FadeIn(whose), run_time=0.5)
        self.finish()


class B3(Timed):
    beat = "B3"
    def construct(self):
        m1, m2 = disc("Model 1").move_to(P1), disc("Model 2").move_to(P2)
        ref = refsq().move_to(PR)
        lines = VGroup(DashedLine(ref[0].get_bottom(), m1[0].get_top(), color=DIM), DashedLine(ref[0].get_bottom(), m2[0].get_top(), color=DIM))
        whose = txt("whose mistake?", 30, FG, BOLD).move_to(UP * 0.2)
        self.add(m1, m2, ref, lines, whose)
        self.play_(FadeOut(whose), run_time=0.4)
        self.at("agree")
        self.play_(m1.animate.scale(1.15), m2.animate.scale(1.15), rate_func=there_and_back, run_time=0.6)
        self.at("disagrees")
        self.play_(ref.animate.scale(1.15), rate_func=there_and_back, run_time=0.6)
        self.play_(*[l.animate.set_color(FG) for l in lines], run_time=0.3)

        # question rows
        self.at("improve")
        n, cw = 12, 0.62
        x0 = -cw * n / 2 + cw / 2 - 0.6
        def row(y):
            return VGroup(*[Square(cw - 0.08, color=DIM, stroke_width=2).move_to([x0 + i * cw, y, 0]) for i in range(n)])
        r1, r2 = row(-0.9), row(-1.75)
        l1 = txt("Model 1", 20, FG).next_to(r1, LEFT, buff=0.25)
        l2 = txt("Model 2", 20, FG).next_to(r2, LEFT, buff=0.25)
        hdr = txt("12 test questions", 20, DIM).next_to(r1, UP, buff=0.18)
        KEY = 6
        miss1, miss2 = [1, 4, 9, KEY], [3, 4, 10, KEY]
        def fills(r, idx):
            return VGroup(*[Square(cw - 0.08, color=RED, fill_color=RED, fill_opacity=0.8, stroke_width=0).move_to(r[i]) for i in idx])
        f1, f2 = fills(r1, miss1), fills(r2, miss2)
        keytag = txt("wrong key", 18, DIM).next_to(r1[KEY], UP, buff=0.18)
        slider_line = Line(LEFT * 2.5, RIGHT * 2.5, color=DIM).move_to([x0 + cw * 5.5, -2.7, 0])
        knob = Dot(slider_line.point_from_proportion(0.25), radius=0.13, color=BLUE)
        slab = txt("accuracy", 20, DIM).next_to(slider_line, LEFT, buff=0.25)
        self.play_(FadeIn(r1), FadeIn(r2), FadeIn(l1), FadeIn(l2), FadeIn(hdr), run_time=0.5)
        self.play_(FadeIn(f1, lag_ratio=0.1), FadeIn(f2, lag_ratio=0.1), Create(slider_line), FadeIn(knob), FadeIn(slab), run_time=0.7)
        self.play_(FadeOut(hdr), FadeIn(keytag), run_time=0.3)

        # share bar: shared misses = cols 4 (chance) and KEY
        bar_frame = Rectangle(width=0.55, height=2.0, color=DIM, stroke_width=2).move_to([5.8, -2.0, 0])
        bar_fill = Rectangle(width=0.55, height=1.0, fill_color=AMBER, fill_opacity=0.9, stroke_width=0).align_to(bar_frame, DOWN).set_x(5.8)
        blab = txt("shared misses\nmade by the key", 18, AMBER_T).next_to(bar_frame, UP, buff=0.15)
        pct = txt("50%", 22, AMBER_T, BOLD).next_to(bar_frame, DOWN, buff=0.12)
        illu = txt("illustration", 16, DIM).next_to(pct, DOWN, buff=0.08)

        self.at("wash out")
        order = [(f1, 0), (f2, 0), (f1, 2), (f2, 2), (f1, 1), (f2, 1)]  # col4 last
        props = [0.38, 0.5, 0.6, 0.7, 0.8, 0.88]
        for (g, i), p in zip(order[:4], props[:4]):
            self.play_(FadeOut(g[i], scale=0.5), knob.animate.move_to(slider_line.point_from_proportion(p)), run_time=0.45)
        self.at("same question")
        hl = SurroundingRectangle(VGroup(r1[KEY], r2[KEY]), color=AMBER, buff=0.08, stroke_width=4)
        self.play_(Create(hl), run_time=0.5)
        self.play_(FadeIn(bar_frame), FadeIn(bar_fill), FadeIn(blab), FadeIn(pct), FadeIn(illu), run_time=0.5)
        # the chance-shared col 4 fades; key column stays
        tgt = Rectangle(width=0.55, height=2.0, fill_color=AMBER, fill_opacity=0.9, stroke_width=0).move_to(bar_frame)
        self.play_(FadeOut(f1[1], scale=0.5), FadeOut(f2[1], scale=0.5), knob.animate.move_to(slider_line.point_from_proportion(0.95)), run_time=0.8)
        self.at("key")
        p100 = txt("100%", 22, AMBER_T, BOLD).move_to(pct)
        self.play_(Transform(bar_fill, tgt), Transform(pct, p100), ref[0].animate.set_color(AMBER), run_time=0.9)
        keyl = txt("key", 20, AMBER_T).move_to(ref[1])
        self.play_(Transform(ref[1], keyl), run_time=0.3)

        # teachers
        self.at("teachers")
        tl = txt("teacher", 20, AMBER_T).move_to(ref[1])
        band = Rectangle(width=cw, height=2.0, fill_color=AMBER, fill_opacity=0.22, stroke_width=0).move_to(hl)
        random.seed(3)
        noise = VGroup(*[Dot([x0 + random.uniform(-0.2, 11.2) * cw, random.uniform(-2.1, -0.55), 0], radius=0.05, color=DIM) for _ in range(40)])
        tilt = txt("tilt: kept", 18, AMBER_T).next_to(band, DOWN, buff=0.05).shift(DOWN * 0.0)
        nlab = txt("noise: dropped", 18, DIM).next_to(r2, DOWN, buff=0.12).align_to(r2, LEFT)
        self.play_(Transform(ref[1], tl), FadeOut(hl), FadeIn(band), FadeIn(noise), FadeOut(keytag), run_time=0.6)
        self.play_(FadeOut(noise, lag_ratio=0.05), FadeIn(nlab), run_time=1.4)
        self.play_(FadeIn(Text("", font=FONT)), run_time=0.1)

        # graders
        self.at("graders")
        gl = txt("grader", 20, AMBER_T).move_to(ref[1])
        dim_all = VGroup(r1, r2, f1, f2, band, l1, l2, slider_line, knob, slab, nlab, bar_frame, bar_fill, blab, pct, illu)
        self.play_(Transform(ref[1], gl), FadeOut(dim_all), run_time=0.5)
        cols = [BLUE, AMBER, GREEN, RED, "#B48EAD", "#88C0D0", "#EBCB8B", "#D08770", "#A3BE8C", "#5E81AC", "#BF616A"]
        champs = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 0, 3]  # 13 graders, 11 distinct winners (illustrative)
        gx = [-5.2 + i * 0.85 for i in range(13)]
        graders = VGroup(*[Circle(0.2, color=FG, stroke_width=3).move_to([x, -2.2, 0]) for x in gx])
        glab = txt("13 graders", 20, DIM).next_to(graders, DOWN, buff=0.2)
        crowns = VGroup(*[Polygon([-0.2, 0, 0], [-0.2, 0.25, 0], [-0.1, 0.12, 0], [0, 0.3, 0], [0.1, 0.12, 0], [0.2, 0.25, 0], [0.2, 0, 0],
                                  color=cols[c], fill_color=cols[c], fill_opacity=1, stroke_width=0).next_to(graders[i], UP, buff=0.15) for i, c in enumerate(champs)])
        self.play_(FadeIn(graders, lag_ratio=0.05), FadeIn(glab), run_time=0.6)
        self.play_(LaggedStart(*[FadeIn(c, shift=DOWN * 0.3) for c in crowns], lag_ratio=0.12), run_time=1.6)
        self.at("eleven")
        n11 = txt("11 different champions", 30, FG, BOLD).next_to(crowns, UP, buff=0.35)
        self.play_(FadeIn(n11, scale=1.2), run_time=0.5)
        self.finish()


class B4(Timed):
    beat = "B4"
    def construct(self):
        img = ImageMobject("/tmp/pilot/fig01a.png"); img.width = 11.5
        panel = RoundedRectangle(corner_radius=0.15, width=img.width + 0.4, height=img.height + 0.4, fill_color=WHITE, fill_opacity=1, stroke_width=0)
        self.add(panel, img)
        src = txt("Taught Alike, Graded Alike, Fig. 1(a)", 18, DIM).to_corner(DR, buff=0.2)
        self.add(src)
        W, H = 650, 345
        def p(px, py):
            return np.array([img.get_left()[0] + px / W * img.width, img.get_top()[1] - py / H * img.height, 0])
        self.at("0.57")
        r1 = Circle(0.38, color=RED, stroke_width=6).move_to(p(560, 113))
        self.play_(Create(r1), run_time=0.5)
        self.at("0.50")
        r2 = Circle(0.38, color=BLUE, stroke_width=6).move_to(p(580, 157))
        self.play_(Create(r2), run_time=0.5)
        trace = Line(p(450, 150), p(580, 150), color=BLUE, stroke_width=6)
        r3 = Circle(0.32, color=BLUE, stroke_width=5).move_to(p(450, 150))
        self.play_(Create(r3), Create(trace), run_time=0.8)
        self.finish()


class B5(Timed):
    beat = "B5"
    def construct(self):
        t = txt("Caveats", 32, FG, BOLD).to_corner(UL, buff=0.6)
        self.play_(FadeIn(t), run_time=0.4)
        self.at("small")
        teacher = Circle(0.9, color=AMBER, fill_color=AMBER, fill_opacity=0.25, stroke_width=4).move_to(LEFT * 3.5 + UP * 0.6)
        tl = txt("teacher", 22, AMBER_T).next_to(teacher, DOWN, buff=0.15)
        student = Circle(0.9, color=BLUE, fill_color=BLUE, fill_opacity=0.25, stroke_width=4).move_to(LEFT * 0.8 + UP * 0.6)
        self.play_(FadeIn(teacher), FadeIn(tl), FadeIn(student), run_time=0.5)
        self.play_(student.animate.scale(0.55), run_time=0.6)
        sl = txt("student ≤ 8B", 22, BLUE).next_to(student, DOWN, buff=0.15)
        note = txt("much stronger students copy less", 22, DIM).next_to(VGroup(teacher, student), DOWN, buff=0.9)
        self.play_(FadeIn(sl), run_time=0.4)
        self.play_(FadeIn(note), run_time=0.5)
        self.at("older and newer models")
        tag1 = VGroup(RoundedRectangle(corner_radius=0.15, width=3.4, height=0.7, color=DIM, stroke_width=3), txt("older: 5-shot", 24, FG))
        tag2 = VGroup(RoundedRectangle(corner_radius=0.15, width=3.4, height=0.7, color=BLUE, stroke_width=3), txt("frontier: 0-shot", 24, FG))
        for g in (tag1, tag2): g[1].move_to(g[0])
        tags = VGroup(tag1, tag2).arrange(DOWN, buff=0.3).move_to(RIGHT * 4.0 + UP * 0.4)
        pl = txt("prompted differently", 22, DIM).next_to(tags, DOWN, buff=0.25)
        self.play_(FadeIn(tags, lag_ratio=0.3), FadeIn(pl), run_time=0.7)
        self.finish()
