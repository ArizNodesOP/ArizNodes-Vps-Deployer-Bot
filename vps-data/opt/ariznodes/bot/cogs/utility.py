"""Utility: bot info, server/user info, converters, calculator, reminders, polls and other everyday helpers."""
from __future__ import annotations

import ast
import asyncio
import base64
import hashlib
import math
import operator
import re
import secrets
import string
import time
import unicodedata
import urllib.parse
import uuid as uuidlib
from typing import Optional

import discord
import psutil

from .. import ui as T
from ..base import AzCog, cmd
from ..config import VERSION, cfg
from ..core import UserError

_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv, ast.FloorDiv: operator.floordiv,
        ast.Mod: operator.mod, ast.Pow: operator.pow, ast.USub: operator.neg, ast.UAdd: operator.pos}
_FUNCS = {"sqrt": math.sqrt, "sin": math.sin, "cos": math.cos, "tan": math.tan, "log": math.log, "abs": abs, "round": round, "floor": math.floor, "ceil": math.ceil}
_CONST = {"pi": math.pi, "e": math.e}


def safe_eval(expr: str) -> float:
    """Evaluate arithmetic only (no names, attributes or calls except a few math functions)."""
    def ev(n):
        if isinstance(n, ast.Expression):
            return ev(n.body)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)) and not isinstance(n.value, bool):
            return n.value
        if isinstance(n, ast.Name) and n.id in _CONST:
            return _CONST[n.id]
        if isinstance(n, ast.BinOp) and type(n.op) in _OPS:
            a, b = ev(n.left), ev(n.right)
            if isinstance(n.op, ast.Pow) and (abs(b) > 1000 or abs(a) > 1e6):
                raise UserError("That power is too large.")
            return _OPS[type(n.op)](a, b)
        if isinstance(n, ast.UnaryOp) and type(n.op) in _OPS:
            return _OPS[type(n.op)](ev(n.operand))
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in _FUNCS and not n.keywords:
            return _FUNCS[n.func.id](*[ev(a) for a in n.args])
        raise UserError("I can only do numbers, + - * / // % ** ( ) and sqrt/sin/cos/tan/log/abs/round/floor/ceil.")
    if len(expr) > 200:
        raise UserError("Expression too long.")
    try:
        return ev(ast.parse(expr.replace("^", "**").replace("×", "*").replace("÷", "/"), mode="eval"))
    except (SyntaxError, ZeroDivisionError, ValueError, OverflowError, TypeError) as exc:
        raise UserError(f"Can't calculate that ({type(exc).__name__}).")


def parse_duration(text: str) -> int:
    total = 0
    for num, unit in re.findall(r"(\d+)\s*([smhdw])", text.lower()):
        total += int(num) * {"s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800}[unit]
    return total


class Utility(AzCog):
    category, icon, order = "Utility", "🧰", 9

    # ------------------------------------------------------------------ bot
    @cmd("ping", "Bot latency.", ["latency", "pong"], hybrid=True)
    async def ping(self, ctx):
        t0 = time.perf_counter()
        msg = await ctx.send(embed=T.embed(f"{T.e('ping')} Pinging…", "", "info"))
        ms = (time.perf_counter() - t0) * 1000
        await msg.edit(embed=T.embed(f"{T.e('ping')} Pong!", f"**Gateway:** `{self.bot.latency * 1000:.0f} ms`\n**Round trip:** `{ms:.0f} ms`", "ok"))

    @cmd("uptime", "How long the bot has been running.", ["botuptime"], hybrid=True)
    async def uptime(self, ctx):
        await ctx.ok(f"Online for **{T.fmt_dur(time.time() - self.bot.started)}**", "Uptime")

    @cmd("botinfo", "Bot statistics.", ["bot", "statsbot"], hybrid=True)
    async def botinfo(self, ctx):
        proc = psutil.Process()
        total = (await self.db.one("SELECT COUNT(*) c FROM vps"))["c"]
        await ctx.card(f"{T.e('server')} ArizNodes Vps Deployer Bot", T.bi("The all-in-one VPS deployer"), "info", [
            ("Version", f"`V{VERSION}`", True), ("Servers hosted", f"`{total}`", True), ("Discord servers", f"`{len(self.bot.guilds)}`", True),
            ("Commands", f"`{len(set(c.qualified_name for c in self.bot.walk_commands()))}`", True),
            ("Memory", f"`{T.fmt_bytes(proc.memory_info().rss)}`", True), ("Uptime", f"`{T.fmt_dur(time.time() - self.bot.started)}`", True)])

    @cmd("invite", "Invite link for the bot.", ["addbot"], hybrid=True)
    async def invite(self, ctx):
        perms = discord.Permissions(send_messages=True, embed_links=True, attach_files=True, read_message_history=True,
                                    use_external_emojis=True, manage_expressions=True, add_reactions=True, manage_messages=True,
                                    kick_members=True, ban_members=True, moderate_members=True, manage_channels=True, manage_roles=True, manage_nicknames=True)
        url = discord.utils.oauth_url(self.bot.user.id, permissions=perms, scopes=("bot", "applications.commands"))
        await ctx.card(f"{T.e('link')} Invite ArizNodes", f"[Click here to add me to a server]({url})", "info")

    @cmd("about", "What this bot is.", ["info_bot"], hybrid=True)
    async def about(self, ctx):
        p = ctx.clean_prefix
        await ctx.card(f"{T.e('crown')} About ArizNodes", T.bi("Deploy real Linux servers (LXC containers) from Discord."), "info", [
            ("What it does", "Admins deploy VPS on Node 1–6 with the OS you pick. Owners control them with buttons, SSH, Web SSH and a website.", False),
            ("Start", f"`{p}help` • `{p}quickstart` • `{p}nodes` • `{p}images`", False), ("Website", cfg.DASH_URL, False)])

    @cmd("credits", "Who made this.", ["thanks"])
    async def credits(self, ctx):
        await ctx.card(f"{T.e('heart')} Credits", "Built for **ArizNodes**.\nPowered by discord.py, LXD, aiohttp, Pinggy, sshx and Cloudflare Tunnel.", "info")

    @cmd("support", "Where to get help.", ["helpserver"])
    async def support(self, ctx):
        await ctx.card(f"{T.e('chat')} Support", f"Ask an ArizNodes admin, or run `{ctx.clean_prefix}help` and `{ctx.clean_prefix}quickstart`.", "info")

    # ------------------------------------------------------------------ discord info
    @cmd("serverinfo", "Information about this Discord server.", ["guildinfo", "si"], hybrid=True)
    async def serverinfo(self, ctx):
        g = ctx.guild
        if g is None:
            raise UserError("Run this inside a server.")
        em = T.embed(f"{T.e('globe')} {g.name}", T.bi(g.description or "—"), "info", [
            ("Owner", f"<@{g.owner_id}>", True), ("Members", f"`{g.member_count}`", True), ("Channels", f"`{len(g.channels)}`", True),
            ("Roles", f"`{len(g.roles)}`", True), ("Emojis", f"`{len(g.emojis)}`", True), ("Boosts", f"`{g.premium_subscription_count}`", True),
            ("Created", discord.utils.format_dt(g.created_at, "R"), True), ("ID", f"`{g.id}`", True)])
        if g.icon:
            em.set_thumbnail(url=g.icon.url)
        await ctx.send(embed=em)

    @cmd("whois", "Information about a user.", ["user", "ui"], hybrid=True)
    async def whois(self, ctx, member: Optional[discord.Member] = None):
        m = member or ctx.author
        em = T.embed(f"{T.e('user')} {m}", f"<@{m.id}>", "info", [
            ("ID", f"`{m.id}`", True), ("Account created", discord.utils.format_dt(m.created_at, "R"), True),
            ("Joined", discord.utils.format_dt(m.joined_at, "R") if getattr(m, "joined_at", None) else "—", True),
            ("Top role", getattr(m.top_role, "mention", "—"), True), ("Bot", "yes" if m.bot else "no", True)])
        em.set_thumbnail(url=m.display_avatar.url)
        await ctx.send(embed=em)

    @cmd("avatar", "Show someone's avatar.", ["av", "pfp"], hybrid=True)
    async def avatar(self, ctx, user: Optional[discord.User] = None):
        u = user or ctx.author
        em = T.embed(f"{T.e('user')} {u.name}", f"[Open full size]({u.display_avatar.url})", "info")
        em.set_image(url=u.display_avatar.url)
        await ctx.send(embed=em)

    @cmd("banner", "Show someone's profile banner.", ["userbanner"])
    async def banner(self, ctx, user: Optional[discord.User] = None):
        u = await self.bot.fetch_user((user or ctx.author).id)
        if not u.banner:
            raise UserError("That user has no banner.")
        em = T.embed(f"{T.e('user')} {u.name}", "", "info")
        em.set_image(url=u.banner.url)
        await ctx.send(embed=em)

    @cmd("servericon", "Show the icon of this server.", ["guildicon"])
    async def servericon(self, ctx):
        if not ctx.guild or not ctx.guild.icon:
            raise UserError("This server has no icon.")
        em = T.embed(f"{T.e('globe')} {ctx.guild.name}", "", "info")
        em.set_image(url=ctx.guild.icon.url)
        await ctx.send(embed=em)

    @cmd("membercount", "How many members this server has.", ["members"])
    async def membercount(self, ctx):
        if not ctx.guild:
            raise UserError("Run this inside a server.")
        await ctx.ok(f"**{ctx.guild.member_count}** members", "Member count")

    @cmd("roles", "List the roles of this server.", ["rolelist"])
    async def roles(self, ctx):
        if not ctx.guild:
            raise UserError("Run this inside a server.")
        rs = [r.mention for r in reversed(ctx.guild.roles) if not r.is_default()]
        await ctx.card(f"{T.e('users')} Roles ({len(rs)})", (" ".join(rs) or "*none*")[:3900], "info")

    @cmd("roleinfo", "Details about a role.", ["ri"])
    async def roleinfo(self, ctx, role: discord.Role):
        await ctx.card(f"{T.e('tag')} {role.name}", "", "info", [
            ("ID", f"`{role.id}`", True), ("Members", f"`{len(role.members)}`", True), ("Colour", f"`{role.colour}`", True),
            ("Mentionable", "yes" if role.mentionable else "no", True), ("Created", discord.utils.format_dt(role.created_at, "R"), True)])

    @cmd("channelinfo", "Details about a channel.", ["ci"])
    async def channelinfo(self, ctx, channel: Optional[discord.TextChannel] = None):
        c = channel or ctx.channel
        await ctx.card(f"{T.e('chat')} #{c.name}", c.topic or "", "info", [
            ("ID", f"`{c.id}`", True), ("Category", c.category.name if c.category else "—", True),
            ("Slowmode", f"`{c.slowmode_delay}s`", True), ("NSFW", "yes" if c.is_nsfw() else "no", True),
            ("Created", discord.utils.format_dt(c.created_at, "R"), True)])

    @cmd("emojiinfo", "Details about a custom emoji → -emojiinfo <:name:id>", ["ei"])
    async def emojiinfo(self, ctx, emoji: discord.PartialEmoji):
        if not emoji.is_custom_emoji():
            raise UserError("That's a normal emoji. Send a custom emoji.")
        em = T.embed(f"{emoji}  {emoji.name}", "", "info", [
            ("ID", f"`{emoji.id}`", True), ("Animated", "yes" if emoji.animated else "no", True),
            ("Format", f"`{'<a:' if emoji.animated else '<:'}{emoji.name}:{emoji.id}>`", False)])
        em.set_thumbnail(url=emoji.url)
        await ctx.send(embed=em)

    @cmd("snowflake", "When was this Discord ID created? → -snowflake <id>", ["idtime"])
    async def snowflake(self, ctx, sid: int):
        await ctx.ok(discord.utils.format_dt(discord.utils.snowflake_time(sid), "F") + " • " + discord.utils.format_dt(discord.utils.snowflake_time(sid), "R"), "Snowflake")

    # ------------------------------------------------------------------ messages
    @cmd("say", "Make the bot say something.", ["echo"])
    async def say(self, ctx, *, text: str):
        try:
            await ctx.message.delete()
        except (discord.HTTPException, AttributeError):
            pass
        await ctx.send(text[:1900], allowed_mentions=discord.AllowedMentions.none())

    @cmd("embed", "Send a fancy embed → -embed Title | text", ["emb"])
    async def embed(self, ctx, *, text: str):
        title, _, body = text.partition("|")
        await ctx.send(embed=T.embed(title.strip()[:250] or "​", T.bi(body.strip()[:3500]), "info"), allowed_mentions=discord.AllowedMentions.none())

    @cmd("poll", "Create a quick poll → -poll Question | option 1 | option 2 …", ["vote"])
    async def poll(self, ctx, *, text: str):
        parts = [p.strip() for p in text.split("|") if p.strip()]
        q, opts = parts[0], parts[1:]
        if len(opts) == 0:
            opts = ["Yes", "No"]
        if len(opts) > 9:
            raise UserError("A poll can have at most 9 options.")
        nums = ["1️⃣", "2️⃣", "3️⃣", "4️⃣", "5️⃣", "6️⃣", "7️⃣", "8️⃣", "9️⃣"]
        msg = await ctx.send(embed=T.embed(f"📊 {q[:240]}", "\n".join(f"{nums[i]} {o[:100]}" for i, o in enumerate(opts)), "info"), allowed_mentions=discord.AllowedMentions.none())
        for i in range(len(opts)):
            await msg.add_reaction(nums[i])

    @cmd("remind", "Remind me later → -remind 10m take a break (lost if the bot restarts)", ["reminder"])
    async def remind(self, ctx, when: str, *, text: str = "your reminder"):
        secs = parse_duration(when)
        if not 5 <= secs <= 86400:
            raise UserError("Time must be between 5 seconds and 24 hours, e.g. `10m`, `2h`, `1h30m`.")
        await ctx.ok(f"I'll remind you <t:{int(time.time()) + secs}:R>.", "Reminder set")

        async def later() -> None:
            await asyncio.sleep(secs)
            try:
                await ctx.author.send(embed=T.embed(f"{T.e('bell')} Reminder", T.bi(text[:1500]), "info"))
            except (discord.Forbidden, discord.HTTPException):
                await ctx.send(f"{ctx.author.mention} {T.e('bell')} reminder: {text[:300]}", allowed_mentions=discord.AllowedMentions(users=True))
        asyncio.create_task(later())

    # ------------------------------------------------------------------ tools
    @cmd("calc", "Calculator → -calc 2*(3+4)", ["math", "calculate"], hybrid=True)
    async def calc(self, ctx, *, expression: str):
        res = safe_eval(expression)
        await ctx.card(f"🧮 {expression[:60]}", f"**= {res:,.10g}**", "info")

    @cmd("timestamp", "Discord timestamps for a time from now → -timestamp 2h", ["ts"])
    async def timestamp(self, ctx, offset: str = "0s"):
        t = int(time.time()) + parse_duration(offset)
        await ctx.card(f"{T.e('clock')} Timestamp", "\n".join(f"<t:{t}:{f}> → `<t:{t}:{f}>`" for f in "tTdDfFR"), "info")

    @cmd("utc", "Current UTC time.", ["time"])
    async def utc(self, ctx):
        await ctx.ok(time.strftime("%A, %d %B %Y • %H:%M:%S UTC", time.gmtime()), "UTC")

    @cmd("hash", "Hash text → -hash sha256 hello", ["checksum"])
    async def hash(self, ctx, algo: str, *, text: str):
        algo = algo.lower()
        if algo not in ("md5", "sha1", "sha256", "sha512"):
            raise UserError("Use md5, sha1, sha256 or sha512.")
        await ctx.card(f"{T.e('lock')} {algo}", f"```{hashlib.new(algo, text.encode()).hexdigest()}```", "info")

    @cmd("b64e", "Base64-encode text.", ["base64"])
    async def b64e(self, ctx, *, text: str):
        await ctx.send(f"```{base64.b64encode(text.encode()).decode()[:1900]}```")

    @cmd("b64d", "Base64-decode text.", ["unbase64"])
    async def b64d(self, ctx, *, text: str):
        try:
            out = base64.b64decode(text.encode(), validate=True).decode("utf-8")
        except Exception:
            raise UserError("That isn't valid Base64 text.")
        await ctx.send(f"```{out[:1900]}```", allowed_mentions=discord.AllowedMentions.none())

    @cmd("urlencode", "Percent-encode text for URLs.", ["urlenc"])
    async def urlencode(self, ctx, *, text: str):
        await ctx.send(f"```{urllib.parse.quote(text)[:1900]}```")

    @cmd("genpass", "Generate a strong password → -genpass [length] (sent privately)", ["password_gen", "pwgen"])
    async def genpass(self, ctx, length: int = 20):
        length = max(8, min(length, 64))
        alphabet = string.ascii_letters + string.digits + "!@#$%^&*-_=+"
        pw = "".join(secrets.choice(alphabet) for _ in range(length))
        await ctx.private(embed=T.embed(f"{T.e('key')} Your new password", f"||`{pw}`||", "ok"))

    @cmd("uuid", "Random UUID.", ["guid"])
    async def uuid(self, ctx):
        await ctx.send(f"```{uuidlib.uuid4()}```")

    @cmd("color", "Preview a colour → -color #7c5cff", ["colour_preview", "hex"])
    async def color(self, ctx, hex_code: str):
        h = hex_code.strip().lstrip("#")
        if not re.fullmatch(r"[0-9a-fA-F]{6}", h):
            raise UserError("Give a 6-digit hex colour like `#7c5cff`.")
        em = discord.Embed(title=f"#{h.upper()}", description=f"RGB `{int(h[:2], 16)}, {int(h[2:4], 16)}, {int(h[4:], 16)}`", colour=int(h, 16))
        await ctx.send(embed=em)

    @cmd("charinfo", "Unicode details of characters → -charinfo ✨", ["unicode"])
    async def charinfo(self, ctx, *, text: str):
        rows = [f"`{c}` — U+{ord(c):04X} {unicodedata.name(c, 'unknown')}" for c in text[:15]]
        await ctx.card(f"{T.e('search')} Characters", "\n".join(rows), "info")


async def setup(bot):
    await bot.add_cog(Utility(bot))
