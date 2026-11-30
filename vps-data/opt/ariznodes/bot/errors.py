"""Turns any exception into a calm, useful message. Nothing ever reaches the user as a raw traceback."""
from __future__ import annotations

import logging
import secrets

from .core import UserError
from .lxd import LXCError

log = logging.getLogger("ariznodes")

HINTS: list[tuple[str, str]] = [
    ("no space left", "The host disk or storage pool is full. An admin should free space (`-cleanup`, delete old snapshots)."),
    ("not enough memory", "The host is out of memory for this request. Try a smaller RAM size or another node."),
    ("permission denied", "The bot cannot talk to LXD. Run `ariznodes doctor` on the host (the service must run as root or in the `lxd` group)."),
    ("lxd.socket", "LXD is not running. On the host run `sudo snap start lxd` and then `ariznodes restart`."),
    ("cannot connect", "LXD is not reachable. On the host run `sudo snap start lxd`."),
    ("failed to fetch", "The image server could not be reached. Check the host's internet and DNS, then try again."),
    ("no such host", "DNS is failing on the host. Check `/etc/resolv.conf`."),
    ("already exists", "That name already exists on the host. Run `-cleanup` to remove leftovers, then retry."),
    ("quota", "The storage pool does not support disk quotas. The VPS works, but the disk limit is not enforced."),
    ("timed out", "The host took too long. It may be busy downloading an image — wait a minute and retry."),
]


def explain(exc: BaseException, where: str = "") -> tuple[str, str, str]:
    """Return (kind, message, ref). kind: warn for user errors, err for system errors."""
    if isinstance(exc, UserError):
        return "warn", str(exc), ""
    ref = secrets.token_hex(3)
    if isinstance(exc, LXCError):
        msg = str(exc)
        for needle, hint in HINTS:
            if needle in msg.lower():
                log.warning("[%s] %s LXC error: %s", ref, where, msg)
                return "err", f"{hint}\n-# ref `{ref}`", ref
        log.warning("[%s] %s LXC error: %s", ref, where, msg)
        return "err", f"The host reported a problem: `{msg[:300]}`\n-# ref `{ref}`", ref
    log.error("[%s] %s unexpected error", ref, where, exc_info=exc)
    return "err", f"An unexpected error happened, but the bot is still running. Please try again.\n-# ref `{ref}` (admins can find it in `ariznodes logs`)", ref
