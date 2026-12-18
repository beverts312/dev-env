"""What the web app fetched from Jira, GitHub, Gmail and the rest, kept on disk in a cache folder beside the config.

An entry never expires: it is read until something stores a fresh one, so every open tab and every server
shares one fetch. Each entry is {"data": ..., "fetched_at": seconds since the epoch}."""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
import time
from pathlib import Path
from typing import Callable

from be import config


def cache_dir() -> Path:
    return config.config_path().parent / "cache"


def entry_path(key: str) -> Path:
    """key's file: a readable slug plus a hash, so keys with odd characters can't collide or escape the folder."""
    slug = re.sub(r"[^A-Za-z0-9._-]+", "_", key)[:60]
    return cache_dir() / f"{slug}-{hashlib.sha1(key.encode()).hexdigest()[:10]}.json"


def get(key: str) -> dict | None:
    """The entry stored under key, or None when there is none or it can't be read."""
    try:
        entry = json.loads(entry_path(key).read_text())
    except (OSError, ValueError):
        return None
    if not isinstance(entry, dict) or "data" not in entry or not isinstance(entry.get("fetched_at"), (int, float)):
        return None
    return entry


def put(key: str, data) -> dict:
    """Store data under key, now. The file is replaced whole, so readers never see half of one."""
    entry = {"data": data, "fetched_at": time.time()}
    path = entry_path(key)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".entry-")
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(entry, f)
        os.replace(tmp, path)
    except BaseException:
        os.unlink(tmp)
        raise
    return entry


def cached(key: str, fetch: Callable[[], dict], refresh: bool = False) -> dict:
    """The stored dict for key, or fetch()'s when there is none or refresh is set, with "fetched_at" added.

    fetch's answer is stored only when it has no "error", so a failure never replaces good data and the next
    read tries again."""
    if not refresh:
        found = get(key)
        if found:
            return {**found["data"], "fetched_at": found["fetched_at"]}
    data = fetch()
    if data.get("error"):
        return {**data, "fetched_at": time.time()}
    entry = put(key, data)
    return {**data, "fetched_at": entry["fetched_at"]}


def drop(prefix: str) -> None:
    """Delete the entries whose key starts with prefix, so the next read fetches them again."""
    slug = re.sub(r"[^A-Za-z0-9._-]+", "_", prefix)[:60]
    for f in cache_dir().glob(f"{glob_escape(slug)}*.json") if cache_dir().is_dir() else []:
        f.unlink(missing_ok=True)


def glob_escape(text: str) -> str:
    return re.sub(r"([\[\]*?])", r"[\1]", text)


def clear() -> int:
    """Delete every entry; returns how many there were."""
    files = list(cache_dir().glob("*.json")) if cache_dir().is_dir() else []
    for f in files:
        f.unlink(missing_ok=True)
    return len(files)
