import asyncio
import time

import pytest

from be import cache, config
from be.commands import pr
from be.server import api, refresh, views


def rows(*numbers):
    return [{"number": n, "repo": "acme/api"} for n in numbers]


@pytest.fixture
def fetches(monkeypatch):
    """Count each table's fetches; set results[table] to what the next one answers."""
    calls, results = [], {t: rows(1) for t in pr.KINDS}
    monkeypatch.setattr(views, "fetch_table", lambda table, *a: calls.append(table) or results[table])
    return calls, results


def only(table):
    for t in pr.KINDS:
        if t != table:
            config.set_value(f"pr.refresh.{t}", "0")


def listen(state):
    got = []
    state.broker.publish = got.append
    return got


def test_interval_is_per_table_and_off_at_zero():
    assert refresh.interval("mine") == 300
    config.set_value("pr.refresh.review", "0")
    config.set_value("pr.refresh.team", "30")
    assert (refresh.interval("review"), refresh.interval("team"), refresh.interval("mine")) == (0, 30, 300)


@pytest.mark.parametrize("bad", ["soon", "-5"])
def test_bad_interval_turns_the_table_off(bad):
    config.set_value("pr.refresh.mine", bad)
    assert refresh.interval("mine") == 0


def test_only_due_tables_are_fetched(fetches):
    calls, _ = fetches
    config.set_value("pr.refresh.mine", "0")
    config.set_value("pr.refresh.review", "60")
    config.set_value("pr.refresh.team", "600")
    state = api.State()
    state.loaded_at.update(review=1000, team=1000)
    assert refresh.refresh_due(state, {}, now=1100) == ["review"]
    assert calls == ["review"]


def test_a_manual_refresh_resets_the_timer(fetches):
    calls, _ = fetches
    state = api.State()
    state.store("mine", rows(1))
    assert "mine" not in refresh.refresh_due(state, {}, now=state.loaded_at["mine"] + 10)


def test_tells_listeners_only_when_rows_change(fetches):
    _, results = fetches
    only("review")
    state = api.State()
    got = listen(state)
    state.loaded["review"], state.loaded_at["review"] = rows(1), 0
    now = time.time()
    refresh.refresh_due(state, {}, now=now + 1000)
    assert got == []
    results["review"] = rows(1, 2)
    refresh.refresh_due(state, {}, now=now + 5000)
    assert got == ["review"] and state.loaded["review"] == rows(1, 2)


def test_a_failed_fetch_keeps_rows_and_waits_an_interval(fetches):
    calls, results = fetches
    only("mine")
    state = api.State()
    got = listen(state)
    state.store("mine", rows(1))
    got.clear()
    results["mine"] = "gh failed"
    tried, now = {}, time.time()
    refresh.refresh_due(state, tried, now=now + 1000)
    refresh.refresh_due(state, tried, now=now + 1100)
    assert state.loaded["mine"] == rows(1) and got == []
    assert calls.count("mine") == 1


def test_pick_up_another_servers_fetch(fetches):
    state = api.State()
    got = listen(state)
    cache.put("table:team", rows(5))
    state.sync("team")
    assert got == ["team"] and state.loaded["team"] == rows(5)


def test_action_edits_are_announced(fetches):
    state = api.State()
    state.store("mine", rows(1, 2))
    got = listen(state)
    state.loaded["mine"].pop()
    state.persist("mine")
    assert got == ["mine"]


def test_stream_sends_changes_and_pings():
    async def go():
        broker = refresh.Broker()
        gone = False

        async def disconnected():
            return gone

        out = refresh.stream(broker, disconnected, heartbeat=0.05)
        assert await anext(out) == ": connected\n\n"
        assert await anext(out) == ": ping\n\n"
        broker.publish("mine")
        assert await anext(out) == 'data: {"table": "mine"}\n\n'
        assert len(broker.subscribers) == 1
        gone = True
        assert [x async for x in out] == []
        assert broker.subscribers == []

    asyncio.run(go())


def test_publish_from_a_thread():
    async def go():
        broker = refresh.Broker()
        queue = broker.subscribe()
        await asyncio.to_thread(broker.publish, "team")
        assert await asyncio.wait_for(queue.get(), 1) == "team"

    asyncio.run(go())
