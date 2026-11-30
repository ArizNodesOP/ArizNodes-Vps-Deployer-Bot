"""Utility Plus, Fun Plus and Server Tools: more everyday commands. Network lookups only ever touch public hosts."""
from __future__ import annotations

import asyncio
import codecs
import ipaddress
import json
import math
import random
import re
import socket
import ssl
import time
import urllib.parse
from datetime import datetime, timezone
from typing import Optional
from zoneinfo import ZoneInfo

import aiohttp
import discord
from discord.ext import commands

from .. import ui as T
from ..base import AzCog, cmd
from ..core import UserError
from ..pages import Pages, ask, chunk_lines

HOST_RE = re.compile(r"^[A-Za-z0-9]([A-Za-z0-9.-]{0,251}[A-Za-z0-9])?$")


async def public_host(host: str) -> str:
    """Resolve and make sure the target is a public address (no scanning of the bot host's private network)."""
    host = host.strip().lower()
    if not HOST_RE.match(host):
        raise UserError("That isn't a valid host name or IP.")
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(host, None, type=socket.SOCK_STREAM)
    except socket.gaierror:
        raise UserError("I can't resolve that host.")
    for info in infos:
        if not ipaddress.ip_address(info[4][0]).is_global:
            raise UserError("For safety I only talk to public internet hosts.")
    return infos[0][4][0]


async def fetch_json(url: str, **kw):
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10), headers={"User-Agent": "ArizNodes-Bot"}) as s:
            async with s.get(url, **kw) as r:
                if r.status == 404:
                    raise UserError("Nothing found for that.")
                if r.status != 200:
                    raise UserError(f"The service answered HTTP {r.status}.")
                return await r.json(content_type=None)
    except (aiohttp.ClientError, asyncio.TimeoutError):
        raise UserError("The lookup service didn't answer. Try again later.")


MORSE = {"a": ".-", "b": "-...", "c": "-.-.", "d": "-..", "e": ".", "f": "..-.", "g": "--.", "h": "....", "i": "..", "j": ".---", "k": "-.-", "l": ".-..",
         "m": "--", "n": "-.", "o": "---", "p": ".--.", "q": "--.-", "r": ".-.", "s": "...", "t": "-", "u": "..-", "v": "...-", "w": ".--", "x": "-..-",
         "y": "-.--", "z": "--..", "0": "-----", "1": ".----", "2": "..---", "3": "...--", "4": "....-", "5": ".....", "6": "-....", "7": "--...", "8": "---..", "9": "----."}
UNITS = {  # factor to a base unit per family
    "length": {"mm": 0.001, "cm": 0.01, "m": 1, "km": 1000, "in": 0.0254, "ft": 0.3048, "yd": 0.9144, "mi": 1609.344},
    "mass": {"mg": 1e-6, "g": 0.001, "kg": 1, "t": 1000, "oz": 0.0283495, "lb": 0.453592},
    "data": {"b": 1, "kb": 1024, "mb": 1024 ** 2, "gb": 1024 ** 3, "tb": 1024 ** 4, "pb": 1024 ** 5},
    "time": {"s": 1, "min": 60, "h": 3600, "d": 86400, "w": 604800},
}
LOREM = ("lorem ipsum dolor sit amet consectetur adipiscing elit sed do eiusmod tempor incididunt ut labore et dolore magna aliqua ut enim ad minim "
         "veniam quis nostrud exercitation ullamco laboris nisi aliquip ex ea commodo consequat").split()


class UtilityPlus(AzCog):
    category, icon, order = "Utility Plus", "🧪", 15

    # ---- internet lookups
    @cmd("weather", "Current weather → -weather Berlin", ["wttr", "forecast"])
    async def weather(self, ctx, *, city: str):
        data = await fetch_json(f"https://wttr.in/{urllib.parse.quote(city[:60])}?format=j1")
        c = data["current_condition"][0]
        area = data.get("nearest_area", [{}])[0].get("areaName", [{"value": city}])[0]["value"]
        await ctx.card(f"🌤️ Weather • {area}", T.bi(c["weatherDesc"][0]["value"]), "info", [
            ("Temperature", f"{c['temp_C']}°C (feels {c['FeelsLikeC']}°C)", True), ("Humidity", f"{c['humidity']}%", True), ("Wind", f"{c['windspeedKmph']} km/h", True)])

    @cmd("crypto", "Crypto price in USD/EUR → -crypto bitcoin", ["cryptoprice", "price"])
    async def crypto(self, ctx, coin: str = "bitcoin"):
        cid = re.sub(r"[^a-z0-9-]", "", coin.lower())[:40]
        data = await fetch_json(f"https://api.coingecko.com/api/v3/simple/price?ids={cid}&vs_currencies=usd,eur&include_24hr_change=true")
        if cid not in data:
            raise UserError("Unknown coin id (use the full name, e.g. `bitcoin`, `ethereum`).")
        d = data[cid]
        await ctx.card(f"🪙 {cid.title()}", "", "info", [("USD", f"${d['usd']:,}", True), ("EUR", f"€{d['eur']:,}", True), ("24h", f"{d.get('usd_24h_change', 0):+.2f}%", True)])

    @cmd("define", "Dictionary definition → -define serendipity", ["dictionary", "meaning"])
    async def define(self, ctx, word: str):
        data = await fetch_json(f"https://api.dictionaryapi.dev/api/v2/entries/en/{urllib.parse.quote(word[:40])}")
        meanings = data[0]["meanings"][:3]
        lines = [f"**{m['partOfSpeech']}** — {m['definitions'][0]['definition']}" for m in meanings]
        await ctx.card(f"📖 {data[0]['word']}", "\n".join(lines), "info")

    @cmd("ipinfo", "Where is an IP or domain? → -ipinfo 1.1.1.1", ["geoip", "iplookup"])
    async def ipinfo(self, ctx, target: str):
        ip = await public_host(target)
        d = await fetch_json(f"http://ip-api.com/json/{ip}?fields=status,message,country,regionName,city,isp,org,as,timezone,query")
        if d.get("status") != "success":
            raise UserError(d.get("message", "No data."))
        await ctx.card(f"🌍 {d['query']}", "", "info", [("Location", f"{d['city']}, {d['regionName']}, {d['country']}", False), ("ISP", d["isp"], True), ("AS", d["as"], True), ("Time zone", d["timezone"], True)])

    @cmd("dnslookup", "Resolve a domain to IP addresses → -dnslookup example.com", ["resolve", "nslookup"])
    async def dnslookup(self, ctx, domain: str):
        if not HOST_RE.match(domain.lower()):
            raise UserError("That isn't a valid domain.")
        try:
            infos = await asyncio.get_running_loop().getaddrinfo(domain, None, type=socket.SOCK_STREAM)
        except socket.gaierror:
            raise UserError("No DNS answer for that name.")
        ips = sorted({i[4][0] for i in infos})
        await ctx.card(f"🔎 {domain}", "\n".join(f"`{i}`" for i in ips[:12]), "info")

    @cmd("qr", "Make a QR code → -qr https://example.com", ["qrcode"])
    async def qr(self, ctx, *, text: str):
        em = T.embed("🔳 QR code", f"`{text[:200]}`", "info")
        em.set_image(url=f"https://api.qrserver.com/v1/create-qr-code/?size=300x300&data={urllib.parse.quote(text[:500])}")
        await ctx.send(embed=em)

    @cmd("github", "GitHub user or repo → -github torvalds/linux", ["gh"])
    async def github(self, ctx, target: str):
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,60}(/[A-Za-z0-9_.-]{1,100})?", target):
            raise UserError("Use `user` or `user/repo`.")
        d = await fetch_json(f"https://api.github.com/{'repos' if '/' in target else 'users'}/{target}")
        if "/" in target:
            await ctx.card(f"🐙 {d['full_name']}", d.get("description") or "—", "info", [("Stars", f"⭐ {d['stargazers_count']:,}", True), ("Forks", f"{d['forks_count']:,}", True), ("Language", d.get("language") or "—", True), ("Link", d["html_url"], False)])
        else:
            await ctx.card(f"🐙 {d['login']}", d.get("bio") or "—", "info", [("Repos", str(d["public_repos"]), True), ("Followers", f"{d['followers']:,}", True), ("Link", d["html_url"], False)])

    @cmd("pypi", "Latest version of a Python package → -pypi requests", ["pip"])
    async def pypi(self, ctx, package: str):
        d = (await fetch_json(f"https://pypi.org/pypi/{urllib.parse.quote(package[:60])}/json"))["info"]
        await ctx.card(f"🐍 {d['name']} {d['version']}", d.get("summary") or "—", "info", [("Install", f"`pip install {d['name']}`", False)])

    @cmd("npmpkg", "Latest version of an npm package → -npmpkg express", ["npminfo"])
    async def npmpkg(self, ctx, package: str):
        d = await fetch_json(f"https://registry.npmjs.org/{urllib.parse.quote(package[:60], safe='@/')}/latest")
        await ctx.card(f"📦 {d['name']} {d['version']}", d.get("description") or "—", "info", [("Install", f"`npm i {d['name']}`", False)])

    @cmd("mcstatus", "Minecraft server status → -mcstatus play.example.com", ["minecraft", "mcserver"])
    async def mcstatus(self, ctx, host: str):
        await public_host(host.split(":")[0])
        d = await fetch_json(f"https://api.mcsrvstat.us/3/{urllib.parse.quote(host[:100])}")
        if not d.get("online"):
            return await ctx.warn(f"`{host}` is offline or unreachable.", "Server offline")
        await ctx.card(f"⛏️ {host}", "\n".join(d.get("motd", {}).get("clean", [])[:2]) or "online", "ok", [
            ("Players", f"{d['players']['online']}/{d['players']['max']}", True), ("Version", str(d.get("version", "?")), True)])

    # ---- network checks (public hosts only)
    @cmd("portcheck", "Is a TCP port open? → -portcheck example.com 443", ["checkport"])
    async def portcheck(self, ctx, host: str, port: int):
        if not 1 <= port <= 65535:
            raise UserError("Port must be 1–65535.")
        ip = await public_host(host)
        t0 = time.monotonic()
        try:
            _, w = await asyncio.wait_for(asyncio.open_connection(ip, port), 5)
            w.close()
            await ctx.ok(f"`{host}:{port}` is **open** ({(time.monotonic() - t0) * 1000:.0f} ms).", "Port open")
        except (OSError, asyncio.TimeoutError):
            await ctx.warn(f"`{host}:{port}` is **closed or filtered**.", "Port closed")

    @cmd("tcpping", "TCP connect time to a host:port → -tcpping example.com 443", ["pinghost"])
    async def tcpping(self, ctx, host: str, port: int = 443):
        ip = await public_host(host)
        times = []
        for _ in range(4):
            t0 = time.monotonic()
            try:
                _, w = await asyncio.wait_for(asyncio.open_connection(ip, port), 4)
                w.close()
                times.append((time.monotonic() - t0) * 1000)
            except (OSError, asyncio.TimeoutError):
                pass
        if not times:
            raise UserError("No answer on that port.")
        await ctx.card(f"🏓 {host}:{port}", f"min `{min(times):.0f} ms` • avg `{sum(times) / len(times):.0f} ms` • max `{max(times):.0f} ms` • {len(times)}/4 answered", "info")

    @cmd("httpcheck", "Status code and response time of a URL → -httpcheck https://example.com", ["siteup", "isup"])
    async def httpcheck(self, ctx, url: str):
        u = urllib.parse.urlparse(url if "://" in url else "https://" + url)
        if u.scheme not in ("http", "https") or not u.hostname:
            raise UserError("Give an http(s) URL.")
        await public_host(u.hostname)
        t0 = time.monotonic()
        try:
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10)) as s:
                async with s.head(u.geturl(), allow_redirects=False) as r:
                    ms = (time.monotonic() - t0) * 1000
                    await ctx.card(f"{'🟢' if r.status < 400 else '🔴'} {u.hostname}", f"HTTP **{r.status}** in `{ms:.0f} ms`", "ok" if r.status < 400 else "warn",
                                   [("Server", r.headers.get("Server", "—"), True), ("Location", r.headers.get("Location", "—")[:100], True)])
        except (aiohttp.ClientError, asyncio.TimeoutError):
            await ctx.warn(f"`{u.hostname}` did not answer.", "Down?")

    @cmd("sslcheck", "When does a site's TLS certificate expire? → -sslcheck example.com", ["certcheck"])
    async def sslcheck(self, ctx, domain: str):
        ip = await public_host(domain)
        try:
            _, w = await asyncio.wait_for(asyncio.open_connection(ip, 443, ssl=ssl.create_default_context(), server_hostname=domain), 6)
        except (OSError, asyncio.TimeoutError, ssl.SSLError) as exc:
            raise UserError(f"TLS failed: {type(exc).__name__}")
        cert = w.get_extra_info("peercert")
        w.close()
        end = int(ssl.cert_time_to_seconds(cert["notAfter"]))
        issuer = dict(x[0] for x in cert["issuer"]).get("organizationName", "?")
        days = (end - int(time.time())) // 86400
        await ctx.card(f"🔒 {domain}", f"Expires <t:{end}:R> (**{days}** days)", "ok" if days > 14 else "warn", [("Issuer", issuer, True)])

    # ---- converters & text tools
    @cmd("cidr", "Subnet calculator → -cidr 192.168.1.0/24", ["subnet"])
    async def cidr(self, ctx, network: str):
        try:
            n = ipaddress.ip_network(network, strict=False)
        except ValueError:
            raise UserError("Use CIDR notation like `10.0.0.0/24`.")
        await ctx.card(f"🧮 {n}", "", "info", [("Netmask", str(n.netmask), True), ("Addresses", f"{n.num_addresses:,}", True), ("First", str(n.network_address), True),
                                                ("Last", str(n.broadcast_address if n.version == 4 else n[-1]), True)])

    @cmd("convert", "Convert units → -convert 10 km mi (length, mass, data, time, temp)", ["unit", "units"])
    async def convert(self, ctx, value: float, src: str, dst: str):
        s, d = src.lower(), dst.lower()
        if {s, d} <= {"c", "f", "k"}:
            c = value if s == "c" else (value - 32) * 5 / 9 if s == "f" else value - 273.15
            out = c if d == "c" else c * 9 / 5 + 32 if d == "f" else c + 273.15
        else:
            fam = next((f for f in UNITS.values() if s in f and d in f), None)
            if not fam:
                raise UserError("Units must be in the same family: " + ", ".join(", ".join(f) for f in UNITS.values()) + ", c/f/k")
            out = value * fam[s] / fam[d]
        await ctx.card("🔁 Convert", f"**{value:g} {src}** = **{out:,.6g} {dst}**", "info")

    @cmd("tobase", "Convert a number between bases → -tobase ff 16 2", ["basecalc"])
    async def tobase(self, ctx, number: str, src: int = 10, dst: int = 2):
        if not (2 <= src <= 36 and 2 <= dst <= 36):
            raise UserError("Bases are 2–36.")
        try:
            n = int(number, src)
        except ValueError:
            raise UserError("That number isn't valid in the source base.")
        digits = "0123456789abcdefghijklmnopqrstuvwxyz"
        out, x = "", abs(n)
        while x:
            x, r = divmod(x, dst)
            out = digits[r] + out
        await ctx.card("🔢 Base conversion", f"`{number}` (base {src}) = `{('-' if n < 0 else '') + (out or '0')}` (base {dst})", "info")

    @cmd("rot13", "ROT13 encode/decode.", ["rot"])
    async def rot13(self, ctx, *, text: str):
        await ctx.card("🔤 ROT13", f"```{codecs.encode(text[:1500], 'rot13')}```", "info")

    @cmd("morse", "Text to morse code → -morse sos", ["tomorse"])
    async def morse(self, ctx, *, text: str):
        await ctx.card("📡 Morse", "```" + " ".join(MORSE.get(c, "/" if c == " " else "") for c in text.lower()[:300]) + "```", "info")

    @cmd("caesar", "Caesar cipher → -caesar 3 hello", ["shiftcipher"])
    async def caesar(self, ctx, shift: int, *, text: str):
        out = "".join(chr((ord(c) - (65 if c.isupper() else 97) + shift) % 26 + (65 if c.isupper() else 97)) if c.isalpha() and c.isascii() else c for c in text[:1500])
        await ctx.card(f"🔐 Caesar +{shift}", f"```{out}```", "info")

    @cmd("slugify", "Make a URL-friendly slug.", ["slug"])
    async def slugify(self, ctx, *, text: str):
        await ctx.card("🔗 Slug", f"`{re.sub(r'[^a-z0-9]+', '-', text.lower()).strip('-')[:100]}`", "info")

    @cmd("lorem", "Placeholder text → -lorem 30", ["ipsum"])
    async def lorem(self, ctx, words: int = 30):
        words = max(5, min(words, 150))
        await ctx.card("📝 Lorem ipsum", " ".join(random.choice(LOREM) for _ in range(words)).capitalize() + ".", "info")

    @cmd("jsonfmt", "Pretty-print JSON → -jsonfmt {\"a\":1}", ["prettyjson"])
    async def jsonfmt(self, ctx, *, text: str):
        try:
            out = json.dumps(json.loads(text), indent=2, ensure_ascii=False)
        except json.JSONDecodeError as exc:
            raise UserError(f"Invalid JSON: {exc.msg} (char {exc.pos})")
        await ctx.send(embed=T.embed("🧾 JSON", f"```json\n{out[:3800]}\n```", "info"))

    @cmd("cronhelp", "Explain a cron schedule → -cronhelp */5 * * * *", ["cron"])
    async def cronhelp(self, ctx, *, expr: str):
        f = expr.split()
        if len(f) != 5:
            raise UserError("A cron schedule has 5 fields: minute hour day-of-month month day-of-week.")
        names = ["minute", "hour", "day of month", "month", "day of week"]
        lines = [f"**{n}** `{v}` — " + ("every" if v == "*" else f"every {v[2:]}" if v.startswith("*/") else f"at {v}") for n, v in zip(names, f)]
        await ctx.card("⏰ Cron", "\n".join(lines), "info")

    @cmd("epoch", "Unix time ⇄ date → -epoch [1700000000 | 2026-01-01]", ["unixtime"])
    async def epoch(self, ctx, value: Optional[str] = None):
        if value is None:
            return await ctx.card("🕒 Now", f"`{int(time.time())}` • <t:{int(time.time())}:F>", "info")
        if value.lstrip("-").isdigit():
            ts = int(value)
            if not -62135596800 <= ts <= 253402300799:
                raise UserError("That timestamp is out of range.")
            return await ctx.card("🕒 Epoch", f"`{ts}` = <t:{ts}:F> = `{datetime.fromtimestamp(ts, timezone.utc).isoformat()}`", "info")
        try:
            d = datetime.fromisoformat(value).replace(tzinfo=timezone.utc)
        except ValueError:
            raise UserError("Use a number or an ISO date like `2026-12-31` or `2026-12-31T20:00`.")
        await ctx.card("🕒 Epoch", f"`{value}` UTC = `{int(d.timestamp())}`", "info")

    @cmd("countdown", "Time until a date → -countdown 2026-12-31 [20:00]", ["until"])
    async def countdown(self, ctx, date: str, at: str = "00:00"):
        try:
            d = datetime.fromisoformat(f"{date}T{at}").replace(tzinfo=timezone.utc)
        except ValueError:
            raise UserError("Use `YYYY-MM-DD` and optionally `HH:MM` (UTC).")
        await ctx.card("⏳ Countdown", f"<t:{int(d.timestamp())}:F> — <t:{int(d.timestamp())}:R>", "info")

    @cmd("worldtime", "Time in a city/zone → -worldtime Asia/Tokyo", ["tz", "clock"])
    async def worldtime(self, ctx, zone: str = "UTC"):
        try:
            now = datetime.now(ZoneInfo(zone))
        except Exception:
            raise UserError("Unknown zone. Use names like `Europe/Berlin` or `America/New_York`.")
        await ctx.card(f"🌐 {zone}", f"**{now:%H:%M:%S}** • {now:%A %d %B %Y}", "info")

    @cmd("pwcheck", "Rate the strength of a password idea (never stored) → -pwcheck <password>", ["passstrength"])
    async def pwcheck(self, ctx, *, password: str):
        try:
            await ctx.message.delete()
        except discord.HTTPException:
            pass
        pool = sum(n for ok, n in ((re.search(r"[a-z]", password), 26), (re.search(r"[A-Z]", password), 26), (re.search(r"\d", password), 10), (re.search(r"[^\w]", password), 32)) if ok)
        bits = len(password) * math.log2(pool) if pool else 0
        label = "weak" if bits < 40 else "okay" if bits < 60 else "strong" if bits < 80 else "excellent"
        await ctx.card("🔑 Password strength", f"**{label}** — about `{bits:.0f}` bits. Your message was deleted and nothing was saved.\n-# Tip: `genpass` makes a strong one.", "info")

    # ---- memos & AFK
    @cmd("memo", "Save a private memo → -memo buy milk", ["remember", "todo"])
    async def memo(self, ctx, *, text: str):
        n = (await self.db.one("SELECT COUNT(*) c FROM notes WHERE user_id=?", ctx.author.id))["c"]
        if n >= 50:
            raise UserError("You have 50 memos already. Delete some with `-delmemo`.")
        i = await self.db.execute("INSERT INTO notes(user_id,text,ts) VALUES(?,?,?)", ctx.author.id, text[:500], int(time.time()))
        await ctx.ok(f"Saved as `#{i}`.", "Memo saved")

    @cmd("memos", "List your memos.", ["mymemos", "todos"])
    async def memos(self, ctx):
        rows = await self.db.all("SELECT * FROM notes WHERE user_id=? ORDER BY id DESC LIMIT 50", ctx.author.id)
        await Pages(ctx.author.id, f"📝 Your memos ({len(rows)})", chunk_lines([f"`#{r['id']}` <t:{r['ts']}:R> — {r['text']}" for r in rows] or ["*No memos yet.*"])).send(ctx)

    @cmd("delmemo", "Delete a memo → -delmemo <id>", ["rmmemo"])
    async def delmemo(self, ctx, memo_id: int):
        r = await self.db.one("SELECT id FROM notes WHERE id=? AND user_id=?", memo_id, ctx.author.id)
        if not r:
            raise UserError("That isn't one of your memos.")
        await self.db.execute("DELETE FROM notes WHERE id=?", memo_id)
        await ctx.ok("Deleted.", "Memo removed")

    @cmd("afk", "Set yourself AFK: people who mention you get told → -afk lunch", ["away"])
    async def afk(self, ctx, *, reason: str = "AFK"):
        await self.db.execute("INSERT OR REPLACE INTO afk(user_id,reason,ts) VALUES(?,?,?)", ctx.author.id, reason[:100], int(time.time()))
        await ctx.ok(f"You're AFK: {reason[:100]}", "AFK on")

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.author.bot or not message.guild:
            return
        ctx_prefix = await self.bot.default_prefix(message.guild)
        if message.content.lower().startswith((ctx_prefix + "afk", ctx_prefix + "away")):
            return
        if await self.db.one("SELECT 1 FROM afk WHERE user_id=?", message.author.id):
            await self.db.execute("DELETE FROM afk WHERE user_id=?", message.author.id)
            await message.channel.send(embed=T.ok_embed(f"Welcome back {message.author.mention}, AFK removed.", "AFK off"), delete_after=6)
        for m in message.mentions[:3]:
            r = await self.db.one("SELECT * FROM afk WHERE user_id=?", m.id)
            if r:
                await message.channel.send(embed=T.warn_embed(f"**{m.display_name}** is AFK: {r['reason']} (<t:{r['ts']}:R>)", "AFK"), delete_after=10)


TRIVIA = [
    ("Which planet is known as the Red Planet?", ["Mars", "Venus", "Jupiter", "Mercury"]), ("What does CPU stand for?", ["Central Processing Unit", "Computer Personal Unit", "Core Power Utility", "Central Program Updater"]),
    ("Which kernel powers Linux distributions?", ["Linux", "NT", "Darwin", "Mach"]), ("What is the default SSH port?", ["22", "21", "80", "443"]),
    ("Which language is discord.py written in?", ["Python", "Java", "Go", "Rust"]), ("How many bits are in a byte?", ["8", "4", "16", "32"]),
    ("What does DNS translate?", ["Domain names to IP addresses", "Emails to phones", "Files to folders", "Ports to protocols"]), ("What is 7 × 8?", ["56", "54", "48", "64"]),
    ("Which command lists files in Linux?", ["ls", "cd", "pwd", "cat"]), ("What does LXC stand for?", ["Linux Containers", "Light eXecution Cloud", "Local XML Config", "Linux Xen Core"]),
    ("Which HTTP status means 'Not Found'?", ["404", "200", "500", "301"]), ("What is the capital of Japan?", ["Tokyo", "Kyoto", "Osaka", "Seoul"]),
]
RIDDLES = [("What has keys but can't open locks?", "a keyboard"), ("What gets wetter the more it dries?", "a towel"), ("What has a head and a tail but no body?", "a coin"),
           ("What can travel the world while staying in a corner?", "a stamp"), ("The more you take, the more you leave behind. What are they?", "footsteps")]
WYR = ["be able to fly or be invisible?", "have unlimited RAM or unlimited disk?", "never use SSH again or never use a browser again?", "always have 1 ms ping or 10 Gbit speed?",
       "debug in production or write docs for everything?", "live without music or without movies?"]
TRUTHS = ["What was your first computer?", "What's the weirdest thing you've googled this week?", "Which app do you open most?", "What's a skill you wish you had?"]
DARES = ["Change your nickname to something silly for 10 minutes.", "Send the last emoji you used 5 times.", "Say something nice about the person above you.", "Write a haiku about servers."]
JOKES = ["Why do programmers prefer dark mode? Because light attracts bugs.", "There are 10 types of people: those who understand binary and those who don't.",
         "A SQL query walks into a bar, walks up to two tables and asks: 'Can I join you?'", "!false — it's funny because it's true."]
PICKUPS = ["Are you a server? Because you've got my full uptime.", "Is your name Wi-Fi? I'm feeling a connection.", "You must be a 200 OK — you make everything better."]
COMPLIMENTS = ["You have excellent taste in servers.", "Your uptime is inspiring.", "You make this community better.", "Great energy today!"]
ROASTS = ["You're the reason we have rate limits.", "Your code runs on hope and coffee.", "You'd lose a ping contest to a pigeon."]
CATFACTS = ["Cats sleep 12–16 hours a day.", "A group of cats is called a clowder.", "Cats can rotate their ears 180 degrees."]
DOGFACTS = ["Dogs' noses are wet to help absorb scent.", "A dog's sense of smell is up to 100,000× stronger than ours.", "Puppies are born deaf."]
SIGNS = {"aries": "Bold moves pay off today.", "taurus": "Patience wins; a server stays up for you.", "gemini": "Talk it out — a good chat fixes the bug.", "cancer": "Back up before you leap.",
         "leo": "Shine — someone is watching your deploy.", "virgo": "Details matter; check the logs.", "libra": "Balance load, balance life.", "scorpio": "A hidden fix reveals itself.",
         "sagittarius": "Try something new today.", "capricorn": "Steady work compounds.", "aquarius": "An idea from a stranger helps.", "pisces": "Trust your instincts, then verify."}
SLOT = ["🍒", "🍋", "🍇", "🔔", "💎", "7️⃣"]


class FunPlus(AzCog):
    category, icon, order = "Fun Plus", "🎉", 16

    @cmd("slotmachine", "Spin the slot machine.", ["slot", "spin"])
    async def slotmachine(self, ctx):
        r = [random.choice(SLOT) for _ in range(3)]
        res = "💥 **JACKPOT!**" if len(set(r)) == 1 else "✨ Two of a kind!" if len(set(r)) == 2 else "Nothing this time."
        await ctx.card("🎰 Slots", f"# {' '.join(r)}\n{res}", "ok" if len(set(r)) < 3 else "info")

    @cmd("roulette", "Bet on red, black or green → -roulette red", ["rl"])
    async def roulette(self, ctx, color: str = "red"):
        color = color.lower()
        if color not in ("red", "black", "green"):
            raise UserError("Pick `red`, `black` or `green`.")
        n = random.randint(0, 36)
        out = "green" if n == 0 else "red" if n % 2 else "black"
        await ctx.card("🎡 Roulette", f"The ball lands on **{n} ({out})**. " + ("🎉 You win!" if out == color else "You lose."), "ok" if out == color else "warn")

    @cmd("wyr", "Would you rather…?", ["wouldyourather"])
    async def wyr(self, ctx):
        await ctx.card("🤔 Would you rather", f"…{random.choice(WYR)}", "info")

    @cmd("truth", "A truth question.", ["tod_truth"])
    async def truth(self, ctx):
        await ctx.card("🫣 Truth", random.choice(TRUTHS), "info")

    @cmd("dare", "A dare.", ["tod_dare"])
    async def dare(self, ctx):
        await ctx.card("😈 Dare", random.choice(DARES), "info")

    @cmd("riddle", "A riddle — answer within 30s.", ["puzzleme"])
    async def riddle(self, ctx):
        q, a = random.choice(RIDDLES)
        await ctx.card("🧩 Riddle", q + "\n-# You have 30 seconds…", "info")
        try:
            m = await self.bot.wait_for("message", timeout=30, check=lambda m: m.author == ctx.author and m.channel == ctx.channel)
        except asyncio.TimeoutError:
            return await ctx.warn(f"Time's up! It was **{a}**.", "Riddle")
        await (ctx.ok("Correct!", "Riddle solved") if a.split()[-1] in m.content.lower() else ctx.warn(f"Not quite — it was **{a}**.", "Riddle"))

    @cmd("pickup", "A (nerdy) pickup line.", ["flirt"])
    async def pickup(self, ctx):
        await ctx.card("💘 Pickup line", random.choice(PICKUPS), "info")

    @cmd("nerdjoke", "A programmer joke.", ["pun"])
    async def nerdjoke(self, ctx):
        await ctx.card("😄 Joke", random.choice(JOKES), "info")

    @cmd("kindword", "Give someone a kind word → -kindword @user", ["nicewords"])
    async def kindword(self, ctx, member: Optional[discord.Member] = None):
        await ctx.card("💜 Compliment", f"{(member or ctx.author).mention} — {random.choice(COMPLIMENTS)}", "ok")

    @cmd("roast", "A friendly roast → -roast @user", ["burn"])
    async def roast(self, ctx, member: Optional[discord.Member] = None):
        await ctx.card("🔥 Roast", f"{(member or ctx.author).mention} — {random.choice(ROASTS)}\n-# all in good fun", "warn")

    @cmd("catfact", "A cat fact.", ["cat"])
    async def catfact(self, ctx):
        await ctx.card("🐱 Cat fact", random.choice(CATFACTS), "info")

    @cmd("dogfact", "A dog fact.", ["dog"])
    async def dogfact(self, ctx):
        await ctx.card("🐶 Dog fact", random.choice(DOGFACTS), "info")

    @cmd("horoscope", "Your (very scientific) horoscope → -horoscope leo", ["zodiac"])
    async def horoscope(self, ctx, sign: str):
        s = sign.lower()
        if s not in SIGNS:
            raise UserError("Signs: " + ", ".join(SIGNS))
        await ctx.card(f"🔮 {s.title()}", SIGNS[s], "info")

    @cmd("emojify", "Turn text into big letter emojis.", ["bigletters"])
    async def emojify(self, ctx, *, text: str):
        out = " ".join(f":regional_indicator_{c}:" if c.isalpha() and c.isascii() else ("   " if c == " " else c) for c in text.lower()[:60])
        await ctx.send(embed=T.embed("🔠 Emojify", out[:3900], "info"))

    @cmd("zalgo", "C̷h̷a̷o̷s̷ text.", ["glitch"])
    async def zalgo(self, ctx, *, text: str):
        marks = [chr(c) for c in range(0x300, 0x36F)]
        await ctx.card("👾 Zalgo", "".join(c + "".join(random.choice(marks) for _ in range(random.randint(1, 4))) for c in text[:120]), "info")

    @cmd("vaporwave", "ＶＡＰＯＲＷＡＶＥ text.", ["aesthetic"])
    async def vaporwave(self, ctx, *, text: str):
        await ctx.card("🌴 Vaporwave", "".join(chr(ord(c) + 0xFEE0) if 33 <= ord(c) <= 126 else c for c in text[:200]), "info")

    @cmd("leet", "1337 speak.", ["leetspeak"])
    async def leet(self, ctx, *, text: str):
        await ctx.card("💾 Leet", text[:300].translate(str.maketrans("aeiostAEIOST", "431057431057")), "info")

    @cmd("guessnum", "Guess my number 1–50 (5 tries).", ["guessgame"])
    async def guessnum(self, ctx):
        n = random.randint(1, 50)
        await ctx.card("🔢 Guess the number", "I'm thinking of a number **1–50**. You have 5 tries — just type numbers.", "info")
        for left in range(4, -1, -1):
            try:
                m = await self.bot.wait_for("message", timeout=30, check=lambda m: m.author == ctx.author and m.channel == ctx.channel and m.content.strip().isdigit())
            except asyncio.TimeoutError:
                return await ctx.warn(f"Too slow! It was **{n}**.", "Game over")
            g = int(m.content)
            if g == n:
                return await ctx.ok(f"You got it — **{n}**!", "You win")
            await ctx.send(embed=T.embed("", f"{'Higher ⬆️' if g < n else 'Lower ⬇️'} • {left} tries left", "info"))
        await ctx.warn(f"Out of tries. It was **{n}**.", "Game over")

    @cmd("mathquiz", "Solve a quick sum in 15 seconds.", ["quickmath"])
    async def mathquiz(self, ctx):
        a, b, op = random.randint(3, 40), random.randint(3, 40), random.choice("+-*")
        ans = {"+": a + b, "-": a - b, "*": a * b}[op]
        await ctx.card("➗ Quick maths", f"**{a} {op} {b} = ?**", "info")
        try:
            m = await self.bot.wait_for("message", timeout=15, check=lambda m: m.author == ctx.author and m.channel == ctx.channel)
        except asyncio.TimeoutError:
            return await ctx.warn(f"Time's up — **{ans}**.", "Quick maths")
        await (ctx.ok("Correct!", "Quick maths") if m.content.strip() == str(ans) else ctx.warn(f"Nope — it was **{ans}**.", "Quick maths"))

    @cmd("trivia", "A multiple-choice question — answer A/B/C/D in 20s.", ["quiz"])
    async def trivia(self, ctx):
        q, opts = random.choice(TRIVIA)
        shuffled = opts[:]
        random.shuffle(shuffled)
        letters = "ABCD"
        await ctx.card("🧠 Trivia", f"**{q}**\n" + "\n".join(f"**{letters[i]}**) {o}" for i, o in enumerate(shuffled)) + "\n-# Type A, B, C or D", "info")
        try:
            m = await self.bot.wait_for("message", timeout=20, check=lambda m: m.author == ctx.author and m.channel == ctx.channel and m.content.strip().upper() in tuple(letters))
        except asyncio.TimeoutError:
            return await ctx.warn(f"Time's up! Answer: **{opts[0]}**", "Trivia")
        await (ctx.ok(f"Correct — **{opts[0]}**!", "Trivia") if shuffled[letters.index(m.content.strip().upper())] == opts[0] else ctx.warn(f"Wrong — the answer is **{opts[0]}**.", "Trivia"))

    @cmd("scramble", "Unscramble the word in 25s.", ["unscramble"])
    async def scramble(self, ctx):
        word = random.choice(["server", "docker", "kernel", "network", "console", "cluster", "storage", "gateway", "firewall", "terminal"])
        letters = list(word)
        while "".join(letters) == word:
            random.shuffle(letters)
        await ctx.card("🔀 Unscramble", f"**{''.join(letters).upper()}**", "info")
        try:
            m = await self.bot.wait_for("message", timeout=25, check=lambda m: m.author == ctx.author and m.channel == ctx.channel)
        except asyncio.TimeoutError:
            return await ctx.warn(f"Time's up — **{word}**.", "Unscramble")
        await (ctx.ok("Correct!", "Unscramble") if m.content.strip().lower() == word else ctx.warn(f"Nope — **{word}**.", "Unscramble"))

    @cmd("iq", "Measure someone's (totally real) IQ → -iq @user", ["iqtest"])
    async def iq(self, ctx, member: Optional[discord.Member] = None):
        m = member or ctx.author
        random.seed(m.id + int(time.time() // 86400))
        v = random.randint(70, 160)
        random.seed()
        await ctx.card("🧠 IQ", f"{m.mention}: **{v}** (today's reading)", "info")

    @cmd("hackme", "A very serious fake hacking sequence → -hackme @user", ["fakehack"])
    async def hackme(self, ctx, member: Optional[discord.Member] = None):
        m = member or ctx.author
        async with ctx.working("Hacking", f"target: {m.display_name}") as w:
            for step in ("Finding IP…", "Bypassing firewall…", "Reading 'secret' notes…", "Downloading cat pictures…"):
                await asyncio.sleep(1.2)
                await w.update(step)
            await w.done(T.ok_embed(f"{m.mention} was successfully hacked.\n-# (it's a joke — nothing happened)", "Hack complete"))

    @cmd("pickrole", "Randomly pick a member → -pickrole [@role]", ["randomuser", "picker"])
    async def pickrole(self, ctx, role: Optional[discord.Role] = None):
        pool = [m for m in (role.members if role else ctx.guild.members) if not m.bot] if ctx.guild else []
        if not pool:
            raise UserError("Nobody to pick from.")
        await ctx.card("🎯 Picked", random.choice(pool).mention, "ok")


def _can(guild: discord.Guild, me_perm: str) -> bool:
    return getattr(guild.me.guild_permissions, me_perm, False)


class ServerTools(AzCog):
    category, icon, order = "Server Tools", "🛠️", 17

    async def cog_check(self, ctx) -> bool:
        if ctx.guild is None:
            raise commands.NoPrivateMessage()
        return True

    # ---- welcome & autorole
    @cmd("setwelcome", "Set the welcome channel and message → -setwelcome #channel Welcome {user} to {server}!", ["welcome"])
    @commands.has_permissions(manage_guild=True)
    async def setwelcome(self, ctx, channel: discord.TextChannel, *, text: str = "Welcome {user} to **{server}**! 🎉"):
        await self.db.set(f"welcome:{ctx.guild.id}", f"{channel.id}|{text[:500]}")
        await ctx.ok(f"Welcome messages go to {channel.mention}.\nPlaceholders: `{{user}}` `{{server}}` `{{count}}`", "Welcome set")

    @cmd("welcomeoff", "Turn welcome messages off.", ["nowelcome"])
    @commands.has_permissions(manage_guild=True)
    async def welcomeoff(self, ctx):
        await self.db.set(f"welcome:{ctx.guild.id}", "")
        await ctx.ok("Welcome messages are off.", "Welcome off")

    @cmd("testwelcome", "Preview the welcome message.", ["welcometest"])
    @commands.has_permissions(manage_guild=True)
    async def testwelcome(self, ctx):
        await self._welcome(ctx.author, ctx.channel)

    async def _welcome(self, member: discord.Member, channel=None):
        raw = await self.db.get(f"welcome:{member.guild.id}", "")
        if not raw and channel is None:
            return
        cid, _, text = (raw or "0|Welcome {user}!").partition("|")
        ch = channel or member.guild.get_channel(int(cid or 0))
        if ch is None:
            return
        msg = text.replace("{user}", member.mention).replace("{server}", member.guild.name).replace("{count}", str(member.guild.member_count))
        em = T.embed(f"{T.e('party')} Welcome!", T.bi(msg), "ok")
        em.set_thumbnail(url=member.display_avatar.url)
        await ch.send(embed=em)

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member):
        try:
            await self._welcome(member)
            rid = await self.db.get(f"autorole:{member.guild.id}", "")
            if rid.isdigit():
                role = member.guild.get_role(int(rid))
                if role and role < member.guild.me.top_role:
                    await member.add_roles(role, reason="ArizNodes autorole")
        except Exception:
            pass

    @cmd("autorole", "Give new members a role automatically → -autorole @role", ["joinrole"])
    @commands.has_permissions(manage_roles=True)
    async def autorole(self, ctx, role: discord.Role):
        if role >= ctx.guild.me.top_role:
            raise UserError("That role is above mine — move my role up first.")
        await self.db.set(f"autorole:{ctx.guild.id}", str(role.id))
        await ctx.ok(f"New members get **{role.name}**.", "Autorole set")

    @cmd("autoroleoff", "Stop giving new members a role.", ["nojoinrole"])
    @commands.has_permissions(manage_roles=True)
    async def autoroleoff(self, ctx):
        await self.db.set(f"autorole:{ctx.guild.id}", "")
        await ctx.ok("Autorole is off.", "Autorole off")

    # ---- channels & roles
    @cmd("topic", "Set this channel's topic → -topic text", ["settopic"])
    @commands.has_permissions(manage_channels=True)
    @commands.bot_has_permissions(manage_channels=True)
    async def topic(self, ctx, *, text: str):
        await ctx.channel.edit(topic=text[:1000])
        await ctx.ok("Topic updated.", "Topic")

    @cmd("chrename", "Rename this channel → -chrename new-name", ["renamechannel"])
    @commands.has_permissions(manage_channels=True)
    @commands.bot_has_permissions(manage_channels=True)
    async def chrename(self, ctx, *, name: str):
        await ctx.channel.edit(name=re.sub(r"[^a-z0-9_-]+", "-", name.lower())[:90] or "channel")
        await ctx.ok("Channel renamed.", "Renamed")

    @cmd("createchannel", "Create a text channel → -createchannel name", ["newchannel", "mkchannel"])
    @commands.has_permissions(manage_channels=True)
    @commands.bot_has_permissions(manage_channels=True)
    async def createchannel(self, ctx, *, name: str):
        c = await ctx.guild.create_text_channel(re.sub(r"[^a-z0-9_-]+", "-", name.lower())[:90] or "new-channel", reason=f"by {ctx.author}")
        await ctx.ok(f"Created {c.mention}.", "Channel created")

    @cmd("deletechannel", "Delete a channel (asks first) → -deletechannel #channel", ["rmchannel"])
    @commands.has_permissions(manage_channels=True)
    @commands.bot_has_permissions(manage_channels=True)
    async def deletechannel(self, ctx, channel: discord.TextChannel):
        if not await ask(ctx, f"Delete {channel.mention} for good?", "Delete"):
            return
        await channel.delete(reason=f"by {ctx.author}")
        await ctx.ok("Channel deleted.", "Deleted")

    @cmd("clonechannel", "Duplicate a channel with its permissions → -clonechannel [#channel]", ["dupchannel"])
    @commands.has_permissions(manage_channels=True)
    @commands.bot_has_permissions(manage_channels=True)
    async def clonechannel(self, ctx, channel: Optional[discord.TextChannel] = None):
        c = await (channel or ctx.channel).clone(reason=f"by {ctx.author}")
        await ctx.ok(f"Cloned to {c.mention}.", "Cloned")

    @cmd("createrole", "Create a role → -createrole Name [#hexcolor]", ["newrole", "mkrole"])
    @commands.has_permissions(manage_roles=True)
    @commands.bot_has_permissions(manage_roles=True)
    async def createrole(self, ctx, name: str, color: str = "#7C5CFF"):
        try:
            col = discord.Colour(int(color.lstrip("#"), 16))
        except ValueError:
            raise UserError("Color must be hex like `#7C5CFF`.")
        r = await ctx.guild.create_role(name=name[:50], colour=col, reason=f"by {ctx.author}")
        await ctx.ok(f"Created {r.mention}.", "Role created")

    @cmd("deleterole", "Delete a role (asks first) → -deleterole @role", ["rmrole"])
    @commands.has_permissions(manage_roles=True)
    @commands.bot_has_permissions(manage_roles=True)
    async def deleterole(self, ctx, role: discord.Role):
        if role >= ctx.guild.me.top_role or (ctx.author.id != ctx.guild.owner_id and role >= ctx.author.top_role):
            raise UserError("That role is too high for you or for me.")
        if not await ask(ctx, f"Delete role **{role.name}**?", "Delete"):
            return
        await role.delete(reason=f"by {ctx.author}")
        await ctx.ok("Role deleted.", "Deleted")

    @cmd("rolecolor", "Change a role's color → -rolecolor @role #ff00aa", ["colorrole"])
    @commands.has_permissions(manage_roles=True)
    @commands.bot_has_permissions(manage_roles=True)
    async def rolecolor(self, ctx, role: discord.Role, color: str):
        if role >= ctx.guild.me.top_role:
            raise UserError("That role is above mine.")
        try:
            await role.edit(colour=discord.Colour(int(color.lstrip("#"), 16)))
        except ValueError:
            raise UserError("Color must be hex like `#ff00aa`.")
        await ctx.ok(f"Updated {role.mention}.", "Color changed")

    # ---- voice
    @cmd("vckick", "Disconnect a member from voice → -vckick @user", ["vcdisconnect"])
    @commands.has_permissions(move_members=True)
    @commands.bot_has_permissions(move_members=True)
    async def vckick(self, ctx, member: discord.Member):
        if not member.voice:
            raise UserError("They aren't in a voice channel.")
        await member.move_to(None, reason=f"by {ctx.author}")
        await ctx.ok(f"**{member.display_name}** was disconnected.", "Voice kick")

    @cmd("vcmute", "Server-mute a member in voice → -vcmute @user", ["voicemute"])
    @commands.has_permissions(mute_members=True)
    @commands.bot_has_permissions(mute_members=True)
    async def vcmute(self, ctx, member: discord.Member):
        await member.edit(mute=True, reason=f"by {ctx.author}")
        await ctx.ok(f"**{member.display_name}** is muted in voice.", "Muted")

    @cmd("vcunmute", "Remove a voice mute → -vcunmute @user", ["voiceunmute"])
    @commands.has_permissions(mute_members=True)
    @commands.bot_has_permissions(mute_members=True)
    async def vcunmute(self, ctx, member: discord.Member):
        await member.edit(mute=False, reason=f"by {ctx.author}")
        await ctx.ok(f"**{member.display_name}** can speak again.", "Unmuted")

    # ---- messages
    @cmd("serverbans", "List banned users.", ["banned", "bansinfo"])
    @commands.has_permissions(ban_members=True)
    @commands.bot_has_permissions(ban_members=True)
    async def serverbans(self, ctx):
        entries = [e async for e in ctx.guild.bans(limit=100)]
        await Pages(ctx.author.id, f"🔨 Bans ({len(entries)})", chunk_lines([f"`{e.user.id}` **{e.user}** — {(e.reason or 'no reason')[:80]}" for e in entries] or ["*Nobody is banned.*"])).send(ctx)

    @cmd("pinmsg", "Pin a message by ID (or reply) → -pinmsg <message id>", ["pin"])
    @commands.has_permissions(manage_messages=True)
    @commands.bot_has_permissions(manage_messages=True)
    async def pinmsg(self, ctx, message_id: Optional[int] = None):
        mid = message_id or (ctx.message.reference.message_id if ctx.message.reference else None)
        if not mid:
            raise UserError("Give a message ID or reply to a message.")
        msg = await ctx.channel.fetch_message(mid)
        await msg.pin(reason=f"by {ctx.author}")
        await ctx.ok("Pinned.", "Pinned")

    @cmd("unpinmsg", "Unpin a message → -unpinmsg <message id>", ["unpin"])
    @commands.has_permissions(manage_messages=True)
    @commands.bot_has_permissions(manage_messages=True)
    async def unpinmsg(self, ctx, message_id: int):
        msg = await ctx.channel.fetch_message(message_id)
        await msg.unpin(reason=f"by {ctx.author}")
        await ctx.ok("Unpinned.", "Unpinned")

    @cmd("purgebots", "Delete recent messages from bots → -purgebots 50", ["clearbots"])
    @commands.has_permissions(manage_messages=True)
    @commands.bot_has_permissions(manage_messages=True, read_message_history=True)
    async def purgebots(self, ctx, amount: int = 50):
        deleted = await ctx.channel.purge(limit=max(1, min(amount, 300)) + 1, check=lambda m: m.author.bot)
        await ctx.send(embed=T.ok_embed(f"Removed **{len(deleted)}** bot messages.", "Purged"), delete_after=5)

    @cmd("purgelinks", "Delete recent messages that contain links → -purgelinks 50", ["clearlinks"])
    @commands.has_permissions(manage_messages=True)
    @commands.bot_has_permissions(manage_messages=True, read_message_history=True)
    async def purgelinks(self, ctx, amount: int = 50):
        deleted = await ctx.channel.purge(limit=max(1, min(amount, 300)) + 1, check=lambda m: "http://" in m.content or "https://" in m.content)
        await ctx.send(embed=T.ok_embed(f"Removed **{len(deleted)}** messages with links.", "Purged"), delete_after=5)

    @cmd("inviteinfo", "Details of an invite → -inviteinfo <code>", ["invinfo"])
    async def inviteinfo(self, ctx, code: str):
        try:
            inv = await self.bot.fetch_invite(code.split("/")[-1], with_counts=True)
        except discord.NotFound:
            raise UserError("That invite doesn't exist or has expired.")
        await ctx.card(f"✉️ {inv.guild.name if inv.guild else 'Invite'}", "", "info", [("Members", str(inv.approximate_member_count or "?"), True), ("Online", str(inv.approximate_presence_count or "?"), True),
                                                                                      ("Channel", f"#{inv.channel.name}" if inv.channel else "—", True)])

    @cmd("serverroles", "List every role with member counts.", ["rolecount"])
    async def serverroles(self, ctx):
        rows = [f"{r.mention} • `{len(r.members)}`" for r in reversed(ctx.guild.roles[1:])]
        await Pages(ctx.author.id, f"🎭 Roles ({len(rows)})", chunk_lines(rows or ["*No roles.*"])).send(ctx)


async def setup(bot):
    await bot.add_cog(UtilityPlus(bot))
    await bot.add_cog(FunPlus(bot))
    await bot.add_cog(ServerTools(bot))
