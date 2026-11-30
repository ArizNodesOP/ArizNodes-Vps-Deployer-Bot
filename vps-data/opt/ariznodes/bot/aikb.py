"""Local knowledge base: the AI is 'trained' at start-up by indexing the whole bot, website and install.sh source (BM25).
Retrieval means the assistant can quote the real code; nothing leaves the machine except the few snippets sent with a question."""
from __future__ import annotations

import math
import re
import time
from collections import Counter
from pathlib import Path

from .config import BASE

WORD = re.compile(r"[a-z0-9_]+")
SECRET = re.compile(r"(?i)((?:token|secret|password|passwd|api[_-]?key|authorization)\s*[=:]\s*)(['\"]?)[^\s'\"]{6,}")
SKIP_PARTS = {"__pycache__", "logs", "data", "backups", "venv", ".venv", "node_modules"}
EXTS = {".py", ".sh", ".md", ".js", ".css", ".html", ".txt", ".example"}


def redact(text: str) -> str:
    return SECRET.sub(lambda m: f"{m.group(1)}{m.group(2)}«hidden»", text)


STOP = {"how", "does", "the", "a", "an", "to", "is", "it", "of", "and", "or", "in", "on", "for", "do", "i", "my", "me", "can", "what", "why", "when", "with", "this", "that", "are", "be", "you"}


def tokens(text: str) -> list[str]:
    out: list[str] = []
    for w in WORD.findall(text.lower()):
        out.append(w)
        if "_" in w:
            out.extend(p for p in w.split("_") if len(p) > 2)
    return out


class KB:
    def __init__(self) -> None:
        self.chunks: list[dict] = []
        self.df: Counter[str] = Counter()
        self.avg = 1.0
        self.state: dict = {"state": "idle", "files": 0, "chunks": 0, "ts": 0, "secs": 0.0, "error": ""}

    # ---------------------------------------------------------------- training
    def build(self, roots: list[Path] | None = None) -> dict:
        t0 = time.time()
        self.state.update(state="training", error="")
        roots = roots or [BASE / "bot", BASE / "web", BASE / "install.sh", BASE / "README.md", BASE / ".env.example", BASE / "requirements.txt"]
        files: list[Path] = []
        for r in roots:
            if r.is_file():
                files.append(r)
            elif r.is_dir():
                files += [p for p in r.rglob("*") if p.is_file() and p.suffix in EXTS and not (SKIP_PARTS & set(p.parts))]
        chunks: list[dict] = []
        for f in files:
            if f.name == ".env":
                continue
            try:
                lines = f.read_text(errors="replace").splitlines()
            except OSError:
                continue
            rel = str(f.relative_to(BASE)) if BASE in f.parents else f.name
            step, size = 36, 46
            for i in range(0, max(1, len(lines)), step):
                body = "\n".join(lines[i:i + size]).strip()
                if len(body) < 20:
                    continue
                chunks.append({"file": rel, "line": i + 1, "text": redact(body)[:2400], "tf": Counter(tokens(rel + " " + body))})
        df: Counter[str] = Counter()
        for c in chunks:
            df.update(c["tf"].keys())
            c["len"] = sum(c["tf"].values())
        self.chunks, self.df = chunks, df
        self.avg = (sum(c["len"] for c in chunks) / len(chunks)) if chunks else 1.0
        self.state.update(state="ready", files=len(files), chunks=len(chunks), ts=int(time.time()), secs=round(time.time() - t0, 2))
        return self.state

    # ---------------------------------------------------------------- retrieval
    def search(self, query: str, k: int = 5) -> list[dict]:
        q = [w for w in tokens(query) if w in self.df and w not in STOP]
        if not q or not self.chunks:
            return []
        n = len(self.chunks)
        scored = []
        for c in self.chunks:
            s = 0.0
            for w in set(q):
                f = c["tf"].get(w, 0)
                if not f:
                    continue
                idf = math.log(1 + (n - self.df[w] + 0.5) / (self.df[w] + 0.5))
                s += idf * f * 2.2 / (f + 1.2 * (0.25 + 0.75 * c["len"] / self.avg))
            if s:
                scored.append((s, c))
        scored.sort(key=lambda x: -x[0])
        return [{"file": c["file"], "line": c["line"], "text": c["text"], "score": round(s, 2)} for s, c in scored[:k]]


KB_SINGLETON = KB()
