"""Help center: categories, search, per-command help. Built automatically from every loaded cog."""
from __future__ import annotations

from typing import Optional

import discord
from discord import ui as dui
from discord.ext import commands

from .. import ui as T
from ..base import AzCog, cmd
from ..config import cfg
from ..pages import Pages, chunk_lines


def visible(cog: commands.Cog) -> list[commands.Command]:
    return sorted([c for c in cog.get_commands() if not c.hidden], key=lambda c: c.name)


def categories(bot) -> list[commands.Cog]:
    cogs = [c for c in bot.cogs.values() if isinstance(c, AzCog) and visible(c)]
    return sorted(cogs, key=lambda c: getattr(c, "order", 50))


def total_commands(bot) -> int:
    return sum(len(visible(c)) for c in categories(bot))


class CategorySelect(dui.Select):
    def __init__(self, bot, author_id: int):
        opts = [discord.SelectOption(label=c.category, value=c.qualified_name, description=f"{len(visible(c))} commands", emoji=c.icon)
                for c in categories(bot)[:25]]
        super().__init__(placeholder="Pick a category…", options=opts, min_values=1, max_values=1)
        self.bot, self.author_id = bot, author_id

    async def callback(self, interaction: discord.Interaction) -> None:
        if interaction.user.id != self.author_id:
            return await interaction.response.send_message(embed=T.warn_embed("Run `-help` yourself to browse."), ephemeral=True)
        cog = self.bot.get_cog(self.values[0])
        pg = Pages(self.author_id, f"{cog.icon} {cog.category}", category_pages(cog, await self.bot.default_prefix(interaction.guild)))
        await interaction.response.send_message(embed=pg.make(), view=pg if len(pg.pages) > 1 else None, ephemeral=True)


def category_pages(cog, prefix: str) -> list[str]:
    lines = []
    for c in visible(cog):
        al = f" *({', '.join(c.aliases[:2])})*" if c.aliases else ""
        lines.append(f"`{prefix}{c.name}`{al} — {c.brief or c.help or '—'}")
    return chunk_lines(lines)


class HelpView(dui.View):
    def __init__(self, bot, author_id: int):
        super().__init__(timeout=240)
        self.add_item(CategorySelect(bot, author_id))
        self.add_item(dui.Button(label="Dashboard", emoji="🌐", url=cfg.DASH_URL)) if cfg.DASH_URL.startswith("http") and "localhost" not in cfg.DASH_URL and "127.0.0.1" not in cfg.DASH_URL else None


class Help(AzCog):
    category, icon, order = "Help & Info", "📚", 0

    @cmd("help", "Open the premium help center (categories, search, command info).", ["h", "menu"], hybrid=True)
    async def help_cmd(self, ctx, *, topic: Optional[str] = None):
        prefix = ctx.clean_prefix if hasattr(ctx, "clean_prefix") else cfg.PREFIX
        if topic:
            t = topic.strip().lstrip(prefix).lower()
            c = self.bot.get_command(t)
            if c and not c.hidden:
                cog = c.cog
                return await ctx.card(f"{getattr(cog, 'icon', '📁')} {prefix}{c.qualified_name}", T.bi(c.help or c.brief or "No description."), "info", [
                    ("Usage", f"`{prefix}{c.qualified_name} {c.signature}`".replace(" `", "`"), False),
                    ("Aliases", ", ".join(f"`{a}`" for a in c.aliases) or "none", True),
                    ("Category", getattr(cog, "category", "—"), True),
                    ("Slash", "yes" if isinstance(c, commands.HybridCommand) else "prefix only", True)])
            cog = next((x for x in categories(self.bot) if t in (x.category.lower(), x.qualified_name.lower())), None)
            if cog:
                pg = Pages(ctx.author.id, f"{cog.icon} {cog.category}", category_pages(cog, prefix))
                return await pg.send(ctx)
            return await self.search_cmd(ctx, query=topic)
        cats = categories(self.bot)
        lines = [f"{c.icon} **{c.category}** — `{len(visible(c))}` commands" for c in cats]
        desc = (f"{T.e('crown')} ***The all-in-one VPS deployer.*** Deploy, manage and share LXC servers right from Discord.\n\n"
                + "\n".join(lines)
                + f"\n\n{T.e('bolt')} **{total_commands(self.bot)} commands** • prefix `{prefix}` • slash `/` • no-prefix supported\n"
                  f"{T.e('search')} `{prefix}help <command>` • `{prefix}search <word>`")
        await ctx.send(embed=T.embed(f"{T.e('star')} ArizNodes Help Center", desc, "info"), view=HelpView(self.bot, ctx.author.id))

    @cmd("commands", "List every command in one category.", ["cmds"])
    async def commands_cmd(self, ctx, *, category: str = ""):
        if not category:
            return await ctx.invoke(self.help_cmd)
        await ctx.invoke(self.help_cmd, topic=category)

    @cmd("categories", "Show all command categories and their sizes.", ["cats"])
    async def categories_cmd(self, ctx):
        rows = [f"{c.icon} **{c.category}** — `{len(visible(c))}`" for c in categories(self.bot)]
        await ctx.card(f"{T.e('folder')} Categories", "\n".join(rows) + f"\n\n**Total:** `{total_commands(self.bot)}` commands", "info")

    @cmd("search", "Search commands by name or description.", ["find"])
    async def search_cmd(self, ctx, *, query: str):
        q = query.lower().strip()
        hits = []
        for cog in categories(self.bot):
            for c in visible(cog):
                if q in c.name or any(q in a for a in c.aliases) or q in (c.help or "").lower():
                    hits.append(f"{cog.icon} `{ctx.clean_prefix}{c.name}` — {c.brief or c.help or '—'}")
        if not hits:
            return await ctx.warn(f"Nothing matches `{q[:40]}`.", "No results")
        await Pages(ctx.author.id, f"{T.e('search')} Results for “{q[:40]}”", chunk_lines(hits)).send(ctx)

    @cmd("cmdcount", "How many commands the bot has.", ["totalcommands"])
    async def cmdcount(self, ctx):
        slash = sum(1 for c in self.bot.walk_commands() if isinstance(c, commands.HybridCommand))
        await ctx.card(f"{T.e('bolt')} Command count", f"**{total_commands(self.bot)}** commands in **{len(categories(self.bot))}** categories • **{slash}** also work as `/` slash commands.", "info")

    @cmd("quickstart", "Short guide: how VPS deployment works.", ["start_here", "guide"])
    async def quickstart(self, ctx):
        p = ctx.clean_prefix
        await ctx.card(f"{T.e('rocket')} Quick start", T.bi("From zero to a running server in a minute"), "info", [
            ("1 • Admin deploys", f"`{p}deploy @user 12 2 20` → pick node → pick OS", False),
            ("2 • Credentials", "The owner receives SSH details in DMs", False),
            ("3 • Manage", f"`{p}manage` opens buttons: Start, Stop, Restart, Reinstall, Stats, Console, Password, Web SSH, Ports, Share, Advanced, Live", False),
            ("4 • Access", f"`{p}ssh` • `{p}sshx` (browser) • `{p}tunnel` (Pinggy IPv4, 1 hour)", False),
            ("5 • Extend", f"`{p}renew` before it expires", False)])


async def setup(bot):
    await bot.add_cog(Help(bot))
