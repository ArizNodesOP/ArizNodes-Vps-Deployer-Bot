"""Error ring buffer + allow-listed auto-fixes used by the AI assistant (and the web dashboard)."""
from __future__ import annotations

import logging
import re
import sys
import time
import traceback
from collections import deque
from dataclasses import dataclass

from .config import BASE

RING: deque[dict] = deque(maxlen=80)


class RingHandler(logging.Handler):
    """Keeps the last WARNING+ records (with traceback tail) so the AI can explain and fix them."""

    def emit(self, record: logging.LogRecord) -> None:
        if record.levelno < logging.WARNING:
            return
        tb = ""
        if record.exc_info:
            tb = "".join(traceback.format_exception(*record.exc_info))[-1500:]
        try:
            msg = record.getMessage()
        except Exception:
            msg = str(record.msg)
        RING.append({"ts": int(record.created), "level": record.levelname, "logger": record.name, "msg": msg[:600], "tb": tb})


def install() -> None:
    root = logging.getLogger()
    if not any(isinstance(h, RingHandler) for h in root.handlers):
        root.addHandler(RingHandler())


def recent(n: int = 8, min_level: str = "WARNING") -> list[dict]:
    order = {"WARNING": 0, "ERROR": 1, "CRITICAL": 2}
    floor = order.get(min_level, 0)
    items = [r for r in RING if order.get(r["level"], 0) >= floor]
    return items[-n:]


def format_errors(items: list[dict], tb: bool = False) -> str:
    if not items:
        return "*No errors recorded since the bot started.* ✨"
    out = []
    for r in items:
        line = f"<t:{r['ts']}:R> `{r['level']}` **{r['logger']}** — {r['msg'][:220]}"
        if tb and r["tb"]:
            line += "\n```" + r["tb"][-500:] + "```"
        out.append(line)
    return "\n".join(out)


@dataclass(frozen=True)
class Fix:
    key: str
    title: str
    pattern: str
    script: str
    note: str


NETFIX = f"bash {BASE}/netfix.sh" if (BASE / "netfix.sh").exists() else "echo 'netfix.sh not found - run: sudo bash install.sh --fix-network'; exit 1"

# Only these scripts can be started by the assistant on its own (with an admin clicking "Apply").
FIXES: tuple[Fix, ...] = (
    Fix("lxd_start", "Start the LXD service", r"lxd\.socket|cannot connect|unix\.socket|lxd: unavailable|dial unix|lxd is not reachable|lxc: not found|No such file or directory: 'lxc'",
        "snap start lxd 2>&1; systemctl start snap.lxd.daemon 2>&1; sleep 4; lxc version 2>&1", "LXD (the container engine) was not answering."),
    Fix("netfix", "Repair container internet (firewall/NAT)", r"no internet|temporary failure in name resolution|network is unreachable|failed to fetch|no such host|could not resolve",
        NETFIX, "Containers or the host cannot reach the internet; firewall/NAT rules are re-applied."),
    Fix("disk_clean", "Free disk space (apt cache, old logs)", r"no space left|disk quota|storage pool is full",
        "apt-get clean 2>&1; journalctl --vacuum-size=100M 2>&1; df -h / | tail -n 2", "The host disk is full. Cache and old logs are cleaned (nothing of yours is deleted)."),
    Fix("ssh_client", "Install the ssh client on the host", r"ssh. client is not installed|openssh-client|No such file or directory: 'ssh'",
        "apt-get install -y openssh-client 2>&1 | tail -n 3", "Pinggy tunnels need the ssh client on the host."),
    Fix("pillow", "Install Pillow (animated emojis)", r"pillow isn't installed|no module named 'pil'|pillow is not installed",
        f"'{sys.executable}' -m pip install -q pillow 2>&1 | tail -n 3", "The emoji generator needs Pillow."),
    Fix("restart_bot", "Restart the bot service", r"unexpected error|event loop|database is locked|sqlite3\.operationalerror",
        "systemctl restart ariznodes 2>&1", "A restart clears stuck state; it takes a few seconds."),
)


def match_fixes(text: str) -> list[Fix]:
    t = text.lower()
    return [f for f in FIXES if re.search(f.pattern, t, re.I)]


def fixes_for_recent(n: int = 10) -> list[Fix]:
    blob = "\n".join(f"{r['msg']}\n{r['tb']}" for r in recent(n))
    return match_fixes(blob)


def fix_by_key(key: str) -> Fix | None:
    return next((f for f in FIXES if f.key == key), None)


def now() -> int:
    return int(time.time())
