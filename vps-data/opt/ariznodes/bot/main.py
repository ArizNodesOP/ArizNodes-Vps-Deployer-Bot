"""ArizNodes VPS Deployer Bot V7 - entry point."""
from __future__ import annotations

import itertools
import logging
import logging.handlers
import os
import sys
import time

import discord
from discord import app_commands
from discord.ext import commands, tasks

from . import lxd
from . import ui as T
from .base import Banned, Ctx, Maintenance, NotAdmin, NotOwner
from .config import BASE, VERSION, cfg
from .core import Service, UserError
from .db import DB
from .errors import explain

log = logging.getLogger("ariznodes")

EXTENSIONS = [
    "bot.cogs.help", "bot.cogs.ai", "bot.cogs.premium", "bot.cogs.apikeys", "bot.cogs.vps", "bot.cogs.quick", "bot.cogs.network", "bot.cogs.nodes", "bot.cogs.admin",
    "bot.cogs.settings", "bot.cogs.emoji", "bot.cogs.noprefix", "bot.cogs.utility", "bot.cogs.fun", "bot.cogs.moderation",
    "bot.cogs.tools", "bot.cogs.installers", "bot.cogs.extras",
    
]


def setup_logging() -> None:
    os.makedirs(BASE / "logs", exist_ok=True)
    fmt = logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s")
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    sh = logging.StreamHandler(sys.stdout)
    sh.setFormatter(fmt)
    fh = logging.handlers.RotatingFileHandler(BASE / "logs" / "bot.log", maxBytes=2_000_000, backupCount=3, encoding="utf-8")
    fh.setFormatter(fmt)
    root.handlers[:] = [sh, fh]
    from . import diag
    diag.install()
    logging.getLogger("discord").setLevel(logging.WARNING)
    logging.getLogger("aiohttp.access").setLevel(logging.WARNING)


class ArizBot(commands.Bot):
    def __init__(self) -> None:
        intents = discord.Intents.default()
        intents.message_content = True  # privileged: enable "Message Content Intent" in the developer portal
        super().__init__(command_prefix=self._prefix, intents=intents, help_command=None, case_insensitive=True,
                         allowed_mentions=discord.AllowedMentions(everyone=False, roles=False, replied_user=False),
                         strip_after_prefix=True)
        self.db = DB()
        self.svc = Service(self.db)
        self.started = time.time()
        self.noprefix_ids: set[int] = set()
        self.exit_code = 0
        self.web_runner = None
        self.add_check(self._global_check)
        self._status_cycle = None

    # ---------------------------------------------------------------- prefix / context
    async def _prefix(self, bot, message: discord.Message):
        prefix = cfg.PREFIX
        if message.guild:
            row = await self.db.one("SELECT prefix FROM guild_prefix WHERE guild_id=?", message.guild.id)
            if row:
                prefix = row["prefix"]
        return commands.when_mentioned_or(prefix)(bot, message)

    async def default_prefix(self, guild: discord.Guild | None) -> str:
        if guild:
            row = await self.db.one("SELECT prefix FROM guild_prefix WHERE guild_id=?", guild.id)
            if row:
                return row["prefix"]
        return cfg.PREFIX

    async def get_context(self, origin, *, cls=Ctx):
        return await super().get_context(origin, cls=cls)

    async def on_message(self, message: discord.Message) -> None:
        if message.author.bot or not message.content:
            return
        content = message.content
        # ".aihelp" always works, whatever the prefix is
        if content.lower().startswith((".aihelp", ".ai ")):
            rest = content[1:]
            message.content = (await self.default_prefix(message.guild)) + rest
        ctx = await self.get_context(message)
        if not ctx.valid and message.author.id in self.noprefix_ids:
            # no-prefix: the first word is a command name or alias -> run it as if the prefix was typed
            first = content.split(None, 1)[0].lower().strip()
            if first and self.get_command(first) is not None:
                message.content = (await self.default_prefix(message.guild)) + content
                ctx = await self.get_context(message)
        if ctx.valid:
            return await self.invoke(ctx)
        message.content = content
        ai = self.get_cog("AIAssistant")
        if ai is not None:
            try:
                await ai.handle_message(message)
            except Exception:
                log.exception("AI message hook failed")

    # ---------------------------------------------------------------- global check + errors
    async def _global_check(self, ctx: commands.Context) -> bool:
        if await self.svc.is_admin(ctx.author.id):
            return True
        if await self.svc.is_banned(ctx.author.id):
            raise Banned("You are banned from using this bot.")
        if await self.db.get("maintenance", "0") == "1":
            raise Maintenance("The bot is in maintenance mode. Please try again soon.")
        return True

    async def on_command_error(self, ctx: commands.Context, error: Exception) -> None:
        if isinstance(error, commands.CommandNotFound):
            return
        if isinstance(error, commands.CommandInvokeError):
            error = error.original
        if isinstance(error, (NotAdmin, NotOwner, Banned, Maintenance)):
            return await ctx.send(embed=T.warn_embed(str(error), "No access"))
        if isinstance(error, commands.CheckFailure):
            return await ctx.send(embed=T.warn_embed(str(error) or "You can't use this command here.", "No access"))
        if isinstance(error, commands.MissingRequiredArgument):
            return await ctx.send(embed=T.warn_embed(f"Missing `{error.param.name}`.\nUsage: `{ctx.clean_prefix}{ctx.command.qualified_name} {ctx.command.signature}`", "Missing argument"))
        if isinstance(error, commands.UserInputError):
            usage = f"\nUsage: `{ctx.clean_prefix}{ctx.command.qualified_name} {ctx.command.signature}`" if ctx.command else ""
            return await ctx.send(embed=T.warn_embed(f"{str(error) or 'Invalid input.'}{usage}", "Invalid input"))
        if isinstance(error, commands.CommandOnCooldown):
            return await ctx.send(embed=T.warn_embed(f"Slow down — try again in `{error.retry_after:.0f}s`.", "Cooldown"))
        if isinstance(error, commands.MissingPermissions):
            return await ctx.send(embed=T.warn_embed("You need: " + ", ".join(f"`{p}`" for p in error.missing_permissions), "Missing permissions"))
        if isinstance(error, commands.BotMissingPermissions):
            return await ctx.send(embed=T.warn_embed("I need: " + ", ".join(f"`{p}`" for p in error.missing_permissions), "I'm missing permissions"))
        if isinstance(error, commands.NoPrivateMessage):
            return await ctx.send(embed=T.warn_embed("This command only works in a server."))
        kind, text, _ = explain(error, f"command {ctx.command}")
        try:
            await ctx.send(embed=T.warn_embed(text) if kind == "warn" else T.err_embed(text))
        except discord.HTTPException:
            pass

    async def on_error(self, event_method: str, *args, **kwargs) -> None:
        log.exception("Unhandled error in event %s", event_method)

    # ---------------------------------------------------------------- lifecycle
    async def setup_hook(self) -> None:
        await self.db.init()
        await self.db.execute("DELETE FROM tunnels")
        T.EM.load(await self.db.all("SELECT key,value FROM emojis"))
        self.noprefix_ids = {r["user_id"] for r in await self.db.all("SELECT user_id FROM noprefix")}
        for ext in EXTENSIONS:
            try:
                await self.load_extension(ext)
            except Exception:
                log.exception("Failed to load %s (the bot keeps running without it)", ext)
        try:
            from web.server import start_web
            self.web_runner = await start_web(self)
            log.info("Dashboard listening on http://%s:%s", cfg.WEB_HOST, cfg.WEB_PORT)
        except Exception:
            log.exception("Dashboard failed to start (bot keeps running)")
        self.tree.on_error = self._tree_error
        try:
            if cfg.GUILD_IDS:
                for gid in cfg.GUILD_IDS:
                    self.tree.copy_global_to(guild=discord.Object(gid))
                    await self.tree.sync(guild=discord.Object(gid))
            else:
                await self.tree.sync()
        except Exception:
            log.exception("Slash command sync failed")
        self.expiry_loop.start()
        self.status_loop.start()

    async def _tree_error(self, interaction: discord.Interaction, error: app_commands.AppCommandError) -> None:
        err = getattr(error, "original", error)
        if isinstance(err, commands.CommandOnCooldown) or isinstance(error, app_commands.CommandOnCooldown):
            err = UserError(f"Slow down — try again in {getattr(err, 'retry_after', 5):.0f}s.")
        elif isinstance(err, (commands.CheckFailure, app_commands.CheckFailure)):
            err = UserError(str(err) or "You can't use this command here.")
        elif isinstance(err, (commands.UserInputError, app_commands.TransformerError)):
            err = UserError(str(err) or "Invalid input.")
        kind, text, _ = explain(err, "slash")
        em = T.warn_embed(text) if kind == "warn" else T.err_embed(text)
        try:
            if interaction.response.is_done():
                await interaction.followup.send(embed=em, ephemeral=True)
            else:
                await interaction.response.send_message(embed=em, ephemeral=True)
        except discord.HTTPException:
            pass

    async def on_ready(self) -> None:
        log.info("Logged in as %s (%s) • %s guilds • V%s", self.user, getattr(self.user, "id", "?"), len(self.guilds), VERSION)

    async def close(self) -> None:
        self.svc.stop_all_tunnels()
        if self.web_runner:
            try:
                await self.web_runner.cleanup()
            except Exception:
                pass
        await super().close()

    # ---------------------------------------------------------------- background loops (never die)
    @tasks.loop(minutes=2)
    async def status_loop(self) -> None:
        try:
            custom = await self.db.get("status_text", "")
            if custom:
                return await self.change_presence(activity=discord.Activity(type=discord.ActivityType.watching, name=custom))
            total = (await self.db.one("SELECT COUNT(*) AS c FROM vps"))["c"]
            if self._status_cycle is None:
                self._status_cycle = itertools.cycle([
                    lambda: f"{cfg.PREFIX}help • {total} VPS hosted", lambda: "ArizNodes VPS Deployer V7",
                    lambda: f"{len(self.guilds)} servers • {cfg.NODE_COUNT} nodes"])
            text = next(self._status_cycle)()
            await self.change_presence(activity=discord.Activity(type=discord.ActivityType.watching, name=text))
        except Exception:
            log.exception("status loop")

    @status_loop.before_loop
    async def _before_status(self) -> None:
        await self.wait_until_ready()

    @tasks.loop(minutes=5)
    async def expiry_loop(self) -> None:
        try:
            now = int(time.time())
            for v in await self.db.all("SELECT * FROM vps WHERE expires_at>0 AND status!='creating'"):
                left = v["expires_at"] - now
                try:
                    if left <= 0 and not v["suspended"]:
                        node = await self.svc.node(v["node_id"])
                        try:
                            await lxd.stop(node["remote"], v["container"], force=True)
                        except lxd.LXCError:
                            pass
                        await self.db.execute("UPDATE vps SET suspended=1, status='stopped' WHERE id=?", v["id"])
                        await self._dm(v["owner_id"], f"{T.e('off')} Your VPS **#{v['id']} {v['container']}** expired and was stopped. Run `-renew {v['id']}` within {cfg.GRACE_DAYS} days or it will be deleted.")
                    elif left <= -cfg.GRACE_DAYS * 86400:
                        await self._dm(v["owner_id"], f"{T.e('trash')} Your VPS **#{v['id']} {v['container']}** was deleted after the grace period.")
                        await self.svc.delete(v, 0)
                    elif 0 < left < 86400 and await self.db.get(f"autorenew:{v['id']}", "0") == "1" and await self.svc.is_premium(v["owner_id"]):
                        new = v["expires_at"] + cfg.DEFAULT_DAYS * 86400
                        await self.db.execute("UPDATE vps SET expires_at=?, warned=0 WHERE id=?", new, v["id"])
                        await self._dm(v["owner_id"], f"{T.e('gem')} Premium auto-renew extended **{v['container']}** until <t:{new}:F>.")
                    elif 0 < left < 86400 and not v["warned"]:
                        await self.db.execute("UPDATE vps SET warned=1 WHERE id=?", v["id"])
                        await self._dm(v["owner_id"], f"{T.e('warn')} Your VPS **#{v['id']} {v['container']}** expires <t:{v['expires_at']}:R>. Run `-renew {v['id']}` to extend it.")
                except Exception:
                    log.exception("expiry handling for #%s", v["id"])
            for s in await self.db.all("SELECT token FROM web_sessions WHERE expires<?", now):
                await self.db.execute("DELETE FROM web_sessions WHERE token=?", s["token"])
        except Exception:
            log.exception("expiry loop")

    @expiry_loop.before_loop
    async def _before_expiry(self) -> None:
        await self.wait_until_ready()

    async def notify_deployed(self, v: dict, by: int) -> bool:
        """DM the owner their credentials and write the log line. Used by the website deploy flow."""
        from .views import dm_credentials
        ok = await dm_credentials(self, v["owner_id"], v)
        await self.log_event(f"{T.e('rocket')} <@{by}> deployed **{v['container']}** (#{v['id']}) for <@{v['owner_id']}> from the website • `{v['os_key']}`")
        return ok

    async def log_event(self, text: str) -> None:
        """Post to the configured log channel (-setlog). Never raises."""
        try:
            cid = (await self.db.get("log_channel", "")).strip()
            if cid.isdigit():
                ch = self.get_channel(int(cid)) or await self.fetch_channel(int(cid))
                await ch.send(embed=T.embed(f"{T.e('eye')} ArizNodes log", text[:3500], "info"))
        except Exception:
            log.debug("log_event failed", exc_info=True)

    async def _dm(self, user_id: int, text: str) -> None:
        try:
            u = self.get_user(user_id) or await self.fetch_user(user_id)
            await u.send(embed=T.embed(f"{T.e('bell')} ArizNodes", text[:3900], "info"))
        except (discord.Forbidden, discord.HTTPException):
            pass


def main() -> None:
    setup_logging()
    if not cfg.TOKEN:
        print("DISCORD_TOKEN is missing. Run `ariznodes setup` (or edit the .env file) and add your bot token.")
        sys.exit(2)
    bot = ArizBot()
    try:
        bot.run(cfg.TOKEN, log_handler=None)
    except discord.LoginFailure:
        print("Discord rejected the bot token. Check DISCORD_TOKEN in your .env file.")
        sys.exit(3)
    except discord.PrivilegedIntentsRequired:
        print("Enable 'Message Content Intent' (and 'Server Members Intent') for your bot in the Discord Developer Portal (Bot tab), then restart.")
        sys.exit(4)
    sys.exit(bot.exit_code)


if __name__ == "__main__":
    main()
