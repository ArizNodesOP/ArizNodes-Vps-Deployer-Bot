"""Interactive flows: node picker, OS picker, live deploy progress, and the -manage control panel."""
from __future__ import annotations

import asyncio
import logging
import time
from typing import TYPE_CHECKING, Awaitable, Callable

import discord
from discord import ui as dui

from . import images
from . import ui as T
from .config import FOOTER
from .core import UserError
from .errors import explain

if TYPE_CHECKING:
    from .main import ArizBot

log = logging.getLogger("ariznodes")


# ------------------------------------------------------------------ helpers
async def send_error(interaction: discord.Interaction, exc: BaseException, where: str = "") -> None:
    kind, msg, _ = explain(exc, where)
    em = T.warn_embed(msg) if kind == "warn" else T.err_embed(msg)
    try:
        if interaction.response.is_done():
            await interaction.followup.send(embed=em, ephemeral=True)
        else:
            await interaction.response.send_message(embed=em, ephemeral=True)
    except discord.HTTPException:
        pass


def code_block(text: str, limit: int = 1800) -> str:
    text = (text or "(no output)").replace("```", "'''")
    if len(text) > limit:
        text = text[: limit - 20] + "\n… (truncated)"
    return f"```\n{text}\n```"


async def dm_credentials(bot: "ArizBot", user_id: int, v: dict, title: str = "Your VPS credentials") -> bool:
    try:
        user = bot.get_user(user_id) or await bot.fetch_user(user_id)
        info = await bot.svc.ssh_info(v)
        ssh = f"ssh root@{info[0]} -p {info[1]}" if info else "SSH port not published yet — use the Ports button."
        em = T.embed(f"{T.e('lock')} {title}", T.bi(f"{v['container']} • #{v['id']}"), "info", [
            (f"{T.e('server')} Container", f"`{v['container']}`", True),
            (f"{T.e('tux')} OS", f"`{v['os_key']}`", True),
            (f"{T.e('cpu')} Specs", f"`{v['ram_gb']} GB` • `{v['cpu']}` vCPU • `{v['disk_gb']} GB`", False),
            (f"{T.e('term')} SSH", f"```{ssh}```", False),
            (f"{T.e('user')} Username", "`root`", True),
            (f"{T.e('key')} Password", f"||`{v['root_pw']}`||", True),
            (f"{T.e('bolt')} Next", "`-manage` to control it • **Web SSH** button for a browser terminal • **Ports** to publish ports", False),
        ])
        await user.send(embed=em)
        return True
    except (discord.Forbidden, discord.HTTPException):
        return False


Runner = Callable[[Callable[[int, str], Awaitable[None]]], Awaitable[dict]]


async def animate(msg: discord.Message, image_key: str, runner: Runner) -> dict:
    """Run `runner(progress)` while editing `msg` with a spinner and the live step list."""
    st = {"step": 0, "note": "", "frame": 0}

    async def progress(step: int, note: str = "") -> None:
        st["step"], st["note"] = step, note

    stop = asyncio.Event()

    async def anim() -> None:
        last = ""
        while not stop.is_set():
            st["frame"] += 1
            text = T.creating_text(image_key, st["frame"], st["step"], st["note"])
            if text != last:
                try:
                    await msg.edit(embed=T.as_embed(text), view=None)
                    last = text
                except discord.HTTPException:
                    pass
            try:
                await asyncio.wait_for(stop.wait(), 1.5)
            except asyncio.TimeoutError:
                pass

    task = asyncio.create_task(anim())
    try:
        return await runner(progress)
    except Exception as exc:
        exc._step = st["step"]  # type: ignore[attr-defined]
        raise
    finally:
        stop.set()
        await task


# ------------------------------------------------------------------ deploy flow
class DeployFlow:
    def __init__(self, bot: "ArizBot", author_id: int, target: discord.abc.User, guild_id: int, ram: int, cpu: int, disk: int, days: int):
        self.bot, self.author_id, self.target = bot, author_id, target
        self.guild_id, self.ram, self.cpu, self.disk, self.days = guild_id, ram, cpu, disk, days
        self.node_id = 0
        self.msg: discord.Message | None = None
        self.busy = False

    async def start(self, ctx) -> None:
        nodes = await self.bot.svc.nodes_usage()
        self.msg = await ctx.send(embed=T.as_embed(T.select_node_text(self.ram, self.cpu, self.disk, self.target.id, self.days)), view=NodeView(self, nodes))

    async def pick_node(self, interaction: discord.Interaction, node_id: int) -> None:
        node = await self.bot.svc.node(node_id)
        used = (await self.bot.db.one("SELECT COUNT(*) AS c FROM vps WHERE node_id=?", node_id))["c"]
        if not node["enabled"]:
            return await interaction.response.send_message(embed=T.warn_embed(f"{node['name']} is disabled."), ephemeral=True)
        if used >= node["slots"]:
            return await interaction.response.send_message(embed=T.warn_embed(f"{node['name']} is full ({used}/{node['slots']}). Pick another."), ephemeral=True)
        self.node_id = node_id
        await interaction.response.edit_message(embed=T.as_embed(T.select_os_text(self.ram, self.cpu, self.disk, self.days)), view=OSView(self))

    async def pick_os(self, interaction: discord.Interaction, os_key: str) -> None:
        if self.busy:
            return await interaction.response.send_message(embed=T.warn_embed("Already deploying…"), ephemeral=True)
        self.busy = True
        await interaction.response.edit_message(embed=T.as_embed(T.creating_text(os_key, 0, 0)), view=None)
        msg = self.msg or interaction.message
        svc = self.bot.svc

        async def runner(progress):
            return await svc.deploy(owner_id=self.target.id, owner_name=self.target.name, node_id=self.node_id, os_key=os_key,
                                    ram_gb=self.ram, cpu=self.cpu, disk_gb=self.disk, days=self.days, guild_id=self.guild_id, progress=progress)
        try:
            v = await animate(msg, os_key, runner)
        except Exception as exc:
            kind, text, _ = explain(exc, "deploy")
            await msg.edit(embed=T.as_embed(f"## {T.e('cross')} Deployment failed\n{text}\n\nNothing was left behind — the slot was released. Try again with `-deploy`.\n{FOOTER}"), view=None)
            self.busy = False
            return
        dm_ok = await dm_credentials(self.bot, self.target.id, v)
        await self.bot.log_event(f"{T.e('rocket')} <@{self.author_id}> deployed **{v['container']}** (#{v['id']}) for <@{self.target.id}> • `{v['os_key']}` • {v['ram_gb']}GB/{v['cpu']}c/{v['disk_gb']}GB")
        text = T.deployed_text(name=v["container"], owner_name=self.target.name, vps_id=v["id"], ram=v["ram_gb"], cpu=v["cpu"],
                               disk=v["disk_gb"], expires_at=v["expires_at"], dm_ok=dm_ok)
        warns = v.get("_warnings") or []
        if warns:
            text = text.replace(FOOTER, "\n".join(f"-# {T.e('warn')} {w}" for w in warns) + f"\n{FOOTER}")
        await msg.edit(embed=T.as_embed(text), view=OpenManageView(self.bot, v["id"], self.target.id))
        self.busy = False


class _OwnedView(dui.View):
    def __init__(self, flow: DeployFlow, timeout: float = 180):
        super().__init__(timeout=timeout)
        self.flow = flow

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.flow.author_id:
            await interaction.response.send_message(embed=T.warn_embed("Only the admin who started this deploy can use these controls."), ephemeral=True)
            return False
        return True

    async def on_timeout(self) -> None:
        try:
            if self.flow.msg and not self.flow.busy:
                await self.flow.msg.edit(embed=T.as_embed(f"## {T.e('clock')} Deployment timed out\nRun `-deploy` again.\n{FOOTER}"), view=None)
        except discord.HTTPException:
            pass

    async def on_error(self, interaction: discord.Interaction, error: Exception, item) -> None:
        await send_error(interaction, error, "deploy-view")


class NodeSelect(dui.Select):
    def __init__(self, flow: DeployFlow, nodes: list[dict]):
        opts = []
        for n in nodes[:25]:
            free = n["slots"] - n["used"]
            state = "FULL" if free <= 0 else f"{free}/{n['slots']} slots free"
            if not n["enabled"]:
                state = "disabled"
            opts.append(discord.SelectOption(label=n["name"], value=str(n["id"]), description=f"{state} • {n['location']}"[:100],
                                             emoji="🖥️" if free > 0 and n["enabled"] else "⛔"))
        super().__init__(placeholder="Choose a node…", options=opts, min_values=1, max_values=1)
        self.flow = flow

    async def callback(self, interaction: discord.Interaction) -> None:
        await self.flow.pick_node(interaction, int(self.values[0]))


class NodeView(_OwnedView):
    def __init__(self, flow: DeployFlow, nodes: list[dict]):
        super().__init__(flow)
        self.add_item(NodeSelect(flow, nodes))

    @dui.button(label="Cancel", style=discord.ButtonStyle.secondary, emoji="✖️", row=1)
    async def cancel(self, interaction: discord.Interaction, button: dui.Button) -> None:
        await interaction.response.edit_message(embed=T.as_embed(f"## {T.e('cross')} Deployment cancelled\n{FOOTER}"), view=None)
        self.stop()


class OSSelect(dui.Select):
    def __init__(self, flow: DeployFlow):
        opts = [discord.SelectOption(label=o.label, value=o.key, description=o.key, emoji=o.emoji) for o in images.CATALOG[:25]]
        super().__init__(placeholder="Choose an operating system…", options=opts, min_values=1, max_values=1)
        self.flow = flow

    async def callback(self, interaction: discord.Interaction) -> None:
        await self.flow.pick_os(interaction, self.values[0])


class OSQuick(dui.Button):
    def __init__(self, flow: DeployFlow, key: str):
        o = images.BY_KEY[key]
        super().__init__(label=o.label.split(" (")[0].replace(" LTS", ""), emoji=o.emoji, style=discord.ButtonStyle.primary, row=1)
        self.flow, self.key = flow, key

    async def callback(self, interaction: discord.Interaction) -> None:
        await self.flow.pick_os(interaction, self.key)


class OSView(_OwnedView):
    def __init__(self, flow: DeployFlow):
        super().__init__(flow)
        self.add_item(OSSelect(flow))
        for k in images.QUICK:
            self.add_item(OSQuick(flow, k))

    @dui.button(label="Cancel", style=discord.ButtonStyle.secondary, emoji="✖️", row=2)
    async def cancel(self, interaction: discord.Interaction, button: dui.Button) -> None:
        await interaction.response.edit_message(embed=T.as_embed(f"## {T.e('cross')} Deployment cancelled\n{FOOTER}"), view=None)
        self.stop()


class OpenManageView(dui.View):
    def __init__(self, bot: "ArizBot", vps_id: int, owner_id: int):
        super().__init__(timeout=3600)
        self.bot, self.vps_id, self.owner_id = bot, vps_id, owner_id

    @dui.button(label="Open control panel", style=discord.ButtonStyle.primary, emoji="🎛️")
    async def open(self, interaction: discord.Interaction, button: dui.Button) -> None:
        try:
            v = await self.bot.svc.get_vps(self.vps_id)
            if not await self.bot.svc.can_access(v, interaction.user.id):
                return await interaction.response.send_message(embed=T.warn_embed("Only the owner and admins can open this panel."), ephemeral=True)
            await interaction.response.defer(ephemeral=True)
            view = ManageView(self.bot, v, interaction.user.id)
            await view.send_ephemeral(interaction)
        except Exception as exc:
            await send_error(interaction, exc, "open-manage")


# ------------------------------------------------------------------ manage panel
class ManageView(dui.View):
    def __init__(self, bot: "ArizBot", v: dict, viewer_id: int, timeout: float = 900):
        super().__init__(timeout=timeout)
        self.bot, self.vps_id, self.viewer_id = bot, v["id"], viewer_id
        self.message: discord.Message | None = None
        self.interaction: discord.Interaction | None = None
        self.live = False
        self._live_task: asyncio.Task | None = None
        self._status = "Unknown"
        self._sync_buttons()

    # ---- rendering
    def _sync_buttons(self) -> None:
        running = self._status == "Running"
        self.start_btn.disabled = running
        self.stop_btn.disabled = self._status in ("Stopped", "Missing")
        self.live_btn.label = "🟢 Live" if self.live else "🔴 Live"
        self.live_btn.style = discord.ButtonStyle.success if self.live else discord.ButtonStyle.secondary

    async def render(self) -> str:
        v = await self.bot.svc.get_vps(self.vps_id)
        node = await self.bot.svc.node(v["node_id"])
        st = await self.bot.svc.stats(v)
        self._status = st["status"]
        self._sync_buttons()
        return T.manage_text(v, node["name"], st)

    async def send(self, ctx) -> None:
        text = await self.render()
        self.message = await ctx.send(embed=T.as_embed(text), view=self)

    async def send_ephemeral(self, interaction: discord.Interaction) -> None:
        text = await self.render()
        self.message = await interaction.followup.send(embed=T.as_embed(text), view=self, ephemeral=True, wait=True)

    async def _edit(self, interaction: discord.Interaction | None = None) -> None:
        text = await self.render()
        if interaction is not None and interaction.response.is_done():
            await interaction.edit_original_response(embed=T.as_embed(text), view=self)
        elif interaction is not None:
            await interaction.response.edit_message(embed=T.as_embed(text), view=self)
        elif self.message:
            await self.message.edit(embed=T.as_embed(text), view=self)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        try:
            v = await self.bot.svc.get_vps(self.vps_id)
        except UserError:
            await interaction.response.send_message(embed=T.warn_embed("This VPS no longer exists."), ephemeral=True)
            return False
        if await self.bot.svc.is_banned(interaction.user.id) or not await self.bot.svc.can_access(v, interaction.user.id):
            await interaction.response.send_message(embed=T.warn_embed("This isn't your VPS panel. Run `-manage` to open your own."), ephemeral=True)
            return False
        return True

    async def on_error(self, interaction: discord.Interaction, error: Exception, item) -> None:
        await send_error(interaction, error, "manage-view")

    async def on_timeout(self) -> None:
        self.live = False
        for item in self.children:
            item.disabled = True  # type: ignore[attr-defined]
        try:
            if self.message:
                await self.message.edit(view=self)
        except discord.HTTPException:
            pass

    async def _owner_only(self, interaction: discord.Interaction) -> dict | None:
        v = await self.bot.svc.get_vps(self.vps_id)
        if v["owner_id"] != interaction.user.id and not await self.bot.svc.is_admin(interaction.user.id):
            await interaction.response.send_message(embed=T.warn_embed("Only the owner or an admin can do this."), ephemeral=True)
            return None
        return v

    async def _power(self, interaction: discord.Interaction, action: str) -> None:
        await interaction.response.defer()
        try:
            await self.bot.svc.power(await self.bot.svc.get_vps(self.vps_id), action)
        except Exception as exc:
            await send_error(interaction, exc, f"power-{action}")
        await self._edit(interaction)

    # ---- row 0
    @dui.button(label="Start", style=discord.ButtonStyle.success, emoji="▶️", row=0)
    async def start_btn(self, interaction: discord.Interaction, button: dui.Button) -> None:
        await self._power(interaction, "start")

    @dui.button(label="Stop", style=discord.ButtonStyle.secondary, emoji="⏹️", row=0)
    async def stop_btn(self, interaction: discord.Interaction, button: dui.Button) -> None:
        await self._power(interaction, "stop")

    @dui.button(label="Restart", style=discord.ButtonStyle.primary, emoji="🔄", row=0)
    async def restart(self, interaction: discord.Interaction, button: dui.Button) -> None:
        await self._power(interaction, "restart")

    @dui.button(label="Reinstall", style=discord.ButtonStyle.danger, emoji="♻️", row=0)
    async def reinstall(self, interaction: discord.Interaction, button: dui.Button) -> None:
        v = await self._owner_only(interaction)
        if not v:
            return
        await interaction.response.send_message(
            f"## {T.e('warn')} Reinstall `#{v['id']}`\n**This wipes every file on the VPS.** Pick the new operating system to confirm.",
            view=ReinstallView(self, v), ephemeral=True)

    # ---- row 1
    @dui.button(label="Stats", style=discord.ButtonStyle.primary, emoji="📊", row=1)
    async def stats(self, interaction: discord.Interaction, button: dui.Button) -> None:
        await interaction.response.defer(ephemeral=True)
        v = await self.bot.svc.get_vps(self.vps_id)
        st = await self.bot.svc.stats(v)
        ports = await self.bot.svc.list_ports(v)
        info = await self.bot.svc.ssh_info(v)
        em = T.embed(f"{T.e('chart')} Stats • {v['container']}", T.bi(st["status"]), "info", [
            ("CPU", f"{T.bar(st['cpu'])} `{st['cpu']:.1f}%`", False),
            ("RAM", f"{T.bar(st['ram'])} `{st['ram']:.1f}%` • {T.fmt_bytes(st['mem_used'])} / {v['ram_gb']} GB", False),
            ("Disk used", f"`{T.fmt_bytes(st['disk_used'])}` / {v['disk_gb']} GB", True),
            ("Processes", f"`{st['procs']}`", True),
            ("Uptime", f"`{T.fmt_dur(st['uptime']) if st['uptime'] else '—'}`", True),
            ("Network", f"⬇️ `{T.fmt_bytes(st['net_rx'])}`  ⬆️ `{T.fmt_bytes(st['net_tx'])}`", False),
            ("Internal IP", f"`{st['ip'] or '—'}`", True),
            ("SSH", f"`ssh root@{info[0]} -p {info[1]}`" if info else "—", False),
            ("Published ports", "\n".join(f"`{p['host_port']}` → `{p['container_port']}`" for p in ports) or "none", False),
        ])
        await interaction.followup.send(embed=em, ephemeral=True)

    @dui.button(label="Console", style=discord.ButtonStyle.secondary, emoji="🖥️", row=1)
    async def console(self, interaction: discord.Interaction, button: dui.Button) -> None:
        await interaction.response.send_modal(CommandModal(self))

    @dui.button(label="Password", style=discord.ButtonStyle.secondary, emoji="🔑", row=1)
    async def password(self, interaction: discord.Interaction, button: dui.Button) -> None:
        v = await self._owner_only(interaction)
        if not v:
            return
        await interaction.response.defer(ephemeral=True)
        try:
            pw = await self.bot.svc.reset_password(v)
        except Exception as exc:
            return await send_error(interaction, exc, "password")
        v = await self.bot.svc.get_vps(self.vps_id)
        dm = await dm_credentials(self.bot, interaction.user.id, v, "New root password")
        await interaction.followup.send(embed=T.ok_embed(f"New root password: ||`{pw}`||\n{'Also sent to your DMs.' if dm else 'I could not DM you — copy it now.'}", "Password reset"), ephemeral=True)

    @dui.button(label="Web SSH", style=discord.ButtonStyle.secondary, emoji="🌐", row=1)
    async def web_ssh(self, interaction: discord.Interaction, button: dui.Button) -> None:
        await interaction.response.defer(ephemeral=True)
        try:
            url = await self.bot.svc.sshx(await self.bot.svc.get_vps(self.vps_id))
        except Exception as exc:
            return await send_error(interaction, exc, "sshx")
        await interaction.followup.send(embed=T.embed(f"{T.e('globe')} Web SSH ready", T.bi("Open the link — it is a full terminal in your browser (sshx)."), "ok",
                                                      [("Link", url, False), ("Stop it", "`-sshxstop`", True)]), ephemeral=True)

    # ---- row 2
    @dui.button(label="Ports", style=discord.ButtonStyle.secondary, emoji="🔌", row=2)
    async def ports(self, interaction: discord.Interaction, button: dui.Button) -> None:
        v = await self.bot.svc.get_vps(self.vps_id)
        view = PortsView(self.bot, v)
        await interaction.response.send_message(await view.text(), view=view, ephemeral=True)

    @dui.button(label="Share", style=discord.ButtonStyle.secondary, emoji="🤝", row=2)
    async def share(self, interaction: discord.Interaction, button: dui.Button) -> None:
        v = await self._owner_only(interaction)
        if not v:
            return
        await interaction.response.send_message(f"## {T.e('users')} Share `#{v['id']}`\nPeople you add can use the panel, console and SSH — but cannot delete, reinstall or reset the password.",
                                                view=ShareView(self.bot, v), ephemeral=True)

    @dui.button(label="Advanced", style=discord.ButtonStyle.secondary, emoji="⚙️", row=2)
    async def advanced(self, interaction: discord.Interaction, button: dui.Button) -> None:
        v = await self.bot.svc.get_vps(self.vps_id)
        await interaction.response.send_message(f"## {T.e('gear')} Advanced • `#{v['id']}`", view=AdvancedView(self, v), ephemeral=True)

    @dui.button(label="🔴 Live", style=discord.ButtonStyle.secondary, emoji="📡", row=2)
    async def live_btn(self, interaction: discord.Interaction, button: dui.Button) -> None:
        self.live = not self.live
        await interaction.response.defer()
        if self.live:
            self._live_task = asyncio.create_task(self._live_loop())
        elif self._live_task:
            self._live_task.cancel()
        await self._edit(interaction)

    async def _live_loop(self) -> None:
        end = time.monotonic() + 180
        try:
            while self.live and time.monotonic() < end:
                await asyncio.sleep(6)
                if not self.live:
                    break
                try:
                    await self._edit(None)
                except discord.HTTPException:
                    break
        except asyncio.CancelledError:
            return
        finally:
            if self.live:
                self.live = False
                try:
                    await self._edit(None)
                except Exception:
                    pass

    # ---- row 3
    @dui.button(label="Refresh", style=discord.ButtonStyle.primary, emoji="🔄", row=3)
    async def refresh(self, interaction: discord.Interaction, button: dui.Button) -> None:
        await interaction.response.defer()
        await self._edit(interaction)

    @dui.button(label="Close", style=discord.ButtonStyle.danger, emoji="❌", row=3)
    async def close(self, interaction: discord.Interaction, button: dui.Button) -> None:
        self.live = False
        if self._live_task:
            self._live_task.cancel()
        self.stop()
        try:
            await interaction.response.defer()
            await interaction.delete_original_response()
        except discord.HTTPException:
            await interaction.edit_original_response(embed=T.as_embed(f"## {T.e('check')} Panel closed\n{FOOTER}"), view=None)


# ------------------------------------------------------------------ sub views / modals
class CommandModal(dui.Modal, title="Run a command (as root)"):
    command = dui.TextInput(label="Command", style=discord.TextStyle.paragraph, max_length=500, placeholder="apt update && apt install -y htop")

    def __init__(self, panel: ManageView):
        super().__init__()
        self.panel = panel

    async def on_submit(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)
        try:
            v = await self.panel.bot.svc.get_vps(self.panel.vps_id)
            rc, out = await self.panel.bot.svc.run_cmd(v, "cd /root 2>/dev/null; " + str(self.command), timeout=90)
        except Exception as exc:
            return await send_error(interaction, exc, "console")
        await interaction.followup.send(embed=T.embed(f"{T.e('term')} Exit code {rc}", code_block(out), "ok" if rc == 0 else "warn"), ephemeral=True)

    async def on_error(self, interaction: discord.Interaction, error: Exception) -> None:
        await send_error(interaction, error, "console-modal")


class ReinstallView(dui.View):
    def __init__(self, panel: ManageView, v: dict):
        super().__init__(timeout=120)
        self.panel, self.v = panel, v
        sel = dui.Select(placeholder="New operating system (this wipes the VPS)…",
                         options=[discord.SelectOption(label=o.label, value=o.key, description=o.key, emoji=o.emoji) for o in images.CATALOG[:25]])
        sel.callback = self._picked  # type: ignore[assignment]
        self.sel = sel
        self.add_item(sel)

    async def _picked(self, interaction: discord.Interaction) -> None:
        key = self.sel.values[0]
        await interaction.response.edit_message(embed=T.as_embed(f"## {T.e('rocket')} Reinstalling with **{key}**… watch the panel above."), view=None)
        msg = self.panel.message
        if not msg:
            return
        svc = self.panel.bot.svc

        async def runner(progress):
            return await svc.reinstall(await svc.get_vps(self.v["id"]), key, progress)
        try:
            v = await animate(msg, key, runner)
        except Exception as exc:
            kind, text, _ = explain(exc, "reinstall")
            await msg.edit(embed=T.as_embed(f"## {T.e('cross')} Reinstall failed\n{text}\n{FOOTER}"), view=None)
            return
        await dm_credentials(self.panel.bot, v["owner_id"], v, "Your VPS was reinstalled")
        await self.panel._edit(None)


class PortModal(dui.Modal):
    def __init__(self, view: "PortsView", add: bool):
        super().__init__(title="Publish a port" if add else "Unpublish a port")
        self.view, self.add = view, add
        self.port = dui.TextInput(label="Port inside the VPS (1-65535)", max_length=5, placeholder="25565")
        self.add_item(self.port)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)
        try:
            p = int(str(self.port).strip())
            v = await self.view.bot.svc.get_vps(self.view.v["id"])
            if self.add:
                hp = await self.view.bot.svc.add_port(v, p)
                host = await self.view.bot.svc.public_host(await self.view.bot.svc.node(v["node_id"]))
                msg = f"Port `{p}` is live at `{host}:{hp}` (TCP)."
            else:
                await self.view.bot.svc.remove_port(v, p)
                msg = f"Port `{p}` is no longer published."
        except ValueError:
            return await send_error(interaction, UserError("That isn't a number."))
        except Exception as exc:
            return await send_error(interaction, exc, "ports")
        await interaction.followup.send(embed=T.ok_embed(msg, "Ports updated"), ephemeral=True)


class PortsView(dui.View):
    def __init__(self, bot: "ArizBot", v: dict):
        super().__init__(timeout=300)
        self.bot, self.v = bot, v

    async def text(self) -> str:
        v = await self.bot.svc.get_vps(self.v["id"])
        ports = await self.bot.svc.list_ports(v)
        host = await self.bot.svc.public_host(await self.bot.svc.node(v["node_id"]))
        rows = "\n".join(f"`{host}:{p['host_port']}` → VPS port `{p['container_port']}` {('• ' + p['label']) if p['label'] else ''}" for p in ports) or "No ports published yet."
        tun = await self.bot.svc.tunnel_info(v)
        t = f"\n**{T.e('globe')} Pinggy:** `{tun['url']}` • expires <t:{tun['expires_at']}:R>" if tun else ""
        return f"## {T.e('link')} Ports • `#{v['id']}`\n{rows}{t}\n-# Publish game servers, web apps and more."

    @dui.button(label="Add port", style=discord.ButtonStyle.success, emoji="➕")
    async def add(self, interaction: discord.Interaction, button: dui.Button) -> None:
        await interaction.response.send_modal(PortModal(self, True))

    @dui.button(label="Remove port", style=discord.ButtonStyle.secondary, emoji="➖")
    async def remove(self, interaction: discord.Interaction, button: dui.Button) -> None:
        await interaction.response.send_modal(PortModal(self, False))

    @dui.button(label="Pinggy IPv4 (1h)", style=discord.ButtonStyle.primary, emoji="🌍")
    async def pinggy(self, interaction: discord.Interaction, button: dui.Button) -> None:
        await interaction.response.defer(ephemeral=True)
        try:
            t = await self.bot.svc.start_tunnel(await self.bot.svc.get_vps(self.v["id"]))
        except Exception as exc:
            return await send_error(interaction, exc, "pinggy")
        host, _, port = t["url"].partition(":")
        await interaction.followup.send(embed=T.embed(f"{T.e('globe')} Pinggy tunnel is live", T.bi("A public TCP address that points to your VPS SSH."), "ok", [
            ("Address", f"`{t['url']}`", False), ("SSH", f"`ssh root@{host} -p {port}`", False),
            ("Expires", f"<t:{t['expires_at']}:R> — press the button again for a new tunnel", False)]), ephemeral=True)

    @dui.button(label="Refresh", style=discord.ButtonStyle.secondary, emoji="🔄")
    async def refresh(self, interaction: discord.Interaction, button: dui.Button) -> None:
        await interaction.response.edit_message(embed=T.as_embed(await self.text()), view=self)


class ShareView(dui.View):
    def __init__(self, bot: "ArizBot", v: dict):
        super().__init__(timeout=180)
        self.bot, self.v = bot, v

    @dui.select(cls=dui.UserSelect, placeholder="Add a person…", min_values=1, max_values=1)
    async def add(self, interaction: discord.Interaction, select: dui.UserSelect) -> None:
        u = select.values[0]
        if u.bot or u.id == self.v["owner_id"]:
            return await interaction.response.send_message(embed=T.warn_embed("Pick a real person who isn't the owner."), ephemeral=True)
        await self.bot.db.execute("INSERT OR IGNORE INTO shared(vps_id,user_id) VALUES(?,?)", self.v["id"], u.id)
        await interaction.response.send_message(embed=T.ok_embed(f"{u.mention} can now manage `#{self.v['id']}`.", "Shared"), ephemeral=True)

    @dui.select(cls=dui.UserSelect, placeholder="Remove a person…", min_values=1, max_values=1)
    async def remove(self, interaction: discord.Interaction, select: dui.UserSelect) -> None:
        u = select.values[0]
        await self.bot.db.execute("DELETE FROM shared WHERE vps_id=? AND user_id=?", self.v["id"], u.id)
        await interaction.response.send_message(embed=T.ok_embed(f"{u.mention} no longer has access.", "Unshared"), ephemeral=True)


class RenameModal(dui.Modal, title="Rename note / label"):
    note = dui.TextInput(label="Note for this VPS", max_length=100, required=False)

    def __init__(self, bot: "ArizBot", v: dict):
        super().__init__()
        self.bot, self.v = bot, v
        self.note.default = v.get("note", "")

    async def on_submit(self, interaction: discord.Interaction) -> None:
        await self.bot.db.execute("UPDATE vps SET note=? WHERE id=?", str(self.note)[:100], self.v["id"])
        await interaction.response.send_message(embed=T.ok_embed("Note saved.", "Updated"), ephemeral=True)


class SnapModal(dui.Modal, title="Create a snapshot"):
    name = dui.TextInput(label="Snapshot name (optional)", max_length=40, required=False, placeholder="before-upgrade")

    def __init__(self, bot: "ArizBot", v: dict):
        super().__init__()
        self.bot, self.v = bot, v

    async def on_submit(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)
        try:
            n = await self.bot.svc.snapshot_create(await self.bot.svc.get_vps(self.v["id"]), str(self.name))
        except Exception as exc:
            return await send_error(interaction, exc, "snapshot")
        await interaction.followup.send(embed=T.ok_embed(f"Snapshot `{n}` created.", "Snapshot"), ephemeral=True)


class AdvancedView(dui.View):
    def __init__(self, panel: ManageView, v: dict):
        super().__init__(timeout=180)
        self.panel, self.v = panel, v
        self.bot = panel.bot

    @dui.button(label="Snapshot", style=discord.ButtonStyle.primary, emoji="📸")
    async def snap(self, interaction: discord.Interaction, button: dui.Button) -> None:
        await interaction.response.send_modal(SnapModal(self.bot, self.v))

    @dui.button(label="Restore", style=discord.ButtonStyle.secondary, emoji="⏪")
    async def restore(self, interaction: discord.Interaction, button: dui.Button) -> None:
        await interaction.response.defer(ephemeral=True)
        snaps = await self.bot.svc.snapshot_list(await self.bot.svc.get_vps(self.v["id"]))
        if not snaps:
            return await interaction.followup.send(embed=T.warn_embed("No snapshots yet. Create one first."), ephemeral=True)
        await interaction.followup.send(embed=T.embed(f"{T.e('camera')} Restore snapshot", T.bi("Pick a snapshot — the VPS rolls back immediately."), "warn"), view=RestoreView(self.bot, self.v, snaps), ephemeral=True)

    @dui.button(label="Renew", style=discord.ButtonStyle.success, emoji="⏰")
    async def renew(self, interaction: discord.Interaction, button: dui.Button) -> None:
        await interaction.response.defer(ephemeral=True)
        try:
            new = await self.bot.svc.renew(await self.bot.svc.get_vps(self.v["id"]))
        except Exception as exc:
            return await send_error(interaction, exc, "renew")
        await interaction.followup.send(embed=T.ok_embed(f"Extended until <t:{new}:F> (<t:{new}:R>).", "Renewed"), ephemeral=True)

    @dui.button(label="Note", style=discord.ButtonStyle.secondary, emoji="📝")
    async def note(self, interaction: discord.Interaction, button: dui.Button) -> None:
        await interaction.response.send_modal(RenameModal(self.bot, self.v))

    @dui.button(label="Delete VPS", style=discord.ButtonStyle.danger, emoji="🗑️")
    async def delete(self, interaction: discord.Interaction, button: dui.Button) -> None:
        v = await self.bot.svc.get_vps(self.v["id"])
        if v["owner_id"] != interaction.user.id and not await self.bot.svc.is_admin(interaction.user.id):
            return await interaction.response.send_message(embed=T.warn_embed("Only the owner or an admin can delete a VPS."), ephemeral=True)
        await interaction.response.send_message(f"## {T.e('warn')} Delete `#{v['id']}` forever?\nAll data is destroyed and cannot be recovered.",
                                                view=ConfirmDelete(self.panel, v), ephemeral=True)


class RestoreView(dui.View):
    def __init__(self, bot: "ArizBot", v: dict, snaps: list[dict]):
        super().__init__(timeout=120)
        self.bot, self.v = bot, v
        sel = dui.Select(placeholder="Snapshot…", options=[discord.SelectOption(label=s["name"][:100], value=s["name"][:100]) for s in snaps[:25]])
        sel.callback = self._picked  # type: ignore[assignment]
        self.sel = sel
        self.add_item(sel)

    async def _picked(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)
        try:
            await self.bot.svc.snapshot_restore(await self.bot.svc.get_vps(self.v["id"]), self.sel.values[0])
        except Exception as exc:
            return await send_error(interaction, exc, "restore")
        await interaction.followup.send(embed=T.ok_embed(f"Restored `{self.sel.values[0]}`.", "Snapshot restored"), ephemeral=True)


class ConfirmDelete(dui.View):
    def __init__(self, panel: ManageView, v: dict):
        super().__init__(timeout=60)
        self.panel, self.v = panel, v

    @dui.button(label="Yes, delete it", style=discord.ButtonStyle.danger, emoji="🗑️")
    async def yes(self, interaction: discord.Interaction, button: dui.Button) -> None:
        await interaction.response.edit_message(embed=T.as_embed(f"{T.SPIN[0]} Deleting…"), view=None)
        try:
            await self.panel.bot.svc.delete(await self.panel.bot.svc.get_vps(self.v["id"]), interaction.user.id)
        except Exception as exc:
            return await send_error(interaction, exc, "delete")
        self.panel.live = False
        try:
            if self.panel.message:
                await self.panel.message.edit(embed=T.as_embed(f"## {T.e('check')} VPS `#{self.v['id']}` deleted\n{FOOTER}"), view=None)
        except discord.HTTPException:
            pass
        await interaction.edit_original_response(embed=T.as_embed(f"{T.e('check')} Deleted."))

    @dui.button(label="Keep it", style=discord.ButtonStyle.secondary)
    async def no(self, interaction: discord.Interaction, button: dui.Button) -> None:
        await interaction.response.edit_message(embed=T.as_embed("Cancelled."), view=None)
