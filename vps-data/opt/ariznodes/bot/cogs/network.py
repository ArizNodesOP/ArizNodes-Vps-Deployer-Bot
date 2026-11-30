"""Network & Access: published ports, Pinggy tunnels (dedicated IPv4 style address), SSH keys, speed tests."""
from __future__ import annotations

import re
import shlex
import time
from typing import Optional

from discord.ext import commands

from .. import lxd
from .. import ui as T
from ..base import AzCog, admin_only, cmd
from ..core import UserError
from ..views import code_block

KEY_RE = re.compile(r"^(ssh-(rsa|ed25519|dss)|ecdsa-sha2-nistp\d+|sk-[a-z0-9@.-]+) [A-Za-z0-9+/=]{20,} ?[^\r\n]{0,80}$")

NETFIX = r"""
set +e
echo "[1/5] forwarding"; sysctl -w net.ipv4.ip_forward=1 >/dev/null
echo "[2/5] docker/iptables: allow the LXD bridge"
for br in lxdbr0 lxcbr0; do
  ip link show $br >/dev/null 2>&1 || continue
  iptables -C FORWARD -i $br -j ACCEPT 2>/dev/null || iptables -I FORWARD -i $br -j ACCEPT
  iptables -C FORWARD -o $br -m state --state RELATED,ESTABLISHED -j ACCEPT 2>/dev/null || iptables -I FORWARD -o $br -m state --state RELATED,ESTABLISHED -j ACCEPT
  iptables -C INPUT -i $br -j ACCEPT 2>/dev/null || iptables -I INPUT -i $br -j ACCEPT
  iptables -t nat -C POSTROUTING -s "$(ip -4 -o addr show $br | awk '{print $4}' | head -n1)" ! -o $br -j MASQUERADE 2>/dev/null || \
    iptables -t nat -A POSTROUTING -s "$(ip -4 -o addr show $br | awk '{print $4}' | head -n1)" ! -o $br -j MASQUERADE
  iptables -C DOCKER-USER -i $br -j ACCEPT 2>/dev/null || iptables -I DOCKER-USER -i $br -j ACCEPT 2>/dev/null
done
echo "[3/5] ufw"
command -v ufw >/dev/null && ufw status 2>/dev/null | grep -q active && { ufw allow in on lxdbr0 >/dev/null; ufw route allow in on lxdbr0 >/dev/null; }
echo "[4/5] firewalld"
command -v firewall-cmd >/dev/null && firewall-cmd --zone=trusted --add-interface=lxdbr0 --permanent >/dev/null 2>&1 && firewall-cmd --reload >/dev/null 2>&1
echo "[5/5] done"
"""


class Network(AzCog):
    category, icon, order = "Network & Access", "🌐", 3

    # ------------------------------------------------------------------ ports
    @commands.group(name="ports", aliases=["port", "portmap"], invoke_without_command=True,
                    help="Published ports → -ports [vps] | -ports add <vps> <port> | -ports remove <vps> <port>",
                    brief="List or manage published ports (add / remove).")
    async def ports(self, ctx, vps: Optional[str] = None):
        v = await self.vps_for(ctx, vps)
        await self._show_ports(ctx, v)

    async def _show_ports(self, ctx, v: dict):
        rows = await self.svc.list_ports(v)
        host = await self.svc.public_host(await self.svc.node(v["node_id"]))
        lines = [f"`{r['container_port']}` ➜ **{host}:{r['host_port']}** {('• ' + r['label']) if r['label'] else ''}" for r in rows]
        await ctx.card(f"{T.e('globe')} Ports • {v['container']}", "\n".join(lines) or "*No ports published.*", "info",
                       [("Add one", f"`{ctx.clean_prefix}ports add {v['id']} <port>`", False)])

    @ports.command(name="add", help="Publish a container port on the host.")
    async def ports_add(self, ctx, vps: str, port: int):
        v = await self.owner_vps(ctx, vps)
        async with ctx.working("Publishing port", f"{v['container']} • {port}") as w:
            hp = await self.svc.add_port(v, port)
            host = await self.svc.public_host(await self.svc.node(v["node_id"]))
            await w.done(T.ok_embed(f"Port **{port}** is now reachable at **{host}:{hp}**", "Port published"))

    @ports.command(name="remove", aliases=["del", "delete", "rm"], help="Stop publishing a port.")
    async def ports_remove(self, ctx, vps: str, port: int):
        v = await self.owner_vps(ctx, vps)
        await self.svc.remove_port(v, port)
        await ctx.ok(f"Port **{port}** is no longer published.", "Port removed")

    @ports.command(name="list", help="List published ports.")
    async def ports_list(self, ctx, vps: Optional[str] = None):
        await self._show_ports(ctx, await self.vps_for(ctx, vps))

    @cmd("portadd", "Publish a port → -portadd <vps> <port>", ["openport"])
    async def portadd(self, ctx, vps: str, port: int):
        await self.ports_add(ctx, vps, port)

    @cmd("portdel", "Unpublish a port → -portdel <vps> <port>", ["closeport"])
    async def portdel(self, ctx, vps: str, port: int):
        await self.ports_remove(ctx, vps, port)

    @cmd("portlist", "List ports of a VPS.", ["openports"])
    async def portlist(self, ctx, vps: Optional[str] = None):
        await self._show_ports(ctx, await self.vps_for(ctx, vps))

    # ------------------------------------------------------------------ pinggy
    @cmd("tunnel", "Create a Pinggy tunnel (public IPv4 address, valid 1 hour) → -tunnel [vps] [port]", ["pinggy", "ipv4"], hybrid=True)
    async def tunnel(self, ctx, vps: Optional[str] = None, port: int = 22):
        await ctx.defer()
        v = await self.owner_vps(ctx, vps)
        async with ctx.working("Opening Pinggy tunnel", f"{v['container']} • port {port}") as w:
            t = await self.svc.start_tunnel(v, port)
            host, _, p = t["url"].partition(":")
            await w.done(T.embed(f"{T.e('globe')} Pinggy tunnel is live", T.bi("Public TCP address for your VPS."), "ok", [
                ("Address", f"`{t['url']}`", False),
                ("SSH", f"`ssh root@{host} -p {p}`" if port == 22 else f"`{host}:{p}` ➜ VPS port `{port}`", False),
                ("Expires", f"<t:{t['expires_at']}:R>", True),
                ("Need more time?", f"Run `{ctx.clean_prefix}tunnel` again after it expires.", False)]))

    @cmd("tunnelstop", "Close your Pinggy tunnel.", ["pinggystop"])
    async def tunnelstop(self, ctx, vps: Optional[str] = None):
        v = await self.owner_vps(ctx, vps)
        self.svc.stop_tunnel(v["id"])
        await ctx.ok(f"Tunnel for **{v['container']}** closed.", "Tunnel closed")

    @cmd("tunnelinfo", "Show your active Pinggy tunnel and its remaining time.", ["tunnelstatus"])
    async def tunnelinfo(self, ctx, vps: Optional[str] = None):
        v = await self.vps_for(ctx, vps)
        t = await self.svc.tunnel_info(v)
        if not t:
            return await ctx.warn(f"No active tunnel. Create one with `{ctx.clean_prefix}tunnel`.", "No tunnel")
        host, _, p = t["url"].partition(":")
        await ctx.card(f"{T.e('globe')} Tunnel • {v['container']}", f"`ssh root@{host} -p {p}`\nExpires <t:{t['expires_at']}:R>", "info")

    @cmd("tunnels", "Admin: list every active Pinggy tunnel.", ["alltunnels"])
    @admin_only()
    async def tunnels(self, ctx):
        rows = await self.db.all("SELECT t.*, v.container FROM tunnels t JOIN vps v ON v.id=t.vps_id ORDER BY t.expires_at")
        lines = [f"**#{r['vps_id']}** `{r['container']}` — `{r['url']}` • <t:{r['expires_at']}:R>" for r in rows]
        await ctx.card(f"{T.e('globe')} Active tunnels ({len(rows)})", "\n".join(lines) or "*None.*", "info")

    # ------------------------------------------------------------------ addresses
    @cmd("ip", "Show internal and public addresses of your VPS.", ["vpsip", "address"], hybrid=True)
    async def ip(self, ctx, vps: Optional[str] = None):
        await ctx.defer()
        v = await self.vps_for(ctx, vps)
        node = await self.svc.node(v["node_id"])
        internal = await lxd.ipv4(node["remote"], v["container"])
        ssh = await self.svc.ssh_info(v)
        await ctx.card(f"{T.e('net')} Addresses • {v['container']}", "", "info", [
            ("Internal (LAN)", f"`{internal or 'offline'}`", True), ("Host", f"`{await self.svc.public_host(node)}`", True),
            ("SSH", f"`ssh root@{ssh[0]} -p {ssh[1]}`" if ssh else "—", False)])

    @cmd("hostip", "Show the public address of the host machine.", ["myip"])
    async def hostip(self, ctx):
        await ctx.ok(f"Host address: **{await self.svc.public_host()}**", "Host IP")

    @cmd("sshcmd", "Just the SSH command for your VPS (easy to copy).", ["sshline"])
    async def sshcmd(self, ctx, vps: Optional[str] = None):
        v = await self.vps_for(ctx, vps)
        info = await self.svc.ssh_info(v)
        if not info:
            raise UserError("No SSH port is published yet. Run `-fixssh` or `-ports add <vps> 22`.")
        await ctx.send(f"```ssh root@{info[0]} -p {info[1]}```")

    # ------------------------------------------------------------------ tools
    @cmd("speedtest", "Measure download speed from inside your VPS.", ["vspeed"])
    async def speedtest(self, ctx, vps: Optional[str] = None):
        await ctx.defer()
        v = await self.vps_for(ctx, vps)
        script = ("curl -s -m 40 -o /dev/null -w '%{speed_download}' 'https://speed.cloudflare.com/__down?bytes=50000000' 2>/dev/null "
                  "|| echo FAIL")
        t0 = time.time()
        rc, out = await self.svc.run_cmd(v, script, timeout=60)
        out = out.strip()
        try:
            mbit = float(out) * 8 / 1_000_000
            text = f"Download: **{mbit:.1f} Mbit/s** (took {time.time() - t0:.0f}s)"
            kind = "ok"
        except ValueError:
            text, kind = "Could not measure — is `curl` installed and does the VPS have internet? Try `-vping`.", "warn"
        await ctx.card(f"{T.e('bolt')} Speed test • {v['container']}", text, kind)

    @cmd("addkey", "Add an SSH public key for root → -addkey <key> [vps]", ["sshkey"])
    async def addkey(self, ctx, *, key: str):
        parts = key.strip().split()
        ref = None
        if parts and re.fullmatch(r"#?\d{1,9}", parts[0]):
            ref, key = parts[0], " ".join(parts[1:])
        key = key.strip()
        if not KEY_RE.match(key):
            raise UserError("That doesn't look like an SSH public key (it should start with `ssh-ed25519` or `ssh-rsa`).")
        v = await self.owner_vps(ctx, ref)
        script = f"mkdir -p /root/.ssh && chmod 700 /root/.ssh && printf '%s\\n' {shlex.quote(key)} >> /root/.ssh/authorized_keys && chmod 600 /root/.ssh/authorized_keys && echo added"
        rc, out = await self.svc.run_cmd(v, script, 30)
        if rc != 0:
            raise UserError(f"Could not add the key: {out[-200:]}")
        await ctx.ok("Key added. You can now log in with your private key.", "SSH key added")

    @cmd("listkeys", "List the SSH keys allowed for root.", ["keys"])
    async def listkeys(self, ctx, vps: Optional[str] = None):
        v = await self.owner_vps(ctx, vps)
        rc, out = await self.svc.run_cmd(v, "awk '{print $1, substr($2,1,24)\"…\", $3}' /root/.ssh/authorized_keys 2>/dev/null || true", 20)
        await ctx.send(code_block(out or "No keys."))

    @cmd("netfix", "Admin: repair 'VPS has no internet' (Docker/ufw/firewalld/NAT on the host).", ["fixnet", "netrepair"])
    @admin_only()
    async def netfix(self, ctx):
        async with ctx.working("Repairing host networking", "forwarding • firewall • NAT") as w:
            rc, out = await lxd.host_sh(NETFIX, 60)
            await w.done(T.embed(f"{T.e('check') if rc == 0 else T.e('warn')} Network repair finished", code_block(out), "ok" if rc == 0 else "warn"))


async def setup(bot):
    await bot.add_cog(Network(bot))
