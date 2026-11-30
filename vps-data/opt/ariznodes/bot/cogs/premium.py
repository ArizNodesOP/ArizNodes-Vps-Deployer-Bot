"""Premium: admin-granted perks (more snapshots, auto-renew, priority tools). Only admins grant or revoke it."""
from __future__ import annotations

import time
from typing import Optional

import discord

from .. import ui as T
from ..base import AzCog, admin_only, cmd
from ..config import cfg
from ..core import UserError
from ..pages import Pages, chunk_lines
from ..views import code_block  # noqa: F401  (kept for parity with other cogs)

PERKS = [
    ("Snapshots", "15 per server instead of 5"),
    ("Auto-renew", "`autorenew <vps> on` renews your server by itself before it expires"),
    ("Premium tools", "`pbackup` (named snapshots) and `pstats` (all your servers at a glance)"),
    ("Premium AI", "The AI assistant treats you as a premium member")]


class Premium(AzCog):
    category, icon, order = "Premium", "💎", 2

    async def _row(self, uid: int):
        return await self.db.one("SELECT * FROM premium WHERE user_id=?", uid)

    @cmd("premium", "Show your premium status and perks.", ["mypremium", "premiumstatus"])
    async def premium(self, ctx):
        r = await self._row(ctx.author.id)
        active = await self.svc.is_premium(ctx.author.id)
        until = "forever" if not r or r["expires_at"] == 0 else f"<t:{r['expires_at']}:R>"
        head = f"{T.e('gem')} **PREMIUM ACTIVE** • {until}" if active else f"{T.e('lock')} **Free tier** — ask an admin for premium."
        await ctx.card(f"{T.e('crown')} Premium", head, "ok" if active else "info", [(k, v, False) for k, v in PERKS])

    @cmd("premiumperks", "What premium gives you.", ["perks"])
    async def premiumperks(self, ctx):
        await ctx.card(f"{T.e('gem')} Premium perks", T.bi("Granted by admins only."), "info", [(k, v, False) for k, v in PERKS])

    @cmd("premiumgive", "Admin: give premium → -premiumgive @user [days] (0 = forever)", ["givepremium", "addpremium"])
    @admin_only()
    async def premiumgive(self, ctx, user: discord.User, days: int = 30):
        if not 0 <= days <= 3650:
            raise UserError("Days must be 0–3650.")
        exp = 0 if days == 0 else int(time.time()) + days * 86400
        await self.db.execute("INSERT OR REPLACE INTO premium(user_id,tier,expires_at,granted_by,ts) VALUES(?,?,?,?,?)", user.id, "premium", exp, ctx.author.id, int(time.time()))
        await self.db.audit(ctx.author.id, "premium_give", f"{user.id} days={days}")
        await ctx.ok(f"<@{user.id}> is now **Premium** " + ("forever." if not days else f"for **{days}** days (<t:{exp}:R>)."), "Premium granted")

    @cmd("premiumrevoke", "Admin: remove premium → -premiumrevoke @user", ["revokepremium", "delpremium"])
    @admin_only()
    async def premiumrevoke(self, ctx, user: discord.User):
        await self.db.execute("DELETE FROM premium WHERE user_id=?", user.id)
        await self.db.audit(ctx.author.id, "premium_revoke", str(user.id))
        await ctx.ok(f"Premium removed from <@{user.id}>.", "Premium revoked")

    @cmd("premiumextend", "Admin: add days to someone's premium → -premiumextend @user <days>", ["extendpremium"])
    @admin_only()
    async def premiumextend(self, ctx, user: discord.User, days: int):
        r = await self._row(user.id)
        base = max(int(time.time()), r["expires_at"]) if r and r["expires_at"] else int(time.time())
        exp = base + days * 86400
        await self.db.execute("INSERT OR REPLACE INTO premium(user_id,tier,expires_at,granted_by,ts) VALUES(?,?,?,?,?)", user.id, "premium", exp, ctx.author.id, int(time.time()))
        await ctx.ok(f"<@{user.id}> premium now ends <t:{exp}:F>.", "Extended")

    @cmd("premiumlist", "Admin: list premium members.", ["premiumusers"])
    @admin_only()
    async def premiumlist(self, ctx):
        rows = await self.db.all("SELECT * FROM premium ORDER BY ts DESC")
        lines = [f"{T.e('gem')} <@{r['user_id']}> • " + ("forever" if not r["expires_at"] else f"<t:{r['expires_at']}:R>") for r in rows] or ["*No premium members yet.*"]
        await Pages(ctx.author.id, f"{T.e('crown')} Premium members ({len(rows)})", chunk_lines(lines)).send(ctx)

    @cmd("premiumcheck", "Admin: check someone's premium → -premiumcheck @user", ["checkpremium"])
    @admin_only()
    async def premiumcheck(self, ctx, user: discord.User):
        r = await self._row(user.id)
        ok = await self.svc.is_premium(user.id)
        await ctx.card(f"{T.e('gem')} Premium • {user.name}", f"Status: **{'active' if ok else 'none'}**" + (f"\nEnds: {'never' if not r['expires_at'] else '<t:%d:F>' % r['expires_at']}" if r else ""), "info")

    @cmd("autorenew", "Premium: renew a server automatically before it expires → -autorenew <vps> on|off", ["pautorenew"])
    async def autorenew(self, ctx, vps: str, mode: str = "on"):
        if not await self.svc.is_premium(ctx.author.id):
            raise UserError("Auto-renew is a Premium perk. Ask an admin for premium.")
        v = await self.owner_vps(ctx, vps)
        on = mode.lower() in ("on", "yes", "1", "true")
        await self.db.set(f"autorenew:{v['id']}", "1" if on else "0")
        await ctx.ok(f"Auto-renew for **{v['container']}** is **{'ON' if on else 'OFF'}**.", "Auto-renew")

    @cmd("pbackup", "Premium: take a named snapshot with the higher premium limit → -pbackup [vps] [name]", ["pbak"])
    async def pbackup(self, ctx, vps: Optional[str] = None, name: Optional[str] = None):
        if not await self.svc.is_premium(ctx.author.id):
            raise UserError("This is a Premium command.")
        v = await self.owner_vps(ctx, vps)
        async with ctx.working("Creating snapshot", v["container"]) as w:
            n = await self.svc.snapshot_create(v, name)
            await w.done(T.ok_embed(f"Snapshot `{n}` of **{v['container']}** created.", "Premium backup"))

    @cmd("pstats", "Premium: CPU/RAM/disk/network of all your servers at once.", ["premiumstats"])
    async def pstats(self, ctx):
        if not await self.svc.is_premium(ctx.author.id):
            raise UserError("This is a Premium command.")
        rows = await self.db.all("SELECT * FROM vps WHERE owner_id=?", ctx.author.id)
        if not rows:
            raise UserError("You have no servers yet.")
        lines = []
        for v in rows[:10]:
            st = await self.svc.stats(v)
            lines.append(f"{T.status_dot(st.get('status', ''))} **{v['container']}** CPU {T.bar(st.get('cpu', 0), 6)} `{st.get('cpu', 0):.0f}%` RAM {T.bar(st.get('ram', 0), 6)} `{st.get('ram', 0):.0f}%`")
        await ctx.card(f"{T.e('chart')} Premium stats", "\n".join(lines), "info")

    @cmd("premiumprice", "Admin: set the text shown to people who ask how to get premium.", ["setpremiuminfo"])
    @admin_only()
    async def premiumprice(self, ctx, *, text: str):
        await self.db.set("premium_info", text[:500])
        await ctx.ok("Saved. It shows in `-howtopremium`.", "Saved")

    @cmd("howtopremium", "How can I get premium?", ["getpremium", "buypremium"])
    async def howtopremium(self, ctx):
        info = await self.db.get("premium_info", "")
        await ctx.card(f"{T.e('gem')} Get Premium", info or f"Premium is granted by admins. Ask one of them in the server. See `{cfg.PREFIX}premiumperks`.", "info")


async def setup(bot):
    await bot.add_cog(Premium(bot))
