"""SQLite layer (stdlib only). All calls are async and serialised through one lock."""
from __future__ import annotations

import asyncio
import os
import sqlite3
import time
from typing import Any, Iterable

from .config import cfg

SCHEMA = """
CREATE TABLE IF NOT EXISTS nodes(
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, remote TEXT NOT NULL DEFAULT '',
  public_host TEXT NOT NULL DEFAULT '', slots INTEGER NOT NULL DEFAULT 10,
  enabled INTEGER NOT NULL DEFAULT 1, location TEXT NOT NULL DEFAULT 'Local', note TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS vps(
  id INTEGER PRIMARY KEY AUTOINCREMENT, container TEXT NOT NULL UNIQUE, owner_id INTEGER NOT NULL,
  owner_name TEXT NOT NULL DEFAULT '', node_id INTEGER NOT NULL, os_key TEXT NOT NULL, image TEXT NOT NULL,
  ram_gb INTEGER NOT NULL, cpu INTEGER NOT NULL, disk_gb INTEGER NOT NULL,
  created_at INTEGER NOT NULL, expires_at INTEGER NOT NULL DEFAULT 0, status TEXT NOT NULL DEFAULT 'creating',
  root_pw TEXT NOT NULL DEFAULT '', suspended INTEGER NOT NULL DEFAULT 0, guild_id INTEGER NOT NULL DEFAULT 0,
  note TEXT NOT NULL DEFAULT '', warned INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS shared(vps_id INTEGER NOT NULL, user_id INTEGER NOT NULL, PRIMARY KEY(vps_id,user_id));
CREATE TABLE IF NOT EXISTS ports(
  vps_id INTEGER NOT NULL, host_port INTEGER NOT NULL UNIQUE, container_port INTEGER NOT NULL,
  label TEXT NOT NULL DEFAULT '', PRIMARY KEY(vps_id, container_port));
CREATE TABLE IF NOT EXISTS tunnels(
  vps_id INTEGER PRIMARY KEY, url TEXT NOT NULL, pid INTEGER NOT NULL DEFAULT 0, expires_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS admins(user_id INTEGER PRIMARY KEY);
CREATE TABLE IF NOT EXISTS bans(user_id INTEGER PRIMARY KEY, reason TEXT NOT NULL DEFAULT '', ts INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS limits(user_id INTEGER PRIMARY KEY, max_vps INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS noprefix(user_id INTEGER PRIMARY KEY, ts INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS emojis(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS guild_prefix(guild_id INTEGER PRIMARY KEY, prefix TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS warns(
  id INTEGER PRIMARY KEY AUTOINCREMENT, guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL,
  mod_id INTEGER NOT NULL, reason TEXT NOT NULL, ts INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS audit(
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts INTEGER NOT NULL, actor INTEGER NOT NULL, action TEXT NOT NULL, detail TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS premium(user_id INTEGER PRIMARY KEY, tier TEXT NOT NULL DEFAULT 'premium', expires_at INTEGER NOT NULL DEFAULT 0, granted_by INTEGER NOT NULL DEFAULT 0, ts INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS api_keys(
  id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, key_hash TEXT NOT NULL UNIQUE, prefix TEXT NOT NULL,
  scopes TEXT NOT NULL DEFAULT 'read', created_by INTEGER NOT NULL DEFAULT 0, created_at INTEGER NOT NULL,
  last_used INTEGER NOT NULL DEFAULT 0, uses INTEGER NOT NULL DEFAULT 0, revoked INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS linked_bots(
  id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE, url TEXT NOT NULL, api_key TEXT NOT NULL,
  created_at INTEGER NOT NULL, last_ok INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS ai_memory(user_id INTEGER NOT NULL, role TEXT NOT NULL, content TEXT NOT NULL, ts INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS afk(user_id INTEGER PRIMARY KEY, reason TEXT NOT NULL DEFAULT '', ts INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS notes(id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, text TEXT NOT NULL, ts INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS web_sessions(
  token TEXT PRIMARY KEY, user_id INTEGER NOT NULL, name TEXT NOT NULL DEFAULT '', avatar TEXT NOT NULL DEFAULT '',
  expires INTEGER NOT NULL);
"""


class DB:
    def __init__(self, path: str | None = None) -> None:
        self.path = path or cfg.DB_PATH
        if self.path != ":memory:":
            os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        self._conn = sqlite3.connect(self.path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA foreign_keys=ON")
        self._lock = asyncio.Lock()

    def _run(self, sql: str, args: Iterable[Any], mode: str):
        cur = self._conn.execute(sql, tuple(args))
        if mode == "one":
            r = cur.fetchone()
            return dict(r) if r else None
        if mode == "all":
            return [dict(r) for r in cur.fetchall()]
        self._conn.commit()
        return cur.lastrowid

    async def _go(self, sql: str, args: Iterable[Any], mode: str):
        async with self._lock:
            return await asyncio.to_thread(self._run, sql, args, mode)

    async def execute(self, sql: str, *args: Any) -> int:
        return await self._go(sql, args, "exec")

    async def one(self, sql: str, *args: Any) -> dict | None:
        return await self._go(sql, args, "one")

    async def all(self, sql: str, *args: Any) -> list[dict]:
        return await self._go(sql, args, "all")

    async def init(self) -> None:
        async with self._lock:
            await asyncio.to_thread(self._conn.executescript, SCHEMA)
        if not await self.one("SELECT id FROM nodes LIMIT 1"):
            for i in range(1, max(1, cfg.NODE_COUNT) + 1):
                await self.execute(
                    "INSERT INTO nodes(id,name,slots,location) VALUES(?,?,?,?)",
                    i, f"Node {i}", cfg.NODE_SLOTS, "Local",
                )

    # ---- settings helpers
    async def get(self, key: str, default: str = "") -> str:
        r = await self.one("SELECT value FROM settings WHERE key=?", key)
        return r["value"] if r else default

    async def set(self, key: str, value: str) -> None:
        await self.execute(
            "INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", key, value
        )

    async def audit(self, actor: int, action: str, detail: str = "") -> None:
        await self.execute("INSERT INTO audit(ts,actor,action,detail) VALUES(?,?,?,?)", int(time.time()), actor, action, detail[:500])
