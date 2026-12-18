"""Keeps the PR tables fresh while someone is looking, and tells whoever is listening when one changes.

Each table (your PRs, review requests, team review requests) has its own interval in seconds, the settings
pr.refresh.mine, pr.refresh.review and pr.refresh.team; 0 turns that table's refreshing off. The app
listens on /api/events and rereads a table when told it changed."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import TYPE_CHECKING, Awaitable, Callable

import click

from be import config
from be.commands import pr
from be.server import views

if TYPE_CHECKING:
    from be.server.api import State

log = logging.getLogger(__name__)

# how often the loop looks for a table that is due, and how often a quiet stream says it's alive
TICK = 5.0
HEARTBEAT = 15.0


class Broker:
    """Subscribers' queues, each tied to the loop that reads it, so a worker thread can publish."""

    def __init__(self) -> None:
        self.subscribers: list[tuple[asyncio.AbstractEventLoop, asyncio.Queue[str]]] = []

    def subscribe(self) -> asyncio.Queue[str]:
        queue: asyncio.Queue[str] = asyncio.Queue()
        self.subscribers.append((asyncio.get_running_loop(), queue))
        return queue

    def unsubscribe(self, queue: asyncio.Queue[str]) -> None:
        self.subscribers = [s for s in self.subscribers if s[1] is not queue]

    def publish(self, table: str) -> None:
        """Tell every subscriber table changed; safe from any thread."""
        for loop, queue in list(self.subscribers):
            try:
                loop.call_soon_threadsafe(queue.put_nowait, table)
            except RuntimeError:
                # its loop has closed, so nobody is reading
                self.unsubscribe(queue)


async def stream(
    broker: Broker, disconnected: Callable[[], Awaitable[bool]], heartbeat: float = HEARTBEAT
):
    """The text of an event stream: a data line for each change, a comment line when it's quiet."""
    queue = broker.subscribe()
    try:
        yield ": connected\n\n"
        while not await disconnected():
            try:
                table = await asyncio.wait_for(queue.get(), heartbeat)
            except asyncio.TimeoutError:
                yield ": ping\n\n"
            else:
                yield f"data: {json.dumps({'table': table})}\n\n"
    finally:
        broker.unsubscribe(queue)


def interval(table: str) -> float:
    """Seconds between table's refreshes; 0 for never, also when the setting isn't a number of seconds."""
    key = f"pr.refresh.{table}"
    try:
        value, source = config.resolve(key)
        seconds = float(value)
    except (click.ClickException, TypeError, ValueError):
        log.warning("%s must be a number of seconds, so %s isn't refreshed", key, table)
        return 0
    if seconds < 0:
        log.warning("%s (%s) is negative, so %s isn't refreshed", key, source, table)
        return 0
    return seconds


def refresh_due(state: State, tried: dict[str, float], now: float | None = None) -> list[str]:
    """Refetch each PR table whose interval has passed since it was fetched or last tried; returns those it
    refetched. A failed fetch keeps the rows already there and is tried again after one interval."""
    now = time.time() if now is None else now
    done = []
    for table in pr.KINDS:
        wait = interval(table)
        with state.lock:
            state.sync(table)
            last = max(state.loaded_at.get(table, 0), tried.get(table, 0))
            if wait <= 0 or now - last < wait:
                continue
            tried[table] = now
            log.info("refreshing %s (every %gs)", table, wait)
            rows = views.fetch_table(table)
            if isinstance(rows, str):
                log.warning("refreshing %s failed, keeping its rows: %s", table, rows)
                continue
            changed = state.loaded.get(table) != rows
            state.store(table, rows)
            log.info("refreshed %s: %d rows, %s", table, len(rows), "changed" if changed else "unchanged")
            done.append(table)
    return done


async def run(state: State) -> None:
    """Refresh due tables until cancelled. With nobody listening it waits, and refreshes the first time
    someone connects, as the tables will be due by then."""
    tried: dict[str, float] = {}
    while True:
        await asyncio.sleep(TICK)
        if not state.broker.subscribers:
            continue
        try:
            await asyncio.to_thread(refresh_due, state, tried)
        except Exception:
            log.exception("refreshing the PR tables failed")
