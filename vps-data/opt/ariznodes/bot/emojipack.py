"""110+ extra animated emojis, drawn procedurally (Pillow). Glyphs live in a centred coordinate space
(-48..48) and every emoji = glyph + colour + motion, so the pack stays small and consistent."""
from __future__ import annotations

import math

TAU = 2 * math.pi
GREEN, RED, AMBER, VIOLET, CYAN, PINK, WHITE = (59, 220, 128), (255, 82, 99), (255, 190, 60), (140, 110, 255), (60, 200, 255), (255, 105, 180), (240, 240, 255)
ORANGE, BLUE, GREY, DARK, LIME, TEAL = (255, 130, 50), (80, 130, 255), (150, 150, 180), (20, 17, 31), (170, 230, 70), (40, 200, 190)


class CV:
    """Canvas with a motion transform (scale k, rotation a, offset dx/dy)."""

    def __init__(self, d, k=1.0, a=0.0, dx=0.0, dy=0.0) -> None:
        self.d, self.k, self.a, self.dx, self.dy = d, k, a, dx, dy
        self._c, self._s = math.cos(a), math.sin(a)

    def p(self, x, y):
        return (48 + self.dx + self.k * (x * self._c - y * self._s), 48 + self.dy + self.k * (x * self._s + y * self._c))

    def poly(self, pts, fill=None, outline=None, width=1):
        q = [self.p(x, y) for x, y in pts]
        if fill is not None:
            self.d.polygon(q, fill=fill)
        if outline is not None:
            self.d.line(q + [q[0]], fill=outline, width=max(1, round(width * self.k)), joint="curve")

    def line(self, pts, fill, width=4):
        self.d.line([self.p(x, y) for x, y in pts], fill=fill, width=max(1, round(width * self.k)), joint="curve")

    def circle(self, x, y, r, fill=None, outline=None, width=1):
        cx, cy = self.p(x, y)
        r *= self.k
        self.d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=fill, outline=outline, width=max(1, round(width * self.k)))

    def ell(self, x, y, rx, ry, fill=None, outline=None, width=1, n=28):
        pts = [(x + rx * math.cos(i * TAU / n), y + ry * math.sin(i * TAU / n)) for i in range(n)]
        self.poly(pts, fill, outline, width)

    def rect(self, x0, y0, x1, y1, fill=None, outline=None, width=1):
        self.poly([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], fill, outline, width)

    def rrect(self, x0, y0, x1, y1, r, fill=None, outline=None, width=1):
        pts = []
        for cx, cy, a0 in ((x1 - r, y0 + r, -90), (x1 - r, y1 - r, 0), (x0 + r, y1 - r, 90), (x0 + r, y0 + r, 180)):
            for i in range(7):
                a = math.radians(a0 + i * 15)
                pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
        self.poly(pts, fill, outline, width)

    def arc(self, x, y, r, a0, a1, fill, width=4):
        n = max(6, int(abs(a1 - a0) / 12))
        self.line([(x + r * math.cos(math.radians(a0 + (a1 - a0) * i / n)), y + r * math.sin(math.radians(a0 + (a1 - a0) * i / n))) for i in range(n + 1)], fill, width)


def _star(n, ro, ri, rot=0.0):
    pts = []
    for i in range(n * 2):
        r = ro if i % 2 == 0 else ri
        a = rot + i * math.pi / n - math.pi / 2
        pts.append((r * math.cos(a), r * math.sin(a)))
    return pts


# ---------------------------------------------------------------- glyphs: g(cv, t, col)
def g_info(c, t, col):
    c.circle(0, 0, 34, fill=col); c.circle(0, -16, 5, fill=DARK); c.rrect(-4, -6, 4, 22, 3, fill=DARK)
def g_question(c, t, col):
    c.circle(0, 0, 34, fill=col); c.arc(0, -8, 12, 180, 440, DARK, 6); c.line([(0, 4), (0, 10)], DARK, 6); c.circle(0, 22, 4, fill=DARK)
def g_play(c, t, col):
    c.circle(0, 0, 34, fill=col); c.poly([(-9, -16), (-9, 16), (17, 0)], fill=DARK)
def g_pause(c, t, col):
    c.circle(0, 0, 34, fill=col); c.rrect(-14, -15, -4, 15, 3, fill=DARK); c.rrect(4, -15, 14, 15, 3, fill=DARK)
def g_stop(c, t, col):
    c.circle(0, 0, 34, fill=col); c.rrect(-14, -14, 14, 14, 4, fill=DARK)
def g_plus(c, t, col):
    c.circle(0, 0, 34, fill=col); c.line([(-16, 0), (16, 0)], DARK, 9); c.line([(0, -16), (0, 16)], DARK, 9)
def g_minus(c, t, col):
    c.circle(0, 0, 34, fill=col); c.line([(-16, 0), (16, 0)], DARK, 9)
def g_dots(c, t, col):
    for i in range(3):
        c.circle(-24 + i * 24, -10 * max(0, math.sin((t - i / 6) * TAU)), 8, fill=col)
def g_hourglass(c, t, col):
    c.poly([(-24, -34), (24, -34), (3, 0), (24, 34), (-24, 34), (-3, 0)], outline=col, width=5)
    f = (t * 2) % 1
    c.poly([(-18 + 18 * f, -30 + 26 * f), (18 - 18 * f, -30 + 26 * f), (0, -2)], fill=AMBER)
    c.poly([(-16 * f, 30), (16 * f, 30), (0, 30 - 22 * f)], fill=AMBER)
def g_bell(c, t, col):
    c.poly([(-24, 18), (-18, -8), (-8, -26), (8, -26), (18, -8), (24, 18)], fill=col); c.rect(-28, 18, 28, 24, fill=col); c.circle(0, 30, 6, fill=AMBER)
def g_eye(c, t, col):
    c.ell(0, 0, 36, 20, outline=col, width=5); k = abs(math.sin(t * TAU)) ** 8
    c.ell(0, 0, 11, 11 * (1 - 0.9 * k), fill=col)
def g_key(c, t, col):
    c.circle(-18, 0, 15, outline=col, width=7); c.line([(-3, 0), (34, 0)], col, 7); c.line([(24, 0), (24, 12)], col, 6); c.line([(32, 0), (32, 10)], col, 6)
def g_search(c, t, col):
    c.circle(-6, -6, 22, outline=col, width=7); c.line([(10, 10), (32, 32)], col, 9)
def g_trash(c, t, col):
    c.rect(-20, -16, 20, 34, fill=col); c.rect(-26, -24, 26, -18, fill=col); c.rect(-8, -32, 8, -24, fill=col)
    for x in (-9, 0, 9):
        c.line([(x, -8), (x, 26)], DARK, 3)
def g_pencil(c, t, col):
    c.poly([(-30, 30), (-26, 14), (16, -28), (30, -14), (-12, 28)], fill=col); c.poly([(-30, 30), (-26, 14), (-12, 28)], fill=WHITE)
def g_copy(c, t, col):
    c.rrect(-8, -8, 28, 32, 5, fill=col); c.rrect(-28, -30, 8, 10, 5, outline=WHITE, width=5)
def g_save(c, t, col):
    c.rrect(-28, -28, 28, 28, 6, fill=col); c.rect(-16, -28, 14, -10, fill=DARK); c.rect(-14, 8, 14, 28, fill=WHITE)
def g_filter(c, t, col):
    c.poly([(-30, -26), (30, -26), (6, 2), (6, 28), (-6, 20), (-6, 2)], fill=col)
def g_share(c, t, col):
    pts = [(-22, 0), (22, -22), (22, 22)]
    c.line([pts[0], pts[1]], col, 4); c.line([pts[0], pts[2]], col, 4)
    for x, y in pts:
        c.circle(x, y, 9, fill=col)
def g_cloud(c, t, col):
    c.circle(-14, 6, 16, fill=col); c.circle(6, -6, 22, fill=col); c.circle(22, 10, 14, fill=col); c.rect(-14, 6, 22, 24, fill=col)
def g_wifi(c, t, col):
    for i in range(3):
        on = (t * 3) % 3 >= i
        c.arc(0, 20, 14 + i * 16, 225, 315, col if on else (60, 60, 90), 7)
    c.circle(0, 20, 5, fill=col)
def g_lock_open(c, t, col):
    c.arc(8, -10, 18, 180, 360, WHITE, 7); c.line([(-10, -10), (-10, -2)], WHITE, 7); c.rrect(-26, -2, 26, 34, 7, fill=col); c.circle(0, 14, 5, fill=DARK)
def g_ban(c, t, col):
    c.circle(0, 0, 30, outline=col, width=8); c.line([(-21, 21), (21, -21)], col, 8)
def g_bug(c, t, col):
    c.ell(0, 6, 16, 22, fill=col); c.circle(0, -20, 10, fill=col)
    for s in (-1, 1):
        for y in (-2, 10, 22):
            c.line([(s * 14, y), (s * 28, y + (4 if y > 10 else -4))], col, 4)
        c.line([(s * 4, -28), (s * 14, -38)], col, 3)
def g_finger(c, t, col):
    for i in range(4):
        c.arc(0, 8, 8 + i * 8, 200, 340 + 20 * math.sin(t * TAU + i), col, 4)
    c.line([(0, 8), (0, 34)], col, 4)
def g_hammer(c, t, col):
    c.line([(-22, 30), (14, -14)], (200, 150, 90), 9); c.rrect(-2, -34, 34, -8, 4, fill=col)
def g_calendar(c, t, col):
    c.rrect(-30, -26, 30, 32, 6, fill=WHITE); c.rrect(-30, -26, 30, -8, 6, fill=col)
    for x in (-18, 18):
        c.rrect(x - 3, -34, x + 3, -18, 2, fill=GREY)
    for r in range(2):
        for q in range(3):
            c.rect(-22 + q * 16, 2 + r * 14, -12 + q * 16, 10 + r * 14, fill=col if (r, q) == (1, int(t * 3) % 3) else GREY)
def g_chat(c, t, col):
    c.rrect(-32, -28, 32, 14, 10, fill=col); c.poly([(-14, 10), (-20, 32), (4, 12)], fill=col)
    for i in range(3):
        c.circle(-14 + i * 14, -7, 4 + (2 if int(t * 3) % 3 == i else 0), fill=DARK)
def g_mail2(c, t, col):
    c.rrect(-32, -22, 32, 22, 6, fill=col); c.line([(-30, -18), (0, 6), (30, -18)], DARK, 4)
def g_user(c, t, col):
    c.circle(0, -14, 14, fill=col); c.ell(0, 34, 28, 26, fill=col)
def g_users(c, t, col):
    c.circle(-14, -12, 12, fill=col); c.ell(-14, 30, 20, 20, fill=col); c.circle(16, -8, 11, fill=WHITE); c.ell(16, 32, 18, 18, fill=WHITE)
def g_robot(c, t, col):
    c.line([(0, -34), (0, -24)], col, 4); c.circle(0, -36, 4, fill=AMBER if t < .5 else RED)
    c.rrect(-28, -24, 28, 26, 10, fill=col)
    k = 1 - 0.8 * (abs(math.sin(t * TAU)) ** 12)
    c.ell(-13, -4, 7, 7 * k, fill=DARK); c.ell(13, -4, 7, 7 * k, fill=DARK); c.line([(-12, 14), (12, 14)], DARK, 4)
def g_music(c, t, col):
    c.line([(-8, -28), (-8, 20)], col, 6); c.line([(18, -34), (18, 12)], col, 6); c.poly([(-8, -28), (18, -34), (18, -22), (-8, -16)], fill=col)
    c.ell(-18, 22, 12, 9, fill=col); c.ell(8, 14, 12, 9, fill=col)
def g_dice(c, t, col):
    c.rrect(-28, -28, 28, 28, 9, fill=WHITE); n = 1 + int(t * 6) % 6
    spots = {1: [(0, 0)], 2: [(-14, -14), (14, 14)], 3: [(-14, -14), (0, 0), (14, 14)], 4: [(-14, -14), (14, -14), (-14, 14), (14, 14)],
             5: [(-14, -14), (14, -14), (0, 0), (-14, 14), (14, 14)], 6: [(-14, -16), (14, -16), (-14, 0), (14, 0), (-14, 16), (14, 16)]}
    for x, y in spots[n]:
        c.circle(x, y, 5, fill=col)
def g_coin(c, t, col):
    w = abs(math.cos(t * TAU)) * 32 + 3
    c.ell(0, 0, w, 32, fill=col); c.ell(0, 0, max(1, w - 8), 24, outline=(200, 130, 20), width=3)
def g_money(c, t, col):
    c.rrect(-34, -20, 34, 20, 6, fill=col); c.circle(0, 0, 11, outline=DARK, width=4); c.circle(-24, 0, 3, fill=DARK); c.circle(24, 0, 3, fill=DARK)
def g_flag(c, t, col):
    c.line([(-22, -34), (-22, 36)], WHITE, 6)
    pts = [(-22 + i * 5, -32 + 4 * math.sin(t * TAU - i * 0.8)) for i in range(11)]
    c.poly(pts + [(x, y + 28) for x, y in reversed(pts)], fill=col)
def g_pin(c, t, col):
    c.poly([(0, 38), (-20, 0), (-18, -16), (0, -32), (18, -16), (20, 0)], fill=col); c.circle(0, -12, 8, fill=DARK)
def g_book(c, t, col):
    c.poly([(-34, -24), (0, -16), (0, 30), (-34, 22)], fill=col); c.poly([(34, -24), (0, -16), (0, 30), (34, 22)], fill=WHITE)
    for i in range(3):
        c.line([(-28, -10 + i * 8), (-6, -4 + i * 8)], DARK, 2)
def g_tag(c, t, col):
    c.poly([(-32, -6), (-6, -32), (30, -32), (30, 4), (4, 30)], fill=col); c.circle(14, -16, 5, fill=DARK)
def g_moon(c, t, col):
    c.circle(0, 0, 32, fill=col); c.circle(14, -8, 28, fill=(32, 27, 52))
    for i, (x, y) in enumerate(((26, -24), (30, 14), (18, 30))):
        c.circle(x, y, 2 + (t * 3 + i) % 1 * 2, fill=WHITE)
def g_sun(c, t, col):
    for i in range(10):
        a = i * TAU / 10
        c.line([(30 * math.cos(a), 30 * math.sin(a)), (40 * math.cos(a), 40 * math.sin(a))], col, 5)
    c.circle(0, 0, 22, fill=col)
def g_snow(c, t, col):
    for i in range(3):
        a = i * math.pi / 3
        c.line([(-34 * math.cos(a), -34 * math.sin(a)), (34 * math.cos(a), 34 * math.sin(a))], col, 5)
    c.circle(0, 0, 8, fill=WHITE)
def g_rainbow(c, t, col):
    for i, k in enumerate((RED, AMBER, GREEN, CYAN, VIOLET)):
        c.arc(0, 22, 36 - i * 6, 180, 360, k, 6)
def g_ghost(c, t, col):
    c.circle(0, -8, 26, fill=col); c.rect(-26, -8, 26, 28, fill=col)
    for i in range(4):
        c.circle(-19.5 + i * 13, 28, 6.5, fill=col)
    c.circle(-10, -8, 5, fill=DARK); c.circle(10, -8, 5, fill=DARK)
def g_skull(c, t, col):
    c.circle(0, -6, 28, fill=col); c.rrect(-16, 10, 16, 32, 5, fill=col)
    c.circle(-11, -6, 8, fill=DARK); c.circle(11, -6, 8, fill=DARK); c.poly([(0, 6), (-4, 14), (4, 14)], fill=DARK)
    for x in (-8, 0, 8):
        c.line([(x, 20), (x, 30)], DARK, 2)
def g_cat(c, t, col):
    c.ell(0, 6, 30, 26, fill=col); c.poly([(-28, -10), (-24, -34), (-8, -18)], fill=col); c.poly([(28, -10), (24, -34), (8, -18)], fill=col)
    k = 1 - 0.8 * (abs(math.sin(t * TAU)) ** 12)
    c.ell(-11, 0, 4, 6 * k, fill=DARK); c.ell(11, 0, 4, 6 * k, fill=DARK); c.poly([(0, 8), (-4, 12), (4, 12)], fill=PINK)
    for s in (-1, 1):
        c.line([(s * 8, 14), (s * 30, 10)], WHITE, 2); c.line([(s * 8, 16), (s * 30, 20)], WHITE, 2)
def g_trophy(c, t, col):
    c.poly([(-24, -30), (24, -30), (20, 4), (8, 14), (-8, 14), (-20, 4)], fill=col); c.rect(-5, 14, 5, 26, fill=col); c.rrect(-18, 26, 18, 34, 3, fill=col)
    c.arc(-24, -14, 10, 90, 270, col, 5); c.arc(24, -14, 10, -90, 90, col, 5)
def g_medal(c, t, col):
    c.poly([(-18, -36), (-6, -36), (4, -6), (-8, -6)], fill=RED); c.poly([(18, -36), (6, -36), (-4, -6), (8, -6)], fill=BLUE)
    c.circle(0, 14, 22, fill=col); c.poly(_star(5, 13, 6), fill=(200, 130, 20))
def g_sparkle(c, t, col):
    for x, y, s, ph in ((-8, 4, 1.0, 0), (18, -20, 0.6, .33), (20, 22, 0.5, .66)):
        k = 0.4 + 0.6 * abs(math.sin((t + ph) * math.pi))
        r = 22 * s * k
        c.poly([(x, y - r), (x + r * .25, y - r * .25), (x + r, y), (x + r * .25, y + r * .25), (x, y + r), (x - r * .25, y + r * .25), (x - r, y), (x - r * .25, y - r * .25)], fill=col)
def g_ticket(c, t, col):
    c.rrect(-34, -20, 34, 20, 6, fill=col); c.circle(-34, 0, 7, fill=(32, 27, 52)); c.circle(34, 0, 7, fill=(32, 27, 52))
    c.line([(12, -16), (12, 16)], DARK, 2)
def g_gem(c, t, col):
    c.poly([(-30, -10), (-16, -28), (16, -28), (30, -10), (0, 34)], fill=col); c.poly([(-30, -10), (30, -10), (0, 34)], outline=WHITE, width=2)
    c.line([(-16, -28), (-6, -10), (0, 34)], WHITE, 2); c.line([(16, -28), (6, -10), (0, 34)], WHITE, 2)
def g_verified(c, t, col):
    c.poly(_star(8, 34, 28, t * 0.2), fill=col); c.line([(-14, 0), (-4, 12), (16, -10)], WHITE, 8)
def g_boost(c, t, col):
    for i in range(2):
        y = 14 - i * 22 - (t * 22) % 22
        c.poly([(-24, y + 10), (0, y - 14), (24, y + 10), (24, y + 20), (0, y - 4), (-24, y + 20)], fill=col)
def g_term(c, t, col):
    c.rrect(-34, -26, 34, 26, 6, fill=(15, 12, 28), outline=col, width=3); c.line([(-24, -12), (-12, -4), (-24, 4)], col, 5)
    if t < .5:
        c.rect(-6, 6, 12, 12, fill=col)
def g_docker(c, t, col):
    for r in range(2):
        for q in range(4 - r):
            c.rect(-30 + q * 14 + r * 7, -10 - r * 12, -20 + q * 14 + r * 7, -2 - r * 12, fill=WHITE)
    c.poly([(-34, 0), (30, 0), (24, 20), (0, 30), (-26, 20)], fill=col)
def g_tux(c, t, col):
    c.ell(0, 6, 22, 30, fill=DARK, outline=WHITE, width=2); c.ell(0, 12, 13, 20, fill=WHITE); c.circle(-7, -14, 4, fill=WHITE); c.circle(7, -14, 4, fill=WHITE)
    c.circle(-7, -14, 2, fill=DARK); c.circle(7, -14, 2, fill=DARK); c.poly([(-6, -6), (6, -6), (0, 1)], fill=AMBER)
    c.ell(-14, 34, 10, 5, fill=AMBER); c.ell(14, 34, 10, 5, fill=AMBER)
def g_monitor(c, t, col):
    c.rrect(-34, -28, 34, 16, 5, fill=col); c.rect(-28, -22, 28, 10, fill=(15, 12, 28)); c.rect(-5, 16, 5, 28, fill=col); c.rect(-18, 28, 18, 33, fill=col)
    c.line([(-20 + i * 8, 4 - 10 * abs(math.sin(t * TAU + i))) for i in range(6)], GREEN, 3)
def g_backup(c, t, col):
    g_cloud(CV(c.d, c.k * .8, c.a, c.dx, c.dy - 6), t, col)
    c.line([(0, 34), (0, 12)], WHITE, 5); c.poly([(-10, 20), (0, 8), (10, 20)], fill=WHITE)
def g_camera(c, t, col):
    c.rrect(-34, -18, 34, 28, 7, fill=col); c.rect(-12, -28, 12, -16, fill=col); c.circle(0, 5, 14, fill=DARK); c.circle(0, 5, 8, fill=CYAN if t > .12 else WHITE)
def g_database(c, t, col):
    for i, y in enumerate((-20, 0, 20)):
        c.rect(-26, y - 2, 26, y + 12, fill=col); c.ell(0, y + 12, 26, 8, fill=col); c.ell(0, y - 2, 26, 8, fill=tuple(min(255, v + 40) for v in col))
    c.circle(16, 28 - 20 * ((t * 3) % 3 // 1), 3, fill=WHITE)
def g_cube(c, t, col):
    c.poly([(0, -34), (30, -18), (0, -2), (-30, -18)], fill=tuple(min(255, v + 50) for v in col)); c.poly([(-30, -18), (0, -2), (0, 34), (-30, 18)], fill=col)
    c.poly([(30, -18), (0, -2), (0, 34), (30, 18)], fill=tuple(int(v * .7) for v in col))
def g_rack(c, t, col):
    for i in range(3):
        y = -32 + i * 22
        c.rrect(-30, y, 30, y + 17, 4, fill=col); c.circle(-20, y + 8, 3, fill=GREEN if int(t * 4 + i) % 2 else AMBER); c.line([(-8, y + 8), (22, y + 8)], DARK, 2)
def g_cpu(c, t, col):
    for i in range(4):
        for s in (-1, 1):
            c.line([(-18 + i * 12, s * 22), (-18 + i * 12, s * 34)], WHITE, 3); c.line([(s * 22, -18 + i * 12), (s * 34, -18 + i * 12)], WHITE, 3)
    c.rrect(-24, -24, 24, 24, 5, fill=col); c.rrect(-12, -12, 12, 12, 3, fill=DARK if t < .5 else WHITE)
def g_ram(c, t, col):
    c.rrect(-36, -16, 36, 16, 3, fill=col)
    for i in range(5):
        c.rect(-28 + i * 12, -10, -20 + i * 12, 4 - 0 if int(t * 5) != i else 8, fill=DARK if int(t * 5) != i else WHITE)
    for i in range(9):
        c.rect(-34 + i * 8, 16, -30 + i * 8, 24, fill=AMBER)
def g_down(c, t, col):
    y = 6 * math.sin(t * TAU); c.line([(0, -30 + y), (0, 12 + y)], col, 9); c.poly([(-18, 2 + y), (0, 24 + y), (18, 2 + y)], fill=col); c.rrect(-30, 30, 30, 36, 3, fill=WHITE)
def g_up(c, t, col):
    y = -6 * math.sin(t * TAU); c.line([(0, 30 + y), (0, -12 + y)], col, 9); c.poly([(-18, -2 + y), (0, -24 + y), (18, -2 + y)], fill=col); c.rrect(-30, 30, 30, 36, 3, fill=WHITE)
def g_router(c, t, col):
    c.rrect(-34, 6, 34, 28, 6, fill=col)
    for i in range(3):
        c.circle(-20 + i * 10, 17, 3, fill=GREEN if int(t * 6) % 3 == i else DARK)
    for x in (-24, 24):
        c.line([(x, 6), (x, -22)], col, 5)
    c.arc(0, 0, 14, 225, 315, WHITE, 3)
def g_signal(c, t, col):
    for i in range(4):
        on = i <= int(t * 5) % 5
        c.rrect(-30 + i * 16, 30 - (i + 1) * 14, -20 + i * 16, 30, 2, fill=col if on else (60, 60, 90))
def g_tunnel(c, t, col):
    c.arc(0, 20, 32, 180, 360, col, 8); c.line([(-32, 20), (-32, 34)], col, 8); c.line([(32, 20), (32, 34)], col, 8)
    for i in range(3):
        k = (t + i / 3) % 1
        c.arc(0, 20, 6 + 20 * k, 180, 360, WHITE, 3)
def g_speed(c, t, col):
    c.arc(0, 14, 32, 150, 390, GREY, 7); a = math.radians(150 + 240 * (0.5 + 0.5 * math.sin(t * TAU)))
    c.line([(0, 14), (26 * math.cos(a), 14 + 26 * math.sin(a))], col, 5); c.circle(0, 14, 5, fill=WHITE)
def g_leaf(c, t, col):
    c.poly([(-28, 30), (-20, -10), (10, -34), (32, -30), (28, 0), (0, 26)], fill=col); c.line([(-26, 28), (14, -14)], DARK, 3)
def g_anchor(c, t, col):
    c.circle(0, -26, 7, outline=col, width=5); c.line([(0, -19), (0, 30)], col, 6); c.line([(-14, -8), (14, -8)], col, 5); c.arc(0, 8, 26, 0, 180, col, 6)
def g_wave(c, t, col):
    c.line([(-34 + i * 6, 4 * math.sin(t * TAU + i * .9) - 8 + i * 0) for i in range(12)], col, 7); c.line([(-34 + i * 6, 14 + 4 * math.sin(t * TAU + i * .9 + 1)) for i in range(12)], CYAN, 7)
def g_refresh(c, t, col):
    c.arc(0, 0, 26, 30, 330, col, 8); c.poly([(18, -34), (36, -14), (10, -12)], fill=col)
def g_power(c, t, col):
    c.arc(0, 4, 28, -50, 230, col, 8); c.line([(0, -34), (0, 0)], col, 8)
def g_restart(c, t, col):
    c.arc(0, 0, 26, 30, 330, col, 8); c.poly([(18, -34), (36, -14), (10, -12)], fill=col); c.circle(0, 0, 8, fill=WHITE)
def g_arrow_r(c, t, col):
    x = 6 * math.sin(t * TAU); c.line([(-30 + x, 0), (18 + x, 0)], col, 9); c.poly([(10 + x, -22), (34 + x, 0), (10 + x, 22)], fill=col)
def g_lightning2(c, t, col):
    c.poly([(8, -36), (-22, 6), (-2, 6), (-10, 36), (24, -8), (4, -8)], fill=col)
def g_house(c, t, col):
    c.poly([(-36, -2), (0, -34), (36, -2)], fill=RED); c.rect(-26, -2, 26, 32, fill=col); c.rect(-7, 10, 7, 32, fill=DARK)
def g_gamepad(c, t, col):
    c.rrect(-36, -16, 36, 24, 14, fill=col); c.line([(-22, 0), (-10, 0)], DARK, 4); c.line([(-16, -6), (-16, 6)], DARK, 4)
    c.circle(14, -4, 4, fill=RED); c.circle(24, 4, 4, fill=GREEN if t < .5 else AMBER)
def g_puzzle(c, t, col):
    c.rrect(-26, -22, 22, 26, 4, fill=col); c.circle(0, -26, 8, fill=col); c.circle(26, 2, 8, fill=col)
def g_target(c, t, col):
    for r, k in ((34, col), (24, WHITE), (14, col), (5, WHITE)):
        c.circle(0, 0, r, fill=k)
def g_code(c, t, col):
    c.line([(-12, -22), (-32, 0), (-12, 22)], col, 8); c.line([(12, -22), (32, 0), (12, 22)], col, 8); c.line([(6, -26), (-6, 26)], WHITE, 5)
def g_link(c, t, col):
    c.rrect(-34, -12, 4, 12, 12, outline=col, width=6); c.rrect(-4, -12, 34, 12, 12, outline=WHITE, width=6)
def g_pie(c, t, col):
    c.circle(0, 0, 32, fill=GREY); c.poly([(0, 0)] + [(32 * math.cos(math.radians(-90 + i * 12)), 32 * math.sin(math.radians(-90 + i * 12))) for i in range(0, 24)], fill=col)
def g_bolt_ring(c, t, col):
    c.circle(0, 0, 34, outline=col, width=5); c.poly([(6, -22), (-14, 4), (0, 4), (-6, 24), (14, -4), (0, -4)], fill=AMBER)
def g_rocket2(c, t, col):
    c.poly([(0, -36), (14, -10), (14, 18), (-14, 18), (-14, -10)], fill=WHITE); c.poly([(0, -36), (14, -10), (-14, -10)], fill=col); c.circle(0, 0, 7, fill=CYAN)
    f = 8 + 8 * abs(math.sin(t * 6 * math.pi)); c.poly([(-8, 18), (8, 18), (0, 18 + f)], fill=AMBER)
def g_infinity(c, t, col):
    c.ell(-16, 0, 15, 15, outline=col, width=7); c.ell(16, 0, 15, 15, outline=col, width=7); c.circle(-16 + 32 * (0.5 + 0.5 * math.sin(t * TAU)), 0, 5, fill=WHITE)
def g_fireball(c, t, col):
    c.circle(8, 6, 22, fill=col); c.poly([(-34, -20), (0, -2), (-34, 10)], fill=AMBER); c.circle(8, 6, 11, fill=AMBER)
def g_heartbeat(c, t, col):
    pts = [(-36, 0), (-18, 0), (-10, -18), (0, 24), (10, -6), (18, 0), (36, 0)]
    c.line(pts, col, 6); c.circle(-36 + 72 * t, 0, 5, fill=WHITE)
def g_shieldcheck(c, t, col):
    c.poly([(0, -36), (30, -24), (28, 6), (0, 36), (-28, 6), (-30, -24)], fill=col); c.line([(-12, 0), (-3, 10), (14, -10)], DARK, 7)
def g_star2(c, t, col):
    c.poly(_star(5, 34, 14), fill=col); c.poly(_star(5, 16, 7), fill=WHITE)
def g_heart2(c, t, col):
    c.circle(-12, -8, 16, fill=col); c.circle(12, -8, 16, fill=col); c.poly([(-27, -2), (27, -2), (0, 32)], fill=col)
def g_check2(c, t, col):
    c.circle(0, 0, 34, outline=col, width=6); c.line([(-14, 2), (-4, 14), (16, -10)], col, 8)
def g_cross2(c, t, col):
    c.circle(0, 0, 34, outline=col, width=6); c.line([(-14, -14), (14, 14)], col, 8); c.line([(14, -14), (-14, 14)], col, 8)

# ---------------------------------------------------------------- motions: m(t) -> (k, a, dx, dy)
def m_pulse(t): return (0.92 + 0.12 * (0.5 + 0.5 * math.sin(t * TAU)), 0, 0, 0)
def m_spin(t): return (1, t * TAU, 0, 0)
def m_bounce(t): return (1, 0, 0, -7 * abs(math.sin(t * math.pi * 2)))
def m_sway(t): return (1, 0.25 * math.sin(t * TAU), 0, 0)
def m_float(t): return (1, 0, 0, 4 * math.sin(t * TAU))
def m_none(t): return (1, 0, 0, 0)
def m_shake(t): return (1, 0.08 * math.sin(t * TAU * 3), 3 * math.sin(t * TAU * 3), 0)
def m_beat(t): return (1 + 0.14 * max(0, math.sin(t * TAU * 2)) ** 3, 0, 0, 0)
def m_slow(t): return (1, t * TAU * 0.5 if False else 0.0, 0, 0)

MOTION = {"pulse": m_pulse, "spin": m_spin, "bounce": m_bounce, "sway": m_sway, "float": m_float, "none": m_none, "shake": m_shake, "beat": m_beat}

# key: (glyph, colour, motion, category, unicode fallback)
SPEC = {
    "info": (g_info, CYAN, "pulse", "Status", "ℹ️"), "question": (g_question, VIOLET, "sway", "Status", "❓"), "play": (g_play, GREEN, "pulse", "Status", "▶️"),
    "pause_btn": (g_pause, AMBER, "pulse", "Status", "⏸️"), "stop_btn": (g_stop, RED, "pulse", "Status", "⏹️"), "dots": (g_dots, VIOLET, "none", "Status", "💬"),
    "hourglass": (g_hourglass, CYAN, "none", "Status", "⏳"), "check2": (g_check2, GREEN, "pulse", "Status", "✅"), "cross2": (g_cross2, RED, "pulse", "Status", "❌"),
    "ok_blue": (g_check2, BLUE, "pulse", "Status", "☑️"), "warn2": (g_info, AMBER, "shake", "Status", "⚠️"), "target": (g_target, RED, "pulse", "Status", "🎯"),
    "server2": (g_rack, VIOLET, "float", "Servers", "🗄️"), "rack": (g_rack, CYAN, "none", "Servers", "🗄️"), "cpu": (g_cpu, GREEN, "pulse", "Servers", "🧮"),
    "ram": (g_ram, CYAN, "none", "Servers", "🧠"), "database": (g_database, VIOLET, "none", "Servers", "🗃️"), "container": (g_cube, ORANGE, "float", "Servers", "📦"),
    "terminal": (g_term, GREEN, "none", "Servers", "💻"), "docker": (g_docker, BLUE, "float", "Servers", "🐳"), "tux": (g_tux, GREY, "sway", "Servers", "🐧"),
    "vm": (g_monitor, VIOLET, "none", "Servers", "🖥️"), "backup": (g_backup, CYAN, "float", "Servers", "💾"), "snapshot": (g_camera, PINK, "pulse", "Servers", "📸"),
    "cloud": (g_cloud, CYAN, "float", "Servers", "☁️"), "speed": (g_speed, GREEN, "none", "Servers", "⏱️"), "pie": (g_pie, VIOLET, "spin", "Servers", "🥧"),
    "code": (g_code, GREEN, "pulse", "Servers", "👨‍💻"), "puzzle": (g_puzzle, PINK, "sway", "Servers", "🧩"), "house": (g_house, AMBER, "bounce", "Servers", "🏠"),
    "wifi": (g_wifi, CYAN, "none", "Network", "📶"), "tunnel": (g_tunnel, VIOLET, "none", "Network", "🚇"), "router": (g_router, GREEN, "none", "Network", "📡"),
    "signal": (g_signal, GREEN, "none", "Network", "📶"), "download": (g_down, GREEN, "none", "Network", "📥"), "upload": (g_up, CYAN, "none", "Network", "📤"),
    "link2": (g_link, CYAN, "pulse", "Network", "🔗"), "wave": (g_wave, CYAN, "none", "Network", "🌊"), "infinity": (g_infinity, VIOLET, "none", "Network", "♾️"),
    "unlock": (g_lock_open, GREEN, "sway", "Security", "🔓"), "key2": (g_key, AMBER, "sway", "Security", "🔑"), "eye": (g_eye, CYAN, "none", "Security", "👁️"),
    "bug": (g_bug, RED, "shake", "Security", "🐛"), "ban": (g_ban, RED, "pulse", "Security", "🚫"), "fingerprint": (g_finger, GREEN, "pulse", "Security", "🧬"),
    "shieldcheck": (g_shieldcheck, GREEN, "pulse", "Security", "🛡️"), "skull": (g_skull, WHITE, "shake", "Security", "💀"), "ghost": (g_ghost, WHITE, "float", "Security", "👻"),
    "hammer": (g_hammer, ORANGE, "sway", "Actions", "🔨"), "plus": (g_plus, GREEN, "pulse", "Actions", "➕"), "minus": (g_minus, RED, "pulse", "Actions", "➖"),
    "trash": (g_trash, RED, "shake", "Actions", "🗑️"), "search": (g_search, CYAN, "sway", "Actions", "🔍"), "edit": (g_pencil, AMBER, "sway", "Actions", "✏️"),
    "copy": (g_copy, CYAN, "pulse", "Actions", "📋"), "save": (g_save, BLUE, "pulse", "Actions", "💾"), "filter": (g_filter, VIOLET, "pulse", "Actions", "🔽"),
    "share": (g_share, PINK, "pulse", "Actions", "🔀"), "refresh": (g_refresh, CYAN, "spin", "Actions", "🔄"), "power": (g_power, GREEN, "pulse", "Actions", "🔌"),
    "restart": (g_restart, AMBER, "spin", "Actions", "🔁"), "arrow": (g_arrow_r, GREEN, "none", "Actions", "➡️"), "zap": (g_lightning2, AMBER, "beat", "Actions", "⚡"),
    "bolt_ring": (g_bolt_ring, AMBER, "spin", "Actions", "🌩️"), "rocket2": (g_rocket2, VIOLET, "float", "Actions", "🚀"), "fireball": (g_fireball, ORANGE, "shake", "Actions", "☄️"),
    "bell2": (g_bell, AMBER, "sway", "Actions", "🔔"), "anchor": (g_anchor, BLUE, "sway", "Actions", "⚓"),
    "calendar": (g_calendar, RED, "none", "Time", "📅"), "hourglass2": (g_hourglass, AMBER, "none", "Time", "⌛"), "heartbeat": (g_heartbeat, RED, "none", "Time", "💓"),
    "chat": (g_chat, CYAN, "float", "Social", "💬"), "mail2": (g_mail2, VIOLET, "bounce", "Social", "📧"), "user": (g_user, CYAN, "float", "Social", "👤"),
    "users": (g_users, VIOLET, "float", "Social", "👥"), "robot": (g_robot, VIOLET, "float", "Social", "🤖"), "music": (g_music, PINK, "bounce", "Social", "🎵"),
    "dice": (g_dice, VIOLET, "shake", "Social", "🎲"), "coin": (g_coin, AMBER, "none", "Social", "🪙"), "money": (g_money, GREEN, "float", "Social", "💵"),
    "flag": (g_flag, RED, "none", "Social", "🚩"), "pin": (g_pin, RED, "bounce", "Social", "📍"), "book": (g_book, VIOLET, "float", "Social", "📖"),
    "tag": (g_tag, PINK, "sway", "Social", "🏷️"), "cat": (g_cat, AMBER, "float", "Social", "🐱"), "gamepad": (g_gamepad, VIOLET, "shake", "Social", "🎮"),
    "moon": (g_moon, AMBER, "float", "Nature", "🌙"), "sun": (g_sun, AMBER, "spin", "Nature", "☀️"), "snow": (g_snow, CYAN, "spin", "Nature", "❄️"),
    "rainbow": (g_rainbow, WHITE, "float", "Nature", "🌈"), "leaf": (g_leaf, GREEN, "sway", "Nature", "🍃"),
    "trophy": (g_trophy, AMBER, "bounce", "Premium", "🏆"), "medal": (g_medal, AMBER, "sway", "Premium", "🏅"), "sparkles": (g_sparkle, AMBER, "none", "Premium", "✨"),
    "ticket": (g_ticket, PINK, "sway", "Premium", "🎫"), "gem": (g_gem, CYAN, "pulse", "Premium", "💎"), "verified": (g_verified, BLUE, "pulse", "Premium", "☑️"),
    "boost": (g_boost, PINK, "none", "Premium", "⏫"), "star2": (g_star2, AMBER, "spin", "Premium", "🌟"), "heart2": (g_heart2, RED, "beat", "Premium", "❤️"),
    "diamond": (g_gem, PINK, "spin", "Premium", "💠"), "crown2": (g_trophy, VIOLET, "pulse", "Premium", "👑"),
}
# colour/motion variants to widen the pack with distinct, useful status colours
for _n, _src, _col, _mo in (("check_cyan", "check2", CYAN, "pulse"), ("cross_amber", "cross2", AMBER, "pulse"), ("play_cyan", "play", CYAN, "pulse"),
                            ("stop_amber", "stop_btn", AMBER, "pulse"), ("pause_cyan", "pause_btn", CYAN, "pulse"), ("info_violet", "info", VIOLET, "pulse"),
                            ("heart_violet", "heart2", VIOLET, "beat"), ("gem_pink", "gem", PINK, "pulse"), ("bolt_cyan", "zap", CYAN, "beat"),
                            ("fire_blue", "fireball", BLUE, "shake"), ("cloud_violet", "cloud", VIOLET, "float"), ("lock_green", "unlock", GREEN, "sway")):
    SPEC[_n] = (SPEC[_src][0], _col, _mo, SPEC[_src][3], SPEC[_src][4])


def make_draw(key: str):
    glyph, col, motion, _cat, _u = SPEC[key]
    mfn = MOTION[motion]

    def draw(d, t):
        k, a, dx, dy = mfn(t)
        glyph(CV(d, k, a, dx, dy), t, col)
    return draw


def pack() -> dict[str, object]:
    return {f"az_{k}": make_draw(k) for k in SPEC}


def categories() -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for k, v in SPEC.items():
        out.setdefault(v[3], []).append(k)
    return out


def fallbacks() -> dict[str, str]:
    return {k: v[4] for k, v in SPEC.items()}
