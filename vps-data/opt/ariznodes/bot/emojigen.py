"""Procedural animated emoji pack (GIF). Used by -nqn_setup so the bot has animated emojis
without needing Nitro and without any external download. Requires Pillow (optional)."""
from __future__ import annotations

import io
import math

try:
    from PIL import Image, ImageDraw
except Exception:  # Pillow missing -> pack unavailable, bot falls back to unicode emojis
    Image = ImageDraw = None  # type: ignore

S = 96
BG = (20, 17, 31)
GREEN, RED, AMBER, VIOLET, CYAN, PINK, WHITE = (59, 220, 128), (255, 82, 99), (255, 190, 60), (140, 110, 255), (60, 200, 255), (255, 105, 180), (240, 240, 255)


def _frame(fn, t: float):
    im = Image.new("RGB", (S, S), BG)
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((2, 2, S - 3, S - 3), 22, fill=(32, 27, 52))
    fn(d, t)
    return im


def _pulse(t: float, lo: float = 0.85, hi: float = 1.1) -> float:
    return lo + (hi - lo) * (0.5 + 0.5 * math.sin(t * 2 * math.pi))


def _circle(d, cx, cy, r, **kw):
    d.ellipse((cx - r, cy - r, cx + r, cy + r), **kw)


def spinner(d, t):
    for i in range(10):
        a = (t * 2 * math.pi) - i * 0.5
        x, y = 48 + 26 * math.cos(a), 48 + 26 * math.sin(a)
        c = tuple(int(v * (1 - i / 11)) for v in VIOLET)
        _circle(d, x, y, 8 - i * 0.5, fill=c)


def check(d, t):
    r = 34 * _pulse(t, 0.95, 1.05)
    _circle(d, 48, 48, r, fill=GREEN)
    p = min(1.0, t * 2.2)
    pts = [(30, 49), (42, 61), (66, 35)]
    seg = [pts[0], pts[1]] if p < 0.5 else pts
    if p < 0.5:
        k = p / 0.5
        seg = [pts[0], (pts[0][0] + (pts[1][0] - pts[0][0]) * k, pts[0][1] + (pts[1][1] - pts[0][1]) * k)]
    elif p < 1:
        k = (p - 0.5) / 0.5
        seg = [pts[0], pts[1], (pts[1][0] + (pts[2][0] - pts[1][0]) * k, pts[1][1] + (pts[2][1] - pts[1][1]) * k)]
    d.line(seg, fill=(15, 40, 25), width=9, joint="curve")


def cross(d, t):
    _circle(d, 48, 48, 34 * _pulse(t, 0.95, 1.05), fill=RED)
    d.line((34, 34, 62, 62), fill=WHITE, width=9)
    d.line((62, 34, 34, 62), fill=WHITE, width=9)


def rocket(d, t):
    y = 4 * math.sin(t * 2 * math.pi)
    fl = 10 + 8 * abs(math.sin(t * 6 * math.pi))
    d.polygon([(40, 62 + y), (56, 62 + y), (48, 62 + fl + y)], fill=AMBER)
    d.ellipse((38, 22 + y, 58, 66 + y), fill=WHITE)
    d.polygon([(38, 34 + y), (48, 12 + y), (58, 34 + y)], fill=RED)
    d.polygon([(38, 54 + y), (28, 68 + y), (38, 64 + y)], fill=VIOLET)
    d.polygon([(58, 54 + y), (68, 68 + y), (58, 64 + y)], fill=VIOLET)
    _circle(d, 48, 42 + y, 5, fill=CYAN)


def server(d, t):
    for i in range(3):
        y = 16 + i * 22
        d.rounded_rectangle((18, y, 78, y + 17), 5, fill=(60, 54, 90))
        on = math.sin(t * 2 * math.pi * (1 + i * 0.5) + i) > 0
        _circle(d, 29, y + 8, 4, fill=GREEN if on else (40, 80, 60))
        _circle(d, 41, y + 8, 3, fill=AMBER if not on else (90, 80, 40))
        d.line((52, y + 8, 70, y + 8), fill=(110, 100, 150), width=2)


def bolt(d, t):
    k = _pulse(t, 0.9, 1.12)
    pts = [(54, 10), (24, 54), (44, 54), (38, 86), (72, 40), (50, 40)]
    d.polygon([(48 + (x - 48) * k, 48 + (y - 48) * k) for x, y in pts], fill=AMBER)


def _star_pts(cx, cy, ro, ri, rot=0.0):
    pts = []
    for i in range(10):
        r = ro if i % 2 == 0 else ri
        a = rot + i * math.pi / 5 - math.pi / 2
        pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


def star(d, t):
    k = _pulse(t, 0.85, 1.12)
    d.polygon(_star_pts(48, 50, 36 * k, 15 * k, math.sin(t * 2 * math.pi) * 0.15), fill=AMBER)


def heart(d, t):
    k = _pulse(t, 0.88, 1.15)
    r = 15 * k
    _circle(d, 48 - r * 0.9, 40, r, fill=PINK)
    _circle(d, 48 + r * 0.9, 40, r, fill=PINK)
    d.polygon([(48 - r * 1.85, 44), (48 + r * 1.85, 44), (48, 44 + r * 2.7)], fill=PINK)


def fire(d, t):
    w = 3 * math.sin(t * 4 * math.pi)
    d.polygon([(48, 8), (70 + w, 46), (66, 76), (48, 86), (30, 76), (26 - w, 46)], fill=(255, 110, 40))
    d.polygon([(48, 34), (60 - w, 58), (57, 76), (48, 82), (39, 76), (36 + w, 58)], fill=AMBER)


def warn(d, t):
    k = _pulse(t, 0.92, 1.06)
    d.polygon([(48, 12 * k), (86 - (86 - 48) * (1 - k), 80), (10 + 38 * (1 - k), 80)], fill=AMBER)
    d.rounded_rectangle((44, 34, 52, 58), 3, fill=(60, 40, 0))
    _circle(d, 48, 68, 4.5, fill=(60, 40, 0))


def lock(d, t):
    g = 3 * math.sin(t * 2 * math.pi)
    d.arc((30, 14 - g, 66, 54 - g), 180, 360, fill=WHITE, width=7)
    d.line((31, 34 - g / 2, 31, 46), fill=WHITE, width=7)
    d.line((65, 34 - g / 2, 65, 46), fill=WHITE, width=7)
    d.rounded_rectangle((22, 44, 74, 82), 8, fill=VIOLET)
    _circle(d, 48, 61, 5, fill=BG)
    d.rectangle((46, 62, 50, 72), fill=BG)


def dot_on(d, t):
    r = 12 + 4 * math.sin(t * 2 * math.pi)
    _circle(d, 48, 48, r + 12, outline=(40, 120, 80), width=3)
    _circle(d, 48, 48, r, fill=GREEN)


def dot_off(d, t):
    r = 12 + 4 * math.sin(t * 2 * math.pi)
    _circle(d, 48, 48, r + 12, outline=(130, 40, 55), width=3)
    _circle(d, 48, 48, r, fill=RED)


def crown(d, t):
    d.polygon([(16, 70), (16, 28), (34, 48), (48, 20), (62, 48), (80, 28), (80, 70)], fill=AMBER)
    d.rectangle((16, 70, 80, 78), fill=(220, 150, 30))
    s = 0.5 + 0.5 * math.sin(t * 2 * math.pi)
    _circle(d, 48, 22, 4 + 3 * s, fill=WHITE)
    _circle(d, 16, 28, 3, fill=RED)
    _circle(d, 80, 28, 3, fill=RED)


def globe(d, t):
    _circle(d, 48, 48, 34, outline=CYAN, width=5)
    for k in (0.2, 0.6):
        w = abs(math.cos(t * math.pi + k * 3)) * 34
        d.ellipse((48 - w, 14, 48 + w, 82), outline=CYAN, width=3)
    d.line((14, 48, 82, 48), fill=CYAN, width=3)


def node(d, t):
    pts = [(48 + 32 * math.cos(i * math.pi / 3), 48 + 32 * math.sin(i * math.pi / 3)) for i in range(6)]
    d.polygon(pts, outline=VIOLET, width=5)
    _circle(d, 48, 48, 9, fill=VIOLET)
    a = t * 2 * math.pi
    _circle(d, 48 + 32 * math.cos(a), 48 + 32 * math.sin(a), 6, fill=GREEN)


def ping(d, t):
    for i in range(3):
        k = (t + i / 3) % 1
        r = 8 + 32 * k
        c = tuple(int(v * (1 - k)) + int(BG[j] * k) for j, v in enumerate(CYAN))
        _circle(d, 48, 48, r, outline=c, width=4)
    _circle(d, 48, 48, 7, fill=CYAN)



def gear(d, t):
    a0 = t * math.pi / 4
    for i in range(8):
        a = a0 + i * math.pi / 4
        x, y = 48 + 30 * math.cos(a), 48 + 30 * math.sin(a)
        _circle(d, x, y, 7, fill=VIOLET)
    _circle(d, 48, 48, 26, fill=VIOLET)
    _circle(d, 48, 48, 11, fill=BG)


def clock(d, t):
    _circle(d, 48, 48, 34, outline=CYAN, width=5)
    for h, ln, w in ((t * 2 * math.pi, 26, 4), (t * 2 * math.pi / 12, 18, 6)):
        a = h - math.pi / 2
        d.line((48, 48, 48 + ln * math.cos(a), 48 + ln * math.sin(a)), fill=WHITE, width=w)
    _circle(d, 48, 48, 4, fill=AMBER)


def chart(d, t):
    for i in range(4):
        h = 14 + 44 * (0.5 + 0.5 * math.sin(t * 2 * math.pi + i * 1.3))
        d.rounded_rectangle((16 + i * 16, 82 - h, 28 + i * 16, 82), 3, fill=(GREEN, CYAN, VIOLET, AMBER)[i])


def disk(d, t):
    _circle(d, 48, 48, 34, fill=(70, 64, 100))
    _circle(d, 48, 48, 10, fill=BG)
    a = t * 2 * math.pi
    d.line((48, 48, 48 + 30 * math.cos(a), 48 + 30 * math.sin(a)), fill=CYAN, width=4)


def mail(d, t):
    y = 4 * abs(math.sin(t * 2 * math.pi))
    d.rounded_rectangle((14, 28 - y, 82, 72 - y), 8, fill=WHITE)
    d.line((14, 32 - y, 48, 56 - y, 82, 32 - y), fill=VIOLET, width=5)
    _circle(d, 74, 28 - y, 8, fill=RED)


def shield(d, t):
    k = _pulse(t, 0.92, 1.06)
    pts = [(48, 10), (80, 22), (76, 54), (48, 86), (20, 54), (16, 22)]
    d.polygon([(48 + (x - 48) * k, 48 + (y - 48) * k) for x, y in pts], fill=CYAN)
    d.line((34, 48, 44, 60, 64, 34), fill=BG, width=7, joint="curve")


def net(d, t):
    for i in range(3):
        on = (t * 3) % 3 >= i
        c = CYAN if on else (50, 70, 90)
        d.arc((48 - 12 * (i + 1), 66 - 12 * (i + 1), 48 + 12 * (i + 1), 66 + 12 * (i + 1)), 225, 315, fill=c, width=5)
    _circle(d, 48, 66, 5, fill=CYAN)


def party(d, t):
    d.polygon([(20, 80), (44, 36), (62, 66)], fill=AMBER)
    for i, c in enumerate((RED, GREEN, CYAN, PINK, VIOLET, AMBER)):
        a = i * 1.05 + t * 2 * math.pi
        r = 12 + 22 * ((t + i / 6) % 1)
        _circle(d, 54 + r * math.cos(a) * 0.9, 38 + r * math.sin(a) * 0.9, 4, fill=c)


PACK = {
    "az_spinner": spinner, "az_check": check, "az_cross": cross, "az_rocket": rocket, "az_server": server,
    "az_bolt": bolt, "az_star": star, "az_heart": heart, "az_fire": fire, "az_warn": warn, "az_lock": lock,
    "az_on": dot_on, "az_off": dot_off, "az_crown": crown, "az_globe": globe, "az_node": node, "az_ping": ping,
    "az_gear": gear, "az_clock": clock, "az_chart": chart, "az_disk": disk, "az_mail": mail, "az_shield": shield,
    "az_net": net, "az_party": party,
}
# emoji registry key -> pack name
KEY_TO_PACK = {
    "spinner": "az_spinner", "check": "az_check", "cross": "az_cross", "rocket": "az_rocket", "server": "az_server",
    "bolt": "az_bolt", "star": "az_star", "heart": "az_heart", "fire": "az_fire", "warn": "az_warn", "lock": "az_lock",
    "on": "az_on", "off": "az_off", "crown": "az_crown", "globe": "az_globe", "node": "az_node", "ping": "az_ping",
    "gear": "az_gear", "tool": "az_gear", "wrench": "az_gear", "clock": "az_clock", "timer": "az_clock", "chart": "az_chart",
    "cpu": "az_chart", "disk": "az_disk", "ram": "az_disk", "mail": "az_mail", "shield": "az_shield", "net": "az_net",
    "party": "az_party", "gift": "az_party",
}


# ---- extended pack (bot/emojipack.py): 114 more animated emojis -> 139 total
from . import emojipack as _xp  # noqa: E402

PACK.update(_xp.pack() if Image is not None else {})
for _k in _xp.SPEC:
    KEY_TO_PACK[_k] = f"az_{_k}"
KEY_TO_PACK["eye"] = "az_eye"
KEY_TO_PACK["cpu"] = "az_cpu"
KEY_TO_PACK["ram"] = "az_ram"
KEY_TO_PACK["tool"] = "az_hammer"
KEY_TO_PACK["user"] = "az_user"
KEY_TO_PACK["users"] = "az_users"
KEY_TO_PACK["chat"] = "az_chat"
KEY_TO_PACK["cloud"] = "az_cloud"
KEY_TO_PACK["tux"] = "az_tux"
KEY_TO_PACK["gift"] = "az_ticket"
KEY_TO_PACK["search"] = "az_search"
KEY_TO_PACK["plus"] = "az_plus"
KEY_TO_PACK["minus"] = "az_minus"
KEY_TO_PACK["trash"] = "az_trash"
KEY_TO_PACK["term"] = "az_terminal"
KEY_TO_PACK["flag"] = "az_flag"
KEY_TO_PACK["tag"] = "az_tag"
KEY_TO_PACK["moon"] = "az_moon"
KEY_TO_PACK["sun"] = "az_sun"
KEY_TO_PACK["box"] = "az_container"
KEY_TO_PACK["link"] = "az_link2"
KEY_TO_PACK["info"] = "az_info"
KEY_TO_PACK["bell"] = "az_bell2"
KEY_TO_PACK["key"] = "az_key2"
KEY_TO_PACK["dice"] = "az_dice"
KEY_TO_PACK["camera"] = "az_snapshot"
KEY_TO_PACK["pause"] = "az_pause_btn"
KEY_TO_PACK["ctrl"] = "az_gear"
KEY_TO_PACK["id"] = "az_tag"
KEY_TO_PACK["folder"] = "az_database"

CATEGORIES: dict[str, list[str]] = {
    "Status": ["check", "cross", "warn", "on", "off", "pause", "spinner"],
    "Servers": ["server", "node", "cpu", "ram", "disk", "tux", "box", "term", "id", "folder"],
    "Actions": ["rocket", "bolt", "gear", "tool", "wrench", "ctrl", "plus", "minus", "trash", "search", "bell", "camera"],
    "Network": ["globe", "net", "ping", "link", "cloud"],
    "Security": ["lock", "key", "shield", "eye"],
    "Time": ["clock", "timer", "chart"],
    "Social": ["crown", "star", "heart", "fire", "party", "gift", "mail", "user", "users", "chat", "dice", "flag", "tag", "moon", "sun", "info"],
}
for _cat, _keys in _xp.categories().items():
    CATEGORIES.setdefault(_cat, [])
    CATEGORIES[_cat] += [k for k in _keys]
KEY_TO_PACK.setdefault("wrench", "az_gear")


def pack_count() -> int:
    return len(PACK)


def available() -> bool:
    return Image is not None


def make_gif(name: str, frames: int = 14, duration: int = 70) -> bytes:
    if not available():
        raise RuntimeError("Pillow is not installed")
    fn = PACK[name]
    imgs = [_frame(fn, i / frames) for i in range(frames)]
    buf = io.BytesIO()
    imgs[0].save(buf, format="GIF", save_all=True, append_images=imgs[1:], duration=duration, loop=0, disposal=2)
    return buf.getvalue()


def make_pack() -> dict[str, bytes]:
    return {name: make_gif(name) for name in PACK}
