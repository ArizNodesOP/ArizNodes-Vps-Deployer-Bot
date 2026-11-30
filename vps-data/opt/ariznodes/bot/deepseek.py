"""Tiny DeepSeek client (OpenAI-compatible /chat/completions). Friendly errors, one retry on a retired model name."""
from __future__ import annotations

import asyncio
import json
import logging

import aiohttp

from .config import cfg

log = logging.getLogger("ariznodes.ai")


class AIError(Exception):
    """Message is safe to show to users."""


def configured() -> bool:
    return bool(cfg.DEEPSEEK_API_KEY)


async def chat(messages: list[dict], *, max_tokens: int = 900, temperature: float = 0.35, timeout: float = 70.0) -> str:
    if not configured():
        raise AIError("No DeepSeek key is set. The owner can add `DEEPSEEK_API_KEY` with `ariznodes env` and restart the bot.")
    url = f"{cfg.DEEPSEEK_BASE}/chat/completions"
    headers = {"Authorization": f"Bearer {cfg.DEEPSEEK_API_KEY}", "Content-Type": "application/json"}
    models = [cfg.DEEPSEEK_MODEL] + [m for m in ("deepseek-chat",) if m != cfg.DEEPSEEK_MODEL]
    last = ""
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=timeout)) as s:
        for model in models:
            body = {"model": model, "messages": messages, "max_tokens": max_tokens, "temperature": temperature, "stream": False}
            try:
                async with s.post(url, headers=headers, data=json.dumps(body)) as r:
                    text = await r.text()
                    if r.status == 200:
                        data = json.loads(text)
                        out = (data["choices"][0]["message"].get("content") or "").strip()
                        if out:
                            return out
                        last = "empty answer"
                        continue
                    last = f"HTTP {r.status}: {text[:200]}"
                    if r.status == 401:
                        raise AIError("DeepSeek rejected the API key (401). Check `DEEPSEEK_API_KEY`.")
                    if r.status == 402:
                        raise AIError("The DeepSeek account has no balance left (402). Top it up and try again.")
                    if r.status == 429:
                        raise AIError("DeepSeek is rate limiting me (429). Try again in a moment.")
                    if r.status in (400, 404) and model != models[-1]:
                        continue  # retired/unknown model name -> try the next one
                    if r.status >= 500:
                        raise AIError(f"DeepSeek is having trouble (HTTP {r.status}). Try again shortly.")
            except asyncio.TimeoutError:
                raise AIError("DeepSeek took too long to answer. Try again.")
            except aiohttp.ClientError as exc:
                raise AIError(f"I couldn't reach DeepSeek ({type(exc).__name__}). Check the host's internet.")
    log.warning("deepseek failed: %s", last)
    raise AIError(f"DeepSeek returned an unexpected answer ({last[:120]}).")
