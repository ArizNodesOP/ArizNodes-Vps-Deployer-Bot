"""No-Prefix: type `deploy` instead of `-deploy`. Free to claim (admins can switch that to admin-grant only)."""
from __future__ import annotations

import time

import discord

from .. import ui as T
from ..base import AzCog, admin_only, cmd
from ..core import UserError


class NoPrefix(AzCog):
    category, icon, order = "No-Prefix", "🔓", 8

    async def _grant(self, uid: int) -> None:
        await self.db.execute("INSERT OR REPLACE INTO noprefix(user_id,ts) VALUES(?,?)", uid, int(time.time()))
        self.bot.noprefix_ids.add(uid)

    async def _revoke(self, uid: int) -> None:
        await self.db.execute("DELETE FROM noprefix WHERE user_id=?", uid)
        self.bot.noprefix_ids.discard(uid)

    @cmd("claim_noprefix", "Claim no-prefix for free: type `deploy`, `manage`, `help`… without the prefix.", ["claimnoprefix", "noprefix_claim", "freenoprefix"])
    async def claim_noprefix(self, ctx):
        if await self.db.get("noprefix_free", "1") != "1" and not await self.svc.is_admin(ctx.author.id):
            raise UserError("No-prefix is handed out by admins right now. Ask one to run `-noprefix_give @you`.")
        if ctx.author.id in self.bot.noprefix_ids:
            return await ctx.warn("You already have no-prefix. Just type a command name, e.g. `manage`.", "Already active")
        await self._grant(ctx.author.id)
        await ctx.send(embed=T.embed(f"{T.e('party')} No-prefix unlocked!", T.bi("Type a command name without the prefix."), "ok", [
            ("Try it", "`manage` • `myvps` • `help` • `ports` • `tunnel`", False),
            ("Turn it off", f"`{ctx.clean_prefix}unclaim_noprefix`", False)]))

    @cmd("unclaim_noprefix", "Give up your no-prefix access.", ["unclaimnoprefix", "noprefix_off", "removenoprefix"])
    async def unclaim_noprefix(self, ctx):
        if ctx.author.id not in self.bot.noprefix_ids:
            return await ctx.warn("You don't have no-prefix.", "Nothing to remove")
        await self._revoke(ctx.author.id)
        await ctx.ok("No-prefix turned off. Use the prefix again.", "Removed")

    @cmd("noprefix", "Do I have no-prefix? How does it work?", ["noprefix_status", "np"])
    async def noprefix(self, ctx):
        has = ctx.author.id in self.bot.noprefix_ids
        free = await self.db.get("noprefix_free", "1") == "1"
        await ctx.card(f"{T.e('on') if has else T.e('off')} No-prefix: {'ACTIVE' if has else 'off'}",
                       "Type a command name on its own (like `deploy` or `manage`) and I run it, no prefix needed.\n"
                       + ("" if has else f"Claim it free with `{ctx.clean_prefix}claim_noprefix`." if free else "Ask an admin to grant it."), "info",
                       [("Claiming is", "free for everyone" if free else "admin-only", True)])

    @cmd("noprefix_give", "Admin: grant no-prefix to a user → -noprefix_give @user", ["givenoprefix", "noprefix_add"])
    @admin_only()
    async def noprefix_give(self, ctx, user: discord.User):
        await self._grant(user.id)
        await ctx.ok(f"<@{user.id}> can now use commands without the prefix.", "Granted")

    @cmd("noprefix_revoke", "Admin: remove no-prefix from a user.", ["revokenoprefix", "noprefix_remove"])
    @admin_only()
    async def noprefix_revoke(self, ctx, user: discord.User):
        await self._revoke(user.id)
        await ctx.ok(f"<@{user.id}> must use the prefix again.", "Revoked")

    @cmd("noprefix_list", "Admin: who has no-prefix.", ["noprefix_users"])
    @admin_only()
    async def noprefix_list(self, ctx):
        rows = await self.db.all("SELECT * FROM noprefix ORDER BY ts DESC LIMIT 50")
        await ctx.card(f"{T.e('users')} No-prefix users ({len(self.bot.noprefix_ids)})", "\n".join(f"<@{r['user_id']}> • <t:{r['ts']}:R>" for r in rows) or "*Nobody yet.*", "info")

    @cmd("noprefix_free", "Admin: let everyone claim no-prefix for free, on or off → -noprefix_free on|off", ["noprefix_mode"])
    @admin_only()
    async def noprefix_free(self, ctx, mode: str):
        if mode.lower() not in ("on", "off"):
            raise UserError("Use `on` or `off`.")
        await self.db.set("noprefix_free", "1" if mode.lower() == "on" else "0")
        await ctx.ok("Free claiming is **ON**." if mode.lower() == "on" else "Free claiming is **OFF** (admins grant it).", "Updated")

    @cmd("noprefix_clear", "Admin: remove no-prefix from everybody.", ["noprefix_reset"])
    @admin_only()
    async def noprefix_clear(self, ctx):
        await self.db.execute("DELETE FROM noprefix")
        self.bot.noprefix_ids.clear()
        await ctx.ok("Everybody must use the prefix again.", "Cleared")


async def setup(bot):
    await bot.add_cog(NoPrefix(bot))
