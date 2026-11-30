"""Fun & Games: dice, coin, 8ball, jokes, text effects, reactions."""
from __future__ import annotations

import random
import re
from typing import Optional

import discord

from .. import ui as T
from ..base import AzCog, cmd
from ..core import UserError

JOKES = [
    "Why do programmers prefer dark mode? Because light attracts bugs.",
    "There are 10 kinds of people: those who understand binary and those who don't.",
    "A SQL query walks into a bar, walks up to two tables and asks: “Can I join you?”",
    "I'd tell you a UDP joke, but you might not get it.",
    "Why did the container go to therapy? Too many unresolved dependencies.",
    "To understand recursion, you must first understand recursion.",
    "My code works and I don't know why. My code fails and I don't know why.",
    "A server's favourite music? Heavy metal… it's all about the racks.",
]
FACTS = [
    "The first computer bug was a real moth found in a relay of the Harvard Mark II in 1947.",
    "Linux powers the vast majority of the world's top supercomputers.",
    "The `@` sign was used in email for the first time in 1971.",
    "LXC containers share the host kernel, which is why they start in about a second.",
    "The first domain name ever registered was symbolics.com in 1985.",
    "Alpine Linux is so small that its base image is only a few megabytes.",
    "A “jiffy” in the Linux kernel is the time between two timer interrupts.",
]
QUOTES = [
    "“Talk is cheap. Show me the code.” — Linus Torvalds",
    "“Simplicity is prerequisite for reliability.” — Edsger W. Dijkstra",
    "“Premature optimization is the root of all evil.” — Donald Knuth",
    "“First, solve the problem. Then, write the code.” — John Johnson",
    "“Programs must be written for people to read.” — Harold Abelson",
]
BALL = ["It is certain.", "Without a doubt.", "Yes — definitely.", "Most likely.", "Signs point to yes.", "Ask again later.",
        "Cannot predict now.", "Don't count on it.", "My sources say no.", "Very doubtful."]
FLIP_MAP = dict(zip("abcdefghijklmnopqrstuvwxyz", "ɐqɔpǝɟƃɥᴉɾʞlɯuodbɹsʇnʌʍxʎz"))


def _target(ctx, member: Optional[discord.Member]) -> str:
    return member.display_name if member else "everyone"


class Fun(AzCog):
    category, icon, order = "Fun & Games", "🎲", 10

    @cmd("coinflip", "Flip a coin.", ["flipcoin", "coin"], hybrid=True)
    async def coinflip(self, ctx):
        await ctx.card("🪙 Coin flip", f"**{random.choice(['Heads', 'Tails'])}!**", "info")

    @cmd("dice", "Roll a six-sided die.", ["die"], hybrid=True)
    async def dice(self, ctx):
        await ctx.card("🎲 Dice", f"You rolled a **{random.randint(1, 6)}**", "info")

    @cmd("roll", "Roll dice → -roll 2d20", ["rolldice"], hybrid=True)
    async def roll(self, ctx, dice: str = "1d6"):
        m = re.fullmatch(r"(\d{1,2})d(\d{1,4})", dice.lower())
        if not m or int(m[1]) < 1 or int(m[2]) < 2:
            raise UserError("Use the NdM format, e.g. `2d20`.")
        rolls = [random.randint(1, int(m[2])) for _ in range(int(m[1]))]
        await ctx.card(f"🎲 {dice}", f"{', '.join(map(str, rolls))}\n**Total: {sum(rolls)}**", "info")

    @cmd("8ball", "Ask the magic 8-ball.", ["eightball", "ask"], hybrid=True)
    async def eightball(self, ctx, *, question: str):
        await ctx.card("🎱 Magic 8-ball", f"**Q:** {question[:200]}\n**A:** {random.choice(BALL)}", "info")

    @cmd("joke", "A nerdy joke.", ["jokes", "dadjoke"], hybrid=True)
    async def joke(self, ctx):
        await ctx.card("😂 Joke", T.bi(random.choice(JOKES)), "info")

    @cmd("fact", "A random tech fact.", ["funfact"], hybrid=True)
    async def fact(self, ctx):
        await ctx.card("💡 Did you know?", T.bi(random.choice(FACTS)), "info")

    @cmd("quote", "A programming quote.", ["wisdom"], hybrid=True)
    async def quote(self, ctx):
        await ctx.card("📜 Quote", T.bi(random.choice(QUOTES)), "info")

    @cmd("fortune", "Your fortune for today.", ["cookie"])
    async def fortune(self, ctx):
        await ctx.card("🥠 Fortune", T.bi(random.choice(["A bug you fix today saves a night next week.", "Your next deploy will be smooth.",
                                                         "Someone will thank you for your documentation.", "Backups are in your future — make one."])), "info")

    @cmd("choose", "Pick one → -choose pizza | burger | tacos", ["pick", "decide"])
    async def choose(self, ctx, *, options: str):
        opts = [o.strip() for o in re.split(r"[|,]", options) if o.strip()]
        if len(opts) < 2:
            raise UserError("Give at least two options separated by `|` or `,`.")
        await ctx.card("🤔 I choose…", f"**{random.choice(opts)[:200]}**", "info")

    @cmd("rps", "Rock paper scissors → -rps rock", ["rockpaperscissors"])
    async def rps(self, ctx, choice: str):
        mine = random.choice(["rock", "paper", "scissors"])
        you = choice.lower()
        if you not in ("rock", "paper", "scissors"):
            raise UserError("Choose rock, paper or scissors.")
        wins = {("rock", "scissors"), ("paper", "rock"), ("scissors", "paper")}
        res = "It's a draw!" if you == mine else ("You win! 🎉" if (you, mine) in wins else "I win! 😎")
        await ctx.card("✂️ Rock Paper Scissors", f"You: **{you}** • Me: **{mine}**\n**{res}**", "info")

    @cmd("guess", "Guess my number 1–10 → -guess 7", ["numbergame"])
    async def guess(self, ctx, number: int):
        n = random.randint(1, 10)
        await ctx.card("🔢 Guess", f"I picked **{n}**. " + ("**You got it!** 🎉" if number == n else "Not this time."), "info")

    @cmd("slap", "Slap someone (playfully).", ["smack"])
    async def slap(self, ctx, member: Optional[discord.Member] = None):
        await ctx.card("👋 Slap!", f"**{ctx.author.display_name}** slaps **{_target(ctx, member)}** with a wet fish 🐟", "info")

    @cmd("hug", "Hug someone.", ["cuddle"])
    async def hug(self, ctx, member: Optional[discord.Member] = None):
        await ctx.card("🤗 Hug!", f"**{ctx.author.display_name}** hugs **{_target(ctx, member)}** 💜", "info")

    @cmd("pat", "Pat someone.", ["headpat"])
    async def pat(self, ctx, member: Optional[discord.Member] = None):
        await ctx.card("🖐️ Pat pat", f"**{ctx.author.display_name}** pats **{_target(ctx, member)}**", "info")

    @cmd("highfive", "High-five someone.", ["hi5"])
    async def highfive(self, ctx, member: Optional[discord.Member] = None):
        await ctx.card("🙌 High five!", f"**{ctx.author.display_name}** high-fives **{_target(ctx, member)}**", "info")

    @cmd("ship", "Compatibility of two people.", ["love"])
    async def ship(self, ctx, a: discord.Member, b: Optional[discord.Member] = None):
        b = b or ctx.author
        pct = (a.id + b.id) % 101
        await ctx.card("💞 Ship", f"**{a.display_name}** × **{b.display_name}**\n{T.bar(pct, 10)} **{pct}%**", "info")

    @cmd("rate", "Rate anything out of 10.", ["rateit"])
    async def rate(self, ctx, *, thing: str):
        score = sum(map(ord, thing.lower())) % 11
        await ctx.card("⭐ Rating", f"**{thing[:100]}** gets **{score}/10**", "info")

    # ---- text effects
    @cmd("mock", "mOcK tExT.", ["spongebob"])
    async def mock(self, ctx, *, text: str):
        await ctx.send("".join(c.upper() if i % 2 else c.lower() for i, c in enumerate(text[:1900])), allowed_mentions=discord.AllowedMentions.none())

    @cmd("reverse", "Reverse text.", ["backwards"])
    async def reverse(self, ctx, *, text: str):
        await ctx.send(text[::-1][:1900], allowed_mentions=discord.AllowedMentions.none())

    @cmd("upper", "UPPERCASE text.", ["caps"])
    async def upper(self, ctx, *, text: str):
        await ctx.send(text.upper()[:1900], allowed_mentions=discord.AllowedMentions.none())

    @cmd("lower", "lowercase text.", ["small"])
    async def lower(self, ctx, *, text: str):
        await ctx.send(text.lower()[:1900], allowed_mentions=discord.AllowedMentions.none())

    @cmd("flip", "Flip text upside down.", ["upsidedown"])
    async def flip(self, ctx, *, text: str):
        await ctx.send("".join(FLIP_MAP.get(c, c) for c in text.lower()[::-1])[:1900], allowed_mentions=discord.AllowedMentions.none())

    @cmd("bigtext", "Turn text into big letters.", ["big", "regional"])
    async def bigtext(self, ctx, *, text: str):
        out = " ".join(f":regional_indicator_{c}:" if c.isalpha() and c.isascii() else ("   " if c == " " else c) for c in text.lower()[:60])
        await ctx.send(out)

    @cmd("binary", "Text to binary.", ["tobinary"])
    async def binary(self, ctx, *, text: str):
        await ctx.send(f"```{' '.join(f'{ord(c):08b}' for c in text[:100])}```")

    @cmd("clap", "Add 👏 between 👏 words.", ["clapify"])
    async def clap(self, ctx, *, text: str):
        await ctx.send(" 👏 ".join(text.split())[:1900], allowed_mentions=discord.AllowedMentions.none())

    @cmd("owo", "Owoify text.", ["uwu"])
    async def owo(self, ctx, *, text: str):
        out = re.sub(r"[rl]", "w", text.lower())
        out = re.sub(r"n([aeiou])", r"ny\1", out) + random.choice([" owo", " uwu", " >w<"])
        await ctx.send(out[:1900], allowed_mentions=discord.AllowedMentions.none())

    @cmd("spoiler", "Hide text in spoilers, letter by letter.", ["spoilertext"])
    async def spoiler(self, ctx, *, text: str):
        await ctx.send("".join(f"||{c}||" for c in text[:300]), allowed_mentions=discord.AllowedMentions.none())

    @cmd("wordcount", "Count words and characters.", ["wc"])
    async def wordcount(self, ctx, *, text: str):
        await ctx.ok(f"**{len(text.split())}** words • **{len(text)}** characters", "Count")

    @cmd("shrug", "¯\\_(ツ)_/¯", ["idk"])
    async def shrug(self, ctx):
        await ctx.send("¯\\_(ツ)_/¯")

    @cmd("tableflip", "(╯°□°)╯︵ ┻━┻", ["flipt"])
    async def tableflip(self, ctx):
        await ctx.send("(╯°□°)╯︵ ┻━┻")

    @cmd("unflip", "┬─┬ノ( º _ ºノ)", ["tablefix"])
    async def unflip(self, ctx):
        await ctx.send("┬─┬ノ( º _ ºノ)")

    @cmd("lenny", "( ͡° ͜ʖ ͡°)", ["lennyface"])
    async def lenny(self, ctx):
        await ctx.send("( ͡° ͜ʖ ͡°)")

    @cmd("compliment", "Give someone a compliment.", ["praise"])
    async def compliment(self, ctx, member: Optional[discord.Member] = None):
        c = random.choice(["writes code that actually works", "is a deployment wizard", "has excellent taste in operating systems",
                           "makes the whole server better", "is faster than a cached response"])
        await ctx.card("💐 Compliment", f"**{_target(ctx, member)}** {c}.", "info")


async def setup(bot):
    await bot.add_cog(Fun(bot))
