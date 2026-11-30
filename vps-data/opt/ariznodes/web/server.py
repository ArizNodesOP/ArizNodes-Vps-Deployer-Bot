"""aiohttp glue for the ArizNodes website: Discord OAuth2 login, session cookie, JSON API, static files.

Default address: http://localhost:8080 (DASH_HOST / DASH_PORT). Put a Cloudflare Tunnel in front of it for a public URL.
"""
from __future__ import annotations

import collections
import json
import os
import logging
import pathlib
import secrets
import time
import urllib.parse
from typing import Any, Awaitable, Callable

from aiohttp import ClientSession, ClientTimeout, web

from bot.config import cfg

from .api import Api, ApiError, to_api_error

log = logging.getLogger("ariznodes.web")
STATIC = pathlib.Path(__file__).resolve().parent / "static"
COOKIE, STATE_COOKIE = "az_session", "az_state"
API_BASE = "https://discord.com/api/v10"
CSP = ("default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' https://cdn.discordapp.com data:; "
       "connect-src 'self'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")

Handler = Callable[[dict, web.Request, dict], Awaitable[Any]]


def secure_cookie() -> bool:
    return cfg.DASH_URL.startswith("https://")


def json_error(status: int, message: str) -> web.Response:
    return web.json_response({"error": message}, status=status, headers={"Cache-Control": "no-store"})


@web.middleware
async def security_headers(request: web.Request, handler):
    try:
        resp = await handler(request)
    except web.HTTPException as exc:
        resp = exc
    resp.headers.setdefault("Content-Security-Policy", CSP)
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("X-Frame-Options", "DENY")
    resp.headers.setdefault("Referrer-Policy", "same-origin")
    resp.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    if isinstance(resp, web.HTTPException):
        raise resp
    return resp


class RateLimiter:
    def __init__(self, limit: int, window: float) -> None:
        self.limit, self.window = limit, window
        self.hits: dict[Any, collections.deque] = collections.defaultdict(collections.deque)

    def allow(self, key: Any) -> bool:
        now, q = time.monotonic(), self.hits[key]
        while q and now - q[0] > self.window:
            q.popleft()
        if len(q) >= self.limit:
            return False
        q.append(now)
        if len(self.hits) > 5000:  # keep memory bounded
            for k in [k for k, v in self.hits.items() if not v]:
                self.hits.pop(k, None)
        return True


def make_app(bot) -> web.Application:
    api = Api(bot)
    app = web.Application(middlewares=[security_headers], client_max_size=64 * 1024)
    writes = RateLimiter(90, 60)
    logins = RateLimiter(20, 300)
    types = {".html": "text/html", ".js": "application/javascript", ".css": "text/css", ".svg": "image/svg+xml", ".png": "image/png", ".woff2": "font/woff2", ".json": "application/json"}
    pages = {p.name: p.read_bytes() for p in STATIC.iterdir() if p.is_file() and p.suffix in types}

    def static(name: str):
        async def h(request: web.Request) -> web.Response:
            return web.Response(body=pages[name], content_type=types[os.path.splitext(name)[1]], charset="utf-8", headers={"Cache-Control": "no-cache"})
        return h

    def origin_ok(request: web.Request) -> bool:
        origin = request.headers.get("Origin")
        if not origin:
            return True
        host = urllib.parse.urlparse(origin).netloc
        allowed = {request.host, urllib.parse.urlparse(cfg.DASH_URL).netloc}
        return host in allowed

    async def run(request: web.Request, fn: Handler, admin: bool) -> web.Response:
        user = await api.user_from_token(request.cookies.get(COOKIE))
        if not user:
            return json_error(401, "Please sign in.")
        body: dict = {}
        if request.method not in ("GET", "HEAD"):
            if request.headers.get("X-AZ") != "1" or not origin_ok(request):
                return json_error(403, "Request blocked (missing security header).")
            if not writes.allow(user["id"]):
                return json_error(429, "Slow down a little.")
            if request.can_read_body:
                try:
                    body = await request.json()
                except (json.JSONDecodeError, UnicodeDecodeError):
                    return json_error(400, "Bad JSON.")
                if not isinstance(body, dict):
                    return json_error(400, "Bad JSON.")
        if admin and not user["is_admin"]:
            return json_error(403, "Admins only.")
        try:
            data = await fn(user, request, body)
        except Exception as exc:
            err = to_api_error(exc)
            if err.status >= 500:
                log.exception("api error on %s %s", request.method, request.path)
            return json_error(err.status, err.message)
        return web.json_response(data, headers={"Cache-Control": "no-store"})

    def route(method: str, path: str, fn: Handler, admin: bool = False) -> None:
        async def h(request: web.Request) -> web.Response:
            return await run(request, fn, admin)
        app.router.add_route(method, path, h)

    def vid(r: web.Request) -> int:
        try:
            return int(r.match_info["id"])
        except ValueError:
            raise ApiError(404, "Server not found.")

    # ---------------------------------------------------------------- bearer-key API for other bots (/api/v1)
    from .v1 import add_v1
    add_v1(app, bot, RateLimiter(120, 60))

    # ---------------------------------------------------------------- JSON API
    route("GET", "/api/me", lambda u, r, b: api.me(u))
    route("GET", "/api/meta", lambda u, r, b: api.meta(u))
    route("GET", "/api/vps", lambda u, r, b: api.list_vps(u, r.query.get("all") == "1"))
    route("GET", "/api/stats", lambda u, r, b: api.stats_all(u))
    route("GET", "/api/vps/{id}", lambda u, r, b: api.detail(u, vid(r)))
    route("GET", "/api/vps/{id}/stats", lambda u, r, b: api.stats(u, vid(r)))
    route("POST", "/api/vps/{id}/credentials", lambda u, r, b: api.credentials(u, vid(r)))
    route("POST", "/api/vps/{id}/power", lambda u, r, b: api.power(u, vid(r), str(b.get("action", ""))))
    route("POST", "/api/vps/{id}/password", lambda u, r, b: api.reset_password(u, vid(r)))
    route("POST", "/api/vps/{id}/sshx", lambda u, r, b: api.sshx(u, vid(r)))
    route("POST", "/api/vps/{id}/tunnel", lambda u, r, b: api.tunnel(u, vid(r)))
    route("DELETE", "/api/vps/{id}/tunnel", lambda u, r, b: api.tunnel_stop(u, vid(r)))
    route("POST", "/api/vps/{id}/exec", lambda u, r, b: api.exec(u, vid(r), str(b.get("command", ""))))
    route("POST", "/api/vps/{id}/ports", lambda u, r, b: api.add_port(u, vid(r), b))
    route("DELETE", "/api/vps/{id}/ports/{port}", lambda u, r, b: api.remove_port(u, vid(r), int(r.match_info["port"]) if r.match_info["port"].isdigit() else 0))
    route("POST", "/api/vps/{id}/renew", lambda u, r, b: api.renew(u, vid(r)))
    route("GET", "/api/vps/{id}/snapshots", lambda u, r, b: api.snapshots(u, vid(r)))
    route("POST", "/api/vps/{id}/snapshots", lambda u, r, b: api.snapshot_create(u, vid(r), b))
    route("POST", "/api/vps/{id}/snapshots/{name}/restore", lambda u, r, b: api.snapshot_restore(u, vid(r), r.match_info["name"]))
    route("DELETE", "/api/vps/{id}/snapshots/{name}", lambda u, r, b: api.snapshot_delete(u, vid(r), r.match_info["name"]))
    route("POST", "/api/vps/{id}/share", lambda u, r, b: api.share_add(u, vid(r), b))
    route("DELETE", "/api/vps/{id}/share/{uid}", lambda u, r, b: api.share_remove(u, vid(r), r.match_info["uid"]))
    route("POST", "/api/vps/{id}/note", lambda u, r, b: api.note(u, vid(r), b))
    route("POST", "/api/vps/{id}/reinstall", lambda u, r, b: api.reinstall(u, vid(r), b))
    route("POST", "/api/vps/{id}/delete", lambda u, r, b: api.delete(u, vid(r), b))
    route("GET", "/api/jobs/{jid}", lambda u, r, b: _sync(api.job(u, r.match_info["jid"])))
    route("POST", "/api/admin/deploy", lambda u, r, b: api.deploy(u, b), admin=True)
    route("GET", "/api/admin/overview", lambda u, r, b: api.overview(u), admin=True)
    route("GET", "/api/commands", lambda u, r, b: api.commands_list(u))
    route("GET", "/api/tier", lambda u, r, b: api.tier(u))
    route("GET", "/api/admin/nodes", lambda u, r, b: api.nodes(u), admin=True)
    route("POST", "/api/admin/nodes/{id}", lambda u, r, b: api.node_update(u, vid(r), b), admin=True)
    route("GET", "/api/admin/users", lambda u, r, b: api.users(u), admin=True)
    route("POST", "/api/admin/users", lambda u, r, b: api.user_action(u, b), admin=True)
    route("GET", "/api/admin/audit", lambda u, r, b: api.audit(u, int(r.query.get("limit", "100") or 100), r.query.get("q", "")), admin=True)
    route("GET", "/api/admin/apikeys", lambda u, r, b: api.apikeys(u), admin=True)
    route("POST", "/api/admin/apikeys", lambda u, r, b: api.apikey_create(u, b), admin=True)
    route("DELETE", "/api/admin/apikeys/{id}", lambda u, r, b: api.apikey_revoke(u, vid(r)), admin=True)
    route("GET", "/api/admin/settings", lambda u, r, b: api.settings(u), admin=True)
    route("POST", "/api/admin/settings", lambda u, r, b: api.settings_update(u, b), admin=True)
    route("GET", "/api/admin/health", lambda u, r, b: api.health(u), admin=True)
    route("POST", "/api/admin/fix/{key}", lambda u, r, b: api.run_fix(u, r.match_info["key"]), admin=True)
    route("GET", "/api/admin/links", lambda u, r, b: api.links(u), admin=True)
    route("POST", "/api/ai", lambda u, r, b: api.ai_chat(u, b))
    route("GET", "/api/ai/status", lambda u, r, b: api.ai_status(u))

    async def logout(request: web.Request) -> web.Response:
        if request.headers.get("X-AZ") != "1" or not origin_ok(request):
            return json_error(403, "Request blocked.")
        token = request.cookies.get(COOKIE)
        if token:
            await api.destroy_session(token)
        resp = web.json_response({"ok": True})
        resp.del_cookie(COOKIE)
        return resp
    app.router.add_post("/api/logout", logout)

    # ---------------------------------------------------------------- Discord OAuth2
    def redirect_uri() -> str:
        return f"{cfg.DASH_URL}/callback"

    async def login(request: web.Request) -> web.Response:
        if not cfg.CLIENT_ID or not cfg.CLIENT_SECRET:
            return web.Response(status=503, content_type="text/plain", text=(
                "Discord login is not configured yet.\n\n1. Open the Discord Developer Portal → your application → OAuth2.\n"
                f"2. Add this redirect URL: {redirect_uri()}\n3. Put DISCORD_CLIENT_ID and DISCORD_CLIENT_SECRET in the .env file.\n"
                "4. Run: ariznodes restart\n"))
        if not logins.allow(request.remote):
            return web.Response(status=429, text="Too many attempts. Wait a few minutes.")
        state = secrets.token_urlsafe(24)
        url = f"https://discord.com/oauth2/authorize?{urllib.parse.urlencode({'client_id': cfg.CLIENT_ID, 'response_type': 'code', 'redirect_uri': redirect_uri(), 'scope': 'identify', 'state': state, 'prompt': 'none'})}"
        resp = web.HTTPFound(url)
        resp.set_cookie(STATE_COOKIE, state, max_age=600, httponly=True, samesite="Lax", secure=secure_cookie())
        raise resp

    async def callback(request: web.Request) -> web.Response:
        def fail(code: str):
            r = web.HTTPFound(f"/?error={code}")
            r.del_cookie(STATE_COOKIE)
            raise r
        state, code = request.query.get("state", ""), request.query.get("code", "")
        expected = request.cookies.get(STATE_COOKIE, "")
        if not code or not state or not expected or not secrets.compare_digest(state, expected):
            fail("state")
        try:
            async with ClientSession(timeout=ClientTimeout(total=15)) as s:
                async with s.post(f"{API_BASE}/oauth2/token", data={
                        "client_id": cfg.CLIENT_ID, "client_secret": cfg.CLIENT_SECRET, "grant_type": "authorization_code",
                        "code": code, "redirect_uri": redirect_uri()}) as r:
                    if r.status != 200:
                        log.warning("Discord token exchange failed: %s", r.status)
                        fail("discord")
                    tok = await r.json()
                async with s.get(f"{API_BASE}/users/@me", headers={"Authorization": f"Bearer {tok['access_token']}"}) as r:
                    if r.status != 200:
                        fail("discord")
                    me = await r.json()
        except web.HTTPException:
            raise
        except Exception:
            log.exception("OAuth callback")
            fail("discord")
        uid = int(me["id"])
        try:
            await api.login_allowed(uid)
        except ApiError as exc:
            fail("banned" if exc.status == 403 else "maintenance")
        avatar = (f"https://cdn.discordapp.com/avatars/{uid}/{me['avatar']}.png?size=128" if me.get("avatar")
                  else f"https://cdn.discordapp.com/embed/avatars/{(uid >> 22) % 6}.png")
        name = me.get("global_name") or me.get("username") or "user"
        token = await api.create_session(uid, name, avatar)
        resp = web.HTTPFound("/")
        resp.set_cookie(COOKIE, token, max_age=cfg.SESSION_DAYS * 86400, httponly=True, samesite="Lax", secure=secure_cookie())
        resp.del_cookie(STATE_COOKIE)
        raise resp

    app.router.add_get("/login", login)
    app.router.add_get("/callback", callback)
    app.router.add_get("/", static("index.html"))
    for _name in pages:
        if _name != "index.html":
            app.router.add_get(f"/{_name}", static(_name))
    app.router.add_get("/healthz", lambda r: _sync_resp({"ok": True}))
    return app


async def _sync(value: Any) -> Any:
    return value


async def _sync_resp(value: Any) -> web.Response:
    return web.json_response(value)


async def start_web(bot) -> web.AppRunner:
    app = make_app(bot)
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    await web.TCPSite(runner, cfg.WEB_HOST, cfg.WEB_PORT).start()
    return runner
