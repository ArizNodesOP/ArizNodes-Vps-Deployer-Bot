"""Admin Tools: fleet overview, power overrides, bans & limits, broadcast, maintenance, host tools."""
from __future__ import annotations

import asyncio
import io
import json
import os
import re
import sqlite3
import time
from typing import Optional

import discord

from .. import lxd
from .. import ui as T
from ..base import AzCog, admin_only, cmd, owner_only
from ..config import BASE, cfg
from ..core import UserError
from ..pages import Pages, ask, chunk_lines
from ..views import code_block

NAME_RE = re.compile(r"-vps-\d+$")


def vps_line(r: dict, nodes: dict | None = None) -> str:
    node = (nodes or {}).get(r["node_id"], f"Node {r['node_id']}")
    flag = " 🚫" if r["suspended"] else ""
    return (f"{T.status_dot(r['status'])} **#{r['id']}** `{r['container']}`{flag} • <@{r['owner_id']}> • {node}\n"
            f"┗ `{r['os_key']}` • `{r['ram_gb']}GB/{r['cpu']}c/{r['disk_gb']}GB` • {T.lifetime_line(r['expires_at'], bool(r['suspended']))}")


class Admin(AzCog):
    category, icon, order = "Admin", "👑", -10

    async def _nodes(self) -> dict:
        return {n["id"]: n["name"] for n in await self.svc.nodes_usage()}

    async def _list(self, ctx, title: str, rows: list[dict]):
        nodes = await self._nodes()
        await Pages(ctx.author.id, f"{T.e('server')} {title} ({len(rows)})", chunk_lines([vps_line(r, nodes) for r in rows] or ["*Nothing here.*"])).send(ctx)

    # ------------------------------------------------------------------ overview
    @cmd("dashboard", "Admin: fleet overview with host load and the website link.", ["adminpanel", "overview"], hybrid=True)
    @admin_only()
    async def dashboard(self, ctx):
        await ctx.defer()
        h = await asyncio.to_thread(self.svc.host_stats)
        total = (await self.db.one("SELECT COUNT(*) c FROM vps"))["c"]
        run = (await self.db.one("SELECT COUNT(*) c FROM vps WHERE status='running'"))["c"]
        users = (await self.db.one("SELECT COUNT(DISTINCT owner_id) c FROM vps"))["c"]
        await ctx.card(f"{T.e('crown')} ArizNodes Dashboard", T.bi("Everything at a glance"), "info", [
            ("Servers", f"`{total}` total • `{run}` running • `{users}` owners", False),
            ("Host CPU", f"{T.bar(h['cpu'])} `{h['cpu']:.0f}%` • `{h['cores']}` cores", False),
            ("Host RAM", f"{T.bar(h['ram'])} `{h['ram']:.0f}%` • {T.fmt_bytes(h['ram_used'])} / {T.fmt_bytes(h['ram_total'])}", False),
            ("Host disk", f"{T.bar(h['disk'])} `{h['disk']:.0f}%` • {T.fmt_bytes(h['disk_used'])} / {T.fmt_bytes(h['disk_total'])}", False),
            ("Website", cfg.DASH_URL, False)])

    @cmd("hoststats", "Admin: CPU, RAM, disk and load of the host machine.", ["host", "sysinfo"])
    @admin_only()
    async def hoststats(self, ctx):
        h = await asyncio.to_thread(self.svc.host_stats)
        await ctx.card(f"{T.e('chart')} Host", "", "info", [
            ("CPU", f"{T.bar(h['cpu'])} `{h['cpu']:.0f}%`", False), ("RAM", f"{T.bar(h['ram'])} `{h['ram']:.0f}%`", False),
            ("Disk", f"{T.bar(h['disk'])} `{h['disk']:.0f}%`", False),
            ("Load", "`" + " ".join(f"{x:.2f}" for x in h["load"]) + "`", True), ("Up", f"`{T.fmt_dur(time.time() - h['boot'])}`", True)])

    @cmd("webdash", "Admin: show the website address.", ["website", "weburl"])
    @admin_only()
    async def webdash(self, ctx):
        await ctx.ok(f"Website: **{cfg.DASH_URL}**\nLocal: `http://localhost:{cfg.WEB_PORT}`", "Dashboard")

    @cmd("allvps", "Admin: every VPS on every node.", ["fleet", "listall"])
    @admin_only()
    async def allvps(self, ctx):
        await self._list(ctx, "All servers", await self.db.all("SELECT * FROM vps ORDER BY id"))

    @cmd("uservps", "Admin: servers owned by a user → -uservps @user", ["vpsof"])
    @admin_only()
    async def uservps(self, ctx, user: discord.User):
        await self._list(ctx, f"Servers of {user.name}", await self.svc.user_vps(user.id, include_shared=False))

    @cmd("vpscount", "Admin: counts by status.", ["fleetcount"])
    @admin_only()
    async def vpscount(self, ctx):
        rows = await self.db.all("SELECT status, COUNT(*) c FROM vps GROUP BY status")
        await ctx.card(f"{T.e('chart')} Servers", "\n".join(f"{T.status_dot(r['status'])} **{r['status']}** — `{r['c']}`" for r in rows) or "*None.*", "info")

    @cmd("usercount", "Admin: how many people own servers.", ["owners"])
    @admin_only()
    async def usercount(self, ctx):
        n = (await self.db.one("SELECT COUNT(DISTINCT owner_id) c FROM vps"))["c"]
        await ctx.ok(f"**{n}** people own at least one server.", "Owners")

    @cmd("topusers", "Admin: who owns the most servers.", ["leaders"])
    @admin_only()
    async def topusers(self, ctx):
        rows = await self.db.all("SELECT owner_id, COUNT(*) c, SUM(ram_gb) r FROM vps GROUP BY owner_id ORDER BY c DESC LIMIT 10")
        await ctx.card(f"{T.e('crown')} Top owners", "\n".join(f"**{i}.** <@{r['owner_id']}> — `{r['c']}` servers • `{r['r']} GB` RAM" for i, r in enumerate(rows, 1)) or "*None.*", "info")

    @cmd("userinfo", "Admin: everything about one user → -userinfo @user", ["userstats"])
    @admin_only()
    async def userinfo(self, ctx, user: discord.User):
        mine = await self.svc.user_vps(user.id, include_shared=False)
        banned = await self.svc.is_banned(user.id)
        await ctx.card(f"{T.e('user')} {user.name}", f"<@{user.id}> • `{user.id}`", "info", [
            ("Servers", f"`{len(mine)}` / `{await self.svc.limit_for(user.id)}`", True), ("Admin", "yes" if await self.svc.is_admin(user.id) else "no", True),
            ("Banned", "yes" if banned else "no", True), ("RAM total", f"`{sum(r['ram_gb'] for r in mine)} GB`", True),
            ("No-prefix", "yes" if user.id in self.bot.noprefix_ids else "no", True)])

    @cmd("expiring", "Admin: servers expiring soon → -expiring [days]", ["soon"])
    @admin_only()
    async def expiring(self, ctx, days: int = 3):
        now = int(time.time())
        await self._list(ctx, f"Expiring within {days}d", await self.db.all("SELECT * FROM vps WHERE expires_at>? AND expires_at<? ORDER BY expires_at", now, now + days * 86400))

    @cmd("expired", "Admin: servers that already expired.", ["overdue"])
    @admin_only()
    async def expired(self, ctx):
        await self._list(ctx, "Expired", await self.db.all("SELECT * FROM vps WHERE expires_at>0 AND expires_at<? ORDER BY expires_at", int(time.time())))

    # ------------------------------------------------------------------ power overrides
    @cmd("suspend", "Admin: stop a VPS and block it from starting → -suspend <vps>", ["freezevps"])
    @admin_only()
    async def suspend(self, ctx, vps: str):
        v = await self.admin_vps(vps)
        try:
            await self.svc.power(v, "kill")
        except UserError:
            pass
        await self.db.execute("UPDATE vps SET suspended=1, status='stopped' WHERE id=?", v["id"])
        await self.db.audit(ctx.author.id, "suspend", f"#{v['id']}")
        await ctx.ok(f"**{v['container']}** is suspended.", "Suspended")

    @cmd("unsuspend", "Admin: lift a suspension and start the VPS.", ["unfreezevps"])
    @admin_only()
    async def unsuspend(self, ctx, vps: str):
        v = await self.admin_vps(vps)
        await self.db.execute("UPDATE vps SET suspended=0 WHERE id=?", v["id"])
        v["suspended"] = 0
        try:
            await self.svc.power(v, "start")
        except UserError:
            pass
        await self.db.audit(ctx.author.id, "unsuspend", f"#{v['id']}")
        await ctx.ok(f"**{v['container']}** is active again.", "Unsuspended")

    @cmd("forcestop", "Admin: force-stop any VPS.", ["fstop"])
    @admin_only()
    async def forcestop(self, ctx, vps: str):
        v = await self.admin_vps(vps)
        await self.svc.power(v, "kill")
        await ctx.ok(f"**{v['container']}** stopped.", "Stopped")

    @cmd("forcestart", "Admin: start any VPS.", ["fstart"])
    @admin_only()
    async def forcestart(self, ctx, vps: str):
        v = await self.admin_vps(vps)
        await self.svc.power(v, "start")
        await ctx.ok(f"**{v['container']}** started.", "Started")

    @cmd("forcerestart", "Admin: restart any VPS.", ["frestart"])
    @admin_only()
    async def forcerestart(self, ctx, vps: str):
        v = await self.admin_vps(vps)
        await self.svc.power(v, "restart")
        await ctx.ok(f"**{v['container']}** restarted.", "Restarted")

    @cmd("forcedelete", "Admin: delete any VPS (asks to confirm).", ["fdelete", "nuke_vps"])
    @admin_only()
    async def forcedelete(self, ctx, vps: str):
        v = await self.admin_vps(vps)
        if not await ask(ctx, f"Permanently delete **{v['container']}** (#{v['id']}) owned by <@{v['owner_id']}>? This cannot be undone.", "Delete forever"):
            return
        async with ctx.working("Deleting VPS", v["container"]) as w:
            await self.svc.delete(v, ctx.author.id)
            await w.done(T.ok_embed(f"**{v['container']}** was deleted.", "Deleted"))

    @cmd("purgeexpired", "Admin: delete every VPS whose grace period is over.", ["cleanexpired"])
    @admin_only()
    async def purgeexpired(self, ctx):
        cutoff = int(time.time()) - cfg.GRACE_DAYS * 86400
        rows = await self.db.all("SELECT * FROM vps WHERE expires_at>0 AND expires_at<?", cutoff)
        if not rows:
            return await ctx.ok("Nothing is past its grace period.", "All clean")
        if not await ask(ctx, f"Delete **{len(rows)}** expired servers?", "Delete them"):
            return
        for v in rows:
            try:
                await self.svc.delete(v, ctx.author.id)
            except Exception:
                pass
        await ctx.ok(f"Deleted **{len(rows)}** expired servers.", "Purged")

    @cmd("setexpiry", "Admin: set days left → -setexpiry <vps> <days> (0 = never)", ["expiryset"])
    @admin_only()
    async def setexpiry(self, ctx, vps: str, days: int):
        v = await self.admin_vps(vps)
        if not 0 <= days <= 3650:
            raise UserError("Days must be 0–3650.")
        await self.svc.set_expiry(v, int(time.time()) + days * 86400 if days else 0)
        await ctx.ok(f"**{v['container']}** now has **{days or '∞'}** days.", "Lifetime set")

    @cmd("addtime", "Admin: add days to a VPS → -addtime <vps> <days>", ["extendvps", "giveddays"])
    @admin_only()
    async def addtime(self, ctx, vps: str, days: int):
        v = await self.admin_vps(vps)
        if not 1 <= days <= 3650:
            raise UserError("Days must be 1–3650.")
        base = max(int(time.time()), v["expires_at"] or 0)
        await self.svc.set_expiry(v, base + days * 86400)
        await ctx.ok(f"Added **{days}** days to **{v['container']}**.", "Time added")

    @cmd("transfer", "Admin: give a VPS to someone else → -transfer <vps> @user", ["givevps", "setowner"])
    @admin_only()
    async def transfer(self, ctx, vps: str, user: discord.User):
        v = await self.admin_vps(vps)
        if user.bot:
            raise UserError("Bots can't own a VPS.")
        if len(await self.svc.user_vps(user.id, include_shared=False)) >= await self.svc.limit_for(user.id):
            raise UserError("That user has reached their VPS limit.")
        await self.db.execute("UPDATE vps SET owner_id=?, owner_name=? WHERE id=?", user.id, user.name, v["id"])
        await self.db.execute("DELETE FROM shared WHERE vps_id=?", v["id"])
        await self.db.audit(ctx.author.id, "transfer", f"#{v['id']} -> {user.id}")
        await ctx.ok(f"**{v['container']}** now belongs to <@{user.id}>.", "Transferred")

    @cmd("vpsnote", "Admin: set a note on any VPS → -vpsnote <vps> <text>", ["adminnote"])
    @admin_only()
    async def vpsnote(self, ctx, vps: str, *, text: str):
        v = await self.admin_vps(vps)
        await self.db.execute("UPDATE vps SET note=? WHERE id=?", text[:200], v["id"])
        await ctx.ok("Note saved.", "Saved")

    @cmd("execvps", "Admin: run a command inside any VPS → -execvps <vps> <command>", ["adminexec"])
    @admin_only()
    async def execvps(self, ctx, vps: str, *, command: str):
        v = await self.admin_vps(vps)
        rc, out = await self.svc.run_cmd(v, command, timeout=90)
        await ctx.send(f"**{T.e('term')} `{v['container']}` • exit `{rc}`**\n{code_block(out)}")

    @cmd("showpass", "Admin: DM yourself the root password of a VPS.", ["adminpass"])
    @admin_only()
    async def showpass(self, ctx, vps: str):
        v = await self.admin_vps(vps)
        await ctx.private(embed=T.embed(f"{T.e('key')} {v['container']}", f"Root password: ||`{v['root_pw']}`||", "info"))

    # ------------------------------------------------------------------ people
    @cmd("addadmin", "Owner: give someone ArizNodes admin rights.", ["promote"])
    @owner_only()
    async def addadmin(self, ctx, user: discord.User):
        await self.db.execute("INSERT OR IGNORE INTO admins(user_id) VALUES(?)", user.id)
        await self.db.audit(ctx.author.id, "addadmin", str(user.id))
        await ctx.ok(f"<@{user.id}> is now an admin.", "Admin added")

    @cmd("removeadmin", "Owner: take admin rights away.", ["demote"])
    @owner_only()
    async def removeadmin(self, ctx, user: discord.User):
        await self.db.execute("DELETE FROM admins WHERE user_id=?", user.id)
        await self.db.audit(ctx.author.id, "removeadmin", str(user.id))
        await ctx.ok(f"<@{user.id}> is no longer an admin.", "Admin removed")

    @cmd("admins", "List the bot owners and admins.", ["staff"])
    async def admins(self, ctx):
        extra = [r["user_id"] for r in await self.db.all("SELECT user_id FROM admins")]
        owners = "\n".join(f"{T.e('crown')} <@{i}>" for i in sorted(cfg.OWNER_IDS)) or "*none set*"
        await ctx.card(f"{T.e('shield')} ArizNodes staff", f"**Owners**\n{owners}\n\n**Admins**\n" + ("\n".join(f"<@{i}>" for i in extra) or "*none*"), "info")

    @cmd("ban", "Admin: block a user from the bot and website → -ban @user [reason]", ["botban"])
    @admin_only()
    async def ban(self, ctx, user: discord.User, *, reason: str = "No reason"):
        if await self.svc.is_admin(user.id):
            raise UserError("You can't ban an admin.")
        await self.db.execute("INSERT OR REPLACE INTO bans(user_id,reason,ts) VALUES(?,?,?)", user.id, reason[:200], int(time.time()))
        await self.db.execute("DELETE FROM web_sessions WHERE user_id=?", user.id)
        await self.db.audit(ctx.author.id, "ban", f"{user.id} {reason[:80]}")
        await ctx.ok(f"<@{user.id}> is banned. Reason: {reason[:200]}", "Banned")

    @cmd("unban", "Admin: lift a bot ban.", ["botunban"])
    @admin_only()
    async def unban(self, ctx, user: discord.User):
        await self.db.execute("DELETE FROM bans WHERE user_id=?", user.id)
        await ctx.ok(f"<@{user.id}> can use the bot again.", "Unbanned")

    @cmd("banlist", "Admin: who is banned from the bot.", ["bans"])
    @admin_only()
    async def banlist(self, ctx):
        rows = await self.db.all("SELECT * FROM bans ORDER BY ts DESC")
        await ctx.card(f"{T.e('shield')} Bans ({len(rows)})", "\n".join(f"<@{r['user_id']}> — {r['reason']} • <t:{r['ts']}:R>" for r in rows) or "*Nobody is banned.*", "info")

    @cmd("setlimit", "Admin: change how many servers a user may own → -setlimit @user <n>", ["userlimit_set"])
    @admin_only()
    async def setlimit(self, ctx, user: discord.User, amount: int):
        if not 0 <= amount <= 100:
            raise UserError("Limit must be 0–100.")
        await self.db.execute("INSERT OR REPLACE INTO limits(user_id,max_vps) VALUES(?,?)", user.id, amount)
        await ctx.ok(f"<@{user.id}> may own **{amount}** servers.", "Limit set")

    @cmd("userlimit", "Show the server limit of a user.", ["getlimit"])
    async def userlimit(self, ctx, user: Optional[discord.User] = None):
        user = user or ctx.author
        await ctx.ok(f"<@{user.id}> may own **{await self.svc.limit_for(user.id)}** servers.", "Limit")

    @cmd("dmuser", "Admin: send a private message as the bot → -dmuser @user <text>", ["pm"])
    @admin_only()
    async def dmuser(self, ctx, user: discord.User, *, text: str):
        try:
            await user.send(embed=T.embed(f"{T.e('mail')} Message from ArizNodes staff", T.bi(text[:1800]), "info"))
        except (discord.Forbidden, discord.HTTPException):
            raise UserError("That user has DMs closed.")
        await ctx.ok("Message delivered.", "Sent")

    @cmd("broadcast", "Admin: DM every server owner → -broadcast <text>", ["bc"])
    @admin_only()
    async def broadcast(self, ctx, *, text: str):
        owners = [r["owner_id"] for r in await self.db.all("SELECT DISTINCT owner_id FROM vps")]
        if not await ask(ctx, f"Send this to **{len(owners)}** owners?\n\n{text[:500]}", "Send broadcast"):
            return
        sent = failed = 0
        async with ctx.working("Broadcasting", f"{len(owners)} owners") as w:
            for uid in owners:
                try:
                    u = self.bot.get_user(uid) or await self.bot.fetch_user(uid)
                    await u.send(embed=T.embed(f"{T.e('bell')} ArizNodes announcement", T.bi(text[:1800]), "info"))
                    sent += 1
                except (discord.Forbidden, discord.HTTPException):
                    failed += 1
                await asyncio.sleep(0.6)
            await w.done(T.ok_embed(f"Delivered to **{sent}**, failed for **{failed}** (DMs closed).", "Broadcast finished"))

    @cmd("announce", "Admin: post a big announcement here → -announce <text>", ["post"])
    @admin_only()
    async def announce(self, ctx, *, text: str):
        await ctx.send(embed=T.embed(f"{T.e('bell')} Announcement", T.bi(text[:3500]), "info"))
        try:
            await ctx.message.delete()
        except (discord.HTTPException, AttributeError):
            pass

    @cmd("maintenance", "Admin: maintenance mode on|off (members are blocked, admins aren't).", ["maint"])
    @admin_only()
    async def maintenance(self, ctx, mode: str = ""):
        cur = await self.db.get("maintenance", "0")
        new = {"on": "1", "off": "0"}.get(mode.lower(), "0" if cur == "1" else "1")
        await self.db.set("maintenance", new)
        await ctx.ok("Maintenance mode is **ON**." if new == "1" else "Maintenance mode is **OFF**.", "Maintenance")

    # ------------------------------------------------------------------ audit / data
    @cmd("auditlog", "Admin: recent admin actions → -auditlog [count]", ["audit"])
    @admin_only()
    async def auditlog(self, ctx, count: int = 15):
        rows = await self.db.all("SELECT * FROM audit ORDER BY id DESC LIMIT ?", max(1, min(count, 60)))
        await Pages(ctx.author.id, f"{T.e('eye')} Audit log", chunk_lines([f"<t:{r['ts']}:R> <@{r['actor']}> **{r['action']}** {r['detail']}" for r in rows] or ["*Empty.*"])).send(ctx)

    @cmd("clearaudit", "Owner: wipe the audit log.", ["wipeaudit"])
    @owner_only()
    async def clearaudit(self, ctx):
        if await ask(ctx, "Erase the whole audit log?", "Erase"):
            await self.db.execute("DELETE FROM audit")
            await ctx.ok("Audit log cleared.", "Done")

    @cmd("dbstats", "Admin: table sizes of the database.", ["database"])
    @admin_only()
    async def dbstats(self, ctx):
        names = ["vps", "nodes", "ports", "tunnels", "admins", "bans", "limits", "noprefix", "warns", "audit", "web_sessions"]
        lines = [f"`{n}` — {(await self.db.one(f'SELECT COUNT(*) c FROM {n}'))['c']}" for n in names]
        size = os.path.getsize(self.db.path) if os.path.exists(self.db.path) else 0
        await ctx.card(f"{T.e('folder')} Database", "\n".join(lines) + f"\n\n**File:** `{T.fmt_bytes(size)}`", "info")

    @cmd("backupdb", "Owner: DM yourself a copy of the database (it contains root passwords).", ["dbbackup"])
    @owner_only()
    async def backupdb(self, ctx):
        dest = BASE / "data" / f"backup-{int(time.time())}.db"

        def snap() -> None:
            out = sqlite3.connect(str(dest))
            with out:
                self.db._conn.backup(out)
            out.close()
        await asyncio.to_thread(snap)
        try:
            await ctx.author.send("🗄️ ArizNodes database backup — keep it private.", file=discord.File(str(dest)))
            await ctx.ok("Backup sent to your DMs.", "Backup done")
        except (discord.Forbidden, discord.HTTPException):
            raise UserError(f"I couldn't DM you the file. It is saved on the host at `{dest}`.")
        finally:
            try:  # keep only the 5 newest local copies
                for old in sorted((BASE / "data").glob("backup-*.db"))[:-5]:
                    old.unlink()
            except OSError:
                pass

    @cmd("exportvps", "Admin: export the server list as JSON (no passwords).", ["exportjson"])
    @admin_only()
    async def exportvps(self, ctx):
        rows = await self.db.all("SELECT id,container,owner_id,node_id,os_key,ram_gb,cpu,disk_gb,created_at,expires_at,status,suspended FROM vps ORDER BY id")
        await ctx.send(file=discord.File(io.BytesIO(json.dumps(rows, indent=2).encode()), filename="ariznodes-servers.json"))

    # ------------------------------------------------------------------ host / lxd
    @cmd("hostexec", "Owner: run a shell command on the HOST machine.", ["hsh"])
    @owner_only()
    async def hostexec(self, ctx, *, command: str):
        rc, out = await lxd.host_sh(command, 60)
        await ctx.send(f"**{T.e('term')} host • exit `{rc}`**\n{code_block(out)}")

    @cmd("hostcontainers", "Admin: raw `lxc list` from the host.", ["lxclist"])
    @admin_only()
    async def hostcontainers(self, ctx):
        rc, out, err = await lxd.run("list", "-c", "ns4m", check=False)
        await ctx.send(code_block(out or err))

    @cmd("hostimages", "Admin: images cached on the host.", ["lxcimages"])
    @admin_only()
    async def hostimages(self, ctx):
        rc, out, err = await lxd.run("image", "list", "-c", "lfpsd", check=False)
        await ctx.send(code_block(out or err))

    @cmd("lxcversion", "Admin: LXD client/server version.", ["lxdversion"])
    @admin_only()
    async def lxcversion(self, ctx):
        await ctx.ok(await lxd.version(), "LXD")

    @cmd("doctor", "Admin: health check of LXD, storage, network.", ["healthcheck", "selfcheck"])
    @admin_only()
    async def doctor(self, ctx):
        await ctx.defer()
        res = await self.svc.doctor()
        await ctx.card(f"{T.e('wrench')} Doctor", "\n".join(f"{T.e('on') if ok else T.e('off')} {line}" for ok, line in res), "ok" if all(o for o, _ in res) else "warn")

    async def _orphans(self) -> list[tuple[dict, str]]:
        known = {r["container"] for r in await self.db.all("SELECT container FROM vps")}
        out = []
        for n in await self.svc.nodes_usage():
            target = [f"{n['remote']}:"] if n["remote"] else []
            rc, text, _ = await lxd.run("list", *target, "--format", "csv", "-c", "n", check=False)
            if rc != 0:
                continue
            for name in text.split():
                if NAME_RE.search(name) and name not in known:
                    out.append((n, name))
        return out

    @cmd("orphaned", "Admin: containers that exist on the host but not in the database.", ["leftovers"])
    @admin_only()
    async def orphaned(self, ctx):
        found = await self._orphans()
        await ctx.card(f"{T.e('search')} Orphaned containers", "\n".join(f"`{n['name']}` → `{name}`" for n, name in found) or "*None — everything matches.*", "info")

    @cmd("cleanup", "Admin: delete orphaned `*-vps-N` containers left by failed deploys.", ["gc"])
    @admin_only()
    async def cleanup(self, ctx):
        found = await self._orphans()
        if not found:
            return await ctx.ok("No leftovers found.", "All clean")
        if not await ask(ctx, "Delete these containers?\n" + "\n".join(f"`{name}`" for _, name in found[:20]), "Delete"):
            return
        for n, name in found:
            await lxd.delete(n["remote"], name)
        await ctx.ok(f"Removed **{len(found)}** containers.", "Cleaned")

    @cmd("stopalltunnels", "Admin: close every Pinggy tunnel.", ["killtunnels"])
    @admin_only()
    async def stopalltunnels(self, ctx):
        await ctx.ok(f"Closed **{self.svc.stop_all_tunnels()}** tunnels.", "Tunnels closed")

    # ------------------------------------------------------------------ bot control
    @cmd("setstatus", "Owner: set a custom status text (empty = automatic).", ["botstatus"])
    @owner_only()
    async def setstatus(self, ctx, *, text: str = ""):
        await self.db.set("status_text", text[:100])
        if text:
            await self.bot.change_presence(activity=discord.Activity(type=discord.ActivityType.watching, name=text[:100]))
        await ctx.ok(f"Status: **{text or 'automatic'}**", "Status set")

    @cmd("sync", "Owner: re-sync the slash commands with Discord.", ["syncslash"])
    @owner_only()
    async def sync(self, ctx):
        synced = await self.bot.tree.sync()
        await ctx.ok(f"Synced **{len(synced)}** slash commands.", "Synced")

    @cmd("reloadcfg", "Owner: reload all command modules and emojis without a restart.", ["reload"])
    @owner_only()
    async def reloadcfg(self, ctx):
        done, bad = 0, []
        for ext in list(self.bot.extensions):
            try:
                await self.bot.reload_extension(ext)
                done += 1
            except Exception as exc:
                bad.append(f"{ext}: {str(exc)[:80]}")
        T.EM.load(await self.db.all("SELECT key,value FROM emojis"))
        await ctx.send(embed=T.embed(f"{T.e('check')} Reloaded", f"**{done}** modules reloaded." + ("\n" + "\n".join(bad) if bad else ""), "warn" if bad else "ok"))

    @cmd("logs", "Owner: last lines of the bot log.", ["botlog"])
    @owner_only()
    async def logs(self, ctx, lines: int = 20):
        p = BASE / "logs" / "bot.log"
        text = "\n".join(p.read_text(errors="ignore").splitlines()[-max(1, min(lines, 40)):]) if p.exists() else "No log file yet."
        await ctx.send(code_block(text, 1900))

    @cmd("restartbot", "Owner: restart the bot process (systemd brings it back).", ["reboot_bot"])
    @owner_only()
    async def restartbot(self, ctx):
        await ctx.ok("Restarting… I'll be back in a few seconds.", "Restarting")
        self.bot.exit_code = 1
        await self.bot.close()

    @cmd("shutdown", "Owner: stop the bot completely.", ["poweroff_bot"])
    @owner_only()
    async def shutdown(self, ctx):
        if await ask(ctx, "Shut the bot down? It will stay offline until you start it on the host (`ariznodes start`).", "Shut down"):
            await ctx.ok("Goodbye.", "Shutting down")
            self.bot.exit_code = 0
            await self.bot.close()


async def setup(bot):
    await bot.add_cog(Admin(bot))
