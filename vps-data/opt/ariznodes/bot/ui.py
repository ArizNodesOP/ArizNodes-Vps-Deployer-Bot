"""Premium look: emoji registry (animated via NQN-style custom emojis), bold-italic text, bars, embeds."""
from __future__ import annotations

import re
import time

import discord

from .config import FOOTER, cfg

FOOTER_PLAIN = FOOTER.replace("-# ", "").replace("  ", " ").strip(" •") + " •"
from .images import DEPLOY_STEPS

SPIN = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"

# key -> unicode fallback. When an animated emoji is registered for the key it replaces the fallback.
DEFAULT_EMOJI: dict[str, str] = {
    "spinner": "⏳", "check": "✅", "cross": "❌", "rocket": "🚀", "server": "🖥️", "warn": "⚠️", "bolt": "⚡",
    "star": "⭐", "crown": "👑", "fire": "🔥", "heart": "💜", "lock": "🔐", "key": "🔑", "globe": "🌐",
    "node": "🧩", "clock": "⏰", "chart": "📊", "cpu": "🧮", "ram": "🧠", "disk": "💾", "on": "🟢", "off": "🔴",
    "pause": "🟡", "mail": "📬", "tool": "🛠️", "shield": "🛡️", "info": "ℹ️", "party": "🎉", "gear": "⚙️",
    "link": "🔗", "trash": "🗑️", "folder": "📁", "user": "👤", "users": "👥", "dice": "🎲", "ping": "🏓",
    "box": "📦", "tag": "🏷️", "eye": "👁️", "bell": "🔔", "wrench": "🔧", "cloud": "☁️", "term": "💻",
    "plus": "➕", "minus": "➖", "search": "🔍", "chat": "💬", "flag": "🚩", "tux": "🐧", "ctrl": "🎛️",
    "id": "🆔", "timer": "⏱️", "camera": "📸", "net": "📡", "moon": "🌙", "sun": "☀️", "gift": "🎁",
}

from .emojikeys import FALLBACK as _EXTRA_FALLBACK  # noqa: E402

for _k, _v in _EXTRA_FALLBACK.items():
    DEFAULT_EMOJI.setdefault(_k, _v)

_CUSTOM = re.compile(r"^<a?:\w{2,32}:\d{15,25}>$")


class Emojis:
    def __init__(self) -> None:
        self.custom: dict[str, str] = {}

    def load(self, rows: list[dict]) -> None:
        self.custom = {r["key"]: r["value"] for r in rows if _CUSTOM.match(r["value"])}

    def __call__(self, key: str) -> str:
        return self.custom.get(key) or DEFAULT_EMOJI.get(key, "▫️")

    @staticmethod
    def valid(value: str) -> bool:
        return bool(_CUSTOM.match(value))


EM = Emojis()


def e(key: str) -> str:
    return EM(key)


def bi(text: object) -> str:
    """bold + italic."""
    s = str(text).strip()
    return f"***{s}***" if s else ""


def bar(pct: float, width: int = 8) -> str:
    pct = max(0.0, min(100.0, pct))
    filled = int(round(pct / 100 * width))
    block = "🟩" if pct < 60 else ("🟨" if pct < 85 else "🟥")
    return block * filled + "⬛" * (width - filled)


def fmt_dur(seconds: float) -> str:
    s = int(seconds)
    d, s = divmod(s, 86400)
    h, s = divmod(s, 3600)
    m, s = divmod(s, 60)
    if d:
        return f"{d}d {h}h {m}m"
    if h:
        return f"{h}h {m}m"
    if m:
        return f"{m}m {s}s"
    return f"{s}s"


def fmt_bytes(n: float) -> str:
    n = float(n)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


def lifetime_line(expires_at: int, suspended: bool = False) -> str:
    if not expires_at:
        return f"{e('on')} Active (never expires)"
    left = expires_at - int(time.time())
    if suspended:
        return f"{e('off')} Suspended • <t:{expires_at}:R>"
    if left <= 0:
        return f"{e('off')} Expired • <t:{expires_at}:R>"
    days = max(0, left // 86400)
    dot = e("on") if days >= 3 else e("pause")
    return f"{dot} Active ({days}d left) • <t:{expires_at}:R>"


def status_dot(status: str) -> str:
    s = status.lower()
    return e("on") if s == "running" else (e("pause") if s in ("frozen", "creating") else e("off"))


def theme_color() -> discord.Colour:
    return discord.Colour(int(getattr(cfg, "THEME_COLOR", 0x7C5CFF)))


KIND_COLOR = {"ok": 0x3BDC80, "err": 0xFF5263, "warn": 0xFFBE3C, "info": 0x7C5CFF}


def embed(title: str, description: str = "", kind: str = "info", fields: list[tuple[str, str, bool]] | None = None) -> discord.Embed:
    em = discord.Embed(title=title[:256], description=description[:4000], colour=discord.Colour(KIND_COLOR.get(kind, 0x7C5CFF)))
    for name, value, inline in fields or []:
        em.add_field(name=name[:256], value=(value or "​")[:1024], inline=inline)
    em.set_footer(text=FOOTER_PLAIN)
    return em


def ok_embed(text: str, title: str = "Done") -> discord.Embed:
    return embed(f"{e('check')} {title}", bi(text), "ok")


def err_embed(text: str, title: str = "Something went wrong") -> discord.Embed:
    return embed(f"{e('cross')} {title}", bi(text), "err")


def warn_embed(text: str, title: str = "Heads up") -> discord.Embed:
    return embed(f"{e('warn')} {title}", bi(text), "warn")


def specs(ram: int, cpu: int, disk: int) -> str:
    return f"**{ram} GB RAM** • **{cpu} vCPU** • **{disk} GB disk**"


# ---------- the four deploy messages (formats requested by the owner) ----------

def select_node_text(ram: int, cpu: int, disk: int, user_id: int, days: int) -> str:
    return (
        f"## Select a node\n{specs(ram, cpu, disk)} for <@{user_id}>\n"
        f"Lifetime: **{days} days**\n{FOOTER}"
    )


def select_os_text(ram: int, cpu: int, disk: int, days: int) -> str:
    return f"## Select an operating system\n{ram} GB RAM • {cpu} vCPU • {disk} GB disk • {days} day lifetime\n{FOOTER}"




def creating_text(image_key: str, frame: int, step: int, note: str = "", failed: bool = False) -> str:
    spin = SPIN[frame % len(SPIN)]
    lines = []
    for i, name in enumerate(DEPLOY_STEPS):
        if failed and i == step:
            lines.append(f"{e('cross')} ~~{name}~~")
        elif i < step:
            lines.append(f"{e('check')} {name}")
        elif i == step:
            lines.append(f"{spin} **{name}…**")
        else:
            lines.append(f"▫️ {name}")
    extra = f"\n-# {note}" if note else ""
    return (
        f"## {spin} {e('rocket')} Starting VPS Deployment\n"
        f"Creating VPS with **{image_key}**…\n\nPlease wait, this takes a few minutes.\n\n"
        + "\n".join(lines) + extra + f"\n{FOOTER}"
    )


def deployed_text(*, name: str, owner_name: str, vps_id: int, ram: int, cpu: int, disk: int, expires_at: int, dm_ok: bool) -> str:
    where = "**Check your DMs!** 📬\n\nCredentials and connection info have been sent to you privately.\nOnly you can see your password and SSH connection details." if dm_ok else (
        "**I couldn't DM you!** 📪\n\nEnable DMs from this server, then run `-resetpass` to receive fresh credentials.")
    return (
        f"## {e('check')} {e('check')} VPS Successfully Deployed!\n"
        f"{e('rocket')} **{name}** is now live and ready to use!\n"
        f"**{e('server')} Server Identity**\n**Container:** `{owner_name}`\n**VPS ID:** `#{vps_id}`\n\n"
        f"**{e('cpu')} Specifications**\n**RAM:** `{ram} GB`\n**CPU:** `{cpu}` vCore\n**Storage:** `{disk} GB`\n\n"
        f"**{e('clock')} Lifetime**\n{lifetime_line(expires_at)}\n\n"
        f"**{e('lock')} Access Your Server**\n{where}\n\n"
        f"**{e('bolt')} Quick Start**\n`-manage` — Open control panel\n`-ports add {vps_id} <port>` — Publish a port\n`-vps renew` — Extend lifetime\n{FOOTER}"
    )


def manage_text(v: dict, node_name: str, st: dict) -> str:
    status = st.get("status", "Unknown")
    cpu = st.get("cpu", 0.0)
    ram = st.get("ram", 0.0)
    up = fmt_dur(st["uptime"]) if st.get("uptime") else "—"
    osk = v["os_key"]
    return (
        f"## Managing {v['container']}\n"
        f"{status_dot(status)} `{status.upper()}` • {e('server')} {node_name}\n"
        f"**{e('cpu')} Allocation**\n`{v['ram_gb']}GB` RAM\n`{v['cpu']}` vCPU\n`{v['disk_gb']}GB` disk\n{e('tux')} `{osk}`\n\n"
        f"**{e('chart')} Right now**\nCPU ● {bar(cpu)} `{cpu:5.1f}%`\nRAM ● {bar(ram)} `{ram:5.1f}%`\n{e('timer')} `{up}`\n\n"
        f"**{e('clock')} Lifetime**\n{lifetime_line(v['expires_at'], bool(v['suspended']))}\n{e('id')} `#{v['id']}`\n\n"
        f"**{e('ctrl')} Controls**\nButtons below • live state refreshes on every action\n{FOOTER}"
    )


def as_embed(text: str, kind: str | None = None, fields: list[tuple[str, str, bool]] | None = None) -> discord.Embed:
    """Turn the markdown-style card text used by the deploy/manage builders into a real embed.
    First `## ` line -> title, the footer line -> embed footer, `**Heading**` blocks stay readable in the description."""
    lines = [ln for ln in str(text).split("\n") if ln.strip() != FOOTER.strip()]
    title = ""
    if lines and lines[0].startswith("#"):
        title = lines.pop(0).lstrip("# ").strip()
    body = "\n".join(lines).strip()
    if not kind:
        head = title or body[:40]
        kind = "ok" if "✅" in head or "Success" in head else ("err" if "❌" in head or "failed" in head.lower() or "cancelled" in head.lower() else "info")
    em = embed(title or "ArizNodes", body, kind, fields)
    return em
