"""API keys + bot linking: let another ArizNodes bot (or your own scripts) talk to this one over /api/v1."""
from __future__ import annotations

import hashlib
import secrets
import time
from typing import Optional

import aiohttp

from .. import ui as T
from ..base import AzCog, admin_only, cmd, owner_only
from ..config import cfg
from ..core import UserError
from ..pages import Pages, ask, chunk_lines

SCOPES = {"read": "see servers, nodes and stats", "manage": "start/stop/restart servers", "deploy": "create servers (admin-level)"}


def hash_key(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


async def remote_get(url: str, key: str, path: str, timeout: float = 12.0):
    base = url.rstrip("/")
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=timeout)) as s:
        async with s.get(f"{base}/api/v1{path}", headers={"Authorization": f"Bearer {key}"}) as r:
            if r.status == 401:
                raise UserError("The other bot rejected the key (401).")
            if r.status == 403:
                raise UserError("The key doesn't have the needed scope (403).")
            if r.status != 200:
                raise UserError(f"The other bot answered HTTP {r.status}.")
            return await r.json()


class ApiKeys(AzCog):
    category, icon, order = "API & Links", "🔗", 12

    def _base(self) -> str:
        return cfg.DASH_URL

    @cmd("apikeycreate", "Admin: create an API key (shown once, sent by DM) → -apikeycreate <name> [read,manage,deploy]", ["apikey", "newapikey", "genkey"])
    @admin_only()
    async def apikeycreate(self, ctx, name: str, scopes: str = "read"):
        sc = sorted({s.strip().lower() for s in scopes.split(",") if s.strip()})
        bad = [s for s in sc if s not in SCOPES]
        if bad or not sc:
            raise UserError("Scopes: " + ", ".join(f"`{s}`" for s in SCOPES))
        if "deploy" in sc and ctx.author.id not in cfg.OWNER_IDS:
            raise UserError("Only the bot owner can create keys with the `deploy` scope.")
        key = "azk_" + secrets.token_urlsafe(32)
        kid = await self.db.execute("INSERT INTO api_keys(name,key_hash,prefix,scopes,created_by,created_at) VALUES(?,?,?,?,?,?)",
                                    name[:40], hash_key(key), key[:10], ",".join(sc), ctx.author.id, int(time.time()))
        await self.db.audit(ctx.author.id, "apikey_create", f"#{kid} {name} {sc}")
        em = T.embed(f"{T.e('key')} API key #{kid} • {name}", T.bi("Copy it now — it is never shown again."), "ok", [
            ("Key", f"||`{key}`||", False), ("Scopes", ", ".join(sc), True), ("Base URL", f"`{self._base()}/api/v1`", False),
            ("Use it", f"`curl -H 'Authorization: Bearer <key>' {self._base()}/api/v1/ping`", False)])
        await ctx.private(embed=em)

    @cmd("apikeys", "Admin: list API keys (never the secret).", ["apikeylist", "keylist"])
    @admin_only()
    async def apikeys(self, ctx):
        rows = await self.db.all("SELECT * FROM api_keys ORDER BY id DESC")
        lines = [f"{T.e('off') if r['revoked'] else T.e('on')} `#{r['id']}` **{r['name']}** • `{r['prefix']}…` • {r['scopes']} • used `{r['uses']}`x" + (f" • <t:{r['last_used']}:R>" if r["last_used"] else "") for r in rows] or ["*No keys yet — `-apikeycreate <name>`*"]
        await Pages(ctx.author.id, f"{T.e('key')} API keys ({len(rows)})", chunk_lines(lines)).send(ctx)

    @cmd("apikeyrevoke", "Admin: revoke an API key → -apikeyrevoke <id>", ["revokekey", "delkey"])
    @admin_only()
    async def apikeyrevoke(self, ctx, key_id: int):
        r = await self.db.one("SELECT * FROM api_keys WHERE id=?", key_id)
        if not r:
            raise UserError("No such key.")
        await self.db.execute("UPDATE api_keys SET revoked=1 WHERE id=?", key_id)
        await self.db.audit(ctx.author.id, "apikey_revoke", f"#{key_id}")
        await ctx.ok(f"Key `#{key_id}` ({r['name']}) can no longer be used.", "Revoked")

    @cmd("apikeyscopes", "What each API key scope allows.", ["apiscopes"])
    async def apikeyscopes(self, ctx):
        await ctx.card(f"{T.e('shield')} API scopes", "\n".join(f"`{k}` — {v}" for k, v in SCOPES.items()), "info")

    @cmd("apiurl", "Admin: the API address and example calls.", ["apidocs", "apihelp"])
    @admin_only()
    async def apiurl(self, ctx):
        b = self._base() + "/api/v1"
        await ctx.card(f"{T.e('link')} ArizNodes API v1", T.bi("Bearer-key REST API"), "info", [
            ("Base", f"`{b}`", False),
            ("Endpoints", "`GET /ping` • `GET /stats` • `GET /nodes` • `GET /vps` • `GET /vps/{id}` • `POST /vps/{id}/power` `{\"action\":\"start|stop|restart\"}`", False),
            ("Header", "`Authorization: Bearer azk_…`", False)])

    @cmd("linkbot", "Owner: connect another ArizNodes bot → -linkbot <name> <https://its-dashboard> <its-api-key>", ["linkadd", "connectbot"])
    @owner_only()
    async def linkbot(self, ctx, name: str, url: str, key: str):
        if not url.startswith(("http://", "https://")):
            raise UserError("The URL must start with http:// or https://")
        try:
            await ctx.message.delete()  # the key was typed in chat - remove it
        except Exception:
            pass
        info = await remote_get(url, key, "/ping")
        await self.db.execute("INSERT OR REPLACE INTO linked_bots(name,url,api_key,created_at,last_ok) VALUES(?,?,?,?,?)", name.lower()[:30], url.rstrip("/"), key, int(time.time()), int(time.time()))
        await self.db.audit(ctx.author.id, "linkbot", f"{name} {url}")
        await ctx.ok(f"Linked **{name}** — it answered: `{str(info)[:150]}`", "Bots linked")

    @cmd("linkedbots", "List linked ArizNodes bots.", ["links", "linklist"])
    @admin_only()
    async def linkedbots(self, ctx):
        rows = await self.db.all("SELECT * FROM linked_bots ORDER BY name")
        await ctx.card(f"{T.e('link')} Linked bots", "\n".join(f"{T.e('on')} **{r['name']}** • {r['url']} • ok <t:{r['last_ok']}:R>" for r in rows) or "*None. Use `-linkbot`.*", "info")

    @cmd("unlinkbot", "Owner: remove a linked bot → -unlinkbot <name>", ["linkremove"])
    @owner_only()
    async def unlinkbot(self, ctx, name: str):
        if not await ask(ctx, f"Unlink **{name}**?", "Unlink"):
            return
        await self.db.execute("DELETE FROM linked_bots WHERE name=?", name.lower())
        await ctx.ok(f"**{name}** was unlinked.", "Unlinked")

    async def _remote(self, name: str) -> dict:
        r = await self.db.one("SELECT * FROM linked_bots WHERE name=?", name.lower())
        if not r:
            raise UserError("No linked bot with that name. See `-linkedbots`.")
        return r

    @cmd("linkping", "Admin: test the connection to a linked bot → -linkping <name>", ["linktest"])
    @admin_only()
    async def linkping(self, ctx, name: str):
        r = await self._remote(name)
        t0 = time.monotonic()
        data = await remote_get(r["url"], r["api_key"], "/ping")
        await self.db.execute("UPDATE linked_bots SET last_ok=? WHERE id=?", int(time.time()), r["id"])
        await ctx.ok(f"**{name}** replied in `{(time.monotonic() - t0) * 1000:.0f} ms`: `{str(data)[:120]}`", "Link is healthy")

    @cmd("remotevps", "Admin: list servers on a linked bot → -remotevps <name>", ["linkvps"])
    @admin_only()
    async def remotevps(self, ctx, name: str):
        r = await self._remote(name)
        rows = await remote_get(r["url"], r["api_key"], "/vps")
        lines = [f"{T.status_dot(v.get('status', ''))} `#{v['id']}` **{v['container']}** • {v['ram_gb']}GB/{v['cpu']}c/{v['disk_gb']}GB • `{v['os_key']}`" for v in rows[:60]] or ["*No servers.*"]
        await Pages(ctx.author.id, f"{T.e('server')} {name} • {len(rows)} servers", chunk_lines(lines)).send(ctx)

    @cmd("remotestats", "Admin: overview numbers of a linked bot → -remotestats <name>", ["linkstats"])
    @admin_only()
    async def remotestats(self, ctx, name: str):
        r = await self._remote(name)
        s = await remote_get(r["url"], r["api_key"], "/stats")
        await ctx.card(f"{T.e('chart')} {name}", "", "info", [(k, f"`{v}`", True) for k, v in list(s.items())[:12]])

    @cmd("remotepower", "Admin: start/stop/restart a server on a linked bot → -remotepower <bot> <id> <action>", ["linkpower"])
    @admin_only()
    async def remotepower(self, ctx, name: str, vps_id: int, action: str):
        if action not in ("start", "stop", "restart"):
            raise UserError("Action: start, stop or restart.")
        r = await self._remote(name)
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=60)) as s:
            async with s.post(f"{r['url']}/api/v1/vps/{vps_id}/power", json={"action": action}, headers={"Authorization": f"Bearer {r['api_key']}"}) as resp:
                if resp.status != 200:
                    raise UserError(f"The other bot answered HTTP {resp.status}.")
        await ctx.ok(f"`{action}` sent to **{name}** server `#{vps_id}`.", "Done")

    @cmd("apiusage", "Admin: which keys were used lately.", ["keyusage"])
    @admin_only()
    async def apiusage(self, ctx, count: Optional[int] = 10):
        rows = await self.db.all("SELECT * FROM api_keys WHERE uses>0 ORDER BY last_used DESC LIMIT ?", max(1, min(count or 10, 25)))
        await ctx.card(f"{T.e('chart')} API usage", "\n".join(f"**{r['name']}** • `{r['uses']}` calls • <t:{r['last_used']}:R>" for r in rows) or "*Not used yet.*", "info")


async def setup(bot):
    await bot.add_cog(ApiKeys(bot))
