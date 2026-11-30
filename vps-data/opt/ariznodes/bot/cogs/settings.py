"""Settings: prefix, theme, default lifetime and size limits, log channel. Changes are saved and survive restarts."""
from __future__ import annotations

import discord

from .. import ui as T
from ..base import AzCog, admin_only, cmd
from ..config import cfg
from ..core import UserError

# attribute on cfg -> (min, max, label)
TUNABLE: dict[str, tuple[int, int, str]] = {
    "DEFAULT_DAYS": (1, 3650, "default lifetime (days)"), "GRACE_DAYS": (0, 60, "grace period (days)"),
    "MAX_VPS_PER_USER": (1, 100, "servers per user"), "MAX_RAM_GB": (1, 4096, "max RAM (GB)"),
    "MAX_CPU": (1, 512, "max vCPU"), "MAX_DISK_GB": (1, 100000, "max disk (GB)"),
    "PINGGY_MINUTES": (5, 720, "Pinggy tunnel length (minutes)"),
}
THEMES = {"purple": 0x7C5CFF, "blue": 0x3C8CFF, "green": 0x2ED573, "pink": 0xFF5FA2, "gold": 0xFFC048, "cyan": 0x2EC4E6, "red": 0xFF5263}


class Settings(AzCog):
    category, icon, order = "Settings", "⚙️", 6

    async def cog_load(self) -> None:
        """Apply saved overrides on startup."""
        for attr in TUNABLE:
            raw = await self.db.get(f"cfg.{attr}", "")
            if raw.lstrip("-").isdigit():
                setattr(cfg, attr, int(raw))
        theme = await self.db.get("theme", "")
        if theme in THEMES:
            T.KIND_COLOR["info"] = THEMES[theme]

    async def _set_int(self, ctx, attr: str, value: int) -> None:
        lo, hi, label = TUNABLE[attr]
        if not lo <= value <= hi:
            raise UserError(f"Value must be between {lo} and {hi}.")
        setattr(cfg, attr, value)
        await self.db.set(f"cfg.{attr}", str(value))
        await self.db.audit(ctx.author.id, f"set {attr}", str(value))
        await ctx.ok(f"{label.capitalize()} is now **{value}**.", "Setting saved")

    @cmd("settings", "Admin: show every setting.", ["config", "cfg"])
    @admin_only()
    async def settings(self, ctx):
        rows = [f"**{label}** — `{getattr(cfg, attr)}`   *(!{self._cmd_for(attr)})*" for attr, (_, _, label) in TUNABLE.items()]
        log_id = await self.db.get("log_channel", "")
        theme = await self.db.get("theme", "purple")
        await ctx.card(f"{T.e('gear')} Settings", "\n".join(rows), "info", [
            ("Prefix", f"`{await self.bot.default_prefix(ctx.guild)}`", True), ("Theme", theme, True),
            ("Log channel", f"<#{log_id}>" if log_id else "off", True), ("Website", cfg.DASH_URL, False)])

    @staticmethod
    def _cmd_for(attr: str) -> str:
        return {"DEFAULT_DAYS": "setdays", "GRACE_DAYS": "setgrace", "MAX_VPS_PER_USER": "setmaxvps", "MAX_RAM_GB": "setmaxram",
                "MAX_CPU": "setmaxcpu", "MAX_DISK_GB": "setmaxdisk", "PINGGY_MINUTES": "setpinggy"}[attr]

    @cmd("prefix", "Show the command prefix of this server.", ["myprefix"])
    async def prefix(self, ctx):
        p = await self.bot.default_prefix(ctx.guild)
        await ctx.ok(f"My prefix here is **{p}** — you can also mention me.", "Prefix")

    @cmd("setprefix", "Admin: change the prefix of this server → -setprefix <prefix>", ["prefixset"])
    @admin_only()
    async def setprefix(self, ctx, prefix: str):
        if ctx.guild is None:
            raise UserError("Run this inside a server.")
        if not 1 <= len(prefix) <= 5 or any(c.isspace() for c in prefix) or "@" in prefix or "`" in prefix:
            raise UserError("A prefix is 1–5 characters, no spaces, no `@` and no backtick.")
        await self.db.execute("INSERT OR REPLACE INTO guild_prefix(guild_id,prefix) VALUES(?,?)", ctx.guild.id, prefix)
        await ctx.ok(f"Prefix changed to **{prefix}**", "Prefix saved")

    @cmd("resetprefix", "Admin: go back to the default prefix.", ["prefixreset"])
    @admin_only()
    async def resetprefix(self, ctx):
        if ctx.guild:
            await self.db.execute("DELETE FROM guild_prefix WHERE guild_id=?", ctx.guild.id)
        await ctx.ok(f"Prefix is **{cfg.PREFIX}** again.", "Prefix reset")

    @cmd("theme", "Admin: change the accent colour → -theme <purple|blue|green|pink|gold|cyan|red>", ["colour", "accent"])
    @admin_only()
    async def theme(self, ctx, name: str = ""):
        name = name.lower()
        if name not in THEMES:
            raise UserError("Pick one of: " + ", ".join(f"`{t}`" for t in THEMES))
        T.KIND_COLOR["info"] = THEMES[name]
        await self.db.set("theme", name)
        await ctx.card(f"{T.e('star')} Theme: {name}", T.bi("This is how embeds look now."), "info")

    @cmd("setlog", "Admin: send deploy/delete events to a channel → -setlog #channel", ["logchannel"])
    @admin_only()
    async def setlog(self, ctx, channel: discord.TextChannel):
        await self.db.set("log_channel", str(channel.id))
        await channel.send(embed=T.embed(f"{T.e('check')} Logging enabled", "ArizNodes will post deploy and delete events here.", "ok"))
        await ctx.ok(f"Logging to {channel.mention}", "Log channel set")

    @cmd("clearlog", "Admin: stop logging to a channel.", ["nolog"])
    @admin_only()
    async def clearlog(self, ctx):
        await self.db.set("log_channel", "")
        await ctx.ok("Event logging is off.", "Log off")

    @cmd("setdays", "Admin: default lifetime of new servers → -setdays <days>", ["setlifetime"])
    @admin_only()
    async def setdays(self, ctx, days: int):
        await self._set_int(ctx, "DEFAULT_DAYS", days)

    @cmd("setgrace", "Admin: days between expiry and deletion → -setgrace <days>", ["setgraceperiod"])
    @admin_only()
    async def setgrace(self, ctx, days: int):
        await self._set_int(ctx, "GRACE_DAYS", days)

    @cmd("setmaxvps", "Admin: default servers per user → -setmaxvps <n>", ["setpervuser"])
    @admin_only()
    async def setmaxvps(self, ctx, amount: int):
        await self._set_int(ctx, "MAX_VPS_PER_USER", amount)

    @cmd("setmaxram", "Admin: biggest RAM a deploy may use (GB) → -setmaxram <gb>", ["maxram"])
    @admin_only()
    async def setmaxram(self, ctx, gb: int):
        await self._set_int(ctx, "MAX_RAM_GB", gb)

    @cmd("setmaxcpu", "Admin: most vCPU a deploy may use → -setmaxcpu <n>", ["maxcpu"])
    @admin_only()
    async def setmaxcpu(self, ctx, cores: int):
        await self._set_int(ctx, "MAX_CPU", cores)

    @cmd("setmaxdisk", "Admin: biggest disk a deploy may use (GB) → -setmaxdisk <gb>", ["maxdisk"])
    @admin_only()
    async def setmaxdisk(self, ctx, gb: int):
        await self._set_int(ctx, "MAX_DISK_GB", gb)

    @cmd("setpinggy", "Admin: Pinggy tunnel length in minutes → -setpinggy <minutes>", ["pinggytime"])
    @admin_only()
    async def setpinggy(self, ctx, minutes: int):
        await self._set_int(ctx, "PINGGY_MINUTES", minutes)


async def setup(bot):
    await bot.add_cog(Settings(bot))
