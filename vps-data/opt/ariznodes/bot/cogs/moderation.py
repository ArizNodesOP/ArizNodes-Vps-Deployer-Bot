"""Moderation: kick, ban, timeout, purge, lock, slowmode, roles, nicknames and warnings."""
from __future__ import annotations

import datetime as dt
import time
from typing import Optional

import discord
from discord.ext import commands

from .. import ui as T
from ..base import AzCog, cmd
from ..core import UserError
from ..pages import Pages, chunk_lines
from .utility import parse_duration


def can_act(ctx, member: discord.Member) -> None:
    if member == ctx.author:
        raise UserError("You can't do that to yourself.")
    if member.id == ctx.guild.owner_id:
        raise UserError("You can't do that to the server owner.")
    if ctx.author.id != ctx.guild.owner_id and member.top_role >= ctx.author.top_role:
        raise UserError("That member's top role is equal to or higher than yours.")
    if member.top_role >= ctx.guild.me.top_role:
        raise UserError("That member's top role is higher than mine. Move my role up first.")


class Moderation(AzCog):
    category, icon, order = "Moderation", "🔨", 11

    async def cog_check(self, ctx) -> bool:
        if ctx.guild is None:
            raise commands.NoPrivateMessage()
        return True

    @cmd("kick", "Kick a member → -kick @user [reason]", ["boot_member"])
    @commands.has_permissions(kick_members=True)
    @commands.bot_has_permissions(kick_members=True)
    async def kick(self, ctx, member: discord.Member, *, reason: str = "No reason"):
        can_act(ctx, member)
        await member.kick(reason=f"{ctx.author}: {reason}")
        await ctx.ok(f"**{member}** was kicked. Reason: {reason[:200]}", "Kicked")

    @cmd("mban", "Ban a member from this Discord server → -mban @user [reason]", ["serverban", "hammer"])
    @commands.has_permissions(ban_members=True)
    @commands.bot_has_permissions(ban_members=True)
    async def mban(self, ctx, member: discord.Member, *, reason: str = "No reason"):
        can_act(ctx, member)
        await member.ban(reason=f"{ctx.author}: {reason}", delete_message_days=0)
        await ctx.ok(f"**{member}** was banned. Reason: {reason[:200]}", "Banned")

    @cmd("munban", "Unban a user by ID → -munban <id>", ["serverunban"])
    @commands.has_permissions(ban_members=True)
    @commands.bot_has_permissions(ban_members=True)
    async def munban(self, ctx, user_id: int, *, reason: str = "No reason"):
        try:
            await ctx.guild.unban(discord.Object(user_id), reason=f"{ctx.author}: {reason}")
        except discord.NotFound:
            raise UserError("That user isn't banned here.")
        await ctx.ok(f"`{user_id}` was unbanned.", "Unbanned")

    @cmd("softban", "Ban then unban to delete a member's recent messages.", ["cleanban"])
    @commands.has_permissions(ban_members=True)
    @commands.bot_has_permissions(ban_members=True)
    async def softban(self, ctx, member: discord.Member, *, reason: str = "Softban"):
        can_act(ctx, member)
        await member.ban(reason=f"softban by {ctx.author}: {reason}", delete_message_days=1)
        await ctx.guild.unban(member, reason="softban")
        await ctx.ok(f"**{member}** was softbanned.", "Softbanned")

    @cmd("timeout", "Mute a member for a while → -timeout @user 10m [reason]", ["mute"])
    @commands.has_permissions(moderate_members=True)
    @commands.bot_has_permissions(moderate_members=True)
    async def timeout(self, ctx, member: discord.Member, duration: str = "10m", *, reason: str = "No reason"):
        can_act(ctx, member)
        secs = parse_duration(duration)
        if not 10 <= secs <= 28 * 86400:
            raise UserError("Duration: 10 seconds to 28 days, e.g. `30m`, `2h`, `1d`.")
        await member.timeout(dt.timedelta(seconds=secs), reason=f"{ctx.author}: {reason}")
        await ctx.ok(f"**{member}** is timed out until <t:{int(time.time()) + secs}:R>.", "Timed out")

    @cmd("untimeout", "Remove a timeout.", ["unmute"])
    @commands.has_permissions(moderate_members=True)
    @commands.bot_has_permissions(moderate_members=True)
    async def untimeout(self, ctx, member: discord.Member):
        await member.timeout(None, reason=f"{ctx.author}")
        await ctx.ok(f"**{member}** can talk again.", "Timeout removed")

    @cmd("purge", "Delete recent messages → -purge 20 [@user]", ["clear", "prune"])
    @commands.has_permissions(manage_messages=True)
    @commands.bot_has_permissions(manage_messages=True, read_message_history=True)
    async def purge(self, ctx, amount: int, member: Optional[discord.Member] = None):
        if not 1 <= amount <= 500:
            raise UserError("Amount must be 1–500.")
        deleted = await ctx.channel.purge(limit=amount + 1, check=(lambda m: m.author == member) if member else None)
        note = await ctx.send(embed=T.ok_embed(f"Deleted **{max(0, len(deleted) - (0 if member else 1))}** messages.", "Purged"))
        await note.delete(delay=4)

    @cmd("lock", "Stop members from typing in this channel.", ["lockdown"])
    @commands.has_permissions(manage_channels=True)
    @commands.bot_has_permissions(manage_channels=True)
    async def lock(self, ctx, channel: Optional[discord.TextChannel] = None):
        c = channel or ctx.channel
        ow = c.overwrites_for(ctx.guild.default_role)
        ow.send_messages = False
        await c.set_permissions(ctx.guild.default_role, overwrite=ow, reason=f"lock by {ctx.author}")
        await ctx.ok(f"{c.mention} is locked 🔒", "Locked")

    @cmd("unlock", "Let members type again.", ["unlockdown"])
    @commands.has_permissions(manage_channels=True)
    @commands.bot_has_permissions(manage_channels=True)
    async def unlock(self, ctx, channel: Optional[discord.TextChannel] = None):
        c = channel or ctx.channel
        ow = c.overwrites_for(ctx.guild.default_role)
        ow.send_messages = None
        await c.set_permissions(ctx.guild.default_role, overwrite=ow, reason=f"unlock by {ctx.author}")
        await ctx.ok(f"{c.mention} is unlocked 🔓", "Unlocked")

    @cmd("hide", "Hide this channel from @everyone.", ["hidechannel"])
    @commands.has_permissions(manage_channels=True)
    @commands.bot_has_permissions(manage_channels=True)
    async def hide(self, ctx, channel: Optional[discord.TextChannel] = None):
        c = channel or ctx.channel
        ow = c.overwrites_for(ctx.guild.default_role)
        ow.view_channel = False
        await c.set_permissions(ctx.guild.default_role, overwrite=ow)
        await ctx.ok(f"{c.mention} is hidden.", "Hidden")

    @cmd("unhide", "Show this channel to @everyone again.", ["showchannel"])
    @commands.has_permissions(manage_channels=True)
    @commands.bot_has_permissions(manage_channels=True)
    async def unhide(self, ctx, channel: Optional[discord.TextChannel] = None):
        c = channel or ctx.channel
        ow = c.overwrites_for(ctx.guild.default_role)
        ow.view_channel = None
        await c.set_permissions(ctx.guild.default_role, overwrite=ow)
        await ctx.ok(f"{c.mention} is visible again.", "Visible")

    @cmd("slowmode", "Set slowmode in seconds (0 = off) → -slowmode 5", ["slow"])
    @commands.has_permissions(manage_channels=True)
    @commands.bot_has_permissions(manage_channels=True)
    async def slowmode(self, ctx, seconds: int = 0):
        if not 0 <= seconds <= 21600:
            raise UserError("Seconds must be 0–21600.")
        await ctx.channel.edit(slowmode_delay=seconds)
        await ctx.ok("Slowmode is off." if not seconds else f"Slowmode is **{seconds}s**.", "Slowmode")

    @cmd("nick", "Change a member's nickname → -nick @user <name> (empty = reset)", ["setnick"])
    @commands.has_permissions(manage_nicknames=True)
    @commands.bot_has_permissions(manage_nicknames=True)
    async def nick(self, ctx, member: discord.Member, *, name: str = ""):
        if member != ctx.author:
            can_act(ctx, member)
        await member.edit(nick=name[:32] or None, reason=f"{ctx.author}")
        await ctx.ok(f"Nickname of **{member.name}**: {name[:32] or 'reset'}", "Nickname")

    @cmd("addrole", "Give a role → -addrole @user @role", ["giverole"])
    @commands.has_permissions(manage_roles=True)
    @commands.bot_has_permissions(manage_roles=True)
    async def addrole(self, ctx, member: discord.Member, role: discord.Role):
        if role >= ctx.guild.me.top_role or (ctx.author.id != ctx.guild.owner_id and role >= ctx.author.top_role):
            raise UserError("That role is too high for you or for me.")
        await member.add_roles(role, reason=f"{ctx.author}")
        await ctx.ok(f"Gave **{role.name}** to **{member.name}**.", "Role added")

    @cmd("removerole", "Take a role away → -removerole @user @role", ["takerole"])
    @commands.has_permissions(manage_roles=True)
    @commands.bot_has_permissions(manage_roles=True)
    async def removerole(self, ctx, member: discord.Member, role: discord.Role):
        if role >= ctx.guild.me.top_role or (ctx.author.id != ctx.guild.owner_id and role >= ctx.author.top_role):
            raise UserError("That role is too high for you or for me.")
        await member.remove_roles(role, reason=f"{ctx.author}")
        await ctx.ok(f"Removed **{role.name}** from **{member.name}**.", "Role removed")

    # ---- warnings
    @cmd("warn", "Warn a member → -warn @user <reason>", ["strike"])
    @commands.has_permissions(manage_messages=True)
    async def warn(self, ctx, member: discord.Member, *, reason: str = "No reason"):
        can_act(ctx, member)
        await self.db.execute("INSERT INTO warns(guild_id,user_id,mod_id,reason,ts) VALUES(?,?,?,?,?)", ctx.guild.id, member.id, ctx.author.id, reason[:300], int(time.time()))
        n = (await self.db.one("SELECT COUNT(*) c FROM warns WHERE guild_id=? AND user_id=?", ctx.guild.id, member.id))["c"]
        try:
            await member.send(embed=T.warn_embed(f"You were warned in **{ctx.guild.name}**: {reason[:300]}", "Warning"))
        except (discord.Forbidden, discord.HTTPException):
            pass
        await ctx.ok(f"**{member}** now has **{n}** warning(s).", "Warned")

    @cmd("warnings", "Show a member's warnings.", ["warns", "infractions"])
    @commands.has_permissions(manage_messages=True)
    async def warnings(self, ctx, member: discord.Member):
        rows = await self.db.all("SELECT * FROM warns WHERE guild_id=? AND user_id=? ORDER BY id DESC", ctx.guild.id, member.id)
        await Pages(ctx.author.id, f"{T.e('warn')} Warnings • {member.name} ({len(rows)})",
                    chunk_lines([f"`#{r['id']}` <t:{r['ts']}:R> by <@{r['mod_id']}> — {r['reason']}" for r in rows] or ["*Clean record.*"])).send(ctx)

    @cmd("delwarn", "Delete one warning by its number.", ["removewarn"])
    @commands.has_permissions(manage_messages=True)
    async def delwarn(self, ctx, warn_id: int):
        r = await self.db.one("SELECT id FROM warns WHERE id=? AND guild_id=?", warn_id, ctx.guild.id)
        if not r:
            raise UserError("No such warning in this server.")
        await self.db.execute("DELETE FROM warns WHERE id=?", warn_id)
        await ctx.ok(f"Warning `#{warn_id}` removed.", "Removed")

    @cmd("clearwarns", "Delete all warnings of a member.", ["resetwarns"])
    @commands.has_permissions(manage_guild=True)
    async def clearwarns(self, ctx, member: discord.Member):
        await self.db.execute("DELETE FROM warns WHERE guild_id=? AND user_id=?", ctx.guild.id, member.id)
        await ctx.ok(f"All warnings of **{member}** were cleared.", "Cleared")


async def setup(bot):
    await bot.add_cog(Moderation(bot))
