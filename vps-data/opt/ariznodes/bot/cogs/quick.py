"""VPS Quick Tools: one-shot commands that run a read-only check inside your VPS and show the result."""
from __future__ import annotations

import re
from typing import Optional

from .. import ui as T
from ..base import AzCog, cmd
from ..views import code_block


class Quick(AzCog):
    category, icon, order = "VPS Quick Tools", "⚡", 2.5

    async def _run(self, ctx, vps: Optional[str], script: str, title: str, timeout: float = 60.0):
        await ctx.defer()
        v = await self.vps_for(ctx, vps)
        rc, out = await self.svc.run_cmd(v, script, timeout=timeout)
        body = f"**{T.e('term')} {title}** • `{v['container']}` • exit `{rc}`\n{code_block(out)}"
        await ctx.send(body)

    # ---- system information
    @cmd("vuptime", "How long your VPS has been up.", ["upvps"])
    async def vuptime(self, ctx, vps: Optional[str] = None):
        await self._run(ctx, vps, "uptime -p 2>/dev/null || uptime", "Uptime")

    @cmd("vload", "Load average of your VPS.", ["vloadavg"])
    async def vload(self, ctx, vps: Optional[str] = None):
        await self._run(ctx, vps, "cat /proc/loadavg", "Load average")

    @cmd("vcpu", "CPU model and core count inside the VPS.", ["vcpuinfo"])
    async def vcpu(self, ctx, vps: Optional[str] = None):
        await self._run(ctx, vps, "grep -m1 'model name' /proc/cpuinfo; echo cores: $(nproc)", "CPU")

    @cmd("vmem", "Memory usage inside the VPS.", ["vram", "vfree"])
    async def vmem(self, ctx, vps: Optional[str] = None):
        await self._run(ctx, vps, "free -h 2>/dev/null || cat /proc/meminfo | head -5", "Memory")

    @cmd("vdisk", "Disk usage inside the VPS.", ["vdf"])
    async def vdisk(self, ctx, vps: Optional[str] = None):
        await self._run(ctx, vps, "df -h / 2>/dev/null", "Disk")

    @cmd("vos", "Operating system release of the VPS.", ["vrelease"])
    async def vos(self, ctx, vps: Optional[str] = None):
        await self._run(ctx, vps, "cat /etc/os-release | head -4", "OS release")

    @cmd("vkernel", "Kernel version the VPS is running on.", ["vuname"])
    async def vkernel(self, ctx, vps: Optional[str] = None):
        await self._run(ctx, vps, "uname -a", "Kernel")

    @cmd("vhost", "Hostname of the VPS.", ["vhostname"])
    async def vhost(self, ctx, vps: Optional[str] = None):
        await self._run(ctx, vps, "hostname", "Hostname")

    @cmd("vdate", "Date and time inside the VPS.", ["vtime"])
    async def vdate(self, ctx, vps: Optional[str] = None):
        await self._run(ctx, vps, "date", "Date")

    @cmd("vusers", "Who is logged in to the VPS.", ["vwho"])
    async def vusers(self, ctx, vps: Optional[str] = None):
        await self._run(ctx, vps, "who 2>/dev/null || echo 'nobody'", "Logged-in users")

    # ---- processes & network
    @cmd("vprocs", "Top processes by memory.", ["vps_top", "vproc"])
    async def vprocs(self, ctx, vps: Optional[str] = None):
        await self._run(ctx, vps, "ps aux --sort=-%mem 2>/dev/null | head -12 || ps | head -12", "Top processes")

    @cmd("vtop", "One snapshot of top.", ["vsnap"])
    async def vtop(self, ctx, vps: Optional[str] = None):
        await self._run(ctx, vps, "top -bn1 2>/dev/null | head -15", "Top")

    @cmd("vnet", "Network interfaces and addresses.", ["vip", "vaddr"])
    async def vnet(self, ctx, vps: Optional[str] = None):
        await self._run(ctx, vps, "ip -brief addr 2>/dev/null || ifconfig", "Network")

    @cmd("vports", "Listening ports inside the VPS.", ["vlisten"])
    async def vports(self, ctx, vps: Optional[str] = None):
        await self._run(ctx, vps, "ss -ltnp 2>/dev/null || netstat -ltn", "Listening ports")

    @cmd("vping", "Check internet access from inside the VPS.", ["vinternet"])
    async def vping(self, ctx, vps: Optional[str] = None):
        await self._run(ctx, vps, "ping -c3 -W2 1.1.1.1 2>&1 | tail -4", "Ping 1.1.1.1", timeout=30)

    @cmd("vdns", "Check DNS resolution inside the VPS.", ["vresolve"])
    async def vdns(self, ctx, vps: Optional[str] = None):
        await self._run(ctx, vps, "getent hosts google.com || nslookup google.com", "DNS", timeout=30)

    @cmd("vpublicip", "The public IPv4 address the VPS uses to reach the internet.", ["vextip"])
    async def vpublicip(self, ctx, vps: Optional[str] = None):
        await self._run(ctx, vps, "curl -s -m 8 https://api.ipify.org || echo 'curl missing or no internet'", "Public IP", timeout=30)

    # ---- software
    @cmd("vupdate", "Update the package lists and upgrade the VPS.", ["vupgrade"])
    async def vupdate(self, ctx, vps: Optional[str] = None):
        script = ("if command -v apt-get >/dev/null; then DEBIAN_FRONTEND=noninteractive apt-get update -y && apt-get upgrade -y; "
                  "elif command -v dnf >/dev/null; then dnf -y upgrade; elif command -v apk >/dev/null; then apk update && apk upgrade; "
                  "elif command -v pacman >/dev/null; then pacman -Syu --noconfirm; elif command -v zypper >/dev/null; then zypper --non-interactive update; "
                  "else echo unsupported package manager; fi 2>&1 | tail -15")
        await self._run(ctx, vps, script, "System update", timeout=600)

    @cmd("vinstall", "Install a package → -vinstall <package> [vps]", ["vpkg"])
    async def vinstall(self, ctx, package: str, vps: Optional[str] = None):
        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9+._-]{0,60}", package):
            return await ctx.warn("That doesn't look like a valid package name.", "Invalid package")
        script = (f"P={package}; if command -v apt-get >/dev/null; then DEBIAN_FRONTEND=noninteractive apt-get install -y $P; "
                  "elif command -v dnf >/dev/null; then dnf install -y $P; elif command -v apk >/dev/null; then apk add $P; "
                  "elif command -v pacman >/dev/null; then pacman -S --noconfirm $P; elif command -v zypper >/dev/null; then zypper --non-interactive install $P; "
                  "else echo unsupported package manager; fi 2>&1 | tail -12")
        await self._run(ctx, vps, script, f"Install {package}", timeout=600)

    @cmd("vdocker", "Install Docker inside the VPS (uses the official script).", ["vinstalldocker"])
    async def vdocker(self, ctx, vps: Optional[str] = None):
        script = ("command -v docker >/dev/null && { docker --version; exit 0; }; "
                  "command -v curl >/dev/null || { apt-get update -y && apt-get install -y curl; } >/dev/null 2>&1; "
                  "curl -fsSL https://get.docker.com | sh 2>&1 | tail -8; docker --version")
        await self._run(ctx, vps, script, "Docker", timeout=900)

    @cmd("vtools", "Install common tools: curl wget git nano htop neofetch.", ["vessentials"])
    async def vtools(self, ctx, vps: Optional[str] = None):
        script = ("if command -v apt-get >/dev/null; then DEBIAN_FRONTEND=noninteractive apt-get install -y curl wget git nano htop neofetch; "
                  "elif command -v dnf >/dev/null; then dnf install -y curl wget git nano htop; elif command -v apk >/dev/null; then apk add curl wget git nano htop; "
                  "elif command -v pacman >/dev/null; then pacman -S --noconfirm curl wget git nano htop; fi 2>&1 | tail -8")
        await self._run(ctx, vps, script, "Common tools", timeout=600)

    @cmd("vneofetch", "Pretty system summary (neofetch / fastfetch).", ["vfetch"])
    async def vneofetch(self, ctx, vps: Optional[str] = None):
        await self._run(ctx, vps, "(neofetch --stdout || fastfetch --pipe) 2>/dev/null | head -20 || echo 'Install with -vtools'", "System summary")

    @cmd("vservices", "Running services inside the VPS.", ["vsvc"])
    async def vservices(self, ctx, vps: Optional[str] = None):
        await self._run(ctx, vps, "systemctl list-units --type=service --state=running --no-pager 2>/dev/null | head -20 || rc-status", "Services")

    @cmd("vlogs", "Last system log lines.", ["vlog"])
    async def vlogs(self, ctx, vps: Optional[str] = None):
        await self._run(ctx, vps, "journalctl -n 20 --no-pager 2>/dev/null || tail -n 20 /var/log/messages /var/log/syslog 2>/dev/null", "Logs")

    @cmd("vpython", "Python version inside the VPS.", ["vpy"])
    async def vpython(self, ctx, vps: Optional[str] = None):
        await self._run(ctx, vps, "python3 --version 2>&1 || echo 'python3 not installed (use -vinstall python3)'", "Python")

    @cmd("vnode", "Node.js version inside the VPS.", ["vnodejs"])
    async def vnode(self, ctx, vps: Optional[str] = None):
        await self._run(ctx, vps, "node --version 2>&1 || echo 'node not installed (use -vinstall nodejs)'", "Node.js")

    @cmd("vgit", "Git version inside the VPS.", ["vgitv"])
    async def vgit(self, ctx, vps: Optional[str] = None):
        await self._run(ctx, vps, "git --version 2>&1 || echo 'git not installed (use -vinstall git)'", "Git")

    @cmd("vreboot", "Reboot from inside the VPS (clean restart).", ["vsoftreboot"])
    async def vreboot(self, ctx, vps: Optional[str] = None):
        await ctx.defer()
        v = await self.vps_for(ctx, vps)
        await self.svc.power(v, "restart")
        await ctx.ok(f"**{v['container']}** restarted.", "Rebooted")

    @cmd("vps", "Shortcut → -vps <manage|renew|start|stop|restart|info|ssh|stats> [id]", ["v"])
    async def vps_cmd(self, ctx, action: str = "manage", vps: Optional[str] = None):
        allowed = {"manage": "manage", "renew": "renew", "start": "start", "stop": "stop", "restart": "restart", "info": "vpsinfo",
                   "ssh": "ssh", "stats": "stats", "list": "myvps", "creds": "creds", "password": "resetpass", "sshx": "sshx"}
        target = allowed.get(action.lower())
        if not target:
            return await ctx.warn("Try: " + ", ".join(f"`{a}`" for a in allowed), "Unknown action")
        c = self.bot.get_command(target)
        if target == "myvps":
            return await ctx.invoke(c)
        await ctx.invoke(c, vps)


async def setup(bot):
    await bot.add_cog(Quick(bot))
