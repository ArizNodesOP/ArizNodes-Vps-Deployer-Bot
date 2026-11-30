"""Emoji & NQN: animated custom emojis for the whole bot, with no Nitro needed.

How it works
  * `-nqn_setup` (admin) uploads the built-in animated emoji pack (GIF) to THIS server. Bots may upload animated
    emojis without Nitro. The bot then uses them in every message (`<a:name:id>` format).
  * You can also point any key at an emoji of your own: `-setemoji rocket <a:myrocket:1234567890>`.
  * NQN-style `:name:` typing: if the NQN bot is in the server, members can type `:az_rocket:` and NQN renders it
    (NQN only works with emojis from servers it shares with you, which is exactly what `-nqn_setup` creates).
"""
from __future__ import annotations

import asyncio
import io
import json
import re

import discord

from .. import emojigen
from .. import ui as T
from ..base import AzCog, admin_only, cmd
from ..core import UserError
from ..pages import ask

CATEGORIES = emojigen.CATEGORIES
EMOJI_RE = re.compile(r"^<a?:\w{2,32}:\d{15,25}>$")


def pack_keys() -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for key, pack in emojigen.KEY_TO_PACK.items():
        out.setdefault(pack, []).append(key)
    return out


def has_manage_emojis(guild: discord.Guild) -> bool:
    p = guild.me.guild_permissions
    return bool(getattr(p, "manage_expressions", False) or getattr(p, "manage_emojis_and_stickers", False) or getattr(p, "manage_emojis", False))


class Emoji(AzCog):
    category, icon, order = "Emoji & NQN", "✨", 7

    @cmd("nqn_setup", "Admin: install the animated emoji pack (uses every server I'm in, no Nitro needed).", ["nqnsetup", "nqn", "emojisetup"])
    @admin_only()
    async def nqn_setup(self, ctx, *, category: str = "all"):
        if not emojigen.available():
            raise UserError("Pillow isn't installed on the host, so I can't generate the emojis. Run `ariznodes update-deps` (or `pip install pillow`).")
        want_keys = set(sum(CATEGORIES.values(), [])) if category.lower() == "all" else set(
            sum((v for k, v in CATEGORIES.items() if k.lower() == category.lower()), []))
        if not want_keys:
            raise UserError("Unknown category. Use one of: " + ", ".join(f"`{c}`" for c in CATEGORIES) + " or `all`.")
        wanted = {pack: keys for pack, keys in pack_keys().items() if want_keys & set(keys)}
        # bots can use an emoji from ANY server they are in, so reuse what exists everywhere first
        found: dict[str, discord.Emoji] = {}
        for g in self.bot.guilds:
            for e in g.emojis:
                if e.name.startswith("az_") and e.animated:
                    found.setdefault(e.name, e)
        mine = [ctx.guild] if ctx.guild else []
        uploaders = mine + [g for g in sorted(self.bot.guilds, key=lambda g: -(g.emoji_limit - sum(1 for e in g.emojis if e.animated))) if g not in mine]
        uploaders = [g for g in uploaders if has_manage_emojis(g)]
        room = {g.id: max(0, g.emoji_limit - sum(1 for e in g.emojis if e.animated)) for g in uploaders}
        used: dict[str, int] = {}
        added, reused, failed = [], [], []
        async with ctx.working("Installing animated emojis", f"{len(wanted)} emojis to place") as w:
            for i, (pack, keys) in enumerate(sorted(wanted.items()), 1):
                emoji = found.get(pack)
                if emoji is not None:
                    reused.append(pack)
                else:
                    target = next((g for g in uploaders if room[g.id] > 0), None)
                    if target is None:
                        failed.append(f"{pack} (no server with a free animated slot + Manage Expressions)")
                        continue
                    try:
                        gif = await asyncio.to_thread(emojigen.make_gif, pack)
                        emoji = await target.create_custom_emoji(name=pack, image=gif, reason=f"ArizNodes nqn_setup by {ctx.author}")
                        room[target.id] -= 1
                        used[target.name] = used.get(target.name, 0) + 1
                        added.append(pack)
                        await asyncio.sleep(1.2)  # stay far below Discord's emoji upload rate limit
                    except discord.HTTPException as exc:
                        failed.append(f"{pack} ({str(exc)[:60]})")
                        continue
                for key in keys:
                    await self.db.execute("INSERT OR REPLACE INTO emojis(key,value) VALUES(?,?)", key, str(emoji))
                if i % 6 == 0:
                    await w.update(f"{i}/{len(wanted)} placed • {len(added)} uploaded…")
            T.EM.load(await self.db.all("SELECT key,value FROM emojis"))
            await self.db.audit(ctx.author.id, "nqn_setup", f"added={len(added)} reused={len(reused)} failed={len(failed)}")
            text = (f"{T.e('check')} **{len(added)}** uploaded • **{len(reused)}** reused • **{len(failed)}** skipped\n"
                    f"The whole bot now uses animated emojis {T.e('rocket')} {T.e('bolt')} {T.e('crown')} {T.e('star')}")
            if used:
                text += "\n\n**Uploaded to:**\n" + "\n".join(f"• {n}: `{c}`" for n, c in used.items())
            if failed:
                text += ("\n\n**Skipped:**\n" + "\n".join(f"• {f}" for f in failed[:8])
                         + f"\n\n-# Discord allows only 50 animated emojis per server (100/150/250 with boosts). The pack has {len(emojigen.PACK)}; "
                           "add the bot to a second server (with Manage Expressions) and run this command again.")
            text += f"\n\n-# NQN tip: members can type `:az_rocket:` with the NQN bot in the server. See `{ctx.clean_prefix}nqn_guide`."
            await w.done(T.embed(f"{T.e('party')} Animated emoji setup finished", text, "ok" if not failed else "warn"))

    @cmd("nqn_remove", "Admin: remove the animated pack from this server and go back to normal emojis.", ["nqnremove", "emojiremove"])
    @admin_only()
    async def nqn_remove(self, ctx):
        mine = [e for g in self.bot.guilds for e in g.emojis if e.name.startswith("az_")]
        if not await ask(ctx, f"Delete **{len(mine)}** `az_*` emojis from every server I'm in and reset the bot to default emojis?", "Remove emojis"):
            return
        for e in mine:
            try:
                await e.delete(reason="ArizNodes -nqn_remove")
                await asyncio.sleep(0.5)
            except discord.HTTPException:
                pass
        await self.db.execute("DELETE FROM emojis")
        T.EM.load([])
        await ctx.ok(f"Removed **{len(mine)}** emojis. The bot uses normal emojis again.", "Reset")

    @cmd("nqn_status", "Is the animated pack installed? What does each key use?", ["nqnstatus", "emojistatus"])
    async def nqn_status(self, ctx):
        n = len(T.EM.custom)
        sample = " ".join(T.e(k) for k in ("spinner", "check", "rocket", "server", "bolt", "lock", "globe", "crown", "star", "on"))
        have = len({e.name for g in self.bot.guilds for e in g.emojis if e.name.startswith("az_")})
        await ctx.card(f"{T.e('star')} Animated emoji status", f"**{n}** keys use custom emojis • **{have}** `az_*` emojis found in my servers\n\n{sample}\n\n"
                       + ("*Run `-nqn_setup` (admin) to turn them on.*" if not n else "*Animated emojis are active.*"), "info")

    @cmd("nqn_guide", "How animated emojis and NQN work with this bot.", ["nqnguide", "emojiguide"])
    async def nqn_guide(self, ctx):
        p = ctx.clean_prefix
        await ctx.card(f"{T.e('party')} Animated emojis & NQN", T.bi("Nitro-style emojis for everyone"), "info", [
            ("1 • Install the pack", f"An admin runs `{p}nqn_setup`. I upload {len(emojigen.PACK)} animated emojis (`az_*`) and use them everywhere.", False),
            ("2 • Format", "Animated emoji: `<a:name:ID>` • Static emoji: `<:name:ID>`\nThe ID is a 17–19 digit number.", False),
            ("3 • Use your own", f"`{p}setemoji rocket <a:myrocket:123456789012345678>` — any emoji from a server I'm in works.", False),
            ("4 • With NQN", "Add the NQN bot to the server. Members type `:az_rocket:` and NQN replaces it with the animated emoji.", False),
            ("5 • Reset", f"`{p}resetemoji <key>` or `{p}nqn_remove`", False)])

    @cmd("emojis", "List every emoji slot by category (and what it currently shows).", ["emojilist", "emojikeys"])
    async def emojis(self, ctx):
        fields = [(f"{cat}", " ".join(f"{T.e(k)} `{k}`" for k in keys), False) for cat, keys in CATEGORIES.items()]
        await ctx.card(f"{T.e('star')} Emoji slots", f"Change one with `{ctx.clean_prefix}setemoji <key> <emoji>`", "info", fields)

    @cmd("emojipreview", "Preview one animated emoji from the pack → -emojipreview <key>", ["emojigif"])
    async def emojipreview(self, ctx, key: str = "rocket"):
        pack = emojigen.KEY_TO_PACK.get(key.lower())
        if not pack or not emojigen.available():
            raise UserError("Unknown key. See `-emojis`.")
        gif = await asyncio.to_thread(emojigen.make_gif, pack)
        await ctx.send(file=discord.File(io.BytesIO(gif), filename=f"{pack}.gif"))

    @cmd("emojisheet", "Show a picture of the whole animated emoji pack.", ["emojigrid", "emojiall"])
    async def emojisheet(self, ctx):
        if not emojigen.available():
            raise UserError("Pillow isn't installed on the host.")
        from PIL import Image
        names = sorted(emojigen.PACK)
        cols = 14
        sheet = Image.new("RGB", (cols * 100, ((len(names) + cols - 1) // cols) * 100), (32, 34, 37))
        for i, n in enumerate(names):
            im = Image.open(io.BytesIO(await asyncio.to_thread(emojigen.make_gif, n)))
            sheet.paste(im.convert("RGB"), ((i % cols) * 100 + 2, (i // cols) * 100 + 2))
        buf = io.BytesIO()
        sheet.save(buf, "PNG")
        buf.seek(0)
        await ctx.send(embed=T.embed(f"{T.e('star')} Emoji pack • {len(names)} animated emojis", "Install them with `nqn_setup`.", "info"),
                       file=discord.File(buf, filename="ariznodes-emoji-pack.png"))

    @cmd("setemoji", "Admin: use your own emoji for a slot → -setemoji <key> <emoji>", ["emojiset"])
    @admin_only()
    async def setemoji(self, ctx, key: str, emoji: str):
        key = key.lower()
        if key not in T.DEFAULT_EMOJI:
            raise UserError("Unknown key. See `-emojis` for the list.")
        if not EMOJI_RE.match(emoji):
            raise UserError("Use the custom emoji format `<a:name:123456789012345678>` (animated) or `<:name:123456789012345678>`. "
                            "Type `\\:youremoji:` in Discord to copy it.")
        await self.db.execute("INSERT OR REPLACE INTO emojis(key,value) VALUES(?,?)", key, emoji)
        T.EM.load(await self.db.all("SELECT key,value FROM emojis"))
        await ctx.ok(f"`{key}` now shows {emoji}", "Emoji set")

    @cmd("resetemoji", "Admin: put one slot back to the default → -resetemoji <key>", ["emojireset"])
    @admin_only()
    async def resetemoji(self, ctx, key: str):
        await self.db.execute("DELETE FROM emojis WHERE key=?", key.lower())
        T.EM.load(await self.db.all("SELECT key,value FROM emojis"))
        await ctx.ok(f"`{key.lower()}` is back to {T.e(key.lower())}", "Emoji reset")

    @cmd("emojiexport", "Admin: export the emoji map as JSON.", ["emojibackup"])
    @admin_only()
    async def emojiexport(self, ctx):
        data = {r["key"]: r["value"] for r in await self.db.all("SELECT key,value FROM emojis")}
        await ctx.send(file=discord.File(io.BytesIO(json.dumps(data, indent=2).encode()), filename="ariznodes-emojis.json"))


async def setup(bot):
    await bot.add_cog(Emoji(bot))
