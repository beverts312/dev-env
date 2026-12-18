from be import cache


def test_round_trip_and_no_expiry():
    assert cache.get("a b/c") is None
    entry = cache.put("a b/c", {"x": 1})
    assert cache.get("a b/c") == entry and entry["data"] == {"x": 1}
    # keys with odd characters stay inside the folder
    assert cache.entry_path("../../x").parent == cache.cache_dir()


def test_cached_fetches_once_unless_refreshed():
    calls = []

    def fetch():
        calls.append(1)
        return {"n": len(calls), "error": None}

    assert cache.cached("k", fetch)["n"] == 1
    assert cache.cached("k", fetch)["n"] == 1
    assert cache.cached("k", fetch, refresh=True)["n"] == 2
    assert cache.cached("k", fetch)["n"] == 2


def test_errors_are_not_stored():
    assert cache.cached("k", lambda: {"error": "boom"})["error"] == "boom"
    assert cache.get("k") is None


def test_corrupt_file_reads_as_missing():
    cache.put("k", {"a": 1})
    cache.entry_path("k").write_text("{not json")
    assert cache.get("k") is None


def test_drop_and_clear():
    cache.put("mail:list:a", {})
    cache.put("mail:thread:1", {})
    cache.put("other", {})
    cache.drop("mail:")
    assert cache.get("mail:list:a") is None and cache.get("mail:thread:1") is None and cache.get("other")
    assert cache.clear() == 1
