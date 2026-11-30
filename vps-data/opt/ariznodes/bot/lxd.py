"""Thin async wrapper around the `lxc` CLI (LXD). Every call is an argv list: no shell, no injection."""
from __future__ import annotations

import asyncio
import json
import re
import shlex
from typing import Any

from .config import cfg


class LXCError(Exception):
    def __init__(self, message: str, rc: int = 1, out: str = "") -> None:
        super().__init__(message)
        self.rc = rc
        self.out = out


_NAME_OK = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")


def valid_name(name: str) -> bool:
    return bool(_NAME_OK.match(name))


def ref(remote: str, name: str) -> str:
    return f"{remote}:{name}" if remote else name


async def run(*args: str, stdin: str | None = None, timeout: float = 120.0, check: bool = True) -> tuple[int, str, str]:
    try:
        proc = await asyncio.create_subprocess_exec(
            cfg.LXC_BIN, *args,
            stdin=asyncio.subprocess.PIPE if stdin is not None else asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
        )
    except FileNotFoundError:
        raise LXCError("LXD is not installed on this host (`lxc` command not found). Run the installer again.")
    try:
        out, err = await asyncio.wait_for(proc.communicate(stdin.encode() if stdin is not None else None), timeout)
    except asyncio.TimeoutError:
        try:
            proc.kill()
        except ProcessLookupError:
            pass
        raise LXCError(f"`lxc {args[0]}` timed out after {int(timeout)}s", rc=124)
    o, e = out.decode(errors="replace").strip(), err.decode(errors="replace").strip()
    if check and proc.returncode != 0:
        raise LXCError((e or o or f"lxc {args[0]} failed")[-600:], rc=proc.returncode or 1, out=o)
    return proc.returncode or 0, o, e


async def query(remote: str, path: str) -> Any:
    _, out, _ = await run("query", f"{remote}:{path}" if remote else path, timeout=30)
    return json.loads(out) if out else {}


async def exists(remote: str, name: str) -> bool:
    rc, _, _ = await run("info", ref(remote, name), timeout=30, check=False)
    return rc == 0


async def status(remote: str, name: str) -> str:
    """Return Running / Stopped / Frozen / Missing."""
    try:
        data = await query(remote, f"/1.0/instances/{name}/state")
        return str(data.get("status", "Unknown"))
    except (LXCError, json.JSONDecodeError):
        return "Missing"


async def state(remote: str, name: str) -> dict:
    return await query(remote, f"/1.0/instances/{name}/state")


async def init(remote: str, name: str, image: str, *, nesting: bool = True) -> None:
    """Download the image (if needed) and create the container, stopped."""
    args = ["init", image, ref(remote, name)]
    if nesting:  # lets users run Docker inside their VPS
        args += ["-c", "security.nesting=true", "-c", "security.syscalls.intercept.mknod=true",
                 "-c", "security.syscalls.intercept.setxattr=true"]
    await run(*args, timeout=1200)


async def apply_limits(remote: str, name: str, *, memory_gb: int, cpu: int, disk_gb: int) -> list[str]:
    """Set RAM/CPU (hard) and root disk quota. Returns warnings (e.g. storage pool without quota support)."""
    warnings: list[str] = []
    await run("config", "set", ref(remote, name), f"limits.memory={memory_gb}GB", f"limits.cpu={cpu}", timeout=30)
    rc, out, err = await run("config", "device", "override", ref(remote, name), "root", f"size={disk_gb}GB", timeout=60, check=False)
    if rc != 0 and "already exists" in (err + out):
        rc, out, err = await run("config", "device", "set", ref(remote, name), "root", "size", f"{disk_gb}GB", timeout=60, check=False)
    if rc != 0:
        warnings.append("Disk quota is not supported by this storage pool, so the disk size is not enforced.")
    return warnings


async def start(remote: str, name: str) -> None:
    await run("start", ref(remote, name), timeout=120)


async def stop(remote: str, name: str, force: bool = False) -> None:
    args = ["stop", ref(remote, name)] + (["--force"] if force else ["--timeout", "30"])
    await run(*args, timeout=120)


async def restart(remote: str, name: str, force: bool = False) -> None:
    args = ["restart", ref(remote, name)] + (["--force"] if force else ["--timeout", "30"])
    await run(*args, timeout=180)


async def delete(remote: str, name: str) -> None:
    await run("delete", "--force", ref(remote, name), timeout=300)


async def config_set(remote: str, name: str, key: str, value: str) -> None:
    await run("config", "set", ref(remote, name), key, value, timeout=30)


async def device_add(remote: str, name: str, dev: str, *params: str) -> None:
    await run("config", "device", "add", ref(remote, name), dev, *params, timeout=30)


async def device_remove(remote: str, name: str, dev: str) -> None:
    await run("config", "device", "remove", ref(remote, name), dev, timeout=30, check=False)


async def exec_sh(remote: str, name: str, script: str, timeout: float = 120.0, check: bool = True, env: dict[str, str] | None = None) -> tuple[int, str, str]:
    args = ["exec", ref(remote, name)]
    for k, v in (env or {}).items():
        args += ["--env", f"{k}={v}"]
    args += ["--", "sh", "-c", script]
    return await run(*args, timeout=timeout, check=check)


async def ipv4(remote: str, name: str) -> str:
    try:
        data = await state(remote, name)
    except LXCError:
        return ""
    for dev, net in (data.get("network") or {}).items():
        if dev == "lo":
            continue
        for a in net.get("addresses", []):
            if a.get("family") == "inet" and a.get("scope") == "global":
                return a.get("address", "")
    return ""


async def snapshots(remote: str, name: str) -> list[dict]:
    try:
        return await query(remote, f"/1.0/instances/{name}/snapshots?recursion=1")
    except LXCError:
        return []


async def snapshot_create(remote: str, name: str, snap: str) -> None:
    await run("snapshot", "create", ref(remote, name), snap, timeout=300)


async def snapshot_restore(remote: str, name: str, snap: str) -> None:
    await run("snapshot", "restore", ref(remote, name), snap, timeout=300)


async def snapshot_delete(remote: str, name: str, snap: str) -> None:
    await run("snapshot", "delete", ref(remote, name), snap, timeout=120)


async def version() -> str:
    try:
        _, out, _ = await run("version", timeout=15)
        return out.replace("\n", " • ")
    except LXCError as exc:
        return f"unavailable ({exc})"


def q(s: str) -> str:
    return shlex.quote(s)


async def host_sh(script: str, timeout: float = 60.0) -> tuple[int, str]:
    """Run a shell snippet on the HOST (admin tools only). Returns (exit code, combined output)."""
    proc = await asyncio.create_subprocess_exec(
        "bash", "-c", script, stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
    try:
        out, _ = await asyncio.wait_for(proc.communicate(), timeout)
    except asyncio.TimeoutError:
        try:
            proc.kill()
        except ProcessLookupError:
            pass
        return 124, f"timed out after {int(timeout)}s"
    return proc.returncode or 0, out.decode(errors="replace").strip()
