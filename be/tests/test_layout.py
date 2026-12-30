import importlib.util
import json
import shlex
import subprocess
from pathlib import Path

import click
import pytest

from be.commands import ws
from be.github import repo_slug

ORIGINAL = Path(__file__).resolve().parents[2] / "scripts" / "workspace_setup.py"


def load_original():
    spec = importlib.util.spec_from_file_location("workspace_setup", ORIGINAL)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_repo_slug():
    assert repo_slug("owner/repo", None) == "owner/repo"
    assert repo_slug("repo", "org") == "org/repo"
    with pytest.raises(click.UsageError):
        repo_slug("repo", None)


def test_workspace_root_relative_uses_parent(tmp_path):
    assert ws.workspace_root("proj", str(tmp_path)) == (tmp_path / "proj").resolve()


def test_workspace_root_absolute_ignores_parent(tmp_path):
    absolute = tmp_path / "proj"
    assert ws.workspace_root(str(absolute), "/elsewhere") == absolute.resolve()


def test_workspace_root_expands_user(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    assert ws.workspace_root("proj", "~/workspaces") == (tmp_path / "workspaces" / "proj").resolve()


def test_workspace_root_unset_parent_is_cwd(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert ws.workspace_root("proj", None) == (tmp_path / "proj").resolve()


def test_claude_command_quotes():
    cmd = ws.claude_command([Path("/tmp/with space")], "m")
    assert cmd == "claude --model m --add-dir '/tmp/with space'"


def surfaces(node):
    return node["pane"]["surfaces"]


def test_layout_has_claude_links_and_a_shell(tmp_path):
    layout = ws.build_layout(tmp_path, [], "m", [("workspace", "http://be/workspaces/p")])
    top, bottom = layout["children"]
    assert layout["direction"] == "vertical"
    assert surfaces(bottom)[0]["cwd"] == str(tmp_path)
    left, right = top["children"]
    assert surfaces(left)[0]["command"] == "claude --model m"
    assert [(s["type"], s["url"]) for s in surfaces(right)] == [
        ("browser", "http://be/workspaces/p"),
    ]


def test_layout_without_links_gives_claude_the_top(tmp_path):
    top, _ = ws.build_layout(tmp_path, [])["children"]
    assert surfaces(top)[0]["name"] == "claude"


def test_terminal_and_workspace_page_can_be_turned_off(tmp_path, monkeypatch):
    monkeypatch.setenv("BE_WS_TERMINAL", "false")
    monkeypatch.setenv("BE_WS_PAGE", "false")
    assert ws.workspace_links(tmp_path) == []
    for layout in (ws.build_layout(tmp_path, []), ws.build_remote_layout(tmp_path, "ssh box")):
        assert "children" not in layout


def test_a_workspace_says_what_it_opens_with(tmp_path, monkeypatch):
    ws.write_manifest(tmp_path, "", [], terminal=False, page=False)
    assert ws.workspace_links(tmp_path) == []
    assert "children" not in ws.build_layout(tmp_path, [])
    # its own choice wins over the settings
    monkeypatch.setenv("BE_WS_TERMINAL", "false")
    ws.set_opens(tmp_path, True, None)
    assert "children" in ws.build_layout(tmp_path, [])
    details = ws.workspace_details(tmp_path)
    assert (details["terminal"], details["page"]) == (True, False)


def test_start_work_opens_plan_mode_pane(tmp_path, monkeypatch):
    from be import cmux

    root = tmp_path / "my proj"
    root.mkdir()
    (root / "workspace.yml").write_text("issue_name: Fix login\n")
    opened, panes = [], []
    monkeypatch.setattr(ws, "open_root", lambda root, model=None, window=None: opened.append((root, model, window)))
    monkeypatch.setattr(cmux, "start", lambda: "cmux")
    monkeypatch.setattr(cmux, "find_workspace", lambda binary, title: "ws1" if title == "Fix login" else None)
    monkeypatch.setattr(cmux, "new_pane", lambda *args: panes.append(args))
    ws.start_work(root, "ACME-12", "opus", "w1")
    assert opened == [(root, "opus", "w1")]
    assert panes == [
        ("cmux", "ws1", "claude --model opus --permission-mode plan 'lets get started on ACME-12'", str(root))
    ]


def test_resume_session_opens_pane_in_its_folder(tmp_path, monkeypatch):
    from be import cmux

    monkeypatch.setattr(ws, "open_root", lambda root, model=None, window=None: None)
    monkeypatch.setattr(cmux, "start", lambda: "cmux")
    monkeypatch.setattr(cmux, "find_workspace", lambda binary, title: "ws1")
    panes = []
    monkeypatch.setattr(cmux, "new_pane", lambda *args: panes.append(args))
    ws.resume_session(tmp_path, tmp_path / "api", "abc", "opus")
    assert panes == [("cmux", "ws1", "claude --model opus --resume abc", str(tmp_path / "api"))]


def test_start_work_needs_the_open_workspace(tmp_path, monkeypatch):
    from be import cmux

    monkeypatch.setattr(ws, "open_root", lambda root, model=None, window=None: None)
    monkeypatch.setattr(cmux, "start", lambda: "cmux")
    monkeypatch.setattr(cmux, "find_workspace", lambda binary, title: None)
    with pytest.raises(click.ClickException, match="could not find"):
        ws.start_work(tmp_path, "ACME-12", "opus")


def test_cloud_issue_opens_claude_in_ws_dir(tmp_path, monkeypatch):
    from be import cmux, config

    config.set_value("ws.dir", str(tmp_path))
    created = []
    monkeypatch.setattr(cmux, "start", lambda: "cmux")
    monkeypatch.setattr(cmux, "new_workspace", lambda binary, name, cwd, **kw: created.append((binary, name, cwd, kw)))
    ws.cloud_issue("rotate the NAT gateway's IP", "opus", "w1")
    assert created == [
        (
            "cmux",
            "cloud issue",
            str(tmp_path),
            {"command": "claude --model opus '/cloud-issue rotate the NAT gateway'\"'\"'s IP'"},
        )
    ]


def test_cloud_issue_defaults_to_home(monkeypatch):
    from be import cmux

    created = []
    monkeypatch.setattr(cmux, "start", lambda: "cmux")
    monkeypatch.setattr(cmux, "new_workspace", lambda binary, name, cwd, **kw: created.append((name, cwd, kw)))
    ws.cloud_issue("x", "opus", "w1")
    assert created[0][1] == str(Path.home())


def test_mail_action_opens_claude_on_the_email(tmp_path, monkeypatch):
    from be import cmux

    created = []
    monkeypatch.setattr(cmux, "start", lambda: "cmux")
    monkeypatch.setattr(cmux, "new_workspace", lambda binary, name, cwd, **kw: created.append((name, cwd, kw)))
    email = tmp_path / "mail" / "t1.md"
    ws.mail_action(email, "Summarize this.", "mail: Budget", "opus", "w1")
    ((name, _, kw),) = created
    assert name == "mail: Budget"
    assert kw["command"] == f"claude --model opus --add-dir {tmp_path / 'mail'} -- 'Summarize this.\n\nEmail: @{email}'"


def test_set_issues_keeps_one_primary_and_dedupes(tmp_path, monkeypatch):
    monkeypatch.setattr(ws, "refresh_issue_name", lambda root: None)
    monkeypatch.setattr(ws, "issue_key", lambda name: None)
    ws.write_manifest(tmp_path, "", [], "Old name")
    ws.set_issues(tmp_path, "acme-1", ["ACME-2", "acme-1", "acme-2", ""])
    manifest = ws.read_manifest(tmp_path)
    assert manifest["primary_issue"] == "ACME-1" and manifest["issues"] == ["ACME-2"]
    assert "issue_name" not in manifest
    assert ws.linked_issues(manifest) == ["ACME-1", "ACME-2"]


def test_link_primary_demotes_the_old_one(tmp_path, monkeypatch):
    monkeypatch.setattr(ws, "refresh_issue_name", lambda root: None)
    monkeypatch.setattr(ws, "issue_key", lambda name: "ACME-1")
    ws.link_issue(tmp_path, "ACME-2")
    ws.link_issue(tmp_path, "ACME-3", primary=True)
    manifest = ws.read_manifest(tmp_path)
    assert manifest["primary_issue"] == "ACME-3"
    assert manifest["issues"] == ["ACME-1", "ACME-2"]
    ws.unlink_issue(tmp_path, "ACME-3")
    manifest = ws.read_manifest(tmp_path)
    assert "primary_issue" not in manifest and manifest["issues"] == ["ACME-1", "ACME-2"]


def test_workspace_links_open_the_workspace_page(tmp_path, monkeypatch):
    from be import config

    monkeypatch.setenv("BE_URL", "http://be/")
    assert ws.workspace_links(tmp_path / "my proj") == [("workspace", "http://be/workspaces/my%20proj")]


def test_saved_urls_become_more_tabs_and_must_be_web_links(tmp_path, monkeypatch):
    from be import config

    monkeypatch.setenv("BE_URL", "http://be")
    ws.write_manifest(tmp_path, "", [])
    with pytest.raises(click.ClickException, match="not an http"):
        ws.set_urls(tmp_path, ["https://a.test/x", "ftp://nope"])
    assert "urls" not in ws.read_manifest(tmp_path)
    ws.set_urls(tmp_path, [" https://a.test/x ", "https://a.test/x", "http://b.test"])
    assert ws.workspace_links(tmp_path)[1:] == [("a.test", "https://a.test/x"), ("b.test", "http://b.test")]
    ws.set_urls(tmp_path, [])
    assert len(ws.workspace_links(tmp_path)) == 1


def test_saved_urls_can_have_titles(tmp_path, monkeypatch):
    from be import config

    monkeypatch.setenv("BE_URL", "http://be")
    ws.write_manifest(tmp_path, "", [])
    ws.set_urls(tmp_path, ["https://a.test/x", "http://b.test"], {"https://a.test/x": " Runbook ", "http://b.test": " ", "http://gone.test": "x"})
    assert ws.read_manifest(tmp_path)["url_titles"] == {"https://a.test/x": "Runbook"}
    assert ws.workspace_links(tmp_path)[1:] == [("Runbook", "https://a.test/x"), ("b.test", "http://b.test")]
    # without titles the saved ones stay, for the urls that remain
    ws.set_urls(tmp_path, ["https://a.test/x"])
    assert ws.read_manifest(tmp_path)["url_titles"] == {"https://a.test/x": "Runbook"}
    ws.set_urls(tmp_path, [])
    assert "url_titles" not in ws.read_manifest(tmp_path)


def test_web_layout_has_a_pane_per_side_and_no_terminals():
    layout = ws.build_web_layout(["https://a.com/x", "https://b.com"], ["https://c.com"])
    left, right = layout["children"]
    assert layout["direction"] == "horizontal"
    assert [s["url"] for s in surfaces(left)] == ["https://a.com/x", "https://b.com"]
    assert [s["url"] for s in surfaces(right)] == ["https://c.com"]


def test_web_layout_with_one_side_is_a_single_pane():
    assert [s["url"] for s in surfaces(ws.build_web_layout([], ["https://c.com"]))] == ["https://c.com"]
    assert [s["url"] for s in surfaces(ws.build_web_layout(["https://a.com"], []))] == ["https://a.com"]


def test_web_workspace_opens_on_the_notes_dir(tmp_path, monkeypatch):
    from be import cmux

    root = tmp_path / "docs"
    opened = []
    monkeypatch.setattr(cmux, "start", lambda: "cmux")
    monkeypatch.setattr(ws, "fetch_issue_name", lambda name: None)
    monkeypatch.setattr(ws, "notes_dir", lambda: tmp_path / "notes")
    monkeypatch.setattr(cmux, "new_workspace", lambda b, name, cwd, layout=None, **kw: opened.append((name, cwd, layout)))
    ws.create_workspace(
        str(root), "", "", "d", None, "", None, None,
        type="web", left_pane=["https://a.com"], right_pane=[],
    )
    name, cwd, layout = opened[0]
    assert (name, cwd) == ("docs", str(tmp_path / "notes"))
    assert surfaces(layout)[0]["url"] == "https://a.com"
    details = ws.workspace_details(root)
    assert details["type"] == "web" and details["left_pane"] == ["https://a.com"]


def test_default_type_and_bad_links():
    assert ws.workspace_type({}) == "default"
    with pytest.raises(click.ClickException):
        ws.clean_urls(["ftp://x"])


def test_notes_file_is_made_once_and_opens_in_the_right_pane(tmp_path, monkeypatch):
    monkeypatch.setenv("BE_URL", "http://be")
    notes = ws.ensure_notes(tmp_path)
    assert notes == tmp_path / "notes.md" and notes.read_text() == ""
    notes.write_text("keep")
    ws.ensure_notes(tmp_path)
    assert notes.read_text() == "keep"
    assert ("notes", notes.resolve().as_uri()) in ws.workspace_links(tmp_path)


def test_deleting_a_workspace_archives_non_empty_notes(tmp_path, monkeypatch):
    vault = tmp_path / "vault"
    monkeypatch.setenv("BE_OBSIDIAN_DIR", str(vault))
    for name, text in (("a", "hello"), ("b", "  \n")):
        root = tmp_path / name
        root.mkdir()
        (root / "notes.md").write_text(text)
        ws.remove_workspace(root)
        assert not root.exists()
    assert (vault / "archives" / "a.md").read_text() == "hello"
    assert not (vault / "archives" / "b.md").exists()
    again = tmp_path / "a"
    again.mkdir()
    (again / "notes.md").write_text("two")
    ws.remove_workspace(again)
    assert (vault / "archives" / "a-2.md").read_text() == "two"


def test_deleting_with_notes_but_no_vault_keeps_the_workspace(tmp_path, monkeypatch):
    monkeypatch.delenv("BE_OBSIDIAN_DIR", raising=False)
    monkeypatch.setattr(ws.config, "resolve", lambda key: ("", "default"))
    root = tmp_path / "a"
    root.mkdir()
    (root / "notes.md").write_text("x")
    with pytest.raises(click.ClickException):
        ws.remove_workspace(root)
    assert root.exists()


def test_remote_command_runs_a_login_shell_in_tmux():
    command = ws.remote_command("my.proj", "me@10.0.0.5", "~/code/a b")
    words = shlex.split(command)
    assert words[:4] == ["TERM=xterm-256color", "ssh", "-t", "me@10.0.0.5"] and len(words) == 5
    remote = shlex.split(words[4])
    assert remote[:3] == ["exec", "$SHELL", "-lc"]
    assert remote[3] == (
        "cd ~/'code/a b'; command -v tmux >/dev/null && exec tmux new-session -A -s my-proj; exec \"$SHELL\" -l"
    )


@pytest.mark.parametrize("attached,session", [("", "p-2"), ("p-2 1\np-3 0", "p-3"), ("p-2 1\np-3 2", "p-4")])
def test_an_extra_remote_pane_takes_the_first_free_session(tmp_path, attached, session):
    remote = shlex.split(ws.remote_command("p", "box", extra=True))[4]
    script = shlex.split(remote)[3].split("; exec \"$SHELL\"")[0]
    fake = tmp_path / "tmux"
    fake.write_text(f'#!/bin/sh\n[ "$1" = list-sessions ] && printf "%s\\n" {shlex.quote(attached)} || echo "$4"\n')
    fake.chmod(0o755)
    env = {"PATH": f"{tmp_path}:/usr/bin:/bin"}
    ran = subprocess.run(["sh", "-c", script], env=env, capture_output=True, text=True)
    assert ran.stdout.strip() == session


def test_remote_pane_splits_the_first_shell(tmp_path, monkeypatch):
    from be import cmux

    ws.write_manifest(tmp_path, "d", [], type="remote", host="me@box", remote_dir="/srv", tmux=False)
    panes = []
    monkeypatch.setattr(ws, "open_root", lambda root, **kw: None)
    monkeypatch.setattr(cmux, "start", lambda: "cmux")
    monkeypatch.setattr(cmux, "find_workspace", lambda binary, name: "ws_1")
    monkeypatch.setattr(cmux, "leftmost_pane", lambda binary, workspace: "pane_1")
    monkeypatch.setattr(cmux, "new_pane", lambda *args, **kw: panes.append((args, kw)))
    ws.remote_pane(tmp_path)

    (args, kw), = panes
    assert args[1] == "ws_1" and "me@box" in args[2] and "cd /srv" in args[2] and kw == {"pane": "pane_1"}
    ws.write_manifest(tmp_path, "d", [])
    with pytest.raises(click.ClickException, match="not a remote workspace"):
        ws.remote_pane(tmp_path)


def test_remote_command_without_tmux_or_a_dir():
    remote = shlex.split(ws.remote_command("p", "macmini", tmux=False))[4]
    assert shlex.split(remote)[3] == 'exec "$SHELL" -l'


@pytest.mark.parametrize("host", ["", "-oProxyCommand=x", "a b"])
def test_a_bad_remote_host_is_refused(host):
    with pytest.raises(click.ClickException):
        ws.clean_host(host)


def test_remote_workspace_opens_ssh_beside_links_over_a_local_shell(tmp_path, monkeypatch):
    from be import cmux

    root = tmp_path / "box"
    opened = []
    monkeypatch.setattr(cmux, "start", lambda: "cmux")
    monkeypatch.setattr(ws, "fetch_issue_name", lambda name: None)
    monkeypatch.setattr(cmux, "new_workspace", lambda b, name, cwd, layout=None, **kw: opened.append((name, cwd, layout)))
    ws.create_workspace(str(root), "api", "", "d", None, "", None, None, type="remote", host="me@box", tmux=False)

    name, cwd, layout = opened[0]
    assert (name, cwd) == ("box", str(root.resolve()))
    top, bottom = layout["children"]
    assert surfaces(top["children"][0])[0]["command"].startswith("TERM=xterm-256color ssh -t me@box ")
    assert "command" not in surfaces(bottom)[0]
    assert not (root / "api").exists()
    details = ws.workspace_details(root)
    assert (details["type"], details["host"], details["tmux"]) == ("remote", "me@box", False)


def test_set_remote_keeps_what_is_not_given(tmp_path):
    ws.write_manifest(tmp_path, "d", [], type="remote", host="me@box", remote_dir="/srv")
    ws.set_remote(tmp_path, None, "", False)
    details = ws.workspace_details(tmp_path)
    assert (details["host"], details["remote_dir"], details["tmux"]) == ("me@box", "", False)
    ws.set_remote(tmp_path, "other", None, True)
    assert ws.workspace_details(tmp_path)["host"] == "other" and ws.workspace_details(tmp_path)["tmux"] is True


def test_claude_is_not_started_for_a_remote_workspace(tmp_path):
    ws.write_manifest(tmp_path, "d", [], type="remote", host="me@box")
    with pytest.raises(click.ClickException, match="remote workspace"):
        ws.start_work(tmp_path, "ACME-1")
    with pytest.raises(click.ClickException, match="remote workspace"):
        ws.resume_session(tmp_path, tmp_path, "abc")


def test_browser_profile_is_set_before_any_browser_tab(monkeypatch):
    from be import cmux

    calls = []

    def run_json(binary, args, what):
        calls.append(args)
        if args[:3] == ["browser", "profile", "list"]:
            return {"browser_profiles": [{"id": "p1", "name": "Work"}]}
        return {"id": "grp", "workspace_id": "ws_1", "tab_id": "t", "pane_id": "p", "terminal_id": "x"}

    monkeypatch.setattr(cmux, "run_json", run_json)
    layout = {"pane": {"surfaces": [{"type": "browser", "url": "https://a.test"}]}}
    cmux.new_workspace("cmux", "n", "/tmp", layout=layout, group="g", profile="work")
    setting = ["browser-profile", "set-workspace-default", "--browserProfile", "p1", "--target", "ws_1"]
    assert calls.index(setting) < next(i for i, a in enumerate(calls) if a[:3] == ["tab", "create", "browser"])
    with pytest.raises(click.ClickException, match="there is: Work"):
        cmux.find_browser_profile("cmux", "nope")


def test_browser_profile_is_saved_and_applied_to_the_open_workspace(tmp_path, monkeypatch):
    from be import cmux

    applied = []
    monkeypatch.setattr(cmux, "find_cmux", lambda: "cmux")
    monkeypatch.setattr(cmux, "cmux_ready", lambda binary: True)
    monkeypatch.setattr(cmux, "find_browser_profile", lambda binary, profile: "p1")
    monkeypatch.setattr(cmux, "find_workspace", lambda binary, name: "ws_1")
    monkeypatch.setattr(cmux, "set_browser_profile", lambda binary, ws_id, profile: applied.append((ws_id, profile)))
    ws.set_browser_profile(tmp_path, " work ")
    assert ws.workspace_details(tmp_path)["browser_profile"] == "work"
    ws.set_browser_profile(tmp_path, "")
    assert "browser_profile" not in ws.read_manifest(tmp_path)
    assert applied == [("ws_1", "work"), ("ws_1", "")]
