"""ArizNodes AI: DeepSeek-powered assistant that knows this bot's own code and install.sh.

* Trains at start-up (indexes bot + website + installer source) - see `-aistatus`.
* `.aihelp` (or `-aihelp`) turns the assistant on for you in this channel; just talk to it.
* Ping the bot: it reads the recent errors, checks health and fixes what it safely can (admins).
* Persona: cool, strict about permissions, always respectful.
"""
from __future__ import annotations

import asyncio
import logging
import re
import time
from typing import Optional

import discord
from discord import ui as dui

from .. import deepseek, diag
from .. import ui as T
from ..aikb import KB_SINGLETON as KB
from ..aikb import redact
from ..base import AzCog, admin_only, cmd, owner_only
from ..config import VERSION, cfg
from ..core import UserError
from ..pages import Pages, ask, chunk_lines

log = logging.getLogger("ariznodes.ai")

PERSONA = """You are **ArizNodes AI**, the built-in assistant of the ArizNodes VPS Deployer Bot (V{version}), written for the community's admins and members.
Personality: cool, calm and sharp. You are strict about rules, permissions and safety, and always respectful and kind - never rude, never sarcastic at the user's expense. Short answers first, details only when useful. Use Discord markdown (bold, `code`, short lists). No more than ~250 words unless the user asks for depth.
You know the whole bot: it deploys real LXC containers through LXD on a host, has nodes, a Discord + web dashboard, sshx web terminals, Pinggy tunnels, prefix `{prefix}` (default `-`), slash commands, no-prefix mode, premium, API keys, and this installer (`install.sh`). Use the CODE CONTEXT below as ground truth for how things work; if it does not cover the question, say so plainly instead of guessing.
Permissions: the asking user's tier is **{tier}**. Tiers: owner > admin > premium > member. Members can only manage servers given to them. Only admins deploy/give servers and use host tools; only the owner runs host shell commands. If a user asks for something above their tier, politely but firmly say no and tell them who can do it.
Safety: never reveal tokens, API keys, passwords, the .env file or other users' private data. Never invent commands - only suggest commands from the COMMAND LIST. When something is broken, give the likely cause, then the exact fix (a bot command, or for owners a short shell command on the host).
{extra}"""


def command_index(bot) -> str:
    rows = []
    for cog in sorted((c for c in bot.cogs.values() if hasattr(c, "category")), key=lambda c: getattr(c, "order", 50)):
        names = sorted(c.name for c in cog.get_commands() if not c.hidden)
        if names:
            rows.append(f"{cog.category}: " + " ".join(names))
    return "\n".join(rows)[:6500]


DANGEROUS = re.compile(r"(rm\s+-rf\s+/(\s|$|\*)|mkfs|dd\s+if=|:\(\)\s*\{|>\s*/dev/sd|shutdown|reboot|halt|poweroff|chmod\s+-R\s+777\s+/|curl[^|]*\|\s*(ba)?sh|wget[^|]*\|\s*(ba)?sh)", re.I)


class FixView(dui.View):
    """Buttons for allow-listed fixes. Only admins can press them."""

    def __init__(self, bot, fixes: list[diag.Fix]):
        super().__init__(timeout=300)
        self.bot = bot
        for f in fixes[:4]:
            b = dui.Button(label=f.title[:78], style=discord.ButtonStyle.success, emoji="🛠️", custom_id=f"fix:{f.key}")
            b.callback = self._make(f)
            self.add_item(b)

    def _make(self, fix: diag.Fix):
        async def cb(interaction: discord.Interaction) -> None:
            if not await self.bot.svc.is_admin(interaction.user.id):
                return await interaction.response.send_message(embed=T.warn_embed("Only admins can apply fixes.", "No access"), ephemeral=True)
            await interaction.response.defer(thinking=True)
            from .. import lxd
            rc, out = await lxd.host_sh(fix.script, 120)
            await self.bot.db.audit(interaction.user.id, "ai_fix", f"{fix.key} rc={rc}")
            await interaction.followup.send(embed=T.embed(f"{T.e('check') if rc == 0 else T.e('warn')} {fix.title}", f"```\n{(out or 'done')[-1500:]}\n```", "ok" if rc == 0 else "warn"))
        return cb


class RunView(dui.View):
    """Owner-approved host command suggested by the AI."""

    def __init__(self, bot, owner_id: int, command: str):
        super().__init__(timeout=120)
        self.bot, self.owner_id, self.command = bot, owner_id, command

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message(embed=T.warn_embed("Only the person who asked (the bot owner) can approve this.", "No access"), ephemeral=True)
            return False
        return True

    @dui.button(label="Run on host", style=discord.ButtonStyle.danger, emoji="⚡")
    async def run(self, interaction: discord.Interaction, button: dui.Button) -> None:
        from .. import lxd
        await interaction.response.defer(thinking=True)
        rc, out = await lxd.host_sh(self.command, 90)
        await self.bot.db.audit(interaction.user.id, "ai_hostrun", self.command[:200])
        self.stop()
        await interaction.followup.send(embed=T.embed(f"{T.e('term')} exit {rc}", f"```\n{(out or '(no output)')[-1700:]}\n```", "ok" if rc == 0 else "warn"))

    @dui.button(label="Cancel", style=discord.ButtonStyle.secondary)
    async def cancel(self, interaction: discord.Interaction, button: dui.Button) -> None:
        self.stop()
        await interaction.response.edit_message(embed=T.warn_embed("Cancelled. Nothing was run."), view=None)


class AIAssistant(AzCog):
    category, icon, order = "AI Assistant", "🤖", 1

    def __init__(self, bot) -> None:
        super().__init__(bot)
        self.sessions: dict[tuple[int, int], float] = {}
        self.last_call: dict[int, float] = {}
        self._train_task: asyncio.Task | None = None

    async def cog_load(self) -> None:
        self._train_task = asyncio.create_task(self.train())

    async def cog_unload(self) -> None:
        if self._train_task:
            self._train_task.cancel()

    # ------------------------------------------------------------------ training
    async def train(self) -> dict:
        """'Train' = index the bot, website and installer source. Runs at every start (see systemctl logs)."""
        log.info("AI training started (indexing bot, website and install.sh)…")
        try:
            st = await asyncio.to_thread(KB.build)
        except Exception as exc:
            KB.state.update(state="error", error=str(exc)[:200])
            log.exception("AI training failed")
            return KB.state
        log.info("AI training complete: %s files, %s chunks in %ss • DeepSeek key: %s", st["files"], st["chunks"], st["secs"], "set" if deepseek.configured() else "missing (local mode)")
        try:
            await self.bot.log_event(f"{T.e('check')} **ArizNodes AI trained** — {st['files']} files, {st['chunks']} code chunks • model `{cfg.DEEPSEEK_MODEL}` • "
                                     + ("online" if deepseek.configured() else "local mode (no DeepSeek key)"))
        except Exception:
            pass
        return st

    # ------------------------------------------------------------------ answering
    async def _memory(self, uid: int, n: int = 6) -> list[dict]:
        rows = await self.db.all("SELECT role,content FROM ai_memory WHERE user_id=? ORDER BY ts DESC LIMIT ?", uid, n)
        return [{"role": r["role"], "content": r["content"]} for r in reversed(rows)]

    async def _remember(self, uid: int, role: str, text: str) -> None:
        await self.db.execute("INSERT INTO ai_memory(user_id,role,content,ts) VALUES(?,?,?,?)", uid, role, text[:1500], int(time.time()))
        await self.db.execute("DELETE FROM ai_memory WHERE user_id=? AND ts NOT IN (SELECT ts FROM ai_memory WHERE user_id=? ORDER BY ts DESC LIMIT 20)", uid, uid)

    def local_answer(self, question: str) -> str:
        words = [w for w in re.findall(r"[a-z_]{3,}", question.lower())]
        hits = []
        for w in words:
            c = self.bot.get_command(w)
            if c and not c.hidden and c.name not in [h.name for h in hits]:
                hits.append(c)
        out = []
        if hits:
            out.append("**Matching commands**\n" + "\n".join(f"• `{cfg.PREFIX}{c.name}` — {c.brief or c.help}" for c in hits[:6]))
        else:
            found = [c for c in self.bot.walk_commands() if not c.hidden and any(w in (c.help or "").lower() or w in c.name for w in words[:4])]
            if found:
                out.append("**Commands that may help**\n" + "\n".join(f"• `{cfg.PREFIX}{c.name}` — {c.brief or c.help}" for c in found[:6]))
        for h in diag.match_fixes(question)[:2]:
            out.append(f"**{h.title}** — {h.note}")
        if not out:
            out.append(f"I can't match that to a command yet. Try `{cfg.PREFIX}help`, or ask the owner to add a DeepSeek key so I can answer in depth.")
        out.append("-# Local mode: no DeepSeek key is configured, so this answer comes from my code index.")
        return "\n\n".join(out)

    async def answer(self, user: discord.abc.User, question: str, extra: str = "") -> str:
        tier = await self.svc.tier(user.id)
        if not deepseek.configured():
            return self.local_answer(question)
        ctx_chunks = KB.search(question, 5)
        code = "\n\n".join(f"[{c['file']}:{c['line']}]\n{c['text'][:1100]}" for c in ctx_chunks)
        extra_txt = ""
        if tier in ("owner", "admin"):
            errs = diag.recent(4)
            if errs:
                extra_txt = "\nRECENT BOT ERRORS (admin-only context):\n" + redact(diag.format_errors(errs, tb=False))
        sys_msg = PERSONA.format(version=VERSION, prefix=cfg.PREFIX, tier=tier, extra=extra) + extra_txt
        sys_msg += f"\n\nCOMMAND LIST:\n{command_index(self.bot)}\n\nCODE CONTEXT:\n{code or '(nothing relevant found)'}"
        msgs = [{"role": "system", "content": sys_msg}] + await self._memory(user.id) + [{"role": "user", "content": question[:1800]}]
        try:
            text = await deepseek.chat(msgs, max_tokens=900)
        except deepseek.AIError as exc:
            return f"{exc}\n\n" + self.local_answer(question)
        text = redact(text)
        await self._remember(user.id, "user", question)
        await self._remember(user.id, "assistant", text)
        return text

    async def reply(self, target, user, question: str, extra: str = "", view=None) -> None:
        """target: ctx or message. Sends the answer as embed(s)."""
        text = await self.answer(user, question, extra)
        pages = chunk_lines(text.split("\n"), 3800) or ["…"]
        for i, page in enumerate(pages[:3]):
            em = T.embed(f"{T.e('robot')} ArizNodes AI" if i == 0 else f"{T.e('robot')} ArizNodes AI (cont.)", page, "info")
            em.set_footer(text=f"{T.FOOTER_PLAIN} • {cfg.DEEPSEEK_MODEL if deepseek.configured() else 'local mode'}")
            kw = {"view": view} if (view is not None and i == len(pages[:3]) - 1) else {}
            if hasattr(target, "reply"):
                await target.reply(embed=em, mention_author=False, **kw)
            else:
                await target.send(embed=em, **kw)

    # ------------------------------------------------------------------ diagnose
    async def diagnose(self, target, user, deep: bool = True) -> None:
        is_admin = await self.svc.is_admin(user.id)
        send = target.reply if hasattr(target, "reply") else target.send
        if not is_admin:
            st = KB.state
            return await send(embed=T.embed(f"{T.e('robot')} ArizNodes AI", T.bi("I'm online and listening.") + f"\nUse `{cfg.PREFIX}aihelp` and just tell me what you need. "
                                                                  f"For anything about the host, ask an admin.\n-# index: {st['chunks']} chunks • {st['state']}", "info"))
        checks = await self.svc.doctor()
        failed = [t for ok, t in checks if not ok]
        errs = diag.recent(6)
        fixes = {f.key: f for f in diag.fixes_for_recent(10)}
        for line in failed:
            for f in diag.match_fixes(line):
                fixes[f.key] = f
        if not failed and not any(r["level"] in ("ERROR", "CRITICAL") for r in errs):
            return await send(embed=T.embed(f"{T.e('check')} All systems healthy", "\n".join(f"{T.e('on')} {t}" for _, t in checks)[:3500] + "\n\n"
                                            + T.bi("No recent errors. I'm standing by."), "ok"))
        applied: list[str] = []
        if cfg.AI_AUTOFIX:
            from .. import lxd
            for f in list(fixes.values()):
                if f.key == "restart_bot":
                    continue
                rc, out = await lxd.host_sh(f.script, 120)
                await self.db.audit(user.id, "ai_autofix", f"{f.key} rc={rc}")
                applied.append(f"{T.e('check') if rc == 0 else T.e('warn')} **{f.title}** → exit {rc}")
        health = "\n".join(f"{T.e('on') if ok else T.e('off')} {t}" for ok, t in checks)[:1500]
        fields = [("Health", health or "—", False), ("Recent errors", diag.format_errors(errs)[:1000], False)]
        if applied:
            fields.append(("I tried to fix", "\n".join(applied), False))
        analysis = ""
        if deep and deepseek.configured():
            q = ("Diagnose this bot's state for the admin. Be concise (max 120 words): likely cause and the exact next step.\nHEALTH:\n" + health
                 + "\nERRORS:\n" + redact(diag.format_errors(errs, tb=True)[:1800]))
            analysis = await self.answer(user, q)
        elif fixes:
            analysis = "\n".join(f"• **{f.title}** — {f.note}" for f in fixes.values())
        if analysis:
            fields.append(("Assessment", analysis[:1000], False))
        pending = [f for f in fixes.values() if f.key not in {a for a in []}]
        view = FixView(self.bot, pending) if pending else None
        await send(embed=T.embed(f"{T.e('robot')} Diagnosis", T.bi("Here is what I found." + (" I already applied the safe fixes." if applied else "")), "warn", fields), **({"view": view} if view else {}))

    # ------------------------------------------------------------------ message hooks (called from ArizBot.on_message)
    async def handle_message(self, message: discord.Message) -> bool:
        if message.author.bot or await self.svc.is_banned(message.author.id):
            return False
        bot_user = self.bot.user
        text = message.content or ""
        mention = bot_user is not None and (bot_user in message.mentions) and re.match(rf"^\s*<@!?{bot_user.id}>", text) is not None
        key = (message.author.id, message.channel.id)
        in_session = self.sessions.get(key, 0) > time.time()
        if not mention and not in_session:
            return False
        now = time.time()
        if now - self.last_call.get(message.author.id, 0) < 2.5:
            return True
        self.last_call[message.author.id] = now
        question = re.sub(rf"<@!?{bot_user.id}>", "", text).strip() if mention else text.strip()
        if in_session:
            self.sessions[key] = now + 1800
        async with message.channel.typing():
            try:
                if mention and (not question or question.lower() in ("help", "fix", "error", "errors", "status", "diag", "check")):
                    await self.diagnose(message, message.author)
                else:
                    view = None
                    if await self.svc.is_admin(message.author.id) and re.search(r"error|broken|not working|doesn.t work|fail|fix|crash|bug", question, re.I):
                        fx = diag.fixes_for_recent(10) or diag.match_fixes(question)
                        view = FixView(self.bot, fx) if fx else None
                    await self.reply(message, message.author, question, view=view)
            except Exception:
                log.exception("ai message handler")
                await message.reply(embed=T.err_embed("I tripped over something while thinking, but I'm still here. Try again."), mention_author=False)
        return True

    # ------------------------------------------------------------------ commands
    @cmd("aihelp", "Turn the AI assistant on for you in this channel (also works as `.aihelp`). `aihelp off` stops it.", ["ai_on", "assistant_on"])
    async def aihelp(self, ctx, mode: str = "on"):
        key = (ctx.author.id, ctx.channel.id)
        if mode.lower() in ("off", "stop", "disable"):
            self.sessions.pop(key, None)
            return await ctx.ok("AI assistant is off for you here. Say `.aihelp` to wake me up again.", "Assistant off")
        tier = await self.svc.tier(ctx.author.id)
        self.sessions[key] = time.time() + 1800
        st = KB.state
        can = {"owner": "everything: servers, nodes, host fixes, errors, code questions, approved host commands",
               "admin": "deploying/giving servers, nodes, errors, diagnosis and safe fixes, how any command works",
               "premium": "your servers, premium tools, and how every command you can use works",
               "member": "your servers, how to connect (SSH, sshx, tunnel), and what each command does"}[tier]
        await ctx.send(embed=T.embed(f"{T.e('robot')} ArizNodes AI is online", T.bi("Cool head, strict on rules, always respectful. Tell me what you need."), "ok", [
            ("Your access", f"**{tier.upper()}** — I can help with {can}.", False),
            ("How to talk to me", f"Just type here for the next **30 minutes**. Or `{ctx.clean_prefix}ai <question>` anytime. Mention me alone and I run a health check.", False),
            ("Training", f"{'✅ trained' if st['state'] == 'ready' else '⏳ ' + st['state']} • `{st['files']}` files • `{st['chunks']}` code chunks"
                         + (" • DeepSeek online" if deepseek.configured() else " • local mode (no DeepSeek key yet)"), False),
            ("Stop", f"`{ctx.clean_prefix}aihelp off`", True)]))

    @cmd("ai", "Ask the AI assistant anything about the bot, your VPS or an error → -ai <question>", ["aiask", "askai", "assistant"])
    async def ai(self, ctx, *, question: str):
        async with ctx.typing():
            await self.reply(ctx, ctx.author, question)

    @cmd("aistatus", "Training state, model and whether DeepSeek is connected.", ["aiinfo"])
    async def aistatus(self, ctx):
        st = KB.state
        await ctx.card(f"{T.e('robot')} AI status", T.bi("Trained on the bot's own code at every start."), "info", [
            ("Training", f"`{st['state']}` • {st['files']} files • {st['chunks']} chunks • {st['secs']}s", False),
            ("DeepSeek", f"{'connected' if deepseek.configured() else 'no key (local mode)'} • model `{cfg.DEEPSEEK_MODEL}`", False),
            ("Auto-fix", "on for admins" if cfg.AI_AUTOFIX else "off", True),
            ("Active sessions", str(sum(1 for t in self.sessions.values() if t > time.time())), True),
            ("Errors seen", str(len(diag.RING)), True)])

    @cmd("aitrain", "Admin: re-train the AI on the current code.", ["aireindex", "aiupdate"])
    @admin_only()
    async def aitrain(self, ctx):
        async with ctx.working("Training the AI", "indexing the bot, website and installer…") as w:
            st = await self.train()
            await w.done(T.embed(f"{T.e('check')} Training complete", f"**{st['files']}** files • **{st['chunks']}** chunks • {st['secs']}s", "ok"))

    @cmd("aireset", "Forget our conversation (your AI memory).", ["aiforget", "aiclear"])
    async def aireset(self, ctx):
        await self.db.execute("DELETE FROM ai_memory WHERE user_id=?", ctx.author.id)
        await ctx.ok("I forgot our earlier conversation.", "Memory cleared")

    @cmd("aierrors", "Admin: show the latest errors the bot recorded → -aierrors [count]", ["errors", "errorlog"])
    @admin_only()
    async def aierrors(self, ctx, count: int = 8):
        items = diag.recent(max(1, min(count, 20)))
        await Pages(ctx.author.id, f"{T.e('warn')} Recent errors ({len(items)})", chunk_lines(diag.format_errors(items, tb=True).split("\n"))).send(ctx)

    @cmd("aidiag", "Admin: full health check + errors + AI assessment + one-click fixes.", ["aicheck", "aiselfcheck"])
    @admin_only()
    async def aidiag(self, ctx):
        async with ctx.typing():
            await self.diagnose(ctx, ctx.author)

    @cmd("aifix", "Admin: list or apply an allow-listed fix → -aifix [key]", ["fixit"])
    @admin_only()
    async def aifix(self, ctx, key: Optional[str] = None):
        if not key:
            return await ctx.card(f"{T.e('tool')} Available fixes", "\n".join(f"`{f.key}` — **{f.title}**\n┗ {f.note}" for f in diag.FIXES), "info")
        fix = diag.fix_by_key(key.lower())
        if not fix:
            raise UserError("Unknown fix key. Run `-aifix` to list them.")
        if not await ask(ctx, f"Run **{fix.title}** on the host?\n```\n{fix.script[:300]}\n```", "Apply fix"):
            return
        from .. import lxd
        rc, out = await lxd.host_sh(fix.script, 120)
        await self.db.audit(ctx.author.id, "ai_fix", f"{fix.key} rc={rc}")
        await ctx.send(embed=T.embed(f"{T.e('check') if rc == 0 else T.e('warn')} {fix.title}", f"```\n{(out or 'done')[-1500:]}\n```", "ok" if rc == 0 else "warn"))

    @cmd("aihost", "Owner: describe a host task; the AI proposes ONE shell command and you approve it → -aihost <task>", ["aishell"])
    @owner_only()
    async def aihost(self, ctx, *, task: str):
        if not deepseek.configured():
            raise UserError("This needs a DeepSeek key (`DEEPSEEK_API_KEY`).")
        async with ctx.typing():
            msgs = [{"role": "system", "content": "You are a careful Linux admin for an Ubuntu/Debian LXD host. Reply with ONE short, non-destructive bash command (or a pipeline) in a single ```bash block, then one sentence explaining it. Never use rm -rf, mkfs, dd, shutdown or reboot."},
                    {"role": "user", "content": task[:600]}]
            try:
                text = await deepseek.chat(msgs, max_tokens=300, temperature=0.1)
            except deepseek.AIError as exc:
                raise UserError(str(exc))
        m = re.search(r"```(?:bash|sh)?\n(.+?)```", text, re.S)
        if not m:
            raise UserError("The AI didn't return a command. Rephrase the task.")
        command = m.group(1).strip()
        if DANGEROUS.search(command) or len(command) > 600:
            return await ctx.warn(f"I refuse to run this:\n```\n{command[:400]}\n```", "Blocked for safety")
        await ctx.send(embed=T.embed(f"{T.e('term')} Proposed host command", f"```bash\n{command}\n```\n{redact(text.split('```')[-1].strip())[:500]}", "warn",
                                     [("Approval", "Nothing runs until you press the button.", False)]), view=RunView(self.bot, ctx.author.id, command))

    @cmd("aiexplain", "Explain how a command works, using the real code → -aiexplain <command>", ["howitworks", "explaincmd"])
    async def aiexplain(self, ctx, command: str):
        c = self.bot.get_command(command.lower().lstrip(cfg.PREFIX))
        if not c or c.hidden:
            raise UserError("I don't know that command. Try `-search <word>`.")
        hits = KB.search(f"def {c.callback.__name__} {c.name}", 2)
        snippet = hits[0]["text"][:900] if hits else ""
        if deepseek.configured():
            async with ctx.typing():
                await self.reply(ctx, ctx.author, f"Explain the command `{c.name}` ({c.help}) in plain words: what it does, who may use it, an example.\nCODE:\n{snippet}")
        else:
            await ctx.card(f"{T.e('info')} {cfg.PREFIX}{c.name}", T.bi(c.help or "—"), "info", [("Usage", f"`{cfg.PREFIX}{c.name} {c.signature}`", False), ("Aliases", ", ".join(c.aliases) or "—", False)])

    @cmd("aiperms", "What can I (or someone else) do with this bot? → -aiperms [@user]", ["whatcanido", "myperms"])
    async def aiperms(self, ctx, user: Optional[discord.User] = None):
        u = user or ctx.author
        if user and user.id != ctx.author.id and not await self.svc.is_admin(ctx.author.id):
            raise UserError("Only admins can check other people's access.")
        tier = await self.svc.tier(u.id)
        table = {
            "owner": "Everything: deploy/give/delete servers, nodes, host tools (`hostexec`, `aihost`), admins, premium, API keys, settings, AI fixes.",
            "admin": "Deploy, give, suspend and delete servers, users, bans, premium, API keys, diagnostics and safe AI fixes. No arbitrary host shell.",
            "premium": "Everything a member can do, plus premium tools (extra snapshots, priority deploys, premium commands).",
            "member": "Manage servers that were given to you (power, SSH, sshx, tunnel, ports, snapshots) and use utility, fun and AI help."}
        await ctx.card(f"{T.e('shield')} Access • {u.name}", f"**Tier:** `{tier.upper()}`\n{table[tier]}", "info",
                       [("No-prefix", "active" if u.id in self.bot.noprefix_ids else "off", True), ("Banned", "yes" if await self.svc.is_banned(u.id) else "no", True)])

    @cmd("aisearch", "Admin: search the bot's own code index → -aisearch <words>", ["codesearch", "findcode"])
    @admin_only()
    async def aisearch(self, ctx, *, query: str):
        hits = KB.search(query, 6)
        if not hits:
            return await ctx.warn("Nothing found in the code index.", "No results")
        await Pages(ctx.author.id, f"{T.e('search')} Code search: {query[:40]}", [f"`{h['file']}:{h['line']}` (score {h['score']})\n```py\n{h['text'][:500]}\n```" for h in hits]).send(ctx)

    @cmd("aipersona", "Meet the AI: how it behaves.", ["aiabout"])
    async def aipersona(self, ctx):
        await ctx.card(f"{T.e('robot')} ArizNodes AI", T.bi("Cool, strict and respectful."), "info", [
            ("Cool", "Short, sharp answers. No fluff.", True), ("Strict", "Permissions and safety come first.", True), ("Respectful", "Always kind, never condescending.", True),
            ("Knows", "The bot's code, install.sh, every command and your access tier.", False),
            ("Fixes", "Ping me: I read the errors and apply safe fixes (admins). Owners can approve host commands with `-aihost`.", False)])

    @cmd("aimodel", "Owner: show the AI model and endpoint in use.", ["aiconfig"])
    @owner_only()
    async def aimodel(self, ctx):
        await ctx.card(f"{T.e('gear')} AI configuration", "", "info", [("Model", f"`{cfg.DEEPSEEK_MODEL}`", True), ("Endpoint", f"`{cfg.DEEPSEEK_BASE}`", True),
                                                                    ("Key", "set" if deepseek.configured() else "missing", True)])


async def setup(bot):
    await bot.add_cog(AIAssistant(bot))
