import json
import subprocess

import click
import pytest

from click.testing import CliRunner

from be import cmux, config
from be.commands import dock
from be.cmux import focus_existing as real_focus_existing

CREATED = {
    "workspace_id": "ws_1",
    "pane_id": "pane_1",
    "tab_id": "tab_1",
    "terminal_id": "term_1",
    "screen_id": "screen_1",
}


@pytest.fixture
def fake_cmux(monkeypatch):
    """Stand in for the cmux binary; returns the argv of each call, and lets tests fail commands.

    A call fails when its first words (after --json) are in the failing set.
    """
    calls = []
    failing = set()
    counter = iter(range(2, 100))

    def run(args, **kwargs):
        calls.append(args)
        words = [a for a in args[1:] if a != "--json"]
        value = {}
        if words[:2] == ["workspace", "list"]:
            value = [
                {"id": "ws_2", "name": "Fix login"},
                {"id": "ws_3", "name": "Fix login"},
            ]
        elif words[:2] == ["pane", "list"]:
            value = [{"id": "pane_1", "focused": False}, {"id": "pane_9", "focused": True}]
        elif words[:3] == ["workspace", "group", "list"]:
            value = [{"id": "grp_1", "name": "prs"}]
        elif words[:3] == ["workspace", "group", "create"]:
            value = {"id": "grp_1", "name": words[4]}
        elif words[:2] == ["workspace", "create"] or "split" in words:
            n = next(counter)
            value = {**CREATED, "workspace_id": f"ws_{n}", "pane_id": f"pane_{n}", "tab_id": f"tab_{n}", "terminal_id": f"term_{n}"}
        failed = any(" ".join(words[:n]) in failing for n in (1, 2, 3))
        out = json.dumps({"value": value}) if "--json" in args else ""
        return subprocess.CompletedProcess(args, 1 if failed else 0, out, "boom\n" if failed else "")

    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(cmux, "focus_existing", real_focus_existing)
    return calls, failing


def words(calls):
    """Each call's argv without the binary and --json."""
    return [[a for a in c[1:] if a != "--json"] for c in calls]


def test_find_workspace_returns_first_match(fake_cmux):
    assert cmux.find_workspace("cmux", "Fix login") == "ws_2"
    assert cmux.find_workspace("cmux", "nope") is None


def test_focus_existing_focuses_the_workspace(fake_cmux, monkeypatch):
    calls, _ = fake_cmux
    monkeypatch.setenv("CMUX_WORKSPACE_ID", "x")
    assert cmux.focus_existing("cmux", "Fix login") is True
    assert words(calls)[-1] == ["workspace", "ws_2", "focus"]
    assert ["open", "-a", "cmux"] not in calls


def test_focus_existing_raises_cmux_from_outside(fake_cmux, monkeypatch):
    calls, _ = fake_cmux
    monkeypatch.delenv("CMUX_WORKSPACE_ID", raising=False)
    assert cmux.focus_existing("cmux", "Fix login") is True
    assert calls[-1] == ["open", "-a", "cmux"]


def test_show_workspace_reports_failure(fake_cmux):
    _, failing = fake_cmux
    failing.add("workspace ws_2 focus")
    with pytest.raises(click.ClickException, match="could not switch"):
        cmux.show_workspace("cmux", "ws_2")


def test_new_pane_splits_the_focused_pane_and_types_the_command(fake_cmux):
    calls, _ = fake_cmux
    cmux.new_pane("cmux", "ws_2", "claude", "/work dir")
    assert words(calls) == [
        ["pane", "list", "--workspace", "ws_2"],
        ["pane", "pane_9", "split", "--right", "--focus"],
        ["terminal", "term_2", "send", "--text", "cd '/work dir' && claude", "--wait", "none"],
    ]


def test_new_pane_reports_failure(fake_cmux):
    _, failing = fake_cmux
    failing.add("pane pane_9 split")
    with pytest.raises(click.ClickException, match="could not open a pane"):
        cmux.new_pane("cmux", "ws_2", "claude", "/work")


def test_new_browser_pane_replaces_the_split_terminal(fake_cmux):
    calls, _ = fake_cmux
    cmux.new_browser_pane("cmux", "ws_2", "https://x.test")
    assert words(calls)[2:] == [
        ["tab", "create", "browser", "--url", "https://x.test", "--pane", "pane_2", "--name", "link"],
        ["tab", "tab_2", "close"],
    ]


def test_new_workspace_without_layout_runs_command(fake_cmux):
    calls, _ = fake_cmux
    assert cmux.new_workspace("cmux", "proj", "/work", command="claude") == "ws_2"
    assert words(calls) == [
        ["workspace", "create", "--name", "proj", "--cwd", "/work", "--focus"],
        ["workspace", "group", "create", "--name", "ws", "--reuse"],
        ["workspace", "group", "grp_1", "add", "--workspace", "ws_2"],
        ["tab", "tab_2", "rename", "claude"],
        ["terminal", "term_2", "send", "--text", "claude", "--wait", "none"],
    ]


def test_new_workspace_group_comes_from_config(fake_cmux, monkeypatch):
    calls, _ = fake_cmux
    monkeypatch.setenv("BE_CMUX_GROUP", "work")
    cmux.new_workspace("cmux", "proj", "/work", command="claude")
    assert ["workspace", "group", "create", "--name", "work", "--reuse"] in words(calls)


def test_new_workspace_builds_the_layout_tree(fake_cmux):
    calls, _ = fake_cmux
    layout = {
        "direction": "horizontal",
        "children": [
            {"pane": {"surfaces": [{"type": "terminal", "name": "claude", "command": "claude", "focus": True}]}},
            {
                "direction": "vertical",
                "children": [
                    {"pane": {"surfaces": [{"type": "terminal", "name": "a", "cwd": "/work/a"}]}},
                    {"pane": {"surfaces": [{"type": "browser", "name": "pr", "url": "https://x.test"}]}},
                ],
            },
        ],
    }
    cmux.new_workspace("cmux", "proj", "/work", layout=layout, group="prs")
    assert words(calls) == [
        ["workspace", "create", "--name", "proj", "--cwd", "/work", "--focus"],
        ["workspace", "group", "create", "--name", "prs", "--reuse"],
        ["workspace", "group", "grp_1", "add", "--workspace", "ws_2"],
        ["tab", "tab_2", "rename", "claude"],
        ["terminal", "term_2", "send", "--text", "claude", "--wait", "none"],
        ["pane", "pane_2", "split", "--right"],
        ["tab", "tab_3", "rename", "a"],
        ["terminal", "term_3", "send", "--text", "cd /work/a", "--wait", "none"],
        ["pane", "pane_3", "split", "--down"],
        ["tab", "create", "browser", "--url", "https://x.test", "--pane", "pane_4", "--name", "pr"],
        ["tab", "tab_4", "close"],
        ["pane", "pane_2", "focus"],
    ]


def test_new_workspace_can_start_with_a_browser(fake_cmux):
    calls_, _ = fake_cmux
    layout = {"pane": {"surfaces": [{"type": "browser", "name": "x", "url": "https://x.test"}]}}
    cmux.new_workspace("cmux", "proj", "/work", layout=layout)
    calls = [" ".join(w) for w in words(calls_)]
    assert any("tab create browser --url https://x.test" in c for c in calls)
    assert any(" close" in c for c in calls)  # the workspace's own terminal tab is closed
    assert not any("send" in c for c in calls)


def test_find_cmux_prefers_the_session_binary(monkeypatch, tmp_path):
    binary = tmp_path / "cmux"
    binary.write_text("")
    binary.chmod(0o755)
    monkeypatch.setenv("CMUX_TUI_CLI", str(binary))
    assert cmux.find_cmux() == str(binary)


def test_agent_states_reports_the_state_that_most_needs_you(monkeypatch):
    answers = {
        ("terminal", "list", "--agents"): [
            {"workspace": "proj", "status": "idle"},
            {"workspace": "proj", "status": "working"},
            {"workspace": "quiet", "status": "idle"},
            {"workspace": "done", "status": "working"},
            {"workspace": None, "status": "working"},
        ],
        ("attention", "list"): {"queue": [{"workspace": "done", "reason": "Claude finished"}]},
    }
    monkeypatch.setattr(cmux, "run_json", lambda binary, args, what: answers[tuple(args)])
    assert cmux.agent_states("cmux") == {
        "proj": {"state": "working", "reason": None},
        "quiet": {"state": "idle", "reason": None},
        "done": {"state": "needs-you", "reason": "Claude finished"},
    }


def test_git_state_reads_branch_counts_and_changed_files(monkeypatch):
    answers = {
        "status": {"branch": "feat/x", "ahead": 2, "behind": 1},
        "diff": {"total_files": 3},
    }
    monkeypatch.setattr(cmux, "run_json", lambda binary, args, what: answers[args[1]])
    assert cmux.git_state("cmux", "/w/api") == {"branch": "feat/x", "ahead": 2, "behind": 1, "changed": 3}
    answers["status"] = {"detached": True}
    answers["diff"] = {}
    assert cmux.git_state("cmux", "/w/api") == {"branch": "", "ahead": 0, "behind": 0, "changed": 0}


def test_new_workspace_opens_several_browser_tabs_in_one_pane(fake_cmux):
    calls, _ = fake_cmux
    layout = {
        "direction": "horizontal",
        "children": [
            {"pane": {"surfaces": [{"type": "terminal", "name": "claude"}]}},
            {"pane": {"surfaces": [
                {"type": "browser", "name": "a", "url": "https://a.test"},
                {"type": "browser", "name": "b", "url": "https://b.test"},
            ]}},
        ],
    }
    cmux.new_workspace("cmux", "proj", "/work", layout=layout)
    assert [w for w in words(calls) if w[:3] == ["tab", "create", "browser"]] == [
        ["tab", "create", "browser", "--url", "https://a.test", "--pane", "pane_3", "--name", "a"],
        ["tab", "create", "browser", "--url", "https://b.test", "--pane", "pane_3", "--name", "b"],
    ]


def test_is_checkout_tells_a_repo_from_a_broken_worktree(tmp_path):
    import subprocess

    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    broken = tmp_path / "broken"
    broken.mkdir()
    (broken / ".git").write_text(f"gitdir: {tmp_path}/gone/.git/worktrees/broken\n")
    assert cmux.is_checkout(str(repo))
    assert not cmux.is_checkout(str(broken))


def test_dock_moves_a_shortcuts_pane_to_the_dock(fake_cmux, monkeypatch):
    calls, _ = fake_cmux
    monkeypatch.setattr(cmux, "start", lambda: "cmux")
    monkeypatch.setattr(cmux, "find_workspace", lambda binary, title: "ws_1")
    config.set_value("be.url", "http://127.0.0.1:9999/")
    result = CliRunner().invoke(dock.dock)
    assert result.exit_code == 0, result.output
    steps = [[a for a in c[1:] if a != "--json"] for c in calls]
    assert ["pane", "pane_9", "split", "--right"] in steps
    assert ["action", "run", "window dock-edge-right"] in steps
    assert steps[-1][:4] == ["action", "run", "pane move-to-dock", "--target"]
    browser = next(s for s in steps if s[:3] == ["tab", "create", "browser"])
    assert browser[browser.index("--url") + 1] == "http://127.0.0.1:9999/shortcuts"


def test_dock_hide_toggles_the_dock(fake_cmux, monkeypatch):
    calls, _ = fake_cmux
    monkeypatch.setattr(cmux, "start", lambda: "cmux")
    result = CliRunner().invoke(dock.dock, ["--hide"])
    assert result.exit_code == 0, result.output
    assert words(calls) == [["action", "run", "window toggle-dock"]]
