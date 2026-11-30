"""Website business logic. Pure asyncio + the bot's Service: no aiohttp and no discord imports, so it is easy to test.

Rules (the same as in Discord):
  * Only admins create servers and give them to people.
  * Owners (and admins) control a server; people it is shared with can look at it and read its stats.
  * Nothing here returns another person's password.
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
import re
import secrets
import time
from typing import Any

from bot import images, lxd
from bot.config import cfg
from bot.core import Service, UserError
from bot.errors import explain
from bot.images import DEPLOY_STEPS

log = logging.getLogger("ariznodes.web")


class ApiError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status, self.message = status, message


def sha(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def to_api_error(exc: BaseException) -> ApiError:
    if isinstance(exc, ApiError):
        return exc
    kind, text, _ = explain(exc, "web")
    text = re.sub(r"\n?-# .*", "", text).replace("`", "")
    return ApiError(400 if kind == "warn" else 500, text)


class Api:
    def __init__(self, bot: Any) -> None:
        self.bot = bot
        self.svc: Service = bot.svc
        self.db = bot.db
        self.jobs: dict[str, dict] = {}
        self._stat_sem = asyncio.Semaphore(6)

    # ------------------------------------------------------------------ sessions
    async def create_session(self, uid: int, name: str, avatar: str) -> str:
        token = secrets.token_urlsafe(32)
        await self.db.execute("INSERT INTO web_sessions(token,user_id,name,avatar,expires) VALUES(?,?,?,?,?)",
                              sha(token), uid, name[:80], avatar[:200], int(time.time()) + cfg.SESSION_DAYS * 86400)
        return token

    async def destroy_session(self, token: str) -> None:
        await self.db.execute("DELETE FROM web_sessions WHERE token=?", sha(token))

    async def user_from_token(self, token: str | None) -> dict | None:
        if not token:
            return None
        row = await self.db.one("SELECT * FROM web_sessions WHERE token=?", sha(token))
        if not row or row["expires"] < time.time():
            return None
        if await self.svc.is_banned(row["user_id"]):
            await self.db.execute("DELETE FROM web_sessions WHERE user_id=?", row["user_id"])
            return None
        return {"id": row["user_id"], "name": row["name"], "avatar": row["avatar"], "is_admin": await self.svc.is_admin(row["user_id"])}

    async def login_allowed(self, uid: int) -> None:
        if await self.svc.is_banned(uid):
            raise ApiError(403, "This account is banned.")
        if await self.db.get("maintenance", "0") == "1" and not await self.svc.is_admin(uid):
            raise ApiError(503, "ArizNodes is in maintenance mode. Try again soon.")

    # ------------------------------------------------------------------ helpers
    async def _vps(self, user: dict, vps_id: int | str, manage: bool = False) -> dict:
        try:
            v = await self.svc.get_vps(int(vps_id))
        except (UserError, ValueError):
            raise ApiError(404, "Server not found.")
        if not await self.svc.can_access(v, user["id"]):
            raise ApiError(404, "Server not found.")  # do not reveal that it exists
        if manage and v["owner_id"] != user["id"] and not user["is_admin"]:
            raise ApiError(403, "Only the owner or an admin can do this.")
        return v

    async def _public(self, v: dict, user: dict, nodes: dict[int, str] | None = None) -> dict:
        nodes = nodes or {n["id"]: n["name"] for n in await self.svc.nodes_usage()}
        role = "owner" if v["owner_id"] == user["id"] else ("admin" if user["is_admin"] else "shared")
        ports = await self.svc.list_ports(v)
        ssh = await self.svc.ssh_info(v) if ports else None
        return {"id": v["id"], "container": v["container"], "owner_id": str(v["owner_id"]), "owner_name": v["owner_name"],
                "node": nodes.get(v["node_id"], f"Node {v['node_id']}"), "node_id": v["node_id"], "os": v["os_key"], "ram_gb": v["ram_gb"],
                "cpu": v["cpu"], "disk_gb": v["disk_gb"], "created_at": v["created_at"], "expires_at": v["expires_at"], "status": v["status"],
                "suspended": bool(v["suspended"]), "note": v["note"], "role": role, "can_manage": role in ("owner", "admin"),
                "ports": [{"container": p["container_port"], "host": p["host_port"], "label": p["label"]} for p in ports],
                "ssh": {"host": ssh[0], "port": ssh[1]} if ssh else None}

    @staticmethod
    def _int(body: dict, key: str, lo: int, hi: int) -> int:
        try:
            val = int(body.get(key))
        except (TypeError, ValueError):
            raise ApiError(400, f"`{key}` must be a number.")
        if not lo <= val <= hi:
            raise ApiError(400, f"`{key}` must be between {lo} and {hi}.")
        return val

    # ------------------------------------------------------------------ read
    async def me(self, user: dict) -> dict:
        return {"id": str(user["id"]), "name": user["name"], "avatar": user["avatar"], "is_admin": user["is_admin"],
                "self_limit": await self.svc.limit_for(user["id"])}

    async def meta(self, user: dict) -> dict:
        nodes = await self.svc.nodes_usage()
        return {"nodes": [{"id": n["id"], "name": n["name"], "location": n["location"], "slots": n["slots"], "used": n["used"], "enabled": bool(n["enabled"])} for n in nodes],
                "os": [{"key": o.key, "label": o.label, "family": o.family} for o in images.CATALOG],
                "plans": {k: {"ram": r, "cpu": c, "disk": d} for k, (r, c, d) in images.PLANS.items()},
                "limits": {"ram": cfg.MAX_RAM_GB, "cpu": cfg.MAX_CPU, "disk": cfg.MAX_DISK_GB, "days": cfg.DEFAULT_DAYS},
                "steps": DEPLOY_STEPS}

    async def list_vps(self, user: dict, everything: bool = False) -> list[dict]:
        if everything and not user["is_admin"]:
            raise ApiError(403, "Admins only.")
        rows = await self.db.all("SELECT * FROM vps ORDER BY id") if everything else await self.svc.user_vps(user["id"])
        nodes = {n["id"]: n["name"] for n in await self.svc.nodes_usage()}
        return [await self._public(v, user, nodes) for v in rows]

    async def detail(self, user: dict, vps_id: int) -> dict:
        v = await self._vps(user, vps_id)
        out = await self._public(v, user)
        t = await self.svc.tunnel_info(v)
        out["tunnel"] = {"url": t["url"], "expires_at": t["expires_at"]} if t else None
        out["shared"] = [str(r["user_id"]) for r in await self.db.all("SELECT user_id FROM shared WHERE vps_id=?", v["id"])] if out["can_manage"] else []
        return out

    async def stats(self, user: dict, vps_id: int) -> dict:
        v = await self._vps(user, vps_id)
        async with self._stat_sem:
            st = await self.svc.stats(v)
        return {k: st[k] for k in ("status", "cpu", "ram", "mem_used", "disk_used", "uptime", "procs", "net_rx", "net_tx")}

    async def stats_all(self, user: dict) -> dict:
        rows = [v for v in await self.svc.user_vps(user["id"]) if v["status"] == "running"]

        async def one(v: dict):
            try:
                async with self._stat_sem:
                    st = await asyncio.wait_for(self.svc.stats(v), 20)
                return str(v["id"]), {"status": st["status"], "cpu": st["cpu"], "ram": st["ram"], "uptime": st["uptime"]}
            except Exception:
                return str(v["id"]), None
        return {k: val for k, val in await asyncio.gather(*(one(v) for v in rows)) if val}

    async def credentials(self, user: dict, vps_id: int) -> dict:
        v = await self._vps(user, vps_id, manage=True)
        info = await self.svc.ssh_info(v)
        await self.db.audit(user["id"], "web:credentials", f"#{v['id']}")
        return {"user": "root", "password": v["root_pw"], "ssh": f"ssh root@{info[0]} -p {info[1]}" if info else ""}

    # ------------------------------------------------------------------ actions
    async def power(self, user: dict, vps_id: int, action: str) -> dict:
        if action not in ("start", "stop", "restart", "kill"):
            raise ApiError(400, "Unknown action.")
        v = await self._vps(user, vps_id, manage=True)
        await self.svc.power(v, action)
        return {"ok": True, "status": (await self.svc.get_vps(v["id"]))["status"]}

    async def reset_password(self, user: dict, vps_id: int) -> dict:
        v = await self._vps(user, vps_id, manage=True)
        pw = await self.svc.reset_password(v)
        await self.db.audit(user["id"], "web:resetpass", f"#{v['id']}")
        return {"password": pw}

    async def sshx(self, user: dict, vps_id: int) -> dict:
        return {"url": await self.svc.sshx(await self._vps(user, vps_id, manage=True))}

    async def tunnel(self, user: dict, vps_id: int) -> dict:
        t = await self.svc.start_tunnel(await self._vps(user, vps_id, manage=True))
        host, _, port = t["url"].partition(":")
        return {"url": t["url"], "ssh": f"ssh root@{host} -p {port}", "expires_at": t["expires_at"]}

    async def tunnel_stop(self, user: dict, vps_id: int) -> dict:
        v = await self._vps(user, vps_id, manage=True)
        self.svc.stop_tunnel(v["id"])
        return {"ok": True}

    async def exec(self, user: dict, vps_id: int, command: str) -> dict:
        v = await self._vps(user, vps_id, manage=True)
        command = (command or "").strip()
        if not command or len(command) > 2000:
            raise ApiError(400, "Enter a command (up to 2000 characters).")
        rc, out = await self.svc.run_cmd(v, "cd /root 2>/dev/null; " + command, timeout=60)
        return {"exit": rc, "output": out[-6000:]}

    async def add_port(self, user: dict, vps_id: int, body: dict) -> dict:
        v = await self._vps(user, vps_id, manage=True)
        port = self._int(body, "port", 1, 65535)
        hp = await self.svc.add_port(v, port)
        return {"container": port, "host": hp}

    async def remove_port(self, user: dict, vps_id: int, port: int) -> dict:
        v = await self._vps(user, vps_id, manage=True)
        await self.svc.remove_port(v, int(port))
        return {"ok": True}

    async def renew(self, user: dict, vps_id: int) -> dict:
        v = await self._vps(user, vps_id, manage=True)
        return {"expires_at": await self.svc.renew(v)}

    async def snapshots(self, user: dict, vps_id: int) -> list[dict]:
        v = await self._vps(user, vps_id, manage=True)
        return [{"name": s.get("name", "").split("/")[-1], "created_at": s.get("created_at", "")} for s in await self.svc.snapshot_list(v)]

    async def snapshot_create(self, user: dict, vps_id: int, body: dict) -> dict:
        v = await self._vps(user, vps_id, manage=True)
        return {"name": await self.svc.snapshot_create(v, str(body.get("name") or ""))}

    async def snapshot_restore(self, user: dict, vps_id: int, name: str) -> dict:
        v = await self._vps(user, vps_id, manage=True)
        await self.svc.snapshot_restore(v, name)
        return {"ok": True}

    async def snapshot_delete(self, user: dict, vps_id: int, name: str) -> dict:
        v = await self._vps(user, vps_id, manage=True)
        await self.svc.snapshot_delete(v, name)
        return {"ok": True}

    async def share_add(self, user: dict, vps_id: int, body: dict) -> dict:
        v = await self._vps(user, vps_id, manage=True)
        uid = str(body.get("user_id", "")).strip()
        if not re.fullmatch(r"\d{15,25}", uid):
            raise ApiError(400, "Enter a Discord user ID (17–19 digits).")
        if int(uid) == v["owner_id"]:
            raise ApiError(400, "That's the owner already.")
        await self.db.execute("INSERT OR IGNORE INTO shared(vps_id,user_id) VALUES(?,?)", v["id"], int(uid))
        return {"ok": True}

    async def share_remove(self, user: dict, vps_id: int, uid: str) -> dict:
        v = await self._vps(user, vps_id, manage=True)
        if not str(uid).isdigit():
            raise ApiError(400, "Bad user id.")
        await self.db.execute("DELETE FROM shared WHERE vps_id=? AND user_id=?", v["id"], int(uid))
        return {"ok": True}

    async def delete(self, user: dict, vps_id: int, body: dict) -> dict:
        v = await self._vps(user, vps_id, manage=True)
        if str(body.get("confirm", "")).strip() != v["container"]:
            raise ApiError(400, f"Type the server name `{v['container']}` to confirm.")
        await self.svc.delete(v, user["id"])
        return {"ok": True}

    async def note(self, user: dict, vps_id: int, body: dict) -> dict:
        v = await self._vps(user, vps_id, manage=True)
        await self.db.execute("UPDATE vps SET note=? WHERE id=?", str(body.get("note", ""))[:200], v["id"])
        return {"ok": True}

    # ------------------------------------------------------------------ long jobs (deploy / reinstall) with live progress
    def _new_job(self, user: dict, kind: str) -> tuple[str, dict]:
        for jid, j in list(self.jobs.items()):  # forget finished jobs after 30 min
            if j["state"] != "running" and time.time() - j["updated"] > 1800:
                self.jobs.pop(jid, None)
        if sum(1 for j in self.jobs.values() if j["state"] == "running") >= 20:
            raise ApiError(429, "Too many jobs are running. Try again in a minute.")
        jid = secrets.token_urlsafe(9)
        job = {"id": jid, "kind": kind, "user": user["id"], "state": "running", "step": 0, "note": "Queued", "error": "", "result": None, "updated": time.time()}
        self.jobs[jid] = job
        return jid, job

    def job(self, user: dict, jid: str) -> dict:
        j = self.jobs.get(jid)
        if not j or (j["user"] != user["id"] and not user["is_admin"]):
            raise ApiError(404, "Job not found.")
        return {k: j[k] for k in ("id", "kind", "state", "step", "note", "error", "result")}

    async def deploy(self, user: dict, body: dict) -> dict:
        if not user["is_admin"]:
            raise ApiError(403, "Only admins can create servers.")
        uid = str(body.get("user_id", "")).strip()
        if not re.fullmatch(r"\d{15,25}", uid):
            raise ApiError(400, "Enter the Discord user ID of the person who gets the server.")
        ram, cpu = self._int(body, "ram", 1, cfg.MAX_RAM_GB), self._int(body, "cpu", 1, cfg.MAX_CPU)
        disk, days = self._int(body, "disk", 1, cfg.MAX_DISK_GB), self._int(body, "days", 0, 3650)
        node_id = self._int(body, "node_id", 1, 10_000)
        osd = images.find(str(body.get("os", "")))
        if not osd:
            raise ApiError(400, "Pick an operating system.")
        try:
            target = await self.bot.fetch_user(int(uid))
        except Exception:
            raise ApiError(400, "Discord doesn't know that user ID.")
        if target.bot:
            raise ApiError(400, "Bots can't own a server.")
        jid, job = self._new_job(user, "deploy")

        async def progress(step: int, note: str = "") -> None:
            job.update(step=step, note=note, updated=time.time())

        async def run() -> None:
            try:
                v = await self.svc.deploy(owner_id=target.id, owner_name=target.name, node_id=node_id, os_key=osd.key, ram_gb=ram, cpu=cpu,
                                          disk_gb=disk, days=days, guild_id=0, progress=progress)
                dm_ok = await self.bot.notify_deployed(v, user["id"])
                result = {"id": v["id"], "container": v["container"], "dm_ok": dm_ok, "warnings": v.get("_warnings") or []}
                if not dm_ok:  # the admin hands over the credentials instead
                    info = await self.svc.ssh_info(v)
                    result["credentials"] = {"password": v["root_pw"], "ssh": f"ssh root@{info[0]} -p {info[1]}" if info else ""}
                job.update(state="done", step=len(DEPLOY_STEPS), note="Finished", result=result, updated=time.time())
            except Exception as exc:
                job.update(state="error", error=to_api_error(exc).message, updated=time.time())
        asyncio.create_task(run())
        return {"job": jid}

    async def reinstall(self, user: dict, vps_id: int, body: dict) -> dict:
        v = await self._vps(user, vps_id, manage=True)
        osd = images.find(str(body.get("os", "")))
        if not osd:
            raise ApiError(400, "Pick an operating system.")
        if str(body.get("confirm", "")).strip() != v["container"]:
            raise ApiError(400, f"Type the server name `{v['container']}` to confirm. Everything on it will be erased.")
        jid, job = self._new_job(user, "reinstall")

        async def progress(step: int, note: str = "") -> None:
            job.update(step=step, note=note, updated=time.time())

        async def run() -> None:
            try:
                nv = await self.svc.reinstall(v, osd.key, progress)
                try:
                    from bot.views import dm_credentials
                    await dm_credentials(self.bot, nv["owner_id"], nv, "Your VPS was reinstalled")
                except Exception:
                    log.debug("credential DM failed", exc_info=True)
                job.update(state="done", step=len(DEPLOY_STEPS), note="Finished", result={"id": nv["id"]}, updated=time.time())
            except Exception as exc:
                job.update(state="error", error=to_api_error(exc).message, updated=time.time())
        asyncio.create_task(run())
        return {"job": jid}

    # ------------------------------------------------------------------ admin
    async def overview(self, user: dict) -> dict:
        if not user["is_admin"]:
            raise ApiError(403, "Admins only.")
        h = await asyncio.to_thread(self.svc.host_stats)
        counts = {r["status"]: r["c"] for r in await self.db.all("SELECT status, COUNT(*) c FROM vps GROUP BY status")}
        owners = (await self.db.one("SELECT COUNT(DISTINCT owner_id) c FROM vps"))["c"]
        return {"host": {"cpu": h["cpu"], "cores": h["cores"], "ram": h["ram"], "ram_used": h["ram_used"], "ram_total": h["ram_total"],
                         "disk": h["disk"], "disk_used": h["disk_used"], "disk_total": h["disk_total"], "load": list(h["load"]), "boot": h["boot"]},
                "counts": counts, "total": sum(counts.values()), "owners": owners,
                "nodes": [{"name": n["name"], "used": n["used"], "slots": n["slots"], "enabled": bool(n["enabled"]), "location": n["location"]} for n in await self.svc.nodes_usage()],
                "lxd": await lxd.version()}

    # ------------------------------------------------------------------ admin: nodes, users, audit, keys, settings, health, AI
    def _admin(self, user: dict) -> None:
        if not user["is_admin"]:
            raise ApiError(403, "Admins only.")

    def _owner(self, user: dict) -> None:
        if user["id"] not in cfg.OWNER_IDS:
            raise ApiError(403, "Only the bot owner can do this.")

    async def tier(self, user: dict) -> dict:
        t = await self.svc.tier(user["id"])
        return {"tier": t, "premium": t != "member"}

    async def nodes(self, user: dict) -> list[dict]:
        self._admin(user)
        return [{"id": n["id"], "name": n["name"], "location": n["location"], "slots": n["slots"], "used": n["used"], "enabled": bool(n["enabled"]),
                 "remote": n["remote"], "public_host": n["public_host"], "note": n["note"]} for n in await self.svc.nodes_usage()]

    async def node_update(self, user: dict, node_id: int, body: dict) -> dict:
        self._admin(user)
        n = await self.db.one("SELECT * FROM nodes WHERE id=?", node_id)
        if not n:
            raise ApiError(404, "Node not found.")
        if "slots" in body:
            await self.db.execute("UPDATE nodes SET slots=? WHERE id=?", self._int(body, "slots", 0, 500), node_id)
        if "enabled" in body:
            await self.db.execute("UPDATE nodes SET enabled=? WHERE id=?", 1 if body.get("enabled") else 0, node_id)
        for key in ("name", "location", "note", "public_host"):
            if key in body:
                val = re.sub(r"[^\w .@:/-]", "", str(body[key]))[:60]
                await self.db.execute(f"UPDATE nodes SET {key}=? WHERE id=?", val, node_id)
        await self.db.audit(user["id"], "web_node_update", f"#{node_id} {sorted(body)}")
        return {"ok": True}

    async def users(self, user: dict) -> list[dict]:
        self._admin(user)
        ids: dict[int, dict] = {}

        def row(uid: int) -> dict:
            return ids.setdefault(uid, {"id": str(uid), "name": "", "servers": 0, "admin": False, "owner": uid in cfg.OWNER_IDS, "banned": False, "premium": False, "noprefix": False})
        for r in await self.db.all("SELECT owner_id, MAX(owner_name) n, COUNT(*) c FROM vps GROUP BY owner_id"):
            x = row(r["owner_id"]); x["name"], x["servers"] = r["n"], r["c"]
        for r in await self.db.all("SELECT user_id FROM admins"):
            row(r["user_id"])["admin"] = True
        for r in await self.db.all("SELECT user_id, reason FROM bans"):
            x = row(r["user_id"]); x["banned"], x["ban_reason"] = True, r["reason"]
        for r in await self.db.all("SELECT user_id, expires_at FROM premium"):
            x = row(r["user_id"]); x["premium"], x["premium_until"] = True, r["expires_at"]
        for r in await self.db.all("SELECT user_id FROM noprefix"):
            row(r["user_id"])["noprefix"] = True
        for uid in cfg.OWNER_IDS:
            row(uid)["admin"] = True
        return sorted(ids.values(), key=lambda x: (-x["servers"], x["id"]))

    async def user_action(self, user: dict, body: dict) -> dict:
        self._admin(user)
        action = str(body.get("action", ""))
        try:
            uid = int(str(body.get("user_id", "")).strip())
        except ValueError:
            raise ApiError(400, "Give a numeric Discord user ID.")
        if uid in cfg.OWNER_IDS and action in ("ban", "admin_remove"):
            raise ApiError(403, "The bot owner can't be changed.")
        now = int(time.time())
        if action == "ban":
            await self.db.execute("INSERT OR REPLACE INTO bans(user_id,reason,ts) VALUES(?,?,?)", uid, str(body.get("reason", ""))[:200], now)
            await self.db.execute("DELETE FROM web_sessions WHERE user_id=?", uid)
        elif action == "unban":
            await self.db.execute("DELETE FROM bans WHERE user_id=?", uid)
        elif action in ("admin_add", "admin_remove"):
            self._owner(user)
            await (self.db.execute("INSERT OR IGNORE INTO admins(user_id) VALUES(?)", uid) if action == "admin_add" else self.db.execute("DELETE FROM admins WHERE user_id=?", uid))
        elif action == "premium_give":
            days = self._int(body, "days", 0, 3650)
            await self.db.execute("INSERT OR REPLACE INTO premium(user_id,tier,expires_at,granted_by,ts) VALUES(?,?,?,?,?)", uid, "premium", 0 if days == 0 else now + days * 86400, user["id"], now)
        elif action == "premium_revoke":
            await self.db.execute("DELETE FROM premium WHERE user_id=?", uid)
        elif action == "noprefix_give":
            await self.db.execute("INSERT OR REPLACE INTO noprefix(user_id,ts) VALUES(?,?)", uid, now)
            self.bot.noprefix_ids.add(uid)
        elif action == "noprefix_revoke":
            await self.db.execute("DELETE FROM noprefix WHERE user_id=?", uid)
            self.bot.noprefix_ids.discard(uid)
        else:
            raise ApiError(400, "Unknown action.")
        await self.db.audit(user["id"], f"web_{action}", str(uid))
        return {"ok": True}

    async def audit(self, user: dict, limit: int = 100, q: str = "") -> list[dict]:
        self._admin(user)
        limit = max(1, min(limit, 500))
        like = f"%{q[:40]}%"
        rows = await self.db.all("SELECT * FROM audit WHERE action LIKE ? OR detail LIKE ? ORDER BY id DESC LIMIT ?", like, like, limit) if q else \
            await self.db.all("SELECT * FROM audit ORDER BY id DESC LIMIT ?", limit)
        return [{"id": r["id"], "ts": r["ts"], "actor": str(r["actor"]), "action": r["action"], "detail": r["detail"]} for r in rows]

    async def apikeys(self, user: dict) -> list[dict]:
        self._admin(user)
        return [{"id": r["id"], "name": r["name"], "prefix": r["prefix"], "scopes": r["scopes"], "created_at": r["created_at"], "last_used": r["last_used"],
                 "uses": r["uses"], "revoked": bool(r["revoked"])} for r in await self.db.all("SELECT * FROM api_keys ORDER BY id DESC")]

    async def apikey_create(self, user: dict, body: dict) -> dict:
        self._admin(user)
        scopes = sorted({s for s in str(body.get("scopes", "read")).split(",") if s in ("read", "manage", "deploy")}) or ["read"]
        if "deploy" in scopes:
            self._owner(user)
        name = re.sub(r"[^\w .-]", "", str(body.get("name", "")))[:40] or "key"
        key = "azk_" + secrets.token_urlsafe(32)
        kid = await self.db.execute("INSERT INTO api_keys(name,key_hash,prefix,scopes,created_by,created_at) VALUES(?,?,?,?,?,?)",
                                    name, sha(key), key[:10], ",".join(scopes), user["id"], int(time.time()))
        await self.db.audit(user["id"], "web_apikey_create", f"#{kid} {name}")
        return {"id": kid, "key": key, "scopes": scopes, "note": "Copy it now. It is never shown again."}

    async def apikey_revoke(self, user: dict, key_id: int) -> dict:
        self._admin(user)
        await self.db.execute("UPDATE api_keys SET revoked=1 WHERE id=?", key_id)
        await self.db.audit(user["id"], "web_apikey_revoke", f"#{key_id}")
        return {"ok": True}

    SETTING_KEYS = {"maintenance": ("0", "1"), "noprefix_free": ("0", "1"), "status_text": None, "premium_info": None}

    async def settings(self, user: dict) -> dict:
        self._admin(user)
        return {"maintenance": await self.db.get("maintenance", "0") == "1", "noprefix_free": await self.db.get("noprefix_free", "1") == "1",
                "status_text": await self.db.get("status_text", ""), "premium_info": await self.db.get("premium_info", ""), "prefix": cfg.PREFIX,
                "dash_url": cfg.DASH_URL, "ai": {"model": cfg.DEEPSEEK_MODEL, "key": bool(cfg.DEEPSEEK_API_KEY), "autofix": cfg.AI_AUTOFIX}}

    async def settings_update(self, user: dict, body: dict) -> dict:
        self._admin(user)
        for k, v in body.items():
            if k not in self.SETTING_KEYS:
                continue
            if self.SETTING_KEYS[k]:
                v = "1" if v in (True, 1, "1", "true", "on") else "0"
            await self.db.set(k, str(v)[:300])
        await self.db.audit(user["id"], "web_settings", ",".join(body)[:200])
        return {"ok": True}

    async def health(self, user: dict) -> dict:
        self._admin(user)
        from bot import diag
        checks = await self.svc.doctor()
        errs = diag.recent(12)
        return {"checks": [{"ok": ok, "text": t} for ok, t in checks], "errors": errs,
                "fixes": [{"key": f.key, "title": f.title, "note": f.note} for f in diag.FIXES]}

    async def run_fix(self, user: dict, key: str) -> dict:
        self._admin(user)
        from bot import diag
        fix = diag.fix_by_key(key)
        if not fix:
            raise ApiError(404, "Unknown fix.")
        rc, out = await lxd.host_sh(fix.script, 120)
        await self.db.audit(user["id"], "web_ai_fix", f"{key} rc={rc}")
        return {"rc": rc, "output": out[-2000:]}

    async def ai_chat(self, user: dict, body: dict) -> dict:
        q = str(body.get("question", "")).strip()[:1500]
        if not q:
            raise ApiError(400, "Ask something first.")
        ai = self.bot.get_cog("AIAssistant")
        if ai is None:
            raise ApiError(503, "The AI assistant is not loaded.")
        from types import SimpleNamespace
        text = await ai.answer(SimpleNamespace(id=user["id"], name=user["name"]), q)
        return {"answer": text}

    async def ai_status(self, user: dict) -> dict:
        from bot.aikb import KB_SINGLETON as KB
        return {**KB.state, "key": bool(cfg.DEEPSEEK_API_KEY), "model": cfg.DEEPSEEK_MODEL}

    async def links(self, user: dict) -> list[dict]:
        self._admin(user)
        return [{"id": r["id"], "name": r["name"], "url": r["url"], "last_ok": r["last_ok"]} for r in await self.db.all("SELECT * FROM linked_bots ORDER BY name")]

    async def commands_list(self, user: dict) -> dict:
        """Searchable command catalogue for the website (admin-category commands are hidden from members)."""
        out = []
        for cog in sorted((c for c in self.bot.cogs.values() if hasattr(c, "category")), key=lambda c: getattr(c, "order", 50)):
            if getattr(cog, "category", "") == "Admin" and not user["is_admin"]:
                continue
            for c in sorted(cog.get_commands(), key=lambda c: c.name):
                if not c.hidden:
                    out.append({"name": c.name, "aliases": list(c.aliases), "help": c.brief or c.help or "", "category": cog.category, "icon": cog.icon,
                                "usage": c.signature, "slash": bool(getattr(c, "app_command", None))})
        return {"prefix": cfg.PREFIX, "total": len(out), "commands": out}
