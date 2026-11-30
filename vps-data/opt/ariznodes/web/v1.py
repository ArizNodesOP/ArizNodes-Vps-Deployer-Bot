"""Public bearer-key REST API (/api/v1) used by other ArizNodes bots and scripts. Never returns passwords or tokens."""
from __future__ import annotations

import hashlib
import json
import time
from typing import Any

from aiohttp import web

from bot.config import VERSION, cfg
from bot.core import UserError


def _sha(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


def _pub(v: dict) -> dict:
    return {k: v[k] for k in ("id", "container", "os_key", "ram_gb", "cpu", "disk_gb", "status", "node_id", "expires_at", "created_at")} | {"owner_id": str(v["owner_id"]), "suspended": bool(v["suspended"])}


def add_v1(app: web.Application, bot, limiter) -> None:
    db, svc = bot.db, bot.svc

    async def auth(request: web.Request, scope: str) -> dict:
        if not cfg.API_ENABLED:
            raise web.HTTPServiceUnavailable(text=json.dumps({"error": "API disabled"}), content_type="application/json")
        h = request.headers.get("Authorization", "")
        if not h.lower().startswith("bearer "):
            raise web.HTTPUnauthorized(text=json.dumps({"error": "Missing Bearer key"}), content_type="application/json")
        row = await db.one("SELECT * FROM api_keys WHERE key_hash=? AND revoked=0", _sha(h[7:].strip()))
        if not row:
            raise web.HTTPUnauthorized(text=json.dumps({"error": "Invalid key"}), content_type="application/json")
        if not limiter.allow(row["id"]):
            raise web.HTTPTooManyRequests(text=json.dumps({"error": "Rate limit"}), content_type="application/json")
        scopes = set(row["scopes"].split(","))
        need = {"read": {"read", "manage", "deploy"}, "manage": {"manage", "deploy"}, "deploy": {"deploy"}}[scope]
        if not (scopes & need):
            raise web.HTTPForbidden(text=json.dumps({"error": f"Key needs the '{scope}' scope"}), content_type="application/json")
        await db.execute("UPDATE api_keys SET last_used=?, uses=uses+1 WHERE id=?", int(time.time()), row["id"])
        return row

    def wrap(scope: str, fn):
        async def h(request: web.Request) -> web.Response:
            await auth(request, scope)
            try:
                data: Any = await fn(request)
            except UserError as exc:
                return web.json_response({"error": str(exc)}, status=400)
            return web.json_response(data, headers={"Cache-Control": "no-store"})
        return h

    async def ping(r):
        return {"ok": True, "name": "ArizNodes Vps Deployer Bot", "version": VERSION, "time": int(time.time())}

    async def stats(r):
        counts = {x["status"]: x["c"] for x in await db.all("SELECT status, COUNT(*) c FROM vps GROUP BY status")}
        nodes = await svc.nodes_usage()
        return {"servers": sum(counts.values()), "running": counts.get("running", 0), "stopped": counts.get("stopped", 0), "nodes": len(nodes),
                "slots_total": sum(n["slots"] for n in nodes), "slots_used": sum(n["used"] for n in nodes),
                "owners": (await db.one("SELECT COUNT(DISTINCT owner_id) c FROM vps"))["c"]}

    async def nodes(r):
        return [{"id": n["id"], "name": n["name"], "location": n["location"], "slots": n["slots"], "used": n["used"], "enabled": bool(n["enabled"])} for n in await svc.nodes_usage()]

    async def vps_list(r):
        return [_pub(v) for v in await db.all("SELECT * FROM vps ORDER BY id")]

    async def vps_one(r):
        try:
            return _pub(await svc.get_vps(int(r.match_info["id"])))
        except ValueError:
            raise UserError("Bad id.")

    async def power(r):
        try:
            v = await svc.get_vps(int(r.match_info["id"]))
            body = await r.json()
        except (ValueError, json.JSONDecodeError):
            raise UserError("Bad request.")
        action = str(body.get("action", ""))
        if action not in ("start", "stop", "restart"):
            raise UserError("action must be start, stop or restart.")
        await svc.power(v, action)
        return {"ok": True, "action": action, "id": v["id"]}

    app.router.add_get("/api/v1/ping", wrap("read", ping))
    app.router.add_get("/api/v1/stats", wrap("read", stats))
    app.router.add_get("/api/v1/nodes", wrap("read", nodes))
    app.router.add_get("/api/v1/vps", wrap("read", vps_list))
    app.router.add_get("/api/v1/vps/{id}", wrap("read", vps_one))
    app.router.add_post("/api/v1/vps/{id}/power", wrap("manage", power))
