"""VPS category: deploy, manage, power, access, snapshots, resize, lifetime, sharing."""
from __future__ import annotations

import re
from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands

from .. import images, lxd
from .. import ui as T
from ..base import AzCog, Ctx, admin_only, cmd
from ..config import cfg
from ..core import SSH_SCRIPT, UserError
from ..images import PLANS
from ..pages import Pages, ask, chunk_lines
from ..views import DeployFlow, ManageView, animate, dm_credentials, code_block
from ..errors import explain

ID_RE = re.compile(r"^<@!?(\d{15,25})>$|^(\d{15,25})$")


class VPS(AzCog):
    category, icon, order = "VPS Management", "🖥️", 1.5

    # ------------------------------------------------------------------ helpers
    async def owner_vps(self, ctx, ref: Optional[str]) -> dict:
        v = await self.vps_for(ctx, ref)
        if v["owner_id"] != ctx.author.id and not await self.svc.is_admin(ctx.author.id):
            raise UserError("Only the owner or an admin can do this.")
        return v

    async def _power(self, ctx, ref, action: str, title: str, done: str, owner_only: bool = False):
        v = await (self.owner_vps(ctx, ref) if owner_only else self.vps_for(ctx, ref))
        async with ctx.working(title, v["container"]) as w:
            await self.svc.power(v, action)
            await w.done(T.ok_embed(f"**{v['container']}** {done}", "Done"))

    async def parse_deploy(self, ctx, args: str):
        target, nums, plan = None, [], None
        for tok in args.split():
            low = tok.lower()
            m = ID_RE.match(tok)
            if m:
                target = int(m.group(1) or m.group(2))
            elif low in PLANS:
                plan = low
            elif re.fullmatch(r"\d{1,4}d?", low):
                nums.append(int(low.rstrip("d")))
            else:
                raise UserError(f"I don't understand `{tok[:30]}`. Usage: `{ctx.clean_prefix}deploy [@user] [ram] [cpu] [disk] [days|plan]`")
        ram, cpu, disk = PLANS[plan] if plan else (4, 2, 20)
        keys = ["ram", "cpu", "disk", "days"]
        vals = {"ram": ram, "cpu": cpu, "disk": disk, "days": cfg.DEFAULT_DAYS}
        for k, n in zip(keys, nums):
            vals[k] = n
        if len(nums) > 4:
            raise UserError("Too many numbers. Usage: `-deploy [@user] [ram] [cpu] [disk] [days]`.")
        user = None
        if ctx.message and ctx.message.mentions:
            user = ctx.message.mentions[0]
        elif target:
            user = (ctx.guild.get_member(target) if ctx.guild else None) or await self.bot.fetch_user(target)
        return (user or ctx.author), vals

    async def start_deploy(self, ctx, user, vals):
        if user.bot:
            raise UserError("Bots can't own a VPS.")
        self.svc.check_specs(vals["ram"], vals["cpu"], vals["disk"])
        if not 0 <= vals["days"] <= 3650:
            raise UserError("Days must be between 0 (never expires) and 3650.")
        flow = DeployFlow(self.bot, ctx.author.id, user, ctx.guild.id if ctx.guild else 0, vals["ram"], vals["cpu"], vals["disk"], vals["days"])
        await flow.start(ctx)
        if ctx.interaction is not None and flow.msg is not None:  # long deploys outlive the 15-minute interaction token
            try:
                flow.msg = await flow.msg.channel.fetch_message(flow.msg.id)
            except (discord.HTTPException, AttributeError):
                pass

    # ------------------------------------------------------------------ deploy
    @cmd("deploy", "Admin: deploy a VPS → -deploy [@user] [ram] [cpu] [disk] [days|plan]", ["create", "newvps"])
    @admin_only()
    @commands.guild_only()
    async def deploy(self, ctx, *, args: str = ""):
        user, vals = await self.parse_deploy(ctx, args)
        await self.start_deploy(ctx, user, vals)

    @app_commands.command(name="deploy", description="Admin: deploy a VPS for a member (node → OS → live progress)")
    @app_commands.describe(user="Who receives the VPS", ram="RAM in GB", cpu="vCPU cores", disk="Disk in GB", days="Lifetime in days (0 = never)")
    @app_commands.guild_only()
    async def slash_deploy(self, interaction: discord.Interaction, user: Optional[discord.User] = None,
                           ram: app_commands.Range[int, 1, 512] = 4, cpu: app_commands.Range[int, 1, 128] = 2,
                           disk: app_commands.Range[int, 1, 4000] = 20, days: app_commands.Range[int, 0, 3650] = 30):
        if not await self.svc.is_admin(interaction.user.id):
            return await interaction.response.send_message(embed=T.warn_embed("Only ArizNodes admins can deploy VPS.", "No access"), ephemeral=True)
        ctx = await Ctx.from_interaction(interaction)
        await self.start_deploy(ctx, user or interaction.user, {"ram": ram, "cpu": cpu, "disk": disk, "days": days})

    @cmd("plans", "Show the plan presets you can pass to -deploy.", ["packages"], hybrid=True)
    async def plans(self, ctx):
        rows = [f"**{n.title()}** — `{r} GB` RAM • `{c}` vCPU • `{d} GB` disk" for n, (r, c, d) in PLANS.items()]
        await ctx.card(f"{T.e('box')} Plans", "\n".join(rows) + f"\n\nUse: `{ctx.clean_prefix}deploy @user pro`", "info",
                       [("Limits", f"Max `{cfg.MAX_RAM_GB} GB` RAM • `{cfg.MAX_CPU}` vCPU • `{cfg.MAX_DISK_GB} GB` disk • `{cfg.MAX_VPS_PER_USER}` VPS per user", False)])

    @cmd("images", "List every operating system you can deploy.", ["os_list", "oslist"], hybrid=True)
    async def images_cmd(self, ctx):
        lines = [f"{o.emoji} **{o.label}** — `{o.key}`" for o in images.CATALOG]
        await Pages(ctx.author.id, f"{T.e('tux')} Operating systems ({len(images.CATALOG)})", chunk_lines(lines)).send(ctx)

    # ------------------------------------------------------------------ panels & info
    @cmd("manage", "Open the control panel (buttons) for your VPS.", ["panel", "control"], hybrid=True)
    async def manage(self, ctx, vps: Optional[str] = None):
        await ctx.defer()
        v = await self.vps_for(ctx, vps)
        await ManageView(self.bot, v, ctx.author.id).send(ctx)

    @cmd("myvps", "List the VPS you own or were given access to.", ["servers", "vpslist"], hybrid=True)
    async def myvps(self, ctx):
        rows = await self.svc.user_vps(ctx.author.id)
        if not rows:
            return await ctx.warn("You don't have a VPS yet. Ask an admin to deploy one for you.", "No servers")
        nodes = {n["id"]: n["name"] for n in await self.svc.nodes_usage()}
        lines = [f"{T.status_dot(r['status'])} **#{r['id']}** `{r['container']}` • {nodes.get(r['node_id'], '?')} • `{r['os_key']}`\n"
                 f"┗ `{r['ram_gb']}GB` • `{r['cpu']}` vCPU • `{r['disk_gb']}GB` • {T.lifetime_line(r['expires_at'], bool(r['suspended']))}" for r in rows]
        await Pages(ctx.author.id, f"{T.e('server')} Your servers ({len(rows)})", chunk_lines(lines)).send(ctx)

    @cmd("vpsinfo", "Detailed information about one VPS.", ["info", "vinfo"], hybrid=True)
    async def vpsinfo(self, ctx, vps: Optional[str] = None):
        await ctx.defer()
        v = await self.vps_for(ctx, vps)
        node = await self.svc.node(v["node_id"])
        st = await self.svc.stats(v)
        ssh = await self.svc.ssh_info(v)
        await ctx.card(f"{T.e('server')} {v['container']}", T.bi(f"#{v['id']} • {st['status']}"), "info", [
            ("Owner", f"<@{v['owner_id']}>", True), ("Node", node["name"], True), ("OS", f"`{v['os_key']}`", True),
            ("Specs", f"`{v['ram_gb']} GB` • `{v['cpu']}` vCPU • `{v['disk_gb']} GB`", False),
            ("CPU", f"{T.bar(st['cpu'])} `{st['cpu']:.1f}%`", True), ("RAM", f"{T.bar(st['ram'])} `{st['ram']:.1f}%`", True),
            ("Lifetime", T.lifetime_line(v["expires_at"], bool(v["suspended"])), False),
            ("SSH", f"`ssh root@{ssh[0]} -p {ssh[1]}`" if ssh else "—", False),
            ("Note", v["note"] or "—", False)])

    @cmd("stats", "Live CPU, RAM, disk and network usage.", ["usage", "vstats"], hybrid=True)
    async def stats(self, ctx, vps: Optional[str] = None):
        await ctx.defer()
        v = await self.vps_for(ctx, vps)
        st = await self.svc.stats(v)
        await ctx.card(f"{T.e('chart')} Stats • {v['container']}", T.bi(st["status"]), "info", [
            ("CPU", f"{T.bar(st['cpu'])} `{st['cpu']:.1f}%`", False),
            ("RAM", f"{T.bar(st['ram'])} `{st['ram']:.1f}%` • {T.fmt_bytes(st['mem_used'])} / {v['ram_gb']} GB", False),
            ("Disk", f"`{T.fmt_bytes(st['disk_used'])}` / {v['disk_gb']} GB", True), ("Processes", f"`{st['procs']}`", True),
            ("Uptime", f"`{T.fmt_dur(st['uptime']) if st['uptime'] else '—'}`", True),
            ("Network", f"⬇️ `{T.fmt_bytes(st['net_rx'])}`  ⬆️ `{T.fmt_bytes(st['net_tx'])}`", False)])

    @cmd("vpsstatus", "Quick live status of every VPS you can access.", ["mystatus"])
    async def vpsstatus(self, ctx):
        rows = await self.svc.user_vps(ctx.author.id)
        if not rows:
            return await ctx.warn("You don't have a VPS yet.", "No servers")
        lines = []
        for r in rows[:25]:
            node = await self.svc.node(r["node_id"])
            s = await lxd.status(node["remote"], r["container"])
            lines.append(f"{T.status_dot(s)} **#{r['id']}** `{r['container']}` — `{s}`")
        await ctx.card(f"{T.e('chart')} Live status", "\n".join(lines), "info")

    @cmd("limits", "Show how many VPS you may own and the size limits.", ["quota"])
    async def limits(self, ctx):
        mine = len(await self.svc.user_vps(ctx.author.id, include_shared=False))
        mx = await self.svc.limit_for(ctx.author.id)
        await ctx.card(f"{T.e('shield')} Your limits", T.bi(f"{mine} / {mx} servers used"), "info",
                       [("Max size", f"`{cfg.MAX_RAM_GB} GB` RAM • `{cfg.MAX_CPU}` vCPU • `{cfg.MAX_DISK_GB} GB` disk", False)])

    # ------------------------------------------------------------------ power
    @cmd("start", "Start your VPS.", ["boot", "poweron"], hybrid=True)
    async def start(self, ctx, vps: Optional[str] = None):
        await ctx.defer()
        await self._power(ctx, vps, "start", "Starting VPS", "is up and running.")

    @cmd("stop", "Gracefully stop your VPS.", ["shutdown_vps", "poweroff"], hybrid=True)
    async def stop(self, ctx, vps: Optional[str] = None):
        await ctx.defer()
        await self._power(ctx, vps, "stop", "Stopping VPS", "was stopped.")

    @cmd("restart", "Restart your VPS.", ["reboot"], hybrid=True)
    async def restart(self, ctx, vps: Optional[str] = None):
        await ctx.defer()
        await self._power(ctx, vps, "restart", "Restarting VPS", "was restarted.")

    @cmd("kill", "Force-stop a frozen VPS immediately.", ["forcekill"])
    async def kill(self, ctx, vps: Optional[str] = None):
        await self._power(ctx, vps, "kill", "Killing VPS", "was force-stopped.", owner_only=True)

    @cmd("pause", "Freeze the VPS (keeps memory, uses no CPU).", ["freeze"])
    async def pause(self, ctx, vps: Optional[str] = None):
        await self._power(ctx, vps, "pause", "Pausing VPS", "is paused.", owner_only=True)

    @cmd("resume", "Unfreeze a paused VPS.", ["unfreeze"])
    async def resume(self, ctx, vps: Optional[str] = None):
        await self._power(ctx, vps, "resume", "Resuming VPS", "is running again.", owner_only=True)

    @cmd("delete", "Permanently delete a VPS (asks to confirm).", ["destroy", "deletevps"])
    async def delete(self, ctx, vps: Optional[str] = None):
        v = await self.owner_vps(ctx, vps)
        if not await ask(ctx, f"Delete **{v['container']}** (#{v['id']}) forever? All data is destroyed and cannot be recovered.", "Yes, delete it"):
            return
        async with ctx.working("Deleting VPS", v["container"]) as w:
            await self.svc.delete(v, ctx.author.id)
            await w.done(T.ok_embed(f"**{v['container']}** was deleted.", "Deleted"))

    @cmd("reinstall", "Wipe the VPS and install another OS → -reinstall <os> [vps]", ["rebuild", "wipe"])
    async def reinstall(self, ctx, os_name: str, vps: Optional[str] = None):
        v = await self.owner_vps(ctx, vps)
        osd = images.find(os_name)
        if not osd:
            raise UserError(f"Unknown OS `{os_name[:30]}`. See `{ctx.clean_prefix}images`.")
        if not await ask(ctx, f"Reinstall **{v['container']}** with **{osd.key}**? **Every file on it will be erased.**", "Yes, wipe it"):
            return
        msg = await ctx.send(T.creating_text(osd.key, 0, 0))

        async def runner(progress):
            return await self.svc.reinstall(await self.svc.get_vps(v["id"]), osd.key, progress)
        try:
            nv = await animate(msg, osd.key, runner)
        except Exception as exc:
            _, text, _ = explain(exc, "reinstall")
            return await msg.edit(embed=T.as_embed(f"## {T.e('cross')} Reinstall failed\n{text}\n{cfg_footer()}"))
        dm = await dm_credentials(self.bot, nv["owner_id"], nv, "Your VPS was reinstalled")
        await msg.edit(embed=T.as_embed(f"## {T.e('check')} Reinstalled with **{osd.key}**\n{'New credentials were sent to the owner by DM.' if dm else 'I could not DM the owner — use `-resetpass`.'}\n{cfg_footer()}"))

    # ------------------------------------------------------------------ access
    @cmd("ssh", "Show how to connect with SSH.", ["connect", "sshinfo"], hybrid=True)
    async def ssh(self, ctx, vps: Optional[str] = None):
        v = await self.vps_for(ctx, vps)
        info = await self.svc.ssh_info(v)
        if not info:
            raise UserError("No SSH port is published yet. Use `-ports` or ask an admin.")
        tun = await self.svc.tunnel_info(v)
        fields = [("Direct SSH", f"```ssh root@{info[0]} -p {info[1]}```", False)]
        if tun:
            h, _, p = tun["url"].partition(":")
            fields.append(("Pinggy (IPv4 tunnel)", f"```ssh root@{h} -p {p}```expires <t:{tun['expires_at']}:R>", False))
        fields.append(("Password", "Sent to your DMs • `-creds` to resend • `-resetpass` for a new one", False))
        await ctx.card(f"{T.e('term')} Connect • {v['container']}", T.bi("Use any SSH client (OpenSSH, PuTTY, Termius)."), "info", fields)

    @cmd("creds", "Send the VPS credentials to your DMs again.", ["credentials", "password"])
    async def creds(self, ctx, vps: Optional[str] = None):
        v = await self.owner_vps(ctx, vps)
        if ctx.interaction is not None:
            await ctx.defer(ephemeral=True)
        ok = await dm_credentials(self.bot, ctx.author.id, v)
        await (ctx.ok("Credentials sent to your DMs.", "Check your DMs") if ok else ctx.warn("I couldn't DM you. Enable DMs and retry.", "DMs closed"))

    @cmd("resetpass", "Generate a new root password (sent by DM).", ["newpass", "resetpassword"], hybrid=True)
    async def resetpass(self, ctx, vps: Optional[str] = None):
        await ctx.defer(ephemeral=True)
        v = await self.owner_vps(ctx, vps)
        pw = await self.svc.reset_password(v)
        v = await self.svc.get_vps(v["id"])
        dm = await dm_credentials(self.bot, ctx.author.id, v, "New root password")
        await ctx.send(embed=T.ok_embed("A new password was generated and sent to your DMs." if dm else f"New password: ||`{pw}`|| (I couldn't DM you).", "Password reset"), ephemeral=True)

    @cmd("sshx", "Open a browser terminal (sshx web SSH).", ["websh", "webssh"], hybrid=True)
    async def sshx(self, ctx, vps: Optional[str] = None):
        await ctx.defer(ephemeral=True)
        v = await self.vps_for(ctx, vps)
        async with ctx.working("Starting sshx", "Installing and launching the web terminal…") as w:
            url = await self.svc.sshx(v)
            await w.done(T.embed(f"{T.e('globe')} Web SSH ready", T.bi("Open the link — a full terminal in your browser."), "ok",
                                 [("Link", url, False), ("Stop it", "`-sshxstop`", True)]))

    @cmd("sshxstop", "Stop the sshx web terminal.", ["websshstop"])
    async def sshxstop(self, ctx, vps: Optional[str] = None):
        v = await self.vps_for(ctx, vps)
        await self.svc.sshx_stop(v)
        await ctx.ok("The web terminal was stopped.", "sshx stopped")

    @cmd("fixssh", "Re-install and repair OpenSSH inside the VPS.", ["repairssh"])
    async def fixssh(self, ctx, vps: Optional[str] = None):
        v = await self.owner_vps(ctx, vps)
        remote = (await self.svc.node(v["node_id"]))["remote"]
        if await lxd.status(remote, v["container"]) != "Running":
            raise UserError("Start the VPS first.")
        async with ctx.working("Repairing SSH", "Installing OpenSSH and enabling root login…") as w:
            rc, out, err = await lxd.exec_sh(remote, v["container"], SSH_SCRIPT, timeout=420, check=False, env={"PW": v["root_pw"]})
            if rc != 0:
                raise UserError(f"Repair failed: {(out or err)[-250:]}")
            await w.done(T.ok_embed("SSH is installed, running and the root password was re-applied.", "SSH repaired"))

    @cmd("exec", "Run one command inside your VPS as root.", ["run", "sh"], hybrid=True)
    @commands.cooldown(3, 10, commands.BucketType.user)
    async def exec_cmd(self, ctx, *, command: str):
        await ctx.defer()
        v = await self.vps_for(ctx, None) if False else None
        # ambiguity-safe: "-exec <id> <command>" targets a specific VPS
        parts = command.split(None, 1)
        ref = None
        if len(parts) == 2 and re.fullmatch(r"#?\d{1,9}", parts[0]):
            ref, command = parts[0], parts[1]
        v = await self.vps_for(ctx, ref)
        rc, out = await self.svc.run_cmd(v, "cd /root 2>/dev/null; " + command, timeout=90)
        await ctx.send(f"**{T.e('term')} `{v['container']}` • exit `{rc}`**\n{code_block(out)}")

    @cmd("diag", "Diagnose a VPS: state, IP, internet, SSH, ports.", ["diagnose", "checkvps"], hybrid=True)
    async def diag(self, ctx, vps: Optional[str] = None):
        await ctx.defer()
        v = await self.vps_for(ctx, vps)
        remote = (await self.svc.node(v["node_id"]))["remote"]
        rows: list[str] = []
        status = await lxd.status(remote, v["container"])
        rows.append(f"{T.e('on') if status == 'Running' else T.e('off')} State: `{status}`")
        if status == "Running":
            ip = await lxd.ipv4(remote, v["container"])
            rows.append(f"{T.e('on') if ip else T.e('off')} Internal IP: `{ip or 'none'}`")
            checks = [("Internet (ping 1.1.1.1)", "ping -c1 -W2 1.1.1.1 >/dev/null 2>&1"),
                      ("DNS (google.com)", "getent hosts google.com >/dev/null 2>&1 || nslookup google.com >/dev/null 2>&1"),
                      ("SSH daemon", "(ss -ltn 2>/dev/null || netstat -ltn 2>/dev/null) | grep -q ':22 '")]
            for label, sh in checks:
                rc, _, _ = await lxd.exec_sh(remote, v["container"], sh, timeout=20, check=False)
                rows.append(f"{T.e('on') if rc == 0 else T.e('off')} {label}: `{'ok' if rc == 0 else 'FAILED'}`")
        ports = await self.svc.list_ports(v)
        rows.append(f"{T.e('on') if any(p['container_port'] == 22 for p in ports) else T.e('off')} SSH port published: `{'yes' if ports else 'no'}`")
        tip = "" if all("FAILED" not in r and "none" not in r for r in rows) else "\n\n**Tips:** `-fixssh` repairs SSH • admins can run `-netfix` for internet problems."
        await ctx.card(f"{T.e('wrench')} Diagnosis • {v['container']}", "\n".join(rows) + tip, "info")

    # ------------------------------------------------------------------ notes / lifetime
    @cmd("note", "Set a note on your VPS (shown in info).", ["setnote", "label"])
    async def note(self, ctx, *, text: str = ""):
        parts = text.split(None, 1)
        ref = None
        if parts and re.fullmatch(r"#?\d{1,9}", parts[0]):
            ref, text = parts[0], (parts[1] if len(parts) > 1 else "")
        v = await self.owner_vps(ctx, ref)
        await self.db.execute("UPDATE vps SET note=? WHERE id=?", text[:100], v["id"])
        await ctx.ok("Note cleared." if not text else f"Note saved: {text[:100]}", "Note")

    @cmd("renew", "Extend your VPS lifetime.", ["extend"], hybrid=True)
    async def renew(self, ctx, vps: Optional[str] = None):
        v = await self.owner_vps(ctx, vps)
        new = await self.svc.renew(v)
        await ctx.ok(f"**{v['container']}** now lasts until <t:{new}:F> (<t:{new}:R>).", "Renewed")

    @cmd("expires", "When does my VPS expire?", ["lifetime", "timeleft"], hybrid=True)
    async def expires(self, ctx, vps: Optional[str] = None):
        v = await self.vps_for(ctx, vps)
        await ctx.card(f"{T.e('clock')} Lifetime • {v['container']}", T.lifetime_line(v["expires_at"], bool(v["suspended"])), "info",
                       [("Renew", f"`{ctx.clean_prefix}renew {v['id']}`", True), ("Grace period", f"`{cfg.GRACE_DAYS}` days after expiry", True)])

    # ------------------------------------------------------------------ snapshots
    @cmd("snapshot", "Create a snapshot (restore point) → -snapshot [name] [vps]", ["snap", "backup_vps"])
    async def snapshot(self, ctx, name: Optional[str] = None, vps: Optional[str] = None):
        v = await self.owner_vps(ctx, vps)
        async with ctx.working("Creating snapshot", v["container"]) as w:
            n = await self.svc.snapshot_create(v, name)
            await w.done(T.ok_embed(f"Snapshot `{n}` created for **{v['container']}**.", "Snapshot saved"))

    @cmd("snapshots", "List snapshots of your VPS.", ["snaps"])
    async def snapshots(self, ctx, vps: Optional[str] = None):
        v = await self.vps_for(ctx, vps)
        snaps = await self.svc.snapshot_list(v)
        await ctx.card(f"{T.e('camera')} Snapshots • {v['container']}", "\n".join(f"• `{s['name']}`" for s in snaps) or "*No snapshots yet.* Create one with `-snapshot`.", "info")

    @cmd("restore", "Roll the VPS back to a snapshot → -restore <name> [vps]", ["rollback"])
    async def restore(self, ctx, name: str, vps: Optional[str] = None):
        v = await self.owner_vps(ctx, vps)
        if not await ask(ctx, f"Roll **{v['container']}** back to `{name[:40]}`? Changes made after the snapshot are lost.", "Yes, restore"):
            return
        async with ctx.working("Restoring snapshot", name[:40]) as w:
            await self.svc.snapshot_restore(v, name)
            await w.done(T.ok_embed(f"Restored `{name[:40]}`.", "Snapshot restored"))

    @cmd("delsnap", "Delete a snapshot → -delsnap <name> [vps]", ["delsnapshot", "rmsnap"])
    async def delsnap(self, ctx, name: str, vps: Optional[str] = None):
        v = await self.owner_vps(ctx, vps)
        await self.svc.snapshot_delete(v, name)
        await ctx.ok(f"Snapshot `{name[:40]}` deleted.", "Deleted")

    # ------------------------------------------------------------------ resize (admin)
    async def _resize(self, ctx, ref, ram=None, cpu=None, disk=None):
        v = await self.admin_vps(ref)
        n_ram, n_cpu, n_disk = ram or v["ram_gb"], cpu or v["cpu"], disk or v["disk_gb"]
        self.svc.check_specs(n_ram, n_cpu, n_disk)
        node = await self.svc.node(v["node_id"])
        async with ctx.working("Resizing VPS", v["container"]) as w:
            warns = await lxd.apply_limits(node["remote"], v["container"], memory_gb=n_ram, cpu=n_cpu, disk_gb=n_disk)
            await self.db.execute("UPDATE vps SET ram_gb=?, cpu=?, disk_gb=? WHERE id=?", n_ram, n_cpu, n_disk, v["id"])
            await self.db.audit(ctx.author.id, "resize", f"#{v['id']} {n_ram}/{n_cpu}/{n_disk}")
            await w.done(T.ok_embed(f"**{v['container']}** is now `{n_ram} GB` RAM • `{n_cpu}` vCPU • `{n_disk} GB` disk." + (f"\n{warns[0]}" if warns else ""), "Resized"))

    @cmd("setram", "Admin: change RAM (GB) → -setram <vps> <gb>", ["ram"])
    @admin_only()
    async def setram(self, ctx, vps: str, gb: int):
        await self._resize(ctx, vps, ram=gb)

    @cmd("setcpu", "Admin: change vCPU cores → -setcpu <vps> <cores>", ["cpu"])
    @admin_only()
    async def setcpu(self, ctx, vps: str, cores: int):
        await self._resize(ctx, vps, cpu=cores)

    @cmd("setdisk", "Admin: change disk (GB) → -setdisk <vps> <gb>", ["disk"])
    @admin_only()
    async def setdisk(self, ctx, vps: str, gb: int):
        await self._resize(ctx, vps, disk=gb)

    @cmd("resize", "Admin: change RAM, CPU and disk at once → -resize <vps> <ram> <cpu> <disk>")
    @admin_only()
    async def resize(self, ctx, vps: str, ram: int, cpu: int, disk: int):
        await self._resize(ctx, vps, ram, cpu, disk)

    # ------------------------------------------------------------------ sharing
    @cmd("share", "Give another member access to your VPS panel.", ["adduser"])
    async def share(self, ctx, member: discord.Member, vps: Optional[str] = None):
        v = await self.owner_vps(ctx, vps)
        if member.bot or member.id == v["owner_id"]:
            raise UserError("Pick a real person who isn't the owner.")
        await self.db.execute("INSERT OR IGNORE INTO shared(vps_id,user_id) VALUES(?,?)", v["id"], member.id)
        await ctx.ok(f"{member.mention} can now manage **{v['container']}** (no delete / reinstall / password).", "Shared")

    @cmd("unshare", "Remove someone's access to your VPS.", ["removeuser"])
    async def unshare(self, ctx, member: discord.Member, vps: Optional[str] = None):
        v = await self.owner_vps(ctx, vps)
        await self.db.execute("DELETE FROM shared WHERE vps_id=? AND user_id=?", v["id"], member.id)
        await ctx.ok(f"{member.mention} no longer has access.", "Unshared")

    @cmd("shared", "See who has access to your VPS.", ["access"])
    async def shared(self, ctx, vps: Optional[str] = None):
        v = await self.owner_vps(ctx, vps)
        rows = await self.db.all("SELECT user_id FROM shared WHERE vps_id=?", v["id"])
        await ctx.card(f"{T.e('users')} Access • {v['container']}", f"**Owner:** <@{v['owner_id']}>\n" + ("\n".join(f"• <@{r['user_id']}>" for r in rows) or "*Nobody else.*"), "info")


def cfg_footer() -> str:
    from ..config import FOOTER
    return FOOTER


async def setup(bot):
    await bot.add_cog(VPS(bot))
