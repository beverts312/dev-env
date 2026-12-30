"""Helpers for driving the cmux terminal app."""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
import time
from shutil import which

import click

from be import config

CMUX_APP_BIN = "/Applications/cmux.app/Contents/Resources/bin/cmux"


def find_cmux() -> str:
    override, _ = config.resolve("cmux.bin")
    if override:
        return override
    # a cmux on PATH can be an older build than the app's own
    for path in (os.environ.get("CMUX_TUI_CLI"), CMUX_APP_BIN):
        if path and os.access(path, os.X_OK):
            return path
    found = which("cmux")
    if found:
        return found
    raise click.ClickException("cmux not found")


def cmux_ready(cmux: str) -> bool:
    return (
        subprocess.run(
            [cmux, "ping"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        ).returncode
        == 0
    )


def ensure_cmux_running(cmux: str) -> None:
    if cmux_ready(cmux):
        return
    subprocess.run(["open", "-a", "cmux"], check=True)
    for _ in range(10):
        if cmux_ready(cmux):
            return
        time.sleep(0.5)
    hint = ""
    if not inside():
        # the default socket mode, cmuxOnly, refuses processes started outside cmux
        hint = (
            "; if cmux is running, its socket may refuse processes outside cmux:"
            " check `cmux app identify` for its access_mode"
        )
    raise click.ClickException(f"cmux did not become ready{hint}")


def start() -> str:
    """Find cmux and make sure it is running; return its path."""
    cmux = find_cmux()
    ensure_cmux_running(cmux)
    return cmux


def run_json(cmux: str, args: list[str], what: str) -> dict:
    """Run `cmux --json args` and return its `value`; fail with `could not {what}` otherwise."""
    result = subprocess.run([cmux, "--json", *args], capture_output=True, text=True)
    if result.returncode != 0:
        sys.stderr.write(result.stdout + result.stderr)
        raise click.ClickException(f"could not {what}")
    try:
        value = json.loads(result.stdout)
    except json.JSONDecodeError:
        raise click.ClickException(f"cmux returned an unreadable answer when it tried to {what}") from None
    if isinstance(value, dict) and "value" in value:
        value = value["value"]
    return value


def inside() -> bool:
    """Whether this process runs in a cmux terminal."""
    return bool(os.environ.get("CMUX_WORKSPACE_ID"))


def type_into(cmux: str, terminal: str, text: str) -> None:
    """Type text and Enter into a terminal's shell, without waiting for it to finish."""
    run_json(cmux, ["terminal", terminal, "send", "--text", text, "--wait", "none"], "type into a cmux terminal")


def surface_of(node: dict) -> dict:
    """The first surface of a layout leaf."""
    return node["pane"]["surfaces"][0]


def first_leaf(node: dict) -> dict:
    """The surface at the top left of a layout tree."""
    while "children" in node:
        node = node["children"][0]
    return surface_of(node)


def leaf_surfaces(node: dict) -> list[dict]:
    """Every surface of the leaf at the top left of a layout tree."""
    while "children" in node:
        node = node["children"][0]
    return node["pane"]["surfaces"]


def shell_line(surface: dict, default_cwd: str | None) -> str | None:
    """What to type into a new terminal for surface: cd to its cwd, then its command."""
    parts = []
    cwd = surface.get("cwd")
    if cwd and cwd != default_cwd:
        parts.append(f"cd {shlex.quote(str(cwd))}")
    if surface.get("command"):
        parts.append(surface["command"])
    return " && ".join(parts) or None


def fill_pane(cmux: str, created: dict, surface: dict, default_cwd: str | None, more: list[dict] = ()) -> None:
    """Make the new pane in `created` (a split or create result) show surface, then a browser
    tab for each of more."""
    tab = created["tab_id"]
    if surface.get("type") == "browser":
        run_json(
            cmux,
            ["tab", "create", "browser", "--url", surface["url"], "--pane", created["pane_id"], "--name", surface.get("name") or "browser"],
            "open a browser tab",
        )
        # the split came with a terminal; the browser replaces it
        run_json(cmux, ["tab", tab, "close"], "close a cmux tab")
        for extra in more:
            run_json(
                cmux,
                ["tab", "create", "browser", "--url", extra["url"], "--pane", created["pane_id"], "--name", extra.get("name") or "browser"],
                "open a browser tab",
            )
        return
    if surface.get("name"):
        run_json(cmux, ["tab", tab, "rename", surface["name"]], "rename a cmux tab")
    line = shell_line(surface, default_cwd)
    if line:
        type_into(cmux, created["terminal_id"], line)


def build_tree(cmux: str, node: dict, pane: str, default_cwd: str | None, focus: list[str]) -> None:
    """Split `pane`, which already shows the first leaf of node, into the rest of node."""
    if "children" not in node:
        if surface_of(node).get("focus"):
            focus.append(pane)
        return
    # horizontal puts the children side by side, vertical stacks them
    direction = "--right" if node.get("direction") == "horizontal" else "--down"
    panes = [pane]
    for child in node["children"][1:]:
        created = run_json(cmux, ["pane", panes[-1], "split", direction], "split a cmux pane")
        surfaces = leaf_surfaces(child)
        fill_pane(cmux, created, surfaces[0], default_cwd, surfaces[1:])
        panes.append(created["pane_id"])
    for child, child_pane in zip(node["children"], panes):
        build_tree(cmux, child, child_pane, default_cwd, focus)


def find_group(cmux: str, name: str) -> str | None:
    """Return the id of the workspace group called name, if there is one."""
    groups = run_json(cmux, ["workspace", "group", "list"], "list cmux workspace groups")
    for group in groups:
        if group.get("name") == name:
            return group.get("id")
    return None


def ensure_group(cmux: str, name: str) -> str:
    """Return the id of the workspace group called name, creating it if need be."""
    return run_json(cmux, ["workspace", "group", "create", "--name", name, "--reuse"], f"create cmux workspace group {name}")["id"]


def new_workspace(
    cmux: str,
    name: str,
    cwd: str,
    layout: dict | None = None,
    command: str | None = None,
    group: str | None = None,
    focus: bool = True,
    profile: str | None = None,
) -> str:
    """Open a workspace named name in cwd, showing layout (see build_layout) or running command.

    The layout's panes are made by splitting, so a leaf's cwd and command are typed into its
    shell. It goes in the workspace group called group, or else in the cmux.group setting's.
    Its browser tabs use the browser profile called profile, when given. Returns the workspace id.
    """
    args = ["workspace", "create", "--name", name, "--cwd", cwd]
    if focus:
        args.append("--focus")
    created = run_json(cmux, args, f"open cmux workspace {name}")
    workspace = created["workspace_id"]
    group = group or config.resolve("cmux.group")[0]
    if group:
        run_json(cmux, ["workspace", "group", ensure_group(cmux, group), "add", "--workspace", workspace], f"add {name} to {group}")
    # before any browser tab, as a tab takes the profile the workspace has when it's made
    if profile:
        try:
            set_browser_profile(cmux, workspace, profile)
        except click.ClickException as e:
            click.echo(f"{name}: {e.format_message()}; continuing", err=True)
    if layout is None:
        layout = {"pane": {"surfaces": [{"type": "terminal", "name": "claude", "command": command}]}}
    # the new workspace comes with a terminal; a browser first leaf replaces it
    fill_pane(cmux, created, first_leaf(layout), cwd, leaf_surfaces(layout)[1:])
    to_focus: list[str] = []
    build_tree(cmux, layout, created["pane_id"], cwd, to_focus)
    if to_focus and focus:
        run_json(cmux, ["pane", to_focus[0], "focus"], "focus a cmux pane")
    return workspace


def find_browser_profile(cmux: str, profile: str) -> str:
    """The id of the browser profile with that name, ignoring case, or id."""
    found = run_json(cmux, ["browser", "profile", "list"], "list cmux browser profiles")
    profiles = found["browser_profiles"] if isinstance(found, dict) else found
    for row in profiles:
        if profile == row.get("id") or profile.casefold() == str(row.get("name")).casefold():
            return row["id"]
    names = ", ".join(str(row.get("name")) for row in profiles)
    raise click.ClickException(f"no cmux browser profile {profile!r} (there is: {names})")


def set_browser_profile(cmux: str, workspace: str, profile: str) -> None:
    """Make browser tabs opened in workspace from now on use profile; an empty one clears that."""
    if not profile:
        args = ["browser-profile", "clear-workspace-default"]
    else:
        args = ["browser-profile", "set-workspace-default", "--browserProfile", find_browser_profile(cmux, profile)]
    run_json(cmux, [*args, "--target", workspace], f"set the browser profile of cmux workspace {workspace}")


def find_workspace(cmux: str, title: str) -> str | None:
    """Return the id of the first open workspace titled title."""
    for workspace in run_json(cmux, ["workspace", "list", "--name", title], "list cmux workspaces"):
        if workspace.get("name") == title and workspace.get("id"):
            return workspace["id"]
    return None


def focused_workspace(cmux: str) -> tuple[str, str] | None:
    """The (id, name) of the workspace cmux is showing, if one is."""
    for workspace in run_json(cmux, ["workspace", "list"], "list cmux workspaces"):
        if workspace.get("focused") and workspace.get("id"):
            return workspace["id"], workspace.get("name") or workspace["id"]
    return None


def raise_cmux() -> None:
    """Bring cmux to the front, unless this was run from inside it."""
    if not inside():
        subprocess.run(["open", "-a", "cmux"])


def open_workspaces(cmux: str) -> dict[str, str]:
    """Map the name of each open workspace to its id."""
    found = run_json(cmux, ["workspace", "list"], "list cmux workspaces")
    return {w["name"]: w["id"] for w in found if w.get("name") and w.get("id")}


def set_task_status(cmux: str, workspace: str, status: str) -> None:
    """Show status (todo, working, needs-attention, review or done) on workspace in cmux's sidebar."""
    run_json(cmux, ["workspace", workspace, "update", "--task-status", status], f"set the status of cmux workspace {workspace}")


def show_workspace(cmux: str, workspace: str) -> None:
    """Switch to workspace and bring cmux to the front."""
    run_json(cmux, ["workspace", workspace, "focus"], f"switch to cmux workspace {workspace}")
    # focusing a workspace doesn't raise cmux over the app we were run from
    raise_cmux()


def new_pane(cmux: str, workspace: str, command: str, cwd: str, pane: str | None = None) -> None:
    """Split a focused terminal pane running command in cwd off to the right of pane, by default
    workspace's focused one."""
    panes = run_json(cmux, ["pane", "list", "--workspace", workspace], f"list the panes of {workspace}")
    if not panes:
        raise click.ClickException(f"cmux workspace {workspace} has no panes")
    pane = pane or next((p for p in panes if p.get("focused")), panes[-1])["id"]
    created = run_json(cmux, ["pane", pane, "split", "--right", "--focus"], f"open a pane in cmux workspace {workspace}")
    fill_pane(cmux, created, {"type": "terminal", "cwd": cwd, "command": command}, None)


def new_browser_pane(cmux: str, workspace: str, url: str) -> None:
    """Split a focused browser pane showing url off to the right of workspace."""
    panes = run_json(cmux, ["pane", "list", "--workspace", workspace], f"list the panes of {workspace}")
    if not panes:
        raise click.ClickException(f"cmux workspace {workspace} has no panes")
    last = next((p for p in panes if p.get("focused")), panes[-1])
    created = run_json(cmux, ["pane", last["id"], "split", "--right", "--focus"], f"open a browser pane in cmux workspace {workspace}")
    fill_pane(cmux, created, {"type": "browser", "url": url, "name": "link"}, None)


def leftmost_pane(cmux: str, workspace: str) -> str:
    """The id of the pane furthest left in workspace, found by walking left from its first pane."""
    panes = run_json(cmux, ["pane", "list", "--workspace", workspace], f"list the panes of {workspace}")
    if not panes:
        raise click.ClickException(f"cmux workspace {workspace} has no panes")
    pane = panes[0]["id"]
    for _ in range(len(panes)):
        found = run_json(cmux, ["pane", pane, "neighbor", "left"], "find the pane on the left").get("pane")
        if not found:
            break
        pane = found["id"]
    return pane


def new_browser_tab(cmux: str, pane: str, url: str) -> None:
    """Add a browser tab showing url to pane, and focus it."""
    created = run_json(cmux, ["tab", "create", "browser", "--url", url, "--pane", pane, "--name", "link"], "open a browser tab")
    # tab create has no --focus flag
    run_json(cmux, ["tab", created["tab_id"], "focus"], "focus a browser tab")


def agent_states(cmux: str) -> dict[str, dict]:
    """What the coding agents in each open workspace are doing, by workspace name.

    state is needs-you when cmux has queued an attention item for the workspace (an agent
    finished, or waits on a dialog), else working when an agent is, else idle. reason says why
    it needs you, when cmux does.
    """
    agents = run_json(cmux, ["terminal", "list", "--agents"], "list cmux agents")
    queue = run_json(cmux, ["attention", "list"], "list cmux attention items").get("queue", [])
    states: dict[str, dict] = {}
    for agent in agents:
        name = agent.get("workspace")
        if not name:
            continue
        working = agent.get("status") == "working" or states.get(name, {}).get("state") == "working"
        states[name] = {"state": "working" if working else "idle", "reason": None}
    for item in queue:
        name = item.get("workspace")
        if name:
            states[name] = {"state": "needs-you", "reason": item.get("reason")}
    return states


def is_checkout(path: str) -> bool:
    """Whether git can read the checkout at path. A worktree whose repository was deleted has a .git
    file but isn't one, and cmux would answer it with an error on every poll."""
    result = subprocess.run(["git", "-C", path, "rev-parse", "--git-dir"], capture_output=True, text=True)
    return result.returncode == 0


def git_state(cmux: str, path: str) -> dict:
    """The branch of the checkout at path, how far it is ahead of and behind its upstream, and
    how many files have uncommitted changes."""
    status = run_json(cmux, ["git", "status", "--path", path], f"read the git status of {path}")
    diff = run_json(cmux, ["git", "diff", "--path", path, "--scope", "uncommitted"], f"read the git diff of {path}")
    return {
        "branch": status.get("branch") or "",
        "ahead": status.get("ahead") or 0,
        "behind": status.get("behind") or 0,
        "changed": diff.get("total_files") or 0,
    }


def focus_existing(cmux: str, title: str) -> bool:
    """Switch to the open workspace titled title; False if there is none."""
    found = find_workspace(cmux, title)
    if found is None:
        return False
    show_workspace(cmux, found)
    click.echo(f"switched to open workspace {title}")
    return True
