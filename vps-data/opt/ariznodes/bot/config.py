"""ArizNodes VPS Deployer Bot V7 - configuration (env driven, no secrets in code)."""
from __future__ import annotations

import os
import pathlib

BASE = pathlib.Path(__file__).resolve().parent.parent
VERSION = "7.0.0"
FOOTER = "-# ArizNodes Vps Deployer Bot V7 •  by ArizNodes  •"


def load_env(path: pathlib.Path | None = None) -> None:
    path = path or (BASE / ".env")
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, val = line.partition("=")
        val = val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in "\"'":
            val = val[1:-1]
        else:
            val = val.split(" #", 1)[0].split("\t#", 1)[0].strip()
        os.environ.setdefault(key.strip(), val)


load_env()


def _int(key: str, default: int) -> int:
    try:
        return int(os.environ.get(key, "").strip() or default)
    except ValueError:
        return default


def _ids(key: str) -> set[int]:
    out: set[int] = set()
    for part in os.environ.get(key, "").replace(";", ",").split(","):
        part = part.strip()
        if part.isdigit():
            out.add(int(part))
    return out


def _clean_url(raw: str) -> str:
    """Accepts sloppy input (markdown link, no scheme, trailing /callback or slash) and returns https://host[:port] or ''."""
    import re
    raw = (raw or "").strip().strip("\"'<>")
    m = re.search(r"https?://[^\s)\]]+", raw)
    if m:
        raw = m.group(0)
    elif raw:
        raw = re.sub(r"^\[([^\]]*)\].*$", r"\1", raw).strip()
        raw = ("http://" if raw.startswith(("localhost", "127.")) else "https://") + raw
    raw = raw.split("#")[0].split("?")[0].rstrip("/")
    if raw.endswith("/callback"):
        raw = raw[: -len("/callback")]
    return raw.rstrip("/") if re.fullmatch(r"https?://[A-Za-z0-9.-]+(:\d+)?(/[^\s]*)?", raw or "") else ""


class Config:
    TOKEN = os.environ.get("DISCORD_TOKEN", "").strip()
    OWNER_IDS = _ids("OWNER_IDS")
    PREFIX = os.environ.get("PREFIX", "-").strip() or "-"
    GUILD_IDS = _ids("DISCORD_GUILD_IDS")  # optional: instant slash sync for these guilds

    DB_PATH = os.environ.get("DB_PATH", str(BASE / "data" / "ariznodes.db"))
    LXC_BIN = os.environ.get("LXC_BIN", "lxc")

    WEB_HOST = os.environ.get("DASH_HOST", "127.0.0.1")
    WEB_PORT = _int("DASH_PORT", 8080)
    DASH_URL = _clean_url(os.environ.get("DASH_URL", "")) or f"http://localhost:{_int('DASH_PORT', 8080)}"
    CLIENT_ID = os.environ.get("DISCORD_CLIENT_ID", "").strip()
    CLIENT_SECRET = os.environ.get("DISCORD_CLIENT_SECRET", "").strip()

    PUBLIC_IP = os.environ.get("PUBLIC_IP", "").strip()
    PORT_START = _int("PORT_START", 20000)
    PORT_END = _int("PORT_END", 29999)

    DEFAULT_DAYS = _int("DEFAULT_DAYS", 30)
    GRACE_DAYS = _int("GRACE_DAYS", 3)
    MAX_LIFETIME_DAYS = _int("MAX_LIFETIME_DAYS", 90)
    MAX_VPS_PER_USER = _int("MAX_VPS_PER_USER", 5)
    MAX_RAM_GB = _int("MAX_RAM_GB", 64)
    MAX_CPU = _int("MAX_CPU", 16)
    MAX_DISK_GB = _int("MAX_DISK_GB", 500)
    NODE_COUNT = _int("NODE_COUNT", 6)
    NODE_SLOTS = _int("NODE_SLOTS", 10)
    PARALLEL_DEPLOYS = _int("PARALLEL_DEPLOYS", 2)

    PINGGY_TOKEN = os.environ.get("PINGGY_TOKEN", "").strip()
    PINGGY_SERVER = os.environ.get("PINGGY_SERVER", "").strip() or ("a.pinggy.io" if os.environ.get("PINGGY_TOKEN", "").strip() else "free.pinggy.io")
    PINGGY_MINUTES = _int("PINGGY_MINUTES", 60)

    SESSION_DAYS = _int("SESSION_DAYS", 7)

    # AI assistant (DeepSeek, OpenAI-compatible API)
    DEEPSEEK_API_KEY = os.environ.get("DEEPSEEK_API_KEY", "").strip()
    DEEPSEEK_BASE = os.environ.get("DEEPSEEK_BASE", "https://api.deepseek.com").rstrip("/")
    DEEPSEEK_MODEL = os.environ.get("DEEPSEEK_MODEL", "deepseek-flash").strip() or "deepseek-flash"
    AI_AUTOFIX = os.environ.get("AI_AUTOFIX", "1") == "1"

    # bot-to-bot API (/api/v1)
    API_ENABLED = os.environ.get("API_ENABLED", "1") == "1"


cfg = Config()
