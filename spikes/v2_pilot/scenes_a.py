"""Pilot Manim scenes for paper A (Lumine 2). Hand-directed: timings come from timing.json."""
import json
from manim import *

T = json.load(open("/tmp/pilot/timing.json"))
BG = "#161A21"; FG = "#E9EDF3"; DIM = "#929CAA"; BLUE = "#7AA2F7"; AMBER = "#C98B3F"; AMBER_T = "#E8C79A"; RED = "#E0605A"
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

    def at(self, key_or_t):
        t = self.anch[key_or_t] if isinstance(key_or_t, str) else key_or_t
        if t > self.clock:
            self.wait(t - self.clock)
            self.clock = t

    def play_(self, *a, run_time=0.6, **k):
        self.play(*a, run_time=run_time, **k)
        self.clock += run_time

    def finish(self):
        end = self.tm["duration"]
        if end > self.clock:
            self.wait(end - self.clock)
            self.clock = end


class A2(Timed):
    beat = "A2"

    def construct(self):
        axis = NumberLine(x_range=[0, 24, 6], length=11, color=DIM, include_numbers=False).shift(DOWN * 0.6)
        ticks = VGroup(*[txt(f"{h} h", 22, DIM).next_to(axis.n2p(h), DOWN, buff=0.25) for h in (0, 6, 12, 18, 24)])
        self.play_(Create(axis), FadeIn(ticks), run_time=0.8)
        self.at("hours")
        b1 = Rectangle(width=axis.n2p(3)[0] - axis.n2p(0)[0], height=0.42, fill_color=DIM, fill_opacity=0.8, stroke_width=0)
        b1.move_to(axis.n2p(0), aligned_edge=LEFT).shift(UP * 1.5)
        l1 = txt("earlier agents: hours", 26, DIM).next_to(b1, UP, buff=0.18, aligned_edge=LEFT)
        self.play_(GrowFromEdge(b1, LEFT), FadeIn(l1), run_time=0.8)
        self.at("day")
        b2 = Rectangle(width=axis.n2p(23.7)[0] - axis.n2p(0)[0], height=0.42, fill_color=BLUE, fill_opacity=0.9, stroke_width=0)
        b2.move_to(axis.n2p(0), aligned_edge=LEFT).shift(UP * 0.4)
        flag = VGroup(Line(ORIGIN, UP * 0.9, color=FG, stroke_width=3), Polygon(UP * 0.9, UP * 0.6 + RIGHT * 0.4, UP * 0.3, color=BLUE, fill_opacity=1, stroke_width=0))
        flag.move_to(b2.get_right(), aligned_edge=DL).shift(UP * 0.2)
        l2 = txt("Lumine 2: the whole story, 23.7 h", 26, FG).next_to(b2, UP, buff=0.18, aligned_edge=LEFT)
        self.play_(GrowFromEdge(b2, LEFT), FadeIn(l2), run_time=1.2)
        self.play_(FadeIn(flag, shift=UP * 0.2), run_time=0.4)
        self.at("more")
        cross = VGroup(Circle(0.32, color=DIM, stroke_width=4), Line(UP * 0.45, DOWN * 0.45, color=DIM, stroke_width=4), Line(LEFT * 0.45, RIGHT * 0.45, color=DIM, stroke_width=4))
        wheel = VGroup(Circle(0.36, color=DIM, stroke_width=4), Circle(0.08, color=DIM, fill_opacity=1), Line(ORIGIN, LEFT * 0.36, color=DIM, stroke_width=4), Line(ORIGIN, RIGHT * 0.36, color=DIM, stroke_width=4), Line(ORIGIN, DOWN * 0.36, color=DIM, stroke_width=4))
        icons = VGroup(cross, wheel).arrange(RIGHT, buff=0.9).to_edge(DOWN, buff=0.7).shift(LEFT * 2.2)
        checks = VGroup(*[txt("✓", 30, DIM).next_to(i, RIGHT, buff=0.12) for i in icons])
        cap = txt("aiming, driving", 22, DIM).next_to(icons, DOWN, buff=0.15)
        self.play_(FadeIn(icons), FadeIn(checks), FadeIn(cap), run_time=0.6)
        self.at("remembering")
        bubble = VGroup(RoundedRectangle(corner_radius=0.3, width=1.6, height=1.0, color=AMBER, fill_color=AMBER, fill_opacity=0.18, stroke_width=4),
                        txt("?", 44, AMBER_T, BOLD))
        bubble[1].move_to(bubble[0])
        bubble.to_edge(DOWN, buff=0.75).shift(RIGHT * 2.6)
        mcap = txt("remembering what, and why", 22, AMBER_T).next_to(bubble, DOWN, buff=0.15)
        self.play_(VGroup(b1, l1, icons, checks, cap, ticks, axis).animate.set_opacity(0.35), FadeIn(bubble, scale=0.7), FadeIn(mcap), run_time=0.6)
        self.play_(bubble.animate.scale(1.12), rate_func=there_and_back, run_time=0.8)
        self.finish()


class A3(Timed):
    beat = "A3"

    def construct(self):
        W, H = 5.2, 6.0
        frame = RoundedRectangle(corner_radius=0.25, width=W, height=H, color=FG, stroke_width=5).shift(LEFT * 2.2 + DOWN * 0.3)
        top = frame.get_top()
        self.at("window")
        lab = txt("128K tokens", 24, DIM).rotate(PI / 2).next_to(frame, LEFT, buff=0.25)
        title = txt("Lumine 2's memory", 30, FG, BOLD).to_corner(UL, buff=0.5)
        self.play_(Create(frame), FadeIn(lab), FadeIn(title), run_time=1.0)
        self.at("double-hung window")
        sys = Rectangle(width=W - 0.4, height=0.5, fill_color=DIM, fill_opacity=0.35, stroke_width=0).move_to(top + DOWN * 0.5)
        lock = txt("system prompt  🔒", 20, DIM).move_to(sys)
        rail_y = frame.get_center()[1] + 0.1
        rail = Line(frame.get_left() + RIGHT * 0.05 + UP * (rail_y - frame.get_center()[1]), frame.get_right() + LEFT * 0.05 + UP * (rail_y - frame.get_center()[1]), color=FG, stroke_width=6).set_y(rail_y)
        up_lab = txt("upper sash: thoughts", 22, AMBER_T).next_to(frame, RIGHT, buff=0.3).set_y(rail_y + 1.6)
        lo_lab = txt("lower sash: last few seconds", 22, BLUE).next_to(frame, RIGHT, buff=0.3).set_y(rail_y - 2.5)
        self.play_(FadeIn(sys), FadeIn(lock), Create(rail), FadeIn(up_lab), FadeIn(lo_lab), run_time=0.9)

        # upper sash: three existing episode cards E1..E3 (illustration; real capacity 15)
        card_w, card_h = W - 0.8, 0.62
        def card(name, note):
            r = RoundedRectangle(corner_radius=0.1, width=card_w, height=card_h, fill_color=AMBER, fill_opacity=0.28, color=AMBER, stroke_width=2)
            t = txt(f"{name}  {note}", 20, AMBER_T).move_to(r)
            return VGroup(r, t)
        cards = [card("E1", "“find the fixer”"), card("E2", "“take the car north”")]
        slots_top = sys.get_bottom()[1] - 0.5
        for i, c in enumerate(cards):
            c.move_to([frame.get_center()[0], slots_top - i * (card_h + 0.12), 0])
        self.add(*cards)

        # lower sash tiles
        lo_top = rail_y - 0.25
        tiles = VGroup()
        counter = txt("frames: 0", 22, DIM).next_to(frame, DOWN, buff=0.25)
        self.add(counter)
        cols, tw, th = 10, (W - 0.6) / 10, 0.22
        keys = ["W", "W", "⇧", "W", "A", "W", "◎", "W", "D", "W"]

        def tile(n):
            r = Rectangle(width=tw - 0.05, height=th, fill_color=BLUE, fill_opacity=0.75, stroke_width=0)
            x = frame.get_left()[0] + 0.3 + (n % cols + 0.5) * tw
            y = lo_top - (n // cols + 0.5) * (th + 0.06)
            return r.move_to([x, y, 0])

        self.at("five screenshots a second")
        # grow tiles from here until "think": 3 tiles per 0.6 s visually
        n = 0
        end = self.anch["think"]
        while self.clock + 0.4 <= end and n < 70:
            new = VGroup(*[tile(n + k) for k in range(3)])
            n += 3
            newc = txt(f"frames: {n}", 22, DIM).move_to(counter)
            self.play(LaggedStart(*[FadeIn(x, scale=1.4) for x in new], lag_ratio=0.3), Transform(counter, newc), run_time=0.4)
            self.clock += 0.4
            tiles.add(*new)
            if abs(self.clock - self.anch["grows"]) < 0.4:
                pass
        # think: last tile flashes amber + bubble
        self.at("think")
        last = tile(n)
        last.set_fill(AMBER, 1)
        bub = VGroup(RoundedRectangle(corner_radius=0.2, width=3.6, height=0.6, fill_color=BG, fill_opacity=1, color=AMBER, stroke_width=3),
                     txt("thought: “head to the elevator”", 20, AMBER_T))
        bub[1].move_to(bub[0])
        bub.next_to(frame, RIGHT, buff=0.3).set_y(rail_y - 0.9)
        self.play_(FadeIn(last, scale=1.6), FadeIn(bub, shift=LEFT * 0.2), run_time=0.6)
        limit = txt("or at 120 frames = 24 s", 20, DIM).next_to(counter, RIGHT, buff=0.4)
        self.play_(FadeIn(limit), run_time=0.4)

        # promotion
        self.at("up")
        e3 = card("E3", "“head to the elevator”").move_to(bub)
        self.play_(ReplacementTransform(VGroup(bub, last), e3), run_time=0.5)
        self.play_(e3.animate.move_to([frame.get_center()[0], slots_top - 2 * (card_h + 0.12), 0]), run_time=1.0)
        self.at("wiped at once")
        zero = txt("frames: 0", 22, DIM).move_to(counter)
        self.play_(FadeOut(tiles, shift=DOWN * 0.15), Transform(counter, zero), run_time=0.35)

        # sawtooth plot
        self.at("sawtooth")
        ax = Axes(x_range=[0, 10, 1], y_range=[0, 120, 40], x_length=5.0, y_length=2.2, tips=False,
                  axis_config={"color": DIM, "stroke_width": 2, "include_ticks": False}).to_edge(RIGHT, buff=0.6).shift(DOWN * 1.9)
        ylab = txt("lower sash size", 18, DIM).next_to(ax, UP, buff=0.1, aligned_edge=LEFT)
        xlab = txt("time", 18, DIM).next_to(ax, DOWN, buff=0.1, aligned_edge=RIGHT)
        pts = [(0, 0), (3, 70), (3, 0), (5.5, 120), (5.5, 0), (8, 50), (8, 0), (10, 40)]
        saw = VMobject(color=BLUE, stroke_width=4).set_points_as_corners([ax.c2p(x, y) for x, y in pts])
        self.play_(FadeOut(lo_lab), FadeOut(limit), Create(ax), FadeIn(ylab), FadeIn(xlab), run_time=0.6)
        self.play_(Create(saw), run_time=1.6, rate_func=linear)

        # upper sash fills to capacity, then slides
        self.at("fifteen")
        cap = txt("keeps up to 15 (3 shown)", 22, AMBER_T).next_to(up_lab, DOWN, buff=0.15, aligned_edge=LEFT)
        dots = txt("…", 30, AMBER_T).move_to([frame.get_center()[0], slots_top - 3 * (card_h + 0.12) + 0.1, 0])
        self.play_(FadeIn(cap), FadeIn(dots), run_time=0.5)
        self.at("slides out")
        e16 = card("E4", "the next thought").move_to([frame.get_center()[0], slots_top - 3 * (card_h + 0.12), 0])
        self.play_(FadeOut(dots), FadeIn(e16, shift=UP * 0.3), run_time=0.5)
        group = VGroup(cards[0], cards[1], e3, e16)
        self.play_(cards[0].animate.shift(UP * 0.4).set_opacity(0), *[m.animate.shift(UP * (card_h + 0.12)) for m in (cards[1], e3, e16)], run_time=0.8)

        self.at("minutes of plans")
        upper_box = VGroup(cards[1], e3, e16)
        br1 = Brace(upper_box, LEFT, color=AMBER_T)
        b1t = txt("minutes", 24, AMBER_T, BOLD).next_to(br1, LEFT, buff=0.1)
        self.play_(FadeOut(lab), GrowFromCenter(br1), FadeIn(b1t), run_time=0.6)
        self.at("seconds of footage")
        lower_area = Rectangle(width=W - 0.4, height=rail_y - frame.get_bottom()[1] - 0.3).move_to([frame.get_center()[0], (rail_y + frame.get_bottom()[1]) / 2, 0])
        br2 = Brace(lower_area, LEFT, color=BLUE)
        b2t = txt("≤ 24 s", 24, BLUE, BOLD).next_to(br2, LEFT, buff=0.1)
        self.play_(GrowFromCenter(br2), FadeIn(b2t), run_time=0.6)

        self.at("rewinds")
        snap = VGroup(RoundedRectangle(corner_radius=0.08, width=0.5, height=0.36, color=FG, stroke_width=3), Circle(0.09, color=FG, stroke_width=3))
        snap.next_to(rail, RIGHT, buff=-0.6).shift(UP * 0.0)
        snap.move_to(rail.get_right() + LEFT * 0.5 + DOWN * 0.35)
        arc = CurvedArrow(lower_area.get_bottom() + RIGHT * 1.2, snap.get_bottom() + DOWN * 0.05, angle=PI / 2, color=FG, stroke_width=3)
        ms = txt("each action within 200 ms", 22, FG).next_to(ax, UP, buff=0.55, aligned_edge=LEFT)
        self.play_(FadeIn(snap), Create(arc), FadeIn(ms), run_time=0.8)
        self.finish()


class A5(Timed):
    beat = "A5"

    def construct(self):
        W, H = 5.2, 6.0
        frame = RoundedRectangle(corner_radius=0.25, width=W, height=H, color=FG, stroke_width=5).shift(LEFT * 2.2 + DOWN * 0.3)
        rail = Line(frame.get_left(), frame.get_right(), color=FG, stroke_width=6).set_y(frame.get_center()[1] + 0.1)
        grp = VGroup(frame, rail).set_stroke(opacity=0.3)
        self.add(grp)
        t1 = txt("still hard over hours:", 30, FG, BOLD).next_to(frame, RIGHT, buff=0.5).set_y(1.6)
        l1 = txt("picking an interrupted goal back up", 24, FG).next_to(t1, DOWN, buff=0.5, aligned_edge=LEFT)
        l2 = txt("recognizing a place it's been", 24, FG).next_to(l1, DOWN, buff=0.3, aligned_edge=LEFT)
        self.play_(FadeIn(t1), run_time=0.5)
        self.play_(FadeIn(l1, shift=UP * 0.1), run_time=0.5)
        self.at(self.anch["been"] - 1.3)
        self.play_(FadeIn(l2, shift=UP * 0.1), run_time=0.5)
        self.at("been")
        pin = VGroup(Circle(0.35, color=AMBER, fill_color=AMBER, fill_opacity=0.25, stroke_width=4), txt("?", 34, AMBER_T, BOLD))
        tip = Triangle(color=AMBER, fill_color=AMBER, fill_opacity=0.25, stroke_width=4).scale(0.22).rotate(PI).next_to(pin[0], DOWN, buff=-0.05)
        pinG = VGroup(pin, tip).next_to(frame, RIGHT, buff=0.7).set_y(-2.2)
        note = txt("outside what the memory holds", 20, DIM).next_to(pinG, RIGHT, buff=0.3)
        self.play_(FadeIn(pinG, shift=DOWN * 0.2), FadeIn(note), run_time=0.6)
        nxt = txt("the next frontier, say the authors", 22, AMBER_T).next_to(l2, DOWN, buff=0.6, aligned_edge=LEFT)
        self.play_(FadeIn(nxt), run_time=0.5)
        self.finish()


class A4(Timed):
    beat = "A4"

    def construct(self):
        img = ImageMobject("/tmp/run/runs/2026-12-04/enrich/2612.02332/figures/fig11.png")
        img.height = 7.6
        self.add(img)
        src = txt("Lumine 2, Fig. 11", 18, DIM).to_corner(DR, buff=0.2)
        self.add(src)
        self.at("43 quests")
        # pan: zoom on the quest list, drift down
        self.play_(img.animate.scale(1.7).shift(DOWN * 2.6 + LEFT * 0.4), run_time=1.2)
        lab = VGroup(RoundedRectangle(corner_radius=0.12, width=3.6, height=0.8, fill_color=BG, fill_opacity=0.92, stroke_width=0), txt("43 quests · 23.7 h", 30, FG, BOLD))
        lab[1].move_to(lab[0]); lab.to_corner(UL, buff=0.4)
        self.play_(FadeIn(lab), img.animate.shift(UP * 4.8), run_time=2.6, rate_func=smooth)
        self.at("27 hours")
        self.play_(img.animate.scale(1 / 1.7).move_to(LEFT * 1.8), FadeOut(lab), run_time=0.8)
        # x-axis: 0 h at left edge of plot, 24 h at right edge, in the figure's own pixels
        wpx, hpx = 1243, 1516  # figure size
        def fx(px):
            return img.get_left()[0] + px / wpx * img.width
        def fy(py):
            return img.get_top()[1] - py / hpx * img.height
        x0, x24 = 244, 1222
        x27 = fx(x0 + (x24 - x0) * 27.3 / 24)
        mark = DashedLine([x27, fy(200), 0], [x27, fy(1450), 0], color=AMBER, stroke_width=4)
        ml = VGroup(RoundedRectangle(corner_radius=0.1, width=2.9, height=0.75, fill_color=BG, fill_opacity=0.92, stroke_width=0), txt("players' average 27.3 h", 22, AMBER_T))
        ml[1].move_to(ml[0]); ml.next_to(mark, RIGHT, buff=0.15).set_y(fy(1300))
        self.play_(Create(mark), FadeIn(ml), run_time=0.7)
        self.finish()
