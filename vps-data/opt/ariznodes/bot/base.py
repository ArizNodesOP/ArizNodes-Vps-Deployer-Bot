"""Shared cog base, custom Context and permission checks."""
from __future__ import annotations

import discord
from discord.ext import commands

from . import ui as T
from .config import cfg


class NotAdmin(commands.CheckFailure):
    pass


class NotOwner(commands.CheckFailure):
    pass


class Banned(commands.CheckFailure):
    pass


class Maintenance(commands.CheckFailure):
    pass


class Working:
    """`async with ctx.working("Starting…") as w:` shows a spinner card; call `await w.done(embed)` to replace it.
    If the body raises, the spinner is removed so the error message stands alone."""

    def __init__(self, ctx, title: str, text: str = "") -> None:
        self.ctx, self.title, self.text, self.msg = ctx, title, text, None

    async def __aenter__(self):
        self.msg = await self.ctx.send(embed=T.embed(f"{T.SPIN[0]} {self.title}", T.bi(self.text) if self.text else "", "info"))
        return self

    async def update(self, text: str) -> None:
        try:
            await self.msg.edit(embed=T.embed(f"{T.SPIN[3]} {self.title}", T.bi(text), "info"))
        except discord.HTTPException:
            pass

    async def done(self, embed: discord.Embed) -> None:
        try:
            await self.msg.edit(embed=embed)
        except discord.HTTPException:
            await self.ctx.send(embed=embed)
        self.msg = None

    async def __aexit__(self, et, ev, tb):
        if et is not None and self.msg is not None:
            try:
                await self.msg.delete()
            except discord.HTTPException:
                pass
        return False


class Ctx(commands.Context):
    async def send(self, content=None, *, embed=None, embeds=None, **kw):  # type: ignore[override]
        """Every reply is an embed: plain text is wrapped automatically (mention-pings are left raw)."""
        am = kw.get("allowed_mentions")
        pings = bool(am is not None and getattr(am, "users", False) is True)
        if content and embed is None and not embeds and not pings:
            text = str(content)
            if text.startswith("```") or "\n" not in text and len(text) < 2000:
                pass
            embed = T.embed("", text[:4000], "info")
            content = None
        return await super().send(content, embed=embed, embeds=embeds, **kw)

    def working(self, title: str, text: str = "") -> Working:
        return Working(self, title, text)

    async def private(self, *, embed: discord.Embed | None = None, content: str | None = None) -> bool:
        """Send something sensitive: ephemeral for slash commands, a DM for prefix commands."""
        if self.interaction is not None:
            await self.send(content=content, embed=embed, ephemeral=True)
            return True
        try:
            await self.author.send(content=content, embed=embed)
        except (discord.Forbidden, discord.HTTPException):
            await self.send(embed=T.warn_embed("I couldn't DM you. Enable DMs from server members and try again.", "DMs closed"))
            return False
        if self.guild:
            await self.send(embed=T.ok_embed("I sent the details to your DMs.", "Check your DMs"))
        return True

    async def ok(self, text: str, title: str = "Done"):
        return await self.send(embed=T.ok_embed(text, title))

    async def warn(self, text: str, title: str = "Heads up"):
        return await self.send(embed=T.warn_embed(text, title))

    async def err(self, text: str, title: str = "Something went wrong"):
        return await self.send(embed=T.err_embed(text, title))

    async def card(self, title: str, desc: str = "", kind: str = "info", fields=None):
        return await self.send(embed=T.embed(title, desc, kind, fields))


def admin_only():
    async def predicate(ctx: commands.Context) -> bool:
        if await ctx.bot.svc.is_admin(ctx.author.id):
            return True
        raise NotAdmin("Only ArizNodes admins can use this command.")
    return commands.check(predicate)


def owner_only():
    async def predicate(ctx: commands.Context) -> bool:
        if ctx.author.id in cfg.OWNER_IDS:
            return True
        raise NotOwner("Only the bot owner can use this command.")
    return commands.check(predicate)


def cmd(name: str | None = None, desc: str = "", aliases: tuple | list = (), hybrid: bool = False, **kw):
    """One decorator for every command. hybrid=True also registers a slash command (Discord allows 100 max)."""
    def deco(fn):
        attrs = dict(name=name or fn.__name__, aliases=list(aliases), help=desc, brief=desc, **kw)
        if hybrid:
            return commands.hybrid_command(description=(desc or "ArizNodes command")[:100], **attrs)(fn)
        return commands.command(**attrs)(fn)
    return deco


class AzCog(commands.Cog):
    category = "General"
    icon = "📁"

    def __init__(self, bot) -> None:
        self.bot = bot

    @property
    def svc(self):
        return self.bot.svc

    @property
    def db(self):
        return self.bot.db

    async def vps_for(self, ctx: commands.Context, ref: str | None):
        return await self.svc.resolve(ctx.author.id, ref)

    async def owner_vps(self, ctx: commands.Context, ref: str | None):
        from .core import UserError
        v = await self.svc.resolve(ctx.author.id, ref)
        if v["owner_id"] != ctx.author.id and not await self.svc.is_admin(ctx.author.id):
            raise UserError("Only the owner or an admin can do this.")
        return v

    async def admin_vps(self, ref: str | int):
        t = str(ref).strip().lstrip("#")
        if not t.isdigit():
            v = await self.db.one("SELECT * FROM vps WHERE container=?", t.lower())
            if not v:
                from .core import UserError
                raise UserError(f"No VPS named `{t}`.")
            return v
        return await self.svc.get_vps(int(t))
