"""Service layer shared by the Discord bot and the website. No discord imports here."""
from __future__ import annotations

import asyncio
import json
import re
import shutil
import secrets
import socket
import string
import time
from typing import Awaitable, Callable

from . import lxd
from .config import cfg
from .db import DB
from .images import OS, find as find_os

Progress = Callable[[int, str], Awaitable[None]]


class UserError(Exception):
    """A problem the user can understand and fix. Shown nicely, never as a traceback."""


ALNUM = string.ascii_letters + string.digits


def gen_password(n: int = 16) -> str:
    return "".join(secrets.choice(ALNUM) for _ in range(n))


def slug(text: str, fallback: str = "user", limit: int = 20) -> str:
    s = re.sub(r"[^a-z0-9]", "", text.lower())[:limit]
    return s or fallback


SSH_SCRIPT = r"""
set +e
export DEBIAN_FRONTEND=noninteractive
if command -v apt-get >/dev/null 2>&1; then
  for i in 1 2 3; do apt-get update -y >/dev/null 2>&1 && break; sleep 3; done
  apt-get install -y openssh-server curl ca-certificates sudo >/dev/null 2>&1
elif command -v dnf >/dev/null 2>&1; then dnf install -y openssh-server curl sudo >/dev/null 2>&1
elif command -v yum >/dev/null 2>&1; then yum install -y openssh-server curl sudo >/dev/null 2>&1
elif command -v apk >/dev/null 2>&1; then apk add --no-cache openssh curl sudo bash shadow >/dev/null 2>&1
elif command -v pacman >/dev/null 2>&1; then pacman -Sy --noconfirm openssh curl sudo >/dev/null 2>&1
elif command -v zypper >/dev/null 2>&1; then zypper --non-interactive install openssh curl sudo >/dev/null 2>&1
elif command -v xbps-install >/dev/null 2>&1; then xbps-install -Sy openssh curl sudo >/dev/null 2>&1
fi
command -v sshd >/dev/null 2>&1 || [ -x /usr/sbin/sshd ] || { echo "sshd install failed (no internet inside the VPS?)"; exit 3; }
mkdir -p /run/sshd /etc/ssh
ssh-keygen -A >/dev/null 2>&1
CFG=/etc/ssh/sshd_config
touch $CFG
sed -i '/^#\?PermitRootLogin/d;/^#\?PasswordAuthentication/d' $CFG
printf '\nPermitRootLogin yes\nPasswordAuthentication yes\n' >> $CFG
echo "root:$PW" | chpasswd || exit 4
if command -v systemctl >/dev/null 2>&1 && [ -d /run/systemd/system ]; then
  systemctl enable ssh >/dev/null 2>&1 || systemctl enable sshd >/dev/null 2>&1
  systemctl restart ssh >/dev/null 2>&1 || systemctl restart sshd >/dev/null 2>&1
elif command -v rc-service >/dev/null 2>&1; then
  rc-update add sshd default >/dev/null 2>&1; rc-service sshd restart >/dev/null 2>&1
else
  service ssh restart >/dev/null 2>&1 || service sshd restart >/dev/null 2>&1 || /usr/sbin/sshd
fi
sleep 1
if command -v ss >/dev/null 2>&1; then ss -ltn 2>/dev/null | grep -q ':22 ' || /usr/sbin/sshd 2>/dev/null
elif command -v netstat >/dev/null 2>&1; then netstat -ltn 2>/dev/null | grep -q ':22 ' || /usr/sbin/sshd 2>/dev/null; fi
exit 0
"""

NET_CHECK = "ping -c1 -W2 1.1.1.1 >/dev/null 2>&1 || (command -v bash >/dev/null 2>&1 && timeout 4 bash -c 'exec 3<>/dev/tcp/1.1.1.1/443' >/dev/null 2>&1) || wget -q -T4 -O /dev/null --spider http://1.1.1.1 >/dev/null 2>&1 || curl -fsS -m4 -o /dev/null http://1.1.1.1 >/dev/null 2>&1"

SSHX_SCRIPT = r"""
set +e
export DEBIAN_FRONTEND=noninteractive
need() { command -v "$1" >/dev/null 2>&1; }
if ! need curl || ! need tar || ! need gzip; then
  if need apt-get; then apt-get update -y >/dev/null 2>&1; apt-get install -y curl ca-certificates tar gzip >/dev/null 2>&1
  elif need apk; then apk add --no-cache curl ca-certificates tar gzip >/dev/null 2>&1
  elif need dnf; then dnf install -y curl tar gzip >/dev/null 2>&1
  elif need yum; then yum install -y curl tar gzip >/dev/null 2>&1
  elif need pacman; then pacman -Sy --noconfirm curl tar gzip >/dev/null 2>&1
  elif need zypper; then zypper --non-interactive install curl tar gzip >/dev/null 2>&1; fi
fi
need curl || { echo "curl is missing and could not be installed (no internet inside the VPS?)"; exit 2; }
# stop an old session by exact process name (never `pkill -f`, it would kill this very script)
pkill -x sshx >/dev/null 2>&1
sleep 1
if ! need sshx; then
  mkdir -p /usr/local/bin
  curl -fsSL https://s3.amazonaws.com/sshx/sshx-$(uname -m)-unknown-linux-musl.tar.gz -o /tmp/sshx.tgz 2>/dev/null \
    && tar -xzf /tmp/sshx.tgz -C /usr/local/bin sshx 2>/dev/null
  need sshx || { mkdir -p /tmp/sshxi && curl -fsSL https://sshx.io/get -o /tmp/sshxi/get.sh 2>/dev/null && sh /tmp/sshxi/get.sh >/tmp/sshxi/out.log 2>&1; }
  [ -x "$HOME/.local/bin/sshx" ] && cp "$HOME/.local/bin/sshx" /usr/local/bin/sshx
  [ -x /usr/local/bin/sshx ] && chmod +x /usr/local/bin/sshx
fi
need sshx || { echo "could not download the sshx program (is sshx.io reachable from the VPS?)"; exit 3; }
rm -f /tmp/sshx.log
setsid nohup sshx -q </dev/null >/tmp/sshx.log 2>&1 &
i=0
while [ $i -lt 40 ]; do
  url=$(sed 's/\x1b\[[0-9;]*[A-Za-z]//g' /tmp/sshx.log 2>/dev/null | grep -o 'https://[A-Za-z0-9.-]*/s/[A-Za-z0-9_-]*#[A-Za-z0-9_-]*' | head -n1)
  if [ -n "$url" ]; then echo "$url"; exit 0; fi
  i=$((i+1)); sleep 1
done
tail -n 5 /tmp/sshx.log
exit 1
"""

_ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")


class Service:
    def __init__(self, db: DB) -> None:
        self.db = db
        self._locks: dict[int, asyncio.Lock] = {}
        self._deploy_sem = asyncio.Semaphore(max(1, cfg.PARALLEL_DEPLOYS))
        self._cpu_last: dict[str, tuple[float, int]] = {}
        self._tunnels: dict[int, tuple[asyncio.subprocess.Process, asyncio.Task]] = {}
        self._public_ip = cfg.PUBLIC_IP

    # ------------------------------------------------------------------ permissions
    def lock(self, vps_id: int) -> asyncio.Lock:
        return self._locks.setdefault(vps_id, asyncio.Lock())

    async def is_admin(self, uid: int) -> bool:
        if uid in cfg.OWNER_IDS:
            return True
        return bool(await self.db.one("SELECT 1 FROM admins WHERE user_id=?", uid))

    async def is_premium(self, uid: int) -> bool:
        if await self.is_admin(uid):
            return True
        r = await self.db.one("SELECT expires_at FROM premium WHERE user_id=?", uid)
        return bool(r and (r["expires_at"] == 0 or r["expires_at"] > time.time()))

    async def tier(self, uid: int) -> str:
        if uid in cfg.OWNER_IDS:
            return "owner"
        if await self.is_admin(uid):
            return "admin"
        return "premium" if await self.is_premium(uid) else "member"

    async def is_banned(self, uid: int) -> bool:
        return bool(await self.db.one("SELECT 1 FROM bans WHERE user_id=?", uid))

    async def can_access(self, v: dict, uid: int) -> bool:
        if v["owner_id"] == uid or await self.is_admin(uid):
            return True
        return bool(await self.db.one("SELECT 1 FROM shared WHERE vps_id=? AND user_id=?", v["id"], uid))

    # ------------------------------------------------------------------ lookups
    async def node(self, node_id: int) -> dict:
        n = await self.db.one("SELECT * FROM nodes WHERE id=?", node_id)
        if not n:
            raise UserError(f"Node `{node_id}` does not exist.")
        return n

    async def nodes_usage(self) -> list[dict]:
        rows = await self.db.all(
            "SELECT n.*, (SELECT COUNT(*) FROM vps v WHERE v.node_id=n.id) AS used FROM nodes n ORDER BY n.id")
        return rows

    async def get_vps(self, vps_id: int) -> dict:
        v = await self.db.one("SELECT * FROM vps WHERE id=?", vps_id)
        if not v:
            raise UserError(f"VPS `#{vps_id}` does not exist.")
        return v

    async def user_vps(self, uid: int, include_shared: bool = True) -> list[dict]:
        if include_shared:
            return await self.db.all(
                "SELECT * FROM vps WHERE owner_id=? OR id IN (SELECT vps_id FROM shared WHERE user_id=?) ORDER BY id", uid, uid)
        return await self.db.all("SELECT * FROM vps WHERE owner_id=? ORDER BY id", uid)

    async def resolve(self, uid: int, ref: str | int | None = None) -> dict:
        """Find the VPS a user means. ref: id, #id, container name, or None (their only VPS)."""
        if ref is not None and str(ref).strip():
            t = str(ref).strip().lstrip("#")
            if t.isdigit():
                v = await self.get_vps(int(t))
            else:
                v = await self.db.one("SELECT * FROM vps WHERE container=?", t.lower())
                if not v:
                    raise UserError(f"No VPS named `{t}`. Use `-myvps` to see yours.")
        else:
            mine = await self.user_vps(uid)
            if not mine:
                raise UserError("You don't have a VPS yet. Ask an admin to deploy one for you.")
            if len(mine) > 1:
                ids = ", ".join(f"`#{x['id']}`" for x in mine[:12])
                raise UserError(f"You have several VPS ({ids}). Add the id, e.g. `-manage {mine[0]['id']}`.")
            v = mine[0]
        if not await self.can_access(v, uid):
            raise UserError("That VPS isn't yours. Ask the owner to share it with you.")
        return v

    async def limit_for(self, uid: int) -> int:
        r = await self.db.one("SELECT max_vps FROM limits WHERE user_id=?", uid)
        return r["max_vps"] if r else cfg.MAX_VPS_PER_USER

    # ------------------------------------------------------------------ public address / ports
    async def public_host(self, node: dict | None = None) -> str:
        if node and node.get("public_host"):
            return node["public_host"]
        if self._public_ip:
            return self._public_ip
        try:
            proc = await asyncio.create_subprocess_exec(
                "curl", "-s", "-m", "6", "https://api.ipify.org",
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
            out, _ = await asyncio.wait_for(proc.communicate(), 8)
            ip = out.decode().strip()
            if re.fullmatch(r"[0-9a-fA-F:.]{3,45}", ip):
                self._public_ip = ip
        except Exception:
            pass
        return self._public_ip or "YOUR_SERVER_IP"

    @staticmethod
    def _port_free(port: int) -> bool:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind(("0.0.0.0", port))
                return True
            except OSError:
                return False

    async def alloc_port(self) -> int:
        used = {r["host_port"] for r in await self.db.all("SELECT host_port FROM ports")}
        for p in range(cfg.PORT_START, cfg.PORT_END + 1):
            if p not in used and await asyncio.to_thread(self._port_free, p):
                return p
        raise UserError("No free public ports are left. Ask an admin to widen the port range.")

    async def add_port(self, v: dict, container_port: int, label: str = "") -> int:
        if not 1 <= container_port <= 65535:
            raise UserError("Port must be between 1 and 65535.")
        if await self.db.one("SELECT 1 FROM ports WHERE vps_id=? AND container_port=?", v["id"], container_port):
            raise UserError(f"Port `{container_port}` is already published for this VPS.")
        count = (await self.db.one("SELECT COUNT(*) AS c FROM ports WHERE vps_id=?", v["id"]))["c"]
        if count >= 10:
            raise UserError("A VPS can publish at most 10 ports.")
        node = await self.node(v["node_id"])
        hp = await self.alloc_port()
        await lxd.device_add(node["remote"], v["container"], f"p{hp}", "proxy",
                             f"listen=tcp:0.0.0.0:{hp}", f"connect=tcp:127.0.0.1:{container_port}")
        await self.db.execute("INSERT INTO ports(vps_id,host_port,container_port,label) VALUES(?,?,?,?)",
                              v["id"], hp, container_port, label)
        return hp

    async def remove_port(self, v: dict, container_port: int) -> None:
        row = await self.db.one("SELECT * FROM ports WHERE vps_id=? AND container_port=?", v["id"], container_port)
        if not row:
            raise UserError(f"Port `{container_port}` is not published.")
        node = await self.node(v["node_id"])
        await lxd.device_remove(node["remote"], v["container"], f"p{row['host_port']}")
        await self.db.execute("DELETE FROM ports WHERE vps_id=? AND container_port=?", v["id"], container_port)

    async def list_ports(self, v: dict) -> list[dict]:
        return await self.db.all("SELECT * FROM ports WHERE vps_id=? ORDER BY container_port", v["id"])

    async def ssh_info(self, v: dict) -> tuple[str, int] | None:
        row = await self.db.one("SELECT host_port FROM ports WHERE vps_id=? AND container_port=22", v["id"])
        if not row:
            return None
        return await self.public_host(await self.node(v["node_id"])), row["host_port"]

    # ------------------------------------------------------------------ deploy / reinstall
    async def deploy(self, *, owner_id: int, owner_name: str, node_id: int, os_key: str, ram_gb: int, cpu: int,
                     disk_gb: int, days: int, guild_id: int, progress: Progress) -> dict:
        osd = find_os(os_key)
        if not osd:
            raise UserError(f"Unknown operating system `{os_key}`. Use `-images` to see the list.")
        self.check_specs(ram_gb, cpu, disk_gb)
        if await self.is_banned(owner_id):
            raise UserError("That user is banned from using VPS.")
        if len(await self.user_vps(owner_id, include_shared=False)) >= await self.limit_for(owner_id):
            raise UserError("That user has reached their VPS limit.")
        async with self._deploy_sem:
            await progress(0, "Checking node capacity")
            node = await self.node(node_id)
            if not node["enabled"]:
                raise UserError(f"{node['name']} is disabled.")
            used = (await self.db.one("SELECT COUNT(*) AS c FROM vps WHERE node_id=?", node_id))["c"]
            if used >= node["slots"]:
                raise UserError(f"{node['name']} is full ({used}/{node['slots']} slots). Pick another node.")
            now = int(time.time())
            pw = gen_password()
            vid = await self.db.execute(
                "INSERT INTO vps(container,owner_id,owner_name,node_id,os_key,image,ram_gb,cpu,disk_gb,created_at,expires_at,status,root_pw,guild_id)"
                " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                f"pending-{secrets.token_hex(4)}", owner_id, owner_name, node_id, osd.key, osd.image, ram_gb, cpu, disk_gb,
                now, now + days * 86400 if days else 0, "creating", pw, guild_id)
            name = f"{slug(owner_name)}-vps-{vid}"
            await self.db.execute("UPDATE vps SET container=? WHERE id=?", name, vid)
            v = await self.get_vps(vid)
            try:
                warnings = await self._provision(v, node, osd, progress)
            except Exception:
                await self._cleanup_failed(v, node)
                raise
            await self.db.execute("UPDATE vps SET status='running' WHERE id=?", vid)
            await self.db.audit(owner_id, "deploy", f"#{vid} {osd.key} {ram_gb}/{cpu}/{disk_gb}")
            v = await self.get_vps(vid)
            v["_warnings"] = warnings
            return v

    async def _cleanup_failed(self, v: dict, node: dict) -> None:
        try:
            if await lxd.exists(node["remote"], v["container"]):
                await lxd.delete(node["remote"], v["container"])
        except Exception:
            pass
        await self.db.execute("DELETE FROM ports WHERE vps_id=?", v["id"])
        await self.db.execute("DELETE FROM vps WHERE id=?", v["id"])

    async def _provision(self, v: dict, node: dict, osd: OS, progress: Progress) -> list[str]:
        remote, name = node["remote"], v["container"]
        warnings: list[str] = []
        await progress(1, f"Pulling {osd.image} — the first download of an image can take a few minutes")
        try:
            await lxd.init(remote, name, osd.image)
        except lxd.LXCError as exc:
            msg = str(exc)
            if "not found" in msg.lower() or "alias" in msg.lower():
                raise UserError(f"The image `{osd.image}` was not found on the image server. Pick another OS. ({msg[:160]})")
            raise
        await progress(2, f"{v['ram_gb']} GB RAM • {v['cpu']} vCPU • {v['disk_gb']} GB disk")
        warnings += await lxd.apply_limits(remote, name, memory_gb=v["ram_gb"], cpu=v["cpu"], disk_gb=v["disk_gb"])
        await progress(3, "Booting the container")
        await lxd.start(remote, name)
        await progress(4, "Waiting for DHCP and internet access")
        ip = ""
        for _ in range(60):
            ip = await lxd.ipv4(remote, name)
            if ip:
                break
            await asyncio.sleep(2)
        if not ip:
            raise UserError("The VPS started but never got an IP address. Run `-netfix` / check `lxdbr0` on the host.")
        net_ok = False
        for _ in range(15):
            rc, _, _ = await lxd.exec_sh(remote, name, NET_CHECK, timeout=15, check=False)
            if rc == 0:
                net_ok = True
                break
            await asyncio.sleep(2)
        if not net_ok:
            warnings.append("The VPS has no internet yet (firewall/NAT on the host?). SSH install may fail.")
        await progress(5, "Installing OpenSSH, enabling root login, setting the password")
        rc, out, err = await lxd.exec_sh(remote, name, SSH_SCRIPT, timeout=420, check=False, env={"PW": v["root_pw"]})
        if rc != 0:
            raise UserError(f"SSH setup failed inside the VPS: {(out or err or 'unknown error')[-300:]}")
        await progress(6, "Mapping a public port to port 22")
        await self._apply_ports(v, node)
        await progress(7, "Verifying the container is real and running")
        warnings += await self.verify_container(remote, name)
        return warnings

    async def verify_container(self, remote: str, name: str) -> list[str]:
        """Proves the VPS exists in LXD, is RUNNING, answers commands and has sshd listening.
        Raises UserError when the container is not real; returns warnings for soft problems."""
        if not await lxd.exists(remote, name):
            raise UserError("Verification failed: LXD has no container with that name. Nothing was created on the host.")
        st = (await lxd.status(remote, name) or "").lower()
        if st != "running":
            raise UserError(f"Verification failed: the container is `{st or 'unknown'}`, not running.")
        rc, out, _ = await lxd.exec_sh(remote, name, "echo az-ok; uname -r", timeout=20, check=False)
        if rc != 0 or "az-ok" not in (out or ""):
            raise UserError("Verification failed: the container does not answer commands.")
        rc, _, _ = await lxd.exec_sh(
            remote, name,
            "(ss -ltn 2>/dev/null || netstat -ltn 2>/dev/null) | grep -q ':22 '", timeout=20, check=False)
        return [] if rc == 0 else ["Verified the container, but sshd is not listening on port 22 yet."]

    async def _apply_ports(self, v: dict, node: dict) -> None:
        rows = await self.list_ports(v)
        if not any(r["container_port"] == 22 for r in rows):
            hp = await self.alloc_port()
            await self.db.execute("INSERT INTO ports(vps_id,host_port,container_port,label) VALUES(?,?,?,?)", v["id"], hp, 22, "ssh")
            rows = await self.list_ports(v)
        for r in rows:
            await lxd.device_remove(node["remote"], v["container"], f"p{r['host_port']}")
            await lxd.device_add(node["remote"], v["container"], f"p{r['host_port']}", "proxy",
                                 f"listen=tcp:0.0.0.0:{r['host_port']}", f"connect=tcp:127.0.0.1:{r['container_port']}")

    async def reinstall(self, v: dict, os_key: str, progress: Progress) -> dict:
        osd = find_os(os_key)
        if not osd:
            raise UserError(f"Unknown operating system `{os_key}`.")
        node = await self.node(v["node_id"])
        async with self.lock(v["id"]):
            await progress(0, "Wiping the old system")
            self.stop_tunnel(v["id"])
            if await lxd.exists(node["remote"], v["container"]):
                await lxd.delete(node["remote"], v["container"])
            pw = gen_password()
            await self.db.execute("UPDATE vps SET os_key=?, image=?, root_pw=?, status='creating' WHERE id=?", osd.key, osd.image, pw, v["id"])
            v = await self.get_vps(v["id"])
            try:
                v["_warnings"] = await self._provision(v, node, osd, progress)
            except Exception:
                await self.db.execute("UPDATE vps SET status='stopped' WHERE id=?", v["id"])
                raise
            await self.db.execute("UPDATE vps SET status='running', warned=0 WHERE id=?", v["id"])
            await self.db.audit(0, "reinstall", f"#{v['id']} -> {osd.key}")
            return v

    @staticmethod
    def check_specs(ram: int, cpu: int, disk: int) -> None:
        if not 1 <= ram <= cfg.MAX_RAM_GB:
            raise UserError(f"RAM must be 1–{cfg.MAX_RAM_GB} GB.")
        if not 1 <= cpu <= cfg.MAX_CPU:
            raise UserError(f"CPU must be 1–{cfg.MAX_CPU} vCPU.")
        if not 1 <= disk <= cfg.MAX_DISK_GB:
            raise UserError(f"Disk must be 1–{cfg.MAX_DISK_GB} GB.")

    # ------------------------------------------------------------------ power
    async def _remote(self, v: dict) -> str:
        return (await self.node(v["node_id"]))["remote"]

    async def power(self, v: dict, action: str) -> None:
        if v["suspended"] and action in ("start", "restart"):
            raise UserError("This VPS is suspended. Renew it or ask an admin.")
        remote = await self._remote(v)
        async with self.lock(v["id"]):
            cur = await lxd.status(remote, v["container"])
            if cur == "Missing":
                raise UserError("The container is missing on the host. Ask an admin to reinstall it.")
            if action == "start":
                if cur == "Running":
                    raise UserError("The VPS is already running.")
                if cur == "Frozen":
                    await lxd.run("start", lxd.ref(remote, v["container"]))
                else:
                    await lxd.start(remote, v["container"])
            elif action == "stop":
                if cur != "Running" and cur != "Frozen":
                    raise UserError("The VPS is already stopped.")
                await lxd.stop(remote, v["container"])
                self.stop_tunnel(v["id"])
            elif action == "kill":
                await lxd.stop(remote, v["container"], force=True)
                self.stop_tunnel(v["id"])
            elif action == "restart":
                if cur == "Running":
                    await lxd.restart(remote, v["container"])
                else:
                    await lxd.start(remote, v["container"])
            elif action == "pause":
                await lxd.run("pause", lxd.ref(remote, v["container"]))
            elif action == "resume":
                await lxd.run("start", lxd.ref(remote, v["container"]))
            else:
                raise UserError(f"Unknown action `{action}`.")
            await self.db.execute("UPDATE vps SET status=? WHERE id=?",
                                  {"start": "running", "stop": "stopped", "kill": "stopped", "restart": "running",
                                   "pause": "paused", "resume": "running"}[action], v["id"])

    async def delete(self, v: dict, actor: int = 0) -> None:
        node = await self.node(v["node_id"])
        async with self.lock(v["id"]):
            self.stop_tunnel(v["id"])
            if await lxd.exists(node["remote"], v["container"]):
                await lxd.delete(node["remote"], v["container"])
            for t in ("shared", "ports", "tunnels"):
                await self.db.execute(f"DELETE FROM {t} WHERE vps_id=?", v["id"])
            await self.db.execute("DELETE FROM vps WHERE id=?", v["id"])
            await self.db.audit(actor, "delete", f"#{v['id']} {v['container']}")

    # ------------------------------------------------------------------ stats / exec
    async def stats(self, v: dict) -> dict:
        remote = await self._remote(v)
        status = await lxd.status(remote, v["container"])
        out = {"status": status, "cpu": 0.0, "ram": 0.0, "mem_used": 0, "disk_used": 0, "uptime": 0, "ip": "", "procs": 0, "net_rx": 0, "net_tx": 0}
        if status != "Running":
            return out
        try:
            st = await lxd.state(remote, v["container"])
        except lxd.LXCError:
            return out
        ns = int((st.get("cpu") or {}).get("usage", 0))
        key = f"{remote}:{v['container']}"
        now = time.monotonic()
        prev = self._cpu_last.get(key)
        if not prev or now - prev[0] > 60:
            await asyncio.sleep(0.6)
            try:
                st2 = await lxd.state(remote, v["container"])
                prev = (now, ns)
                ns = int((st2.get("cpu") or {}).get("usage", ns))
                now = time.monotonic()
            except lxd.LXCError:
                prev = None
        if prev and now > prev[0]:
            out["cpu"] = max(0.0, min(100.0, (ns - prev[1]) / ((now - prev[0]) * 1e9 * max(1, v["cpu"])) * 100))
        self._cpu_last[key] = (now, ns)
        mem = int((st.get("memory") or {}).get("usage", 0))
        out["mem_used"] = mem
        out["ram"] = min(100.0, mem / (v["ram_gb"] * 1024 ** 3) * 100) if v["ram_gb"] else 0.0
        out["disk_used"] = int(((st.get("disk") or {}).get("root") or {}).get("usage", 0))
        out["procs"] = int(st.get("processes", 0))
        for dev, net in (st.get("network") or {}).items():
            if dev == "lo":
                continue
            cnt = net.get("counters") or {}
            out["net_rx"] += int(cnt.get("bytes_received", 0))
            out["net_tx"] += int(cnt.get("bytes_sent", 0))
            for a in net.get("addresses", []):
                if a.get("family") == "inet" and a.get("scope") == "global" and not out["ip"]:
                    out["ip"] = a.get("address", "")
        rc, up, _ = await lxd.exec_sh(remote, v["container"], "cut -d' ' -f1 /proc/uptime", timeout=10, check=False)
        if rc == 0:
            try:
                out["uptime"] = float(up.strip())
            except ValueError:
                pass
        return out

    async def run_cmd(self, v: dict, command: str, timeout: float = 60.0) -> tuple[int, str]:
        remote = await self._remote(v)
        if await lxd.status(remote, v["container"]) != "Running":
            raise UserError("The VPS must be running to run commands.")
        rc, out, err = await lxd.exec_sh(remote, v["container"], command, timeout=timeout, check=False)
        text = out if out else err
        if out and err:
            text = f"{out}\n{err}"
        return rc, _ANSI.sub("", text)

    # ------------------------------------------------------------------ credentials / access
    async def reset_password(self, v: dict) -> str:
        pw = gen_password()
        remote = await self._remote(v)
        if await lxd.status(remote, v["container"]) != "Running":
            raise UserError("Start the VPS first, then reset the password.")
        rc, out, err = await lxd.exec_sh(remote, v["container"], 'echo "root:$PW" | chpasswd', timeout=30, check=False, env={"PW": pw})
        if rc != 0:
            raise UserError(f"Could not set the password: {(err or out)[-200:]}")
        await self.db.execute("UPDATE vps SET root_pw=? WHERE id=?", pw, v["id"])
        return pw

    async def sshx(self, v: dict) -> str:
        remote = await self._remote(v)
        if await lxd.status(remote, v["container"]) != "Running":
            raise UserError("Start the VPS first, then open Web SSH.")
        rc, out, err = await lxd.exec_sh(remote, v["container"], SSHX_SCRIPT, timeout=120, check=False)
        m = re.search(r"https://[A-Za-z0-9.-]+/s/[A-Za-z0-9_-]+#[A-Za-z0-9_-]+", out or "")
        if not m:
            raise UserError(f"sshx did not start (is the VPS online?). Details: {_ANSI.sub('', out or err)[-250:]}")
        return m.group(0)

    async def sshx_stop(self, v: dict) -> None:
        await self.run_cmd(v, "pkill -x sshx || true", 20)

    # ------------------------------------------------------------------ pinggy tunnel (dedicated IPv4 style TCP address, 1 hour)
    def stop_tunnel(self, vps_id: int) -> None:
        item = self._tunnels.pop(vps_id, None)
        if item:
            proc, task = item
            task.cancel()
            try:
                proc.kill()
            except ProcessLookupError:
                pass
        asyncio.get_running_loop().create_task(self.db.execute("DELETE FROM tunnels WHERE vps_id=?", vps_id))

    async def tunnel_info(self, v: dict) -> dict | None:
        row = await self.db.one("SELECT * FROM tunnels WHERE vps_id=?", v["id"])
        if row and row["expires_at"] > time.time() and v["id"] in self._tunnels:
            return row
        return None

    async def start_tunnel(self, v: dict, target_port: int = 22) -> dict:
        remote = await self._remote(v)
        if await lxd.status(remote, v["container"]) != "Running":
            raise UserError("Start the VPS first.")
        existing = await self.tunnel_info(v)
        if existing:
            return existing
        ip = await lxd.ipv4(remote, v["container"])
        if not ip:
            raise UserError("The VPS has no IP address yet.")
        if not shutil.which("ssh"):
            raise UserError("The `ssh` client is not installed on the host. Run `apt-get install -y openssh-client` (or `bash install.sh --upgrade`).")
        user = f"{cfg.PINGGY_TOKEN}+tcp" if cfg.PINGGY_TOKEN else "tcp"
        try:
            # -tt + an open stdin pipe: Pinggy prints its address on the session channel and
            # closes the tunnel as soon as that channel gets EOF (which DEVNULL would send).
            proc = await asyncio.create_subprocess_exec(
                "ssh", "-tt", "-p", "443", "-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=/dev/null",
                "-o", "ServerAliveInterval=30", "-o", "ServerAliveCountMax=3", "-o", "ExitOnForwardFailure=yes",
                "-o", "ConnectTimeout=15", "-o", "LogLevel=ERROR", "-o", "BatchMode=no",
                f"-R0:{ip}:{target_port}", f"{user}@{cfg.PINGGY_SERVER}",
                stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
        except FileNotFoundError:
            raise UserError("The `ssh` client is not installed on the host (apt-get install -y openssh-client).")
        url = ""
        seen = ""
        try:
            async def read_url() -> str:
                nonlocal seen
                assert proc.stdout
                while True:
                    line = await proc.stdout.readline()
                    if not line:
                        return ""
                    text = _ANSI.sub("", line.decode(errors="replace"))
                    seen += text
                    m = re.search(r"tcp://([A-Za-z0-9.-]+:\d+)", text) or re.search(r"\b([A-Za-z0-9-]+\.[A-Za-z0-9.-]*pinggy[A-Za-z0-9.-]*:\d{2,5})\b", text)
                    if m:
                        return m.group(1)
            url = await asyncio.wait_for(read_url(), 30)
        except asyncio.TimeoutError:
            url = ""
        if not url:
            try:
                proc.kill()
            except ProcessLookupError:
                pass
            raise UserError(f"Pinggy did not return an address. {seen.strip()[-200:] or 'Check that the host can reach a.pinggy.io:443.'}")
        expires = int(time.time()) + cfg.PINGGY_MINUTES * 60

        async def killer() -> None:
            try:
                await asyncio.sleep(cfg.PINGGY_MINUTES * 60)
            except asyncio.CancelledError:
                return
            self.stop_tunnel(v["id"])

        self._tunnels[v["id"]] = (proc, asyncio.create_task(killer()))
        await self.db.execute("INSERT OR REPLACE INTO tunnels(vps_id,url,pid,expires_at) VALUES(?,?,?,?)", v["id"], url, proc.pid or 0, expires)
        return {"vps_id": v["id"], "url": url, "pid": proc.pid, "expires_at": expires}

    def stop_all_tunnels(self) -> int:
        n = len(self._tunnels)
        for vid in list(self._tunnels):
            self.stop_tunnel(vid)
        return n

    # ------------------------------------------------------------------ snapshots
    async def snapshot_list(self, v: dict) -> list[dict]:
        return await lxd.snapshots(await self._remote(v), v["container"])

    async def snapshot_create(self, v: dict, name: str | None = None) -> str:
        remote = await self._remote(v)
        name = re.sub(r"[^a-zA-Z0-9_-]", "", name or "") or time.strftime("snap-%Y%m%d-%H%M%S")
        limit = 15 if await self.is_premium(v["owner_id"]) else 5
        if len(await self.snapshot_list(v)) >= limit:
            raise UserError(f"Snapshot limit reached ({limit}). Delete one first with `-delsnap`." + ("" if limit > 5 else " Premium members get 15."))
        await lxd.snapshot_create(remote, v["container"], name[:40])
        return name[:40]

    async def snapshot_restore(self, v: dict, name: str) -> None:
        async with self.lock(v["id"]):
            await lxd.snapshot_restore(await self._remote(v), v["container"], name)

    async def snapshot_delete(self, v: dict, name: str) -> None:
        await lxd.snapshot_delete(await self._remote(v), v["container"], name)

    # ------------------------------------------------------------------ lifetime
    async def renew(self, v: dict, days: int | None = None) -> int:
        days = days or cfg.DEFAULT_DAYS
        now = int(time.time())
        base = max(now, v["expires_at"] or now)
        new = min(base + days * 86400, now + cfg.MAX_LIFETIME_DAYS * 86400)
        if new <= (v["expires_at"] or 0):
            raise UserError(f"You're already at the maximum lifetime ({cfg.MAX_LIFETIME_DAYS} days).")
        await self.db.execute("UPDATE vps SET expires_at=?, warned=0 WHERE id=?", new, v["id"])
        if v["suspended"]:
            await self.db.execute("UPDATE vps SET suspended=0 WHERE id=?", v["id"])
            try:
                await lxd.start(await self._remote(v), v["container"])
                await self.db.execute("UPDATE vps SET status='running' WHERE id=?", v["id"])
            except lxd.LXCError:
                pass
        return new

    async def set_expiry(self, v: dict, ts: int) -> None:
        await self.db.execute("UPDATE vps SET expires_at=?, warned=0 WHERE id=?", ts, v["id"])

    # ------------------------------------------------------------------ host
    @staticmethod
    def host_stats() -> dict:
        import psutil
        vm, du = psutil.virtual_memory(), psutil.disk_usage("/")
        return {"cpu": psutil.cpu_percent(interval=0.3), "cores": psutil.cpu_count() or 1, "ram": vm.percent,
                "ram_used": vm.used, "ram_total": vm.total, "disk": du.percent, "disk_used": du.used,
                "disk_total": du.total, "load": psutil.getloadavg(), "boot": psutil.boot_time()}

    async def doctor(self) -> list[tuple[bool, str]]:
        res: list[tuple[bool, str]] = []
        v = await lxd.version()
        res.append(("unavailable" not in v, f"LXD: {v}"))
        try:
            _, out, _ = await lxd.run("storage", "list", "--format", "json", timeout=20)
            pools = json.loads(out or "[]")
            res.append((bool(pools), f"Storage pools: {', '.join(p['name'] + '/' + p['driver'] for p in pools) or 'none'}"))
        except Exception as exc:
            res.append((False, f"Storage: {exc}"))
        try:
            _, out, _ = await lxd.run("network", "list", "--format", "json", timeout=20)
            nets = [n["name"] for n in json.loads(out or "[]") if n.get("managed")]
            res.append((bool(nets), f"Managed networks: {', '.join(nets) or 'none'}"))
        except Exception as exc:
            res.append((False, f"Network: {exc}"))
        res.append((True, f"Public host: {await self.public_host()}"))
        return res
