"""VPS Tools Plus: one-shot, read-mostly commands that run inside your VPS. Arguments are validated and shell-quoted.
(Generated explicit command methods - edit freely.)"""
from __future__ import annotations

import re
import shlex
from typing import Optional

from .. import ui as T
from ..base import AzCog, cmd
from ..core import UserError
from ..views import code_block

_RULES = {
    "host": (r"[A-Za-z0-9._:-]{1,100}", "a host name or IP"),
    "url": (r"https?://[^\s'\"`$;|&<>]{1,200}", "an http(s) URL"),
    "name": (r"[A-Za-z_][A-Za-z0-9_.-]{0,31}", "a simple name"),
    "name2": (r"[A-Za-z0-9_.-]{1,60}", "a file name (letters, digits, . _ -)"),
    "tz": (r"[A-Za-z_]+(?:/[A-Za-z0-9_+-]+){0,2}", "a time zone like Europe/Berlin"),
    "svc": (r"[A-Za-z0-9_.@-]{1,60}", "a service name"),
    "path": (r"/[A-Za-z0-9_./ -]{0,150}", "an absolute path like /var/log/syslog"),
    "int": (r"[0-9]{1,6}", "a number"),
}
BLOCKED_PATHS = ("/proc/kcore", "/dev/")


def clean(kind: str, value: str) -> str:
    pat, what = _RULES[kind]
    value = value.strip()
    if not re.fullmatch(pat, value) or ".." in value or any(value.startswith(b) for b in BLOCKED_PATHS):
        raise UserError(f"That isn't valid — I need {what}.")
    return shlex.quote(value)


class VpsToolsPlus(AzCog):
    category, icon, order = "VPS Tools Plus", "🧰", 13

    async def _run(self, ctx, vps: Optional[str], script: str, title: str, timeout: float = 60.0):
        await ctx.defer()
        v = await self.owner_vps(ctx, vps)
        rc, out = await self.svc.run_cmd(v, script, timeout=timeout)
        await ctx.send(embed=T.embed(f"{T.e('term')} {title}", f"`{v['container']}` • exit `{rc}`\n{code_block(out)}", "ok" if rc == 0 else "warn"))

    @cmd('vfirewall', 'Firewall rules inside the VPS.', ['vufw'])
    async def vfirewall(self, ctx, vps: Optional[str] = None):
        await self._run(ctx, vps, "ufw status verbose 2>/dev/null || iptables -S 2>/dev/null | head -40 || echo 'no firewall tool installed'", 'Firewall', 30.0)

    @cmd('vcron', 'Cron jobs of root.', ['vcrontab'])
    async def vcron(self, ctx, vps: Optional[str] = None):
        await self._run(ctx, vps, 'crontab -l 2>&1; echo; ls /etc/cron.d 2>/dev/null', 'Cron jobs', 20.0)

    @cmd('vlast', 'Recent logins to the VPS.', ['vlogins'])
    async def vlast(self, ctx, vps: Optional[str] = None):
        await self._run(ctx, vps, "last -n 15 2>/dev/null || echo 'the last command is not installed'", 'Recent logins', 20.0)

    @cmd('vgeo', 'Where the VPS appears to be (country/ISP).', ['vlocation'])
    async def vgeo(self, ctx, vps: Optional[str] = None):
        await self._run(ctx, vps, 'curl -s -m 8 https://ipinfo.io/json | head -20', 'Geo-location', 30.0)

    @cmd('vpinghost', 'Ping a host from inside the VPS → -vpinghost <host> [vps]', ['vpingto'])
    async def vpinghost(self, ctx, arg: str, vps: Optional[str] = None):
        script = 'ping -c 4 -W 3 {a} 2>&1 | tail -8'.replace("{a}", clean('host', arg))
        await self._run(ctx, vps, script, 'Ping', 40.0)

    @cmd('vtrace', 'Trace the route to a host → -vtrace <host> [vps]', ['vtraceroute'])
    async def vtrace(self, ctx, arg: str, vps: Optional[str] = None):
        script = "(command -v traceroute >/dev/null && traceroute -m 12 -w 2 {a}) || (command -v tracepath >/dev/null && tracepath -m 12 {a}) || echo 'install traceroute: -itraceroute'".replace("{a}", clean('host', arg))
        await self._run(ctx, vps, script, 'Traceroute', 90.0)

    @cmd('vcurl', 'HTTP headers of a URL → -vcurl <url> [vps]', ['vhttp'])
    async def vcurl(self, ctx, arg: str, vps: Optional[str] = None):
        script = 'curl -sIL -m 12 {a} | head -25'.replace("{a}", clean('url', arg))
        await self._run(ctx, vps, script, 'HTTP headers', 30.0)

    @cmd('vspeedtest', 'Download speed test from inside the VPS.', ['vspeedcheck'])
    async def vspeedtest(self, ctx, vps: Optional[str] = None):
        await self._run(ctx, vps, "curl -s -o /dev/null -w 'download: %{speed_download} bytes/s in %{time_total}s\\n' -m 40 'https://speed.cloudflare.com/__down?bytes=25000000'", 'Speed test', 60.0)

    @cmd('vmounts', 'Mounted filesystems.', ['vfs'])
    async def vmounts(self, ctx, vps: Optional[str] = None):
        await self._run(ctx, vps, 'df -hT 2>/dev/null | head -20; echo; mount | head -15', 'Mounts', 20.0)

    @cmd('vinodes', 'Inode usage of the root disk.', ['vinode'])
    async def vinodes(self, ctx, vps: Optional[str] = None):
        await self._run(ctx, vps, 'df -i / | tail -n 2', 'Inodes', 20.0)

    @cmd('vtimezone', 'Time zone of the VPS.', ['vtz'])
    async def vtimezone(self, ctx, vps: Optional[str] = None):
        await self._run(ctx, vps, 'timedatectl 2>/dev/null | head -6 || date', 'Time zone', 20.0)

    @cmd('vsettz', 'Set the time zone → -vsettz Europe/Berlin [vps]', ['vsettimezone'])
    async def vsettz(self, ctx, arg: str, vps: Optional[str] = None):
        script = 'ln -sf /usr/share/zoneinfo/{a} /etc/localtime && echo {a} > /etc/timezone; date'.replace("{a}", clean('tz', arg))
        await self._run(ctx, vps, script, 'Set time zone', 20.0)

    @cmd('vsethostname', 'Set the hostname → -vsethostname <name> [vps]', ['vrenamehost'])
    async def vsethostname(self, ctx, arg: str, vps: Optional[str] = None):
        script = 'hostnamectl set-hostname {a} 2>/dev/null || hostname {a}; hostname'.replace("{a}", clean('name', arg))
        await self._run(ctx, vps, script, 'Hostname', 20.0)

    @cmd('vadduser', 'Create a Linux user → -vadduser <name> [vps]', ['vnewuser'])
    async def vadduser(self, ctx, arg: str, vps: Optional[str] = None):
        script = "id {a} >/dev/null 2>&1 && echo 'user already exists' || (useradd -m -s /bin/bash {a} && echo 'created {a} - set a password with: passwd {a}')".replace("{a}", clean('name', arg))
        await self._run(ctx, vps, script, 'Add user', 30.0)

    @cmd('vdeluser', 'Delete a Linux user and home → -vdeluser <name> [vps]', ['vremoveuser'])
    async def vdeluser(self, ctx, arg: str, vps: Optional[str] = None):
        script = 'userdel -r {a} 2>&1 && echo removed'.replace("{a}", clean('name', arg))
        await self._run(ctx, vps, script, 'Delete user', 30.0)

    @cmd('vcleanup', 'Free space inside the VPS (apt cache, old logs).', ['vclean'])
    async def vcleanup(self, ctx, vps: Optional[str] = None):
        await self._run(ctx, vps, '(apt-get autoremove -y -qq; apt-get clean) 2>&1 | tail -3; journalctl --vacuum-size=50M 2>/dev/null | tail -1; df -h / | tail -n 1', 'Cleanup', 120.0)

    @cmd('vswap', 'Create a swap file in GB → -vswap 2 [vps]', ['vaddswap'])
    async def vswap(self, ctx, arg: str, vps: Optional[str] = None):
        script = 'fallocate -l {a}G /swapfile && chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile && swapon --show'.replace("{a}", clean('int', arg))
        await self._run(ctx, vps, script, 'Swap', 60.0)

    @cmd('vkillproc', 'Kill a process by PID → -vkillproc <pid> [vps]', ['vkillpid'])
    async def vkillproc(self, ctx, arg: str, vps: Optional[str] = None):
        script = 'kill -9 {a} && echo killed {a}'.replace("{a}", clean('int', arg))
        await self._run(ctx, vps, script, 'Kill process', 20.0)

    @cmd('vjournal', 'Last log lines of a service → -vjournal <service> [vps]', ['vsvclog'])
    async def vjournal(self, ctx, arg: str, vps: Optional[str] = None):
        script = 'journalctl -u {a} -n 40 --no-pager 2>&1'.replace("{a}", clean('svc', arg))
        await self._run(ctx, vps, script, 'Service log', 30.0)

    @cmd('vfind', 'Find files by name → -vfind <name> [vps]', ['vlocate'])
    async def vfind(self, ctx, arg: str, vps: Optional[str] = None):
        script = 'find / -xdev -iname "*"{a}"*" 2>/dev/null | head -30'.replace("{a}", clean('name2', arg))
        await self._run(ctx, vps, script, 'Find files', 60.0)

    @cmd('vtail', 'Last 40 lines of a file → -vtail </path> [vps]', ['vlogtail'])
    async def vtail(self, ctx, arg: str, vps: Optional[str] = None):
        script = 'tail -n 40 {a} 2>&1'.replace("{a}", clean('path', arg))
        await self._run(ctx, vps, script, 'Tail', 20.0)

    @cmd('vcat', 'Show the start of a file → -vcat </path> [vps]', ['vread'])
    async def vcat(self, ctx, arg: str, vps: Optional[str] = None):
        script = 'head -c 1800 {a} 2>&1'.replace("{a}", clean('path', arg))
        await self._run(ctx, vps, script, 'File', 20.0)

    @cmd('vsize', 'Folder sizes → -vsize </path> [vps]', ['vdu'])
    async def vsize(self, ctx, arg: str, vps: Optional[str] = None):
        script = 'du -sh {a} 2>&1; du -h --max-depth=1 {a} 2>/dev/null | sort -hr | head -12'.replace("{a}", clean('path', arg))
        await self._run(ctx, vps, script, 'Sizes', 60.0)

    @cmd('vlimits', 'Resource limits of the shell.', ['vulimit'])
    async def vlimits(self, ctx, vps: Optional[str] = None):
        await self._run(ctx, vps, 'ulimit -a', 'Limits', 20.0)

    @cmd('vlistening', 'Listening sockets with the owning process.', ['vsockets'])
    async def vlistening(self, ctx, vps: Optional[str] = None):
        await self._run(ctx, vps, 'ss -tulpn 2>/dev/null | head -30 || netstat -tulpn | head -30', 'Sockets', 20.0)

    @cmd('venv', 'Environment variables (secrets hidden).', ['venvvars'])
    async def venv(self, ctx, vps: Optional[str] = None):
        await self._run(ctx, vps, "env | grep -vi -E 'pass|token|secret|key' | head -30", 'Environment', 20.0)

    @cmd('vtopmem', 'Top 10 processes by memory.', ['vmemhogs'])
    async def vtopmem(self, ctx, vps: Optional[str] = None):
        await self._run(ctx, vps, 'ps aux --sort=-%mem | head -11', 'Top memory', 20.0)

    @cmd('vtopcpu', 'Top 10 processes by CPU.', ['vcpuhogs'])
    async def vtopcpu(self, ctx, vps: Optional[str] = None):
        await self._run(ctx, vps, 'ps aux --sort=-%cpu | head -11', 'Top CPU', 20.0)

    @cmd('vzombies', 'Zombie processes.', ['vdefunct'])
    async def vzombies(self, ctx, vps: Optional[str] = None):
        await self._run(ctx, vps, "ps aux | awk '$8 ~ /Z/' | head; echo done", 'Zombies', 20.0)

    @cmd('vbootinfo', 'When the VPS last booted.', ['vlastboot'])
    async def vbootinfo(self, ctx, vps: Optional[str] = None):
        await self._run(ctx, vps, 'who -b 2>/dev/null; uptime -s 2>/dev/null', 'Boot time', 20.0)

    @cmd('vdmesg', 'Kernel messages.', ['vkernlog'])
    async def vdmesg(self, ctx, vps: Optional[str] = None):
        await self._run(ctx, vps, 'dmesg 2>&1 | tail -20', 'dmesg', 20.0)

    @cmd('vhistory', 'Last commands typed as root.', ['vbash'])
    async def vhistory(self, ctx, vps: Optional[str] = None):
        await self._run(ctx, vps, 'tail -n 25 ~/.bash_history 2>&1', 'Shell history', 20.0)

    @cmd('vsshlog', 'Recent SSH login attempts.', ['vauthlog'])
    async def vsshlog(self, ctx, vps: Optional[str] = None):
        await self._run(ctx, vps, '(grep -h sshd /var/log/auth.log 2>/dev/null || journalctl -u ssh -u sshd -n 40 --no-pager 2>/dev/null) | tail -20', 'SSH log', 30.0)

    @cmd('vopenfiles', 'Count of open files per process (top 10).', ['vlsof'])
    async def vopenfiles(self, ctx, vps: Optional[str] = None):
        await self._run(ctx, vps, 'for p in $(ls /proc | grep -E \'^[0-9]+$\' | head -200); do echo "$(ls /proc/$p/fd 2>/dev/null | wc -l) $p $(cat /proc/$p/comm 2>/dev/null)"; done | sort -rn | head -10', 'Open files', 30.0)

    @cmd("vservice", "Control a service: start|stop|restart|status|enable|disable → -vservice restart nginx [vps]", ["vsystemctl", "vctl"])
    async def vservice(self, ctx, action: str, service: str, vps: Optional[str] = None):
        action = action.lower()
        if action not in ("start", "stop", "restart", "status", "enable", "disable", "reload"):
            raise UserError("Action: start, stop, restart, reload, status, enable or disable.")
        svc = clean("svc", service)
        script = f"systemctl {action} {svc} --no-pager 2>&1 | head -20 || service {svc} {action} 2>&1 | head -20"
        await self._run(ctx, vps, script, f"Service {action}", 60.0)

    @cmd("vsudo", "Give a Linux user sudo rights → -vsudo <user> [vps]", ["vmakesudo"])
    async def vsudo(self, ctx, user: str, vps: Optional[str] = None):
        u = clean("name", user)
        await self._run(ctx, vps, f"id {u} >/dev/null 2>&1 || {{ echo 'no such user'; exit 1; }}; (usermod -aG sudo {u} 2>/dev/null || usermod -aG wheel {u}) && echo 'sudo granted to {u}'", "Sudo", 30.0)


async def setup(bot):
    await bot.add_cog(VpsToolsPlus(bot))
