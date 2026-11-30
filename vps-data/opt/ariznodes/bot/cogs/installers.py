"""App Installer: one command installs a program inside your VPS (apt, dnf, yum, apk, pacman or zypper - detected automatically).
(Generated explicit command methods - edit freely.)"""
from __future__ import annotations

from typing import Optional

from .. import lxd
from .. import ui as T
from ..base import AzCog, cmd
from ..core import UserError
from ..views import code_block

APPS: dict[str, str] = {
    'nginx': 'Install the Nginx web server.',
    'apache': 'Install the Apache web server.',
    'mariadb': 'Install MariaDB (MySQL compatible).',
    'postgres': 'Install PostgreSQL.',
    'redis': 'Install Redis.',
    'sqlite': 'Install SQLite.',
    'nodejs': 'Install Node.js and npm.',
    'python': 'Install Python 3, pip and venv.',
    'golang': 'Install Go.',
    'java': 'Install a Java JDK.',
    'php': 'Install PHP (CLI).',
    'rust': 'Install Rust (rustup).',
    'git': 'Install Git.',
    'htop': 'Install htop.',
    'tmux': 'Install tmux.',
    'screen': 'Install GNU screen.',
    'vim': 'Install Vim.',
    'nano': 'Install nano.',
    'neovim': 'Install Neovim.',
    'ufw': 'Install the UFW firewall.',
    'fail2ban': 'Install Fail2ban (blocks brute force).',
    'certbot': "Install Certbot (Let's Encrypt).",
    'rsync': 'Install rsync.',
    'zip': 'Install zip and unzip.',
    'nettools': 'Install net-tools, dnsutils and traceroute.',
    'nmap': 'Install nmap.',
    'build': 'Install a C/C++ build toolchain.',
    'ffmpeg': 'Install FFmpeg.',
    'speedtestcli': 'Install speedtest-cli.',
    'ncdu': 'Install ncdu (disk usage browser).',
    'mc': 'Install Midnight Commander.',
    'fastfetch': 'Install neofetch (system info banner).',
    'pm2': 'Install PM2 process manager (needs Node.js).',
    'yarn': 'Install Yarn (needs Node.js).',
    'codeserver': 'Install code-server (VS Code in the browser, port 8080).',
    'cockpit': 'Install Cockpit (web admin panel, port 9090).',
    'wget': 'Install curl and wget.',
}


def build_script(apt: str, rpm: str, apk: str, pac: str, post: str, verify: str) -> str:
    return (
        "set +e; export DEBIAN_FRONTEND=noninteractive\n"
        "if command -v apt-get >/dev/null 2>&1; then apt-get update -qq >/dev/null 2>&1; apt-get install -y -qq " + apt + " 2>&1 | tail -n 4\n"
        "elif command -v dnf >/dev/null 2>&1; then dnf install -y " + rpm + " 2>&1 | tail -n 4\n"
        "elif command -v yum >/dev/null 2>&1; then yum install -y " + rpm + " 2>&1 | tail -n 4\n"
        "elif command -v apk >/dev/null 2>&1; then apk add --no-cache " + apk + " 2>&1 | tail -n 4\n"
        "elif command -v pacman >/dev/null 2>&1; then pacman -Sy --noconfirm " + pac + " 2>&1 | tail -n 4\n"
        "elif command -v zypper >/dev/null 2>&1; then zypper --non-interactive install " + apt + " 2>&1 | tail -n 4\n"
        "else echo 'No supported package manager found.'; exit 2; fi\n"
        + post + "\necho; echo '--- installed version ---'\n" + verify
    )


class Installers(AzCog):
    category, icon, order = "App Installer", "📦", 14

    async def _install(self, ctx, vps: Optional[str], app: str, script: str, timeout: float = 900.0):
        v = await self.owner_vps(ctx, vps)
        async with ctx.working(f"Installing {app}", f"inside {v['container']} — this can take a few minutes") as w:
            rc, out = await self.svc.run_cmd(v, script, timeout=timeout)
            await self.db.audit(ctx.author.id, "app_install", f"{app} on #{v['id']} rc={rc}")
            await w.done(T.embed(f"{T.e('check') if rc == 0 else T.e('warn')} {app} {'installed' if rc == 0 else 'finished with warnings'}",
                                 f"`{v['container']}` • exit `{rc}`\n{code_block(out)}", "ok" if rc == 0 else "warn"))

    @cmd("apps", "List every app you can install with one command.", ["applist", "installers"])
    async def apps(self, ctx):
        rows = [f"`{ctx.clean_prefix}i{k}` — {d}" for k, d in APPS.items()]
        from ..pages import Pages, chunk_lines
        await Pages(ctx.author.id, f"{T.e('box')} App installer • {len(rows) + 2} apps", chunk_lines(rows + [f"`{ctx.clean_prefix}idocker` — Install Docker (enables nesting for LXC).", f"`{ctx.clean_prefix}installapp <name>` — same as `i<name>`"])).send(ctx)

    @cmd("idocker", "Install Docker inside the VPS (turns on container nesting; the VPS restarts).", ["install_docker"])
    async def idocker(self, ctx, vps: Optional[str] = None):
        v = await self.owner_vps(ctx, vps)
        remote = await self.svc._remote(v)
        try:
            await lxd.config_set(remote, v["container"], "security.nesting", "true")
            await lxd.config_set(remote, v["container"], "security.syscalls.intercept.mknod", "true")
            await lxd.config_set(remote, v["container"], "security.syscalls.intercept.setxattr", "true")
        except lxd.LXCError as exc:
            raise UserError(f"Could not enable nesting: {str(exc)[:150]}")
        await self.svc.power(v, "restart")
        script = "set +e; sleep 5; curl -fsSL https://get.docker.com | sh 2>&1 | tail -n 6; systemctl enable --now docker 2>&1 | tail -1; echo; docker --version 2>&1"
        await self._install(ctx, str(v["id"]), "Docker", script, 900.0)

    @cmd("installapp", "Install an app by name → -installapp nginx [vps]", ["installpkg", "inst"])
    async def installapp(self, ctx, app: str, vps: Optional[str] = None):
        key = app.lower().strip()
        if key == "docker":
            return await ctx.invoke(self.idocker, vps=vps)
        method = getattr(self, "i" + key, None) if key in APPS else None
        if method is None:
            raise UserError("Unknown app. See `-apps`.")
        await ctx.invoke(method, vps=vps)

    @cmd('inginx', 'Install the Nginx web server.', ['install_nginx'])
    async def inginx(self, ctx, vps: Optional[str] = None):
        await self._install(ctx, vps, 'nginx', build_script('nginx', 'nginx', 'nginx', 'nginx', 'systemctl enable --now nginx 2>&1 || service nginx start 2>&1 || nginx', 'nginx -v 2>&1'))

    @cmd('iapache', 'Install the Apache web server.', ['install_apache'])
    async def iapache(self, ctx, vps: Optional[str] = None):
        await self._install(ctx, vps, 'apache', build_script('apache2', 'httpd', 'apache2', 'apache', 'systemctl enable --now apache2 2>&1 || systemctl enable --now httpd 2>&1 || service apache2 start 2>&1', '(apache2 -v || httpd -v) 2>&1 | head -2'))

    @cmd('imariadb', 'Install MariaDB (MySQL compatible).', ['install_mariadb'])
    async def imariadb(self, ctx, vps: Optional[str] = None):
        await self._install(ctx, vps, 'mariadb', build_script('mariadb-server', 'mariadb-server', 'mariadb', 'mariadb', 'systemctl enable --now mariadb 2>&1 || service mariadb start 2>&1 || service mysql start 2>&1', 'mariadb --version 2>&1 || mysql --version 2>&1'))

    @cmd('ipostgres', 'Install PostgreSQL.', ['install_postgres'])
    async def ipostgres(self, ctx, vps: Optional[str] = None):
        await self._install(ctx, vps, 'postgres', build_script('postgresql', 'postgresql-server', 'postgresql', 'postgresql', 'systemctl enable --now postgresql 2>&1 || service postgresql start 2>&1', 'psql --version 2>&1'))

    @cmd('iredis', 'Install Redis.', ['install_redis'])
    async def iredis(self, ctx, vps: Optional[str] = None):
        await self._install(ctx, vps, 'redis', build_script('redis-server', 'redis', 'redis', 'redis', 'systemctl enable --now redis-server 2>&1 || systemctl enable --now redis 2>&1 || service redis-server start 2>&1', 'redis-server --version 2>&1'))

    @cmd('isqlite', 'Install SQLite.', ['install_sqlite'])
    async def isqlite(self, ctx, vps: Optional[str] = None):
        await self._install(ctx, vps, 'sqlite', build_script('sqlite3', 'sqlite', 'sqlite', 'sqlite', 'true', 'sqlite3 --version 2>&1'))

    @cmd('inodejs', 'Install Node.js and npm.', ['install_nodejs'])
    async def inodejs(self, ctx, vps: Optional[str] = None):
        await self._install(ctx, vps, 'nodejs', build_script('nodejs npm', 'nodejs npm', 'nodejs npm', 'nodejs npm', 'true', 'node -v 2>&1; npm -v 2>&1'))

    @cmd('ipython', 'Install Python 3, pip and venv.', ['install_python'])
    async def ipython(self, ctx, vps: Optional[str] = None):
        await self._install(ctx, vps, 'python', build_script('python3 python3-pip python3-venv', 'python3 python3-pip', 'python python-pip', 'python3 py3-pip', 'true', 'python3 --version 2>&1; pip3 --version 2>&1'))

    @cmd('igolang', 'Install Go.', ['install_golang'])
    async def igolang(self, ctx, vps: Optional[str] = None):
        await self._install(ctx, vps, 'golang', build_script('golang-go', 'golang', 'go', 'go', 'true', 'go version 2>&1'))

    @cmd('ijava', 'Install a Java JDK.', ['install_java'])
    async def ijava(self, ctx, vps: Optional[str] = None):
        await self._install(ctx, vps, 'java', build_script('default-jdk-headless', 'java-17-openjdk-devel', 'jdk-openjdk', 'openjdk17', 'true', 'java -version 2>&1 | head -2'))

    @cmd('iphp', 'Install PHP (CLI).', ['install_php'])
    async def iphp(self, ctx, vps: Optional[str] = None):
        await self._install(ctx, vps, 'php', build_script('php-cli', 'php-cli', 'php', 'php', 'true', 'php -v 2>&1 | head -1'))

    @cmd('irust', 'Install Rust (rustup).', ['install_rust'])
    async def irust(self, ctx, vps: Optional[str] = None):
        await self._install(ctx, vps, 'rust', build_script('curl build-essential', 'curl gcc', 'curl base-devel', 'curl build-base', 'curl -fsSL https://sh.rustup.rs | sh -s -- -y 2>&1 | tail -3', '~/.cargo/bin/rustc --version 2>&1'))

    @cmd('igit', 'Install Git.', ['install_git'])
    async def igit(self, ctx, vps: Optional[str] = None):
        await self._install(ctx, vps, 'git', build_script('git', 'git', 'git', 'git', 'true', 'git --version'))

    @cmd('ihtop', 'Install htop.', ['install_htop'])
    async def ihtop(self, ctx, vps: Optional[str] = None):
        await self._install(ctx, vps, 'htop', build_script('htop', 'htop', 'htop', 'htop', 'true', 'htop --version 2>&1 | head -1'))

    @cmd('itmux', 'Install tmux.', ['install_tmux'])
    async def itmux(self, ctx, vps: Optional[str] = None):
        await self._install(ctx, vps, 'tmux', build_script('tmux', 'tmux', 'tmux', 'tmux', 'true', 'tmux -V'))

    @cmd('iscreen', 'Install GNU screen.', ['install_screen'])
    async def iscreen(self, ctx, vps: Optional[str] = None):
        await self._install(ctx, vps, 'screen', build_script('screen', 'screen', 'screen', 'screen', 'true', 'screen --version | head -1'))

    @cmd('ivim', 'Install Vim.', ['install_vim'])
    async def ivim(self, ctx, vps: Optional[str] = None):
        await self._install(ctx, vps, 'vim', build_script('vim', 'vim', 'vim', 'vim', 'true', 'vim --version | head -1'))

    @cmd('inano', 'Install nano.', ['install_nano'])
    async def inano(self, ctx, vps: Optional[str] = None):
        await self._install(ctx, vps, 'nano', build_script('nano', 'nano', 'nano', 'nano', 'true', 'nano --version | head -1'))

    @cmd('ineovim', 'Install Neovim.', ['install_neovim'])
    async def ineovim(self, ctx, vps: Optional[str] = None):
        await self._install(ctx, vps, 'neovim', build_script('neovim', 'neovim', 'neovim', 'neovim', 'true', 'nvim --version | head -1'))

    @cmd('iufw', 'Install the UFW firewall.', ['install_ufw'])
    async def iufw(self, ctx, vps: Optional[str] = None):
        await self._install(ctx, vps, 'ufw', build_script('ufw', 'ufw', 'ufw', 'ufw', 'true', 'ufw version 2>&1 | head -1'))

    @cmd('ifail2ban', 'Install Fail2ban (blocks brute force).', ['install_fail2ban'])
    async def ifail2ban(self, ctx, vps: Optional[str] = None):
        await self._install(ctx, vps, 'fail2ban', build_script('fail2ban', 'fail2ban', 'fail2ban', 'fail2ban', 'systemctl enable --now fail2ban 2>&1 || service fail2ban start 2>&1', 'fail2ban-client --version 2>&1 | head -1'))

    @cmd('icertbot', "Install Certbot (Let's Encrypt).", ['install_certbot'])
    async def icertbot(self, ctx, vps: Optional[str] = None):
        await self._install(ctx, vps, 'certbot', build_script('certbot', 'certbot', 'certbot', 'certbot', 'true', 'certbot --version 2>&1'))

    @cmd('irsync', 'Install rsync.', ['install_rsync'])
    async def irsync(self, ctx, vps: Optional[str] = None):
        await self._install(ctx, vps, 'rsync', build_script('rsync', 'rsync', 'rsync', 'rsync', 'true', 'rsync --version | head -1'))

    @cmd('izip', 'Install zip and unzip.', ['install_zip'])
    async def izip(self, ctx, vps: Optional[str] = None):
        await self._install(ctx, vps, 'zip', build_script('zip unzip', 'zip unzip', 'zip unzip', 'zip unzip', 'true', 'zip -v | head -2'))

    @cmd('inettools', 'Install net-tools, dnsutils and traceroute.', ['install_nettools'])
    async def inettools(self, ctx, vps: Optional[str] = None):
        await self._install(ctx, vps, 'nettools', build_script('net-tools dnsutils traceroute', 'net-tools bind-utils traceroute', 'net-tools bind traceroute', 'net-tools bind-tools traceroute', 'true', 'ifconfig -V 2>&1 | head -1'))

    @cmd('inmap', 'Install nmap.', ['install_nmap'])
    async def inmap(self, ctx, vps: Optional[str] = None):
        await self._install(ctx, vps, 'nmap', build_script('nmap', 'nmap', 'nmap', 'nmap', 'true', 'nmap --version | head -1'))

    @cmd('ibuild', 'Install a C/C++ build toolchain.', ['install_build'])
    async def ibuild(self, ctx, vps: Optional[str] = None):
        await self._install(ctx, vps, 'build', build_script('build-essential', 'gcc gcc-c++ make', 'base-devel', 'build-base', 'true', 'gcc --version | head -1'))

    @cmd('iffmpeg', 'Install FFmpeg.', ['install_ffmpeg'])
    async def iffmpeg(self, ctx, vps: Optional[str] = None):
        await self._install(ctx, vps, 'ffmpeg', build_script('ffmpeg', 'ffmpeg-free', 'ffmpeg', 'ffmpeg', 'true', 'ffmpeg -version | head -1'))

    @cmd('ispeedtestcli', 'Install speedtest-cli.', ['install_speedtestcli'])
    async def ispeedtestcli(self, ctx, vps: Optional[str] = None):
        await self._install(ctx, vps, 'speedtestcli', build_script('speedtest-cli', 'speedtest-cli', 'speedtest-cli', 'speedtest-cli', 'true', 'speedtest-cli --version'))

    @cmd('incdu', 'Install ncdu (disk usage browser).', ['install_ncdu'])
    async def incdu(self, ctx, vps: Optional[str] = None):
        await self._install(ctx, vps, 'ncdu', build_script('ncdu', 'ncdu', 'ncdu', 'ncdu', 'true', 'ncdu --version'))

    @cmd('imc', 'Install Midnight Commander.', ['install_mc'])
    async def imc(self, ctx, vps: Optional[str] = None):
        await self._install(ctx, vps, 'mc', build_script('mc', 'mc', 'mc', 'mc', 'true', 'mc --version | head -1'))

    @cmd('ifastfetch', 'Install neofetch (system info banner).', ['install_fastfetch'])
    async def ifastfetch(self, ctx, vps: Optional[str] = None):
        await self._install(ctx, vps, 'fastfetch', build_script('neofetch', 'neofetch', 'neofetch', 'neofetch', 'true', 'neofetch --version 2>&1 | head -1'))

    @cmd('ipm2', 'Install PM2 process manager (needs Node.js).', ['install_pm2'])
    async def ipm2(self, ctx, vps: Optional[str] = None):
        await self._install(ctx, vps, 'pm2', build_script('nodejs npm', 'nodejs npm', 'nodejs npm', 'nodejs npm', 'npm install -g pm2 2>&1 | tail -2', 'pm2 -v 2>&1'))

    @cmd('iyarn', 'Install Yarn (needs Node.js).', ['install_yarn'])
    async def iyarn(self, ctx, vps: Optional[str] = None):
        await self._install(ctx, vps, 'yarn', build_script('nodejs npm', 'nodejs npm', 'nodejs npm', 'nodejs npm', 'npm install -g yarn 2>&1 | tail -2', 'yarn -v 2>&1'))

    @cmd('icodeserver', 'Install code-server (VS Code in the browser, port 8080).', ['install_codeserver'])
    async def icodeserver(self, ctx, vps: Optional[str] = None):
        await self._install(ctx, vps, 'codeserver', build_script('curl', 'curl', 'curl', 'curl', 'curl -fsSL https://code-server.dev/install.sh | sh 2>&1 | tail -4; systemctl enable --now code-server@root 2>&1 | tail -1', 'code-server --version 2>&1 | head -1'))

    @cmd('icockpit', 'Install Cockpit (web admin panel, port 9090).', ['install_cockpit'])
    async def icockpit(self, ctx, vps: Optional[str] = None):
        await self._install(ctx, vps, 'cockpit', build_script('cockpit', 'cockpit', 'cockpit', 'cockpit', 'systemctl enable --now cockpit.socket 2>&1 | tail -1', 'cockpit-bridge --version 2>&1 | head -1'))

    @cmd('iwget', 'Install curl and wget.', ['install_wget'])
    async def iwget(self, ctx, vps: Optional[str] = None):
        await self._install(ctx, vps, 'wget', build_script('curl wget', 'curl wget', 'curl wget', 'curl wget', 'true', 'curl --version | head -1'))


async def setup(bot):
    await bot.add_cog(Installers(bot))
