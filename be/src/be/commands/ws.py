"""`be ws`: workspace helpers (replaces scripts/workspace_setup.py)."""

from __future__ import annotations

import json
import os
import re
import select
import shlex
import shutil
import subprocess
import sys
import termios
import tty
import urllib.parse
from pathlib import Path

import click
import yaml

from be import cmux, config, jira
from be.github import clone, repo_slug


@click.group()
def ws() -> None:
    """Workspace helpers."""


def parse_csv(value: str) -> list[str]:
    return [item.strip() for item in value.split(",") if item.strip()]


def extra_dir_paths(value: str) -> list[Path]:
    dirs = []
    for raw in parse_csv(value):
        path = Path(raw).expanduser().resolve()
        if not path.is_dir():
            click.echo(f"extra dir does not exist: {path}", err=True)
        dirs.append(path)
    return dirs


def terminal_pane(name: str, cwd: Path, command: str | None = None, focus: bool = False) -> dict:
    surface: dict = {"type": "terminal", "name": name, "cwd": str(cwd)}
    if command:
        surface["command"] = command
    if focus:
        surface["focus"] = True
    return {"pane": {"surfaces": [surface]}}


def claude_command(extra_dirs: list[Path], model: str = "", extra: list[str] = ()) -> str:
    """claude with its model and dirs, then extra, already quoted."""
    parts = ["claude"]
    if model:
        parts += ["--model", shlex.quote(model)]
    for directory in extra_dirs:
        parts += ["--add-dir", shlex.quote(str(directory))]
    parts += extra
    return " ".join(parts)


def workspace_root(work_dir: str, parent: str | None) -> Path:
    """Resolve WORK_DIR. Absolute paths win; relative ones sit under the parent."""
    path = Path(work_dir).expanduser()
    base = Path(parent).expanduser() if parent else Path(".")
    return (base / path).resolve()


def workspace_parent(parent: str | None) -> Path:
    if not parent:
        raise click.UsageError(
            "no workspace directory configured; set ws.dir, WS_DIR, or pass --dir"
        )
    root = Path(parent).expanduser().resolve()
    if not root.is_dir():
        raise click.ClickException(f"{root} is not a directory")
    return root


def workspace_entries(parent: str | None) -> list[Path]:
    root = workspace_parent(parent)
    entries = (
        path for path in root.iterdir() if path.is_dir() and not path.name.startswith(".")
    )
    return sorted(entries, key=lambda path: path.name)


def selection_action(index: int, count: int, key: str) -> tuple[int, str]:
    """Return (index, action) for one key in the interactive list."""
    if key in ("\r", "\n"):
        return index, "open"
    if key in ("q", "Q", "esc"):
        return index, "quit"
    if key in ("d", "D"):
        return index, "delete"
    if key in ("g", "G"):
        return index, "get"
    if key in ("j", "J"):
        return index, "jira"
    if key in ("o", "O"):
        return index, "browse"
    if key == "\t":
        return index, "toggle"
    if key in ("m", "M"):
        return index, "merge"
    if key in ("a", "A"):
        return index, "all"
    if key in ("r", "R"):
        return index, "ready"
    if key in ("u", "U"):
        return index, "automerge"
    if key == "\x03":
        return index, "abort"
    if key == "up":
        return (index - 1) % count, "stay"
    if key == "down":
        return (index + 1) % count, "stay"
    return index, "stay"


def read_key(fd: int) -> str:
    ch = os.read(fd, 1)
    if ch != b"\x1b":
        return ch.decode(errors="replace")
    if not select.select([fd], [], [], 0.05)[0]:
        return "esc"
    nxt = os.read(fd, 1)
    if nxt not in (b"[", b"O") or not select.select([fd], [], [], 0.05)[0]:
        return "esc"
    last = os.read(fd, 1)
    return {b"A": "up", b"B": "down"}.get(last, "esc")


LIST_HINT = "enter open, g get, j refresh Jira, d delete, q quit"


def paint_list(names: list[str], index: int, *, redraw: bool, hint: str = LIST_HINT) -> None:
    if redraw:
        sys.stdout.write(f"\x1b[{len(names) + 1}A")
    # rows must not wrap, or the redraw above moves up too few lines
    width = max(shutil.get_terminal_size().columns - 3, 10)
    for i, name in enumerate(names):
        mark = ">" if i == index else " "
        sys.stdout.write(f"\x1b[2K{mark} {name[:width]}\r\n")
    sys.stdout.write(f"\x1b[2K{hint}\r\n")
    sys.stdout.flush()


def choose(
    names: list[str],
    index: int = 0,
    hint: str = LIST_HINT,
    actions: tuple[str, ...] = ("open", "get", "jira", "delete"),
) -> tuple[str, int] | None:
    """Let the user move through names, starting at index.

    Returns (action, index) for any action in actions, or None on quit; other
    keys are ignored.
    """
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        raise click.ClickException("choosing from a list needs a terminal")
    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    painted = False
    try:
        tty.setraw(fd)
        sys.stdout.write("\x1b[?25l")
        paint_list(names, index, redraw=False, hint=hint)
        painted = True
        while True:
            index, action = selection_action(index, len(names), read_key(fd))
            if action in actions:
                return action, index
            if action == "quit":
                return None
            if action == "abort":
                raise click.Abort()
            paint_list(names, index, redraw=True, hint=hint)
    finally:
        sys.stdout.write("\x1b[?25h")
        if painted:
            sys.stdout.write(f"\x1b[{len(names) + 1}A\x1b[J")
        termios.tcsetattr(fd, termios.TCSADRAIN, old)
        sys.stdout.flush()


def terminal_surfaces(node: object) -> list[dict]:
    found: list[dict] = []

    def walk(value: object) -> None:
        if isinstance(value, dict):
            if value.get("type") == "terminal":
                found.append(value)
            for child in value.values():
                walk(child)
        elif isinstance(value, list):
            for child in value:
                walk(child)

    walk(node)
    return found


def open_vscode(root: Path) -> None:
    """Open a directory, or a .code-workspace file, in VS Code."""
    result = subprocess.run(["open", "-a", "Visual Studio Code", str(root)], capture_output=True, text=True)
    if result.returncode != 0:
        raise click.ClickException(f"could not open VS Code: {(result.stderr or result.stdout).strip()}")


def open_obsidian(vault: Path) -> None:
    """Open a vault, by its folder, in Obsidian."""
    url = f"obsidian://open?path={urllib.parse.quote(str(vault), safe='')}"
    result = subprocess.run(["open", url], capture_output=True, text=True)
    if result.returncode != 0:
        raise click.ClickException(f"could not open Obsidian: {(result.stderr or result.stdout).strip()}")


def cmux_name(root: Path) -> str:
    """What cmux calls root's workspace: its short name, else its issue's name, else its directory's."""
    manifest = read_manifest(root)
    return manifest.get("short_name") or manifest.get("issue_name") or root.name


def open_root(root: Path, model: str | None = None, window: str | None = None) -> None:
    """Open root's workspace in cmux, or switch to it if it is already open."""
    if not root.is_dir():
        raise click.ClickException(f"{root} is not a directory")
    if not model:
        model, _ = config.resolve("claude.model")
    binary = cmux.start()
    name = cmux_name(root)
    profile = read_manifest(root).get("browser_profile")
    if cmux.focus_existing(binary, name):
        apply_browser_profile(binary, name, profile)
        return
    ensure_notes(root)
    details = workspace_details(root)
    if details["type"] == "remote":
        command = remote_command(root.name, details.get("host", ""), details.get("remote_dir", ""), details.get("tmux", True))
        layout = build_remote_layout(root, command, workspace_links(root))
        cmux.new_workspace(binary, name, str(root), layout=layout, group=details.get("group"), profile=profile)
        return
    if details["type"] == "web":
        layout = build_web_layout(details.get("left_pane", []), details.get("right_pane", []))
        cmux.new_workspace(binary, name, str(notes_dir()), layout=layout, group=details.get("group"), profile=profile)
        return
    layout = build_layout(root, [Path(d) for d in details["extra_dirs"]], model or "", workspace_links(root))
    cmux.new_workspace(binary, name, str(root), layout=layout, group=details.get("group"), profile=profile)


def apply_browser_profile(binary: str, name: str, profile: str | None) -> None:
    """Set the saved profile on the open workspace called name, warning if cmux can't."""
    if not profile:
        return
    try:
        workspace = cmux.find_workspace(binary, name)
        if workspace:
            cmux.set_browser_profile(binary, workspace, profile)
    except click.ClickException as e:
        click.echo(f"{name}: {e.format_message()}; continuing", err=True)


def start_work(root: Path, key: str, model: str | None = None, window: str | None = None) -> None:
    """Open root's workspace and start claude in plan mode on key, in a new pane beside the others."""
    refuse_remote(root)
    prompt = shlex.quote(f"lets get started on {key}")
    claude_pane(root, root, ["--permission-mode", "plan", prompt], model, window)


def resume_session(root: Path, cwd: Path, session_id: str, model: str | None = None, window: str | None = None) -> None:
    """Open root's workspace and resume a claude session from cwd, in a new pane beside the others."""
    refuse_remote(root)
    claude_pane(root, cwd, ["--resume", shlex.quote(session_id)], model, window)


def refuse_remote(root: Path) -> None:
    """Fail for a remote workspace, where claude would run on this machine rather than its host."""
    if workspace_type(read_manifest(root)) == "remote":
        raise click.ClickException(f"{root.name} is a remote workspace; open it and run claude in its ssh shell")


def claude_pane(root: Path, cwd: Path, extra: list[str], model: str | None, window: str | None) -> None:
    """Open root's workspace and run claude with extra args from cwd, in a new pane beside the others."""
    if not model:
        model, _ = config.resolve("claude.model")
    open_root(root, model, window)
    binary = cmux.start()
    name = cmux_name(root)
    workspace = cmux.find_workspace(binary, name)
    if workspace is None:
        raise click.ClickException(f"could not find the open cmux workspace {name}")
    cmux.new_pane(binary, workspace, claude_command([], model or "", extra), str(cwd))


def new_session(cwd: Path, model: str | None = None, window: str | None = None) -> None:
    """Open a cmux workspace, named after cwd, running claude in cwd."""
    if not model:
        model, _ = config.resolve("claude.model")
    binary = cmux.start()
    cmux.new_workspace(binary, cwd.name, str(cwd), command=claude_command([], model or ""))


def cloud_issue(text: str, model: str | None = None, window: str | None = None) -> None:
    """Open a cmux workspace running claude's /cloud-issue on text, in ws.dir or home."""
    if not model:
        model, _ = config.resolve("claude.model")
    parent, _ = config.resolve("ws.dir")
    cwd = Path(parent).expanduser() if parent else Path.home()
    binary = cmux.start()
    command = claude_command([], model or "", [shlex.quote(f"/cloud-issue {text}")])
    cmux.new_workspace(binary, "cloud issue", str(cwd), command=command)


LINK_WORKSPACE = "general"


def open_url(url: str, tab: bool = False) -> str:
    """Open url in a new browser pane of the workspace cmux is showing (LINK_WORKSPACE when none is),
    or with tab as a new tab in its leftmost pane, without switching workspaces. Returns the
    workspace's name."""
    parts = urllib.parse.urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise click.ClickException(f"{url} is not an http or https link")
    binary = cmux.start()
    found = cmux.focused_workspace(binary)
    if found is None:
        workspace = cmux.find_workspace(binary, LINK_WORKSPACE)
        if workspace is None:
            raise click.ClickException(f"no cmux workspace named {LINK_WORKSPACE} is open")
        found = (workspace, LINK_WORKSPACE)
    workspace, name = found
    if tab:
        cmux.new_browser_tab(binary, cmux.leftmost_pane(binary, workspace), url)
    else:
        cmux.new_browser_pane(binary, workspace, url)
    cmux.raise_cmux()
    return name


def run_in_general(command: str, cwd: str) -> str:
    """Run command in a new terminal pane of the general workspace, and switch to it. Returns the
    workspace's name."""
    binary = cmux.start()
    workspace = cmux.find_workspace(binary, LINK_WORKSPACE)
    if workspace is None:
        raise click.ClickException(f"no cmux workspace named {LINK_WORKSPACE} is open")
    cmux.new_pane(binary, workspace, command, cwd)
    cmux.show_workspace(binary, workspace)
    return LINK_WORKSPACE


def mail_action(path: Path, prompt: str, name: str, model: str | None = None, window: str | None = None) -> None:
    """Open a cmux workspace running claude on prompt, then the email saved at path, in ws.dir or home."""
    if not model:
        model, _ = config.resolve("claude.model")
    parent, _ = config.resolve("ws.dir")
    cwd = Path(parent).expanduser() if parent else Path.home()
    binary = cmux.start()
    # --add-dir takes several dirs, so -- keeps it from taking the prompt as one
    command = claude_command([path.parent], model or "", ["--", shlex.quote(f"{prompt}\n\nEmail: @{path}")])
    cmux.new_workspace(binary, name, str(cwd), command=command)


MANIFEST = "workspace.yml"


TYPES = ("default", "web", "remote")


def write_manifest(
    root: Path,
    description: str,
    extra_dirs: list[Path],
    issue_name: str | None = None,
    type: str = "default",
    left_pane: list[str] = (),
    right_pane: list[str] = (),
    host: str = "",
    remote_dir: str = "",
    tmux: bool = True,
    browser_profile: str = "",
    terminal: bool | None = None,
    page: bool | None = None,
) -> Path:
    manifest = {
        "name": root.name,
        "description": description,
        "extra_dirs": [str(directory) for directory in extra_dirs],
    }
    if type != "default":
        manifest["type"] = type
    if left_pane:
        manifest["left_pane"] = clean_urls(left_pane)
    if right_pane:
        manifest["right_pane"] = clean_urls(right_pane)
    if host:
        manifest["host"] = clean_host(host)
    if remote_dir.strip():
        manifest["remote_dir"] = remote_dir.strip()
    if not tmux:
        manifest["tmux"] = False
    if browser_profile.strip():
        manifest["browser_profile"] = browser_profile.strip()
    for key, value in (("terminal", terminal), ("page", page)):
        if value is not None:
            manifest[key] = value
    if issue_name:
        manifest["issue_name"] = issue_name
    path = root / MANIFEST
    path.write_text(yaml.safe_dump(manifest, sort_keys=False))
    return path


def read_manifest(root: Path) -> dict:
    path = root / MANIFEST
    manifest = yaml.safe_load(path.read_text()) if path.is_file() else None
    return manifest if isinstance(manifest, dict) else {}


def workspace_type(manifest: dict) -> str:
    """The type saved in manifest: default unless it says another of TYPES."""
    return manifest.get("type") if manifest.get("type") in TYPES else "default"


def workspace_details(root: Path) -> dict:
    """Read the manifest and find the repo checkouts directly under root."""
    manifest = read_manifest(root)
    repos = sorted(
        entry.name for entry in root.iterdir() if entry.is_dir() and (entry / ".git").exists()
    )
    details = {
        "name": manifest.get("name") or root.name,
        "description": manifest.get("description") or "",
        "repos": repos,
        "extra_dirs": manifest.get("extra_dirs") or [],
        "type": workspace_type(manifest),
    }
    if details["type"] == "remote":
        details["host"] = str(manifest.get("host") or "")
        details["remote_dir"] = str(manifest.get("remote_dir") or "")
        details["tmux"] = manifest.get("tmux") is not False
    for pane in ("left_pane", "right_pane"):
        if manifest.get(pane):
            details[pane] = manifest[pane]
    if manifest.get("issue_name"):
        details["issue_name"] = manifest["issue_name"]
    if manifest.get("short_name"):
        details["short_name"] = manifest["short_name"]
    if manifest.get("group"):
        details["group"] = manifest["group"]
    if manifest.get("browser_profile"):
        details["browser_profile"] = manifest["browser_profile"]
    for key in ("terminal", "page"):
        if isinstance(manifest.get(key), bool):
            details[key] = manifest[key]
    if manifest.get("primary_issue"):
        details["primary_issue"] = manifest["primary_issue"]
    if manifest.get("issues"):
        details["issues"] = manifest["issues"]
    if manifest.get("jql"):
        details["jql"] = str(manifest["jql"])
    if manifest.get("urls"):
        details["urls"] = manifest["urls"]
    if manifest.get("url_titles"):
        details["url_titles"] = manifest["url_titles"]
    return details


def linked_issues(manifest: dict) -> list[str]:
    """Every issue key saved in manifest: its primary issue, if one was set, then the secondary ones."""
    issues = manifest.get("issues") if isinstance(manifest.get("issues"), list) else []
    return [k for k in [manifest.get("primary_issue"), *issues] if k]


def primary_key(root: Path) -> str | None:
    """The key of root's primary issue: the one set in the manifest, else the one root is named for."""
    return read_manifest(root).get("primary_issue") or issue_key(root.name)


def set_issues(root: Path, primary: str | None, secondary: list[str]) -> None:
    """Save root's primary issue and its secondary ones, upper-cased and without duplicates.

    An empty primary goes back to the issue root is named for. Changing the primary forgets the
    issue name looked up for the old one, and looks it up again.
    """
    manifest = read_manifest(root) or {"name": root.name, "description": "", "extra_dirs": []}
    primary = (primary or "").strip().upper()
    seen = {primary}
    issues = []
    for key in secondary:
        key = key.strip().upper()
        if key and key not in seen:
            seen.add(key)
            issues.append(key)
    changed = primary != (manifest.get("primary_issue") or "")
    if primary:
        manifest["primary_issue"] = primary
    else:
        manifest.pop("primary_issue", None)
    if issues:
        manifest["issues"] = issues
    else:
        manifest.pop("issues", None)
    if changed:
        manifest.pop("issue_name", None)
    (root / MANIFEST).write_text(yaml.safe_dump(manifest, sort_keys=False))
    if changed:
        refresh_issue_name(root)


def set_jql(root: Path, jql: str) -> None:
    """Save the JQL query whose matches are linked to root, or forget it when empty. A new query is
    run first, so a bad one isn't saved."""
    manifest = read_manifest(root) or {"name": root.name, "description": "", "extra_dirs": []}
    jql = jql.strip()
    if jql == str(manifest.get("jql") or ""):
        return
    if jql:
        try:
            jira.jql_search(jql)
        except jira.JiraError as e:
            raise click.ClickException(f"could not run the JQL: {e}") from e
        manifest["jql"] = jql
    else:
        manifest.pop("jql", None)
    (root / MANIFEST).write_text(yaml.safe_dump(manifest, sort_keys=False))


def jql_links(queries: list[tuple[str, object]]) -> list[tuple[str, list[str]]]:
    """The keys each workspace's JQL matches, as issue_workspaces takes them; queries is (name, jql)
    pairs. A query that fails is reported and left out."""
    found = []
    for name, jql in queries:
        if not jql:
            continue
        try:
            found.append((name, [issue["key"] for issue in jira.jql_search(str(jql))]))
        except jira.JiraError as e:
            click.echo(f"{name}: could not run its JQL: {e}", err=True)
    return found


def clean_urls(urls: list[str]) -> list[str]:
    """urls trimmed and without duplicates; each must be an http or https URL, or none are returned."""
    clean = []
    for url in urls:
        url = url.strip()
        parts = urllib.parse.urlsplit(url)
        if parts.scheme not in ("http", "https") or not parts.netloc:
            raise click.ClickException(f"{url} is not an http or https link")
        if url not in clean:
            clean.append(url)
    return clean


def clean_host(host: str) -> str:
    """host trimmed: an ssh alias or user@address. It can't look like an ssh option."""
    host = host.strip()
    if not host or host.startswith("-") or any(c.isspace() for c in host):
        raise click.ClickException(f"{host!r} is not an ssh host")
    return host


def set_remote(root: Path, host: str | None, remote_dir: str | None, tmux: bool | None) -> None:
    """Save where a remote workspace's shell goes; None leaves a setting as it is."""
    manifest = read_manifest(root)
    if workspace_type(manifest) != "remote":
        raise click.ClickException(f"{root.name} is not a remote workspace")
    if host is not None:
        manifest["host"] = clean_host(host)
    if remote_dir is not None:
        if remote_dir.strip():
            manifest["remote_dir"] = remote_dir.strip()
        else:
            manifest.pop("remote_dir", None)
    if tmux is not None:
        if tmux:
            manifest.pop("tmux", None)
        else:
            manifest["tmux"] = False
    (root / MANIFEST).write_text(yaml.safe_dump(manifest, sort_keys=False))


def set_group(root: Path, group: str) -> None:
    """Save the cmux workspace group this workspace opens in, overriding cmux.group; an empty one clears it.
    It applies the next time the workspace is opened."""
    manifest = read_manifest(root) or {"name": root.name}
    group = group.strip()
    if group:
        manifest["group"] = group
    else:
        manifest.pop("group", None)
    (root / MANIFEST).write_text(yaml.safe_dump(manifest, sort_keys=False))


def opens(root: Path, key: str) -> bool:
    """Whether opening root's workspace includes its terminal or page: what its manifest says, else
    the ws.terminal or ws.page setting."""
    value = read_manifest(root).get(key)
    return value if isinstance(value, bool) else config.enabled(f"ws.{key}")


def set_opens(root: Path, terminal: bool | None, page: bool | None) -> None:
    """Save whether the workspace opens with a terminal and its page; None leaves one as it is."""
    manifest = read_manifest(root) or {"name": root.name}
    for key, value in (("terminal", terminal), ("page", page)):
        if value is not None:
            manifest[key] = value
    (root / MANIFEST).write_text(yaml.safe_dump(manifest, sort_keys=False))


def set_browser_profile(root: Path, profile: str) -> None:
    """Save the cmux browser profile, by name or id, the workspace's browser tabs use; an empty one
    clears it. With cmux running, an unknown one is refused and an open workspace changes at once;
    tabs already open keep theirs."""
    manifest = read_manifest(root) or {"name": root.name}
    profile = profile.strip()
    if profile == (manifest.get("browser_profile") or ""):
        return
    binary = cmux.find_cmux()
    ready = cmux.cmux_ready(binary)
    if ready and profile:
        cmux.find_browser_profile(binary, profile)
    if profile:
        manifest["browser_profile"] = profile
    else:
        manifest.pop("browser_profile", None)
    (root / MANIFEST).write_text(yaml.safe_dump(manifest, sort_keys=False))
    if ready:
        workspace = cmux.find_workspace(binary, cmux_name(root))
        if workspace:
            cmux.set_browser_profile(binary, workspace, profile)


def set_short_name(root: Path, short_name: str) -> None:
    """Save the short name the dock and cmux show for the workspace; an empty one clears it. A cmux
    workspace that's open under the old name is renamed, when cmux is running."""
    before = cmux_name(root)
    manifest = read_manifest(root) or {"name": root.name}
    short_name = short_name.strip()
    if short_name:
        manifest["short_name"] = short_name
    else:
        manifest.pop("short_name", None)
    (root / MANIFEST).write_text(yaml.safe_dump(manifest, sort_keys=False))
    after = cmux_name(root)
    if after == before:
        return
    try:
        binary = cmux.find_cmux()
        if cmux.cmux_ready(binary):
            workspace = cmux.find_workspace(binary, before)
            if workspace:
                cmux.run_json(binary, ["workspace", workspace, "rename", after], f"rename cmux workspace {before}")
    except click.ClickException as e:
        click.echo(f"could not rename cmux workspace {before}: {e.format_message()}", err=True)


def set_urls(root: Path, urls: list[str], titles: dict[str, str] | None = None) -> None:
    """Save the links root's workspace opens as extra browser tabs, without duplicates.

    Each must be an http or https URL, or nothing is saved. titles maps a url to the title shown for
    it, when given; blank ones, and ones for urls no longer saved, are dropped. Without titles the
    saved ones are kept for the urls that remain.
    """
    clean = clean_urls(urls)
    manifest = read_manifest(root) or {"name": root.name, "description": "", "extra_dirs": []}
    if titles is None:
        titles = manifest.get("url_titles") or {}
    kept = {u: titles[u].strip() for u in clean if (titles.get(u) or "").strip()}
    if clean:
        manifest["urls"] = clean
    else:
        manifest.pop("urls", None)
    if kept:
        manifest["url_titles"] = kept
    else:
        manifest.pop("url_titles", None)
    (root / MANIFEST).write_text(yaml.safe_dump(manifest, sort_keys=False))


def set_panes(root: Path, left: list[str] | None, right: list[str] | None) -> None:
    """Save the links a web workspace opens as tabs in its left and right panes; None leaves a pane
    as it is. Each must be an http or https URL, or nothing is saved."""
    cleaned = {
        "left_pane": clean_urls(left) if left is not None else None,
        "right_pane": clean_urls(right) if right is not None else None,
    }
    manifest = read_manifest(root) or {"name": root.name, "description": "", "extra_dirs": []}
    for pane, urls in cleaned.items():
        if urls is None:
            continue
        if urls:
            manifest[pane] = urls
        else:
            manifest.pop(pane, None)
    (root / MANIFEST).write_text(yaml.safe_dump(manifest, sort_keys=False))


def link_issue(root: Path, key: str, primary: bool = False) -> None:
    """Save key in root's manifest as a secondary issue, or as its primary one, so the issue finds
    this workspace though it isn't named after it."""
    manifest = read_manifest(root) or {"name": root.name, "description": "", "extra_dirs": []}
    secondary = manifest.get("issues") if isinstance(manifest.get("issues"), list) else []
    current = manifest.get("primary_issue") or issue_key(root.name)
    if primary:
        # the old primary stays linked, as a secondary
        set_issues(root, key, [k for k in [current, *secondary] if k and k.upper() != key.upper()])
    elif key.upper() != (current or "").upper():
        set_issues(root, manifest.get("primary_issue"), [*secondary, key])


def unlink_issue(root: Path, key: str) -> None:
    """Take key off root's manifest, whether it is the primary issue or a secondary one."""
    manifest = read_manifest(root)
    key = key.upper()
    secondary = [k for k in manifest.get("issues") or [] if k.upper() != key]
    primary = manifest.get("primary_issue")
    set_issues(root, "" if primary and primary.upper() == key else primary, secondary)


def issue_workspaces(workspaces: list[tuple[str, object]]) -> dict[str, str]:
    """Map each upper-cased key a workspace answers to, its directory name and the issues linked to
    it, to that name; workspaces is (name, the manifest's issues) pairs. A name beats a link."""
    found = {}
    for name, issues in workspaces:
        for key in issues if isinstance(issues, list) else []:
            found.setdefault(str(key).upper(), name)
    found.update({name.upper(): name for name, _ in workspaces})
    return found


def issue_key(name: str) -> str | None:
    projects, _ = config.resolve("jira.projects")
    return jira.issue_key(name, projects or {})


def fetch_issue_name(name: str) -> str | None:
    """The Jira summary for a name that starts with a configured project key."""
    key = issue_key(name)
    if not key:
        return None
    try:
        return jira.issue_summary(key)
    except jira.JiraError as e:
        click.echo(f"could not fetch Jira issue {key}: {e}; continuing", err=True)
        return None


def refresh_issue_name(root: Path) -> None:
    """Look up root's Jira issue again and save its summary in the manifest."""
    key = primary_key(root)
    if not key:
        click.echo(f"{root.name} does not start with a key in jira.projects", err=True)
        return
    issue_name = fetch_issue_name(key)
    if not issue_name:
        return
    manifest = read_manifest(root) or {"name": root.name, "description": "", "extra_dirs": []}
    manifest["issue_name"] = issue_name
    (root / MANIFEST).write_text(yaml.safe_dump(manifest, sort_keys=False))
    click.echo(f"{root.name}: {issue_name}")


def sync_task_status(binary: str, entries: list[Path]) -> dict[str, str]:
    """Set the cmux task status of each open workspace named for a Jira issue from the issue's status.

    Returns the status set, by workspace name. Workspaces that aren't open in cmux, or whose
    directory name has no issue key, are skipped.
    """
    open_names = cmux.open_workspaces(binary)
    keys = {}
    for entry in entries:
        name = cmux_name(entry)
        key = issue_key(entry.name)
        if key and name in open_names:
            keys[key] = name
    if not keys:
        return {}
    try:
        issues = jira.search(f"key in ({', '.join(sorted(keys))})")
    except jira.JiraError as e:
        raise click.ClickException(f"could not read the issues from Jira: {e}") from e
    done = {}
    for issue in issues:
        status = jira.task_status(issue)
        name = keys.get(issue["key"].upper())
        if status and name:
            cmux.set_task_status(binary, open_names[name], status)
            done[name] = status
    return done


def workspace_labels(entries: list[Path]) -> list[str]:
    """One line per workspace: its name, then its issue name and description."""
    width = max((len(entry.name) for entry in entries), default=0)
    labels = []
    for entry in entries:
        manifest = read_manifest(entry)
        details = [manifest.get("issue_name"), manifest.get("description")]
        labels.append(f"{entry.name:<{width}}  {' - '.join(d for d in details if d)}".rstrip())
    return labels


def show_workspace(root: Path) -> None:
    click.echo(yaml.safe_dump(workspace_details(root), sort_keys=False), nl=False)


def prompt_create(
    work_dir: str | None, repos: str, extra_dirs: str, description: str
) -> tuple[str, str, str, str]:
    """Ask for each create input, offering any value already given as the default."""
    work_dir = click.prompt("Workspace name", default=work_dir)
    repos = click.prompt("Repos (comma separated)", default=repos, show_default=bool(repos))
    extra_dirs = click.prompt(
        "Extra dirs (comma separated)", default=extra_dirs, show_default=bool(extra_dirs)
    )
    description = click.prompt("Description", default=description, show_default=bool(description))
    return work_dir, repos, extra_dirs, description


def with_terminal(top: dict, root: Path) -> dict:
    """top with a terminal at root underneath, unless that is turned off (see opens)."""
    if not opens(root, "terminal"):
        return top
    return {"direction": "vertical", "children": [top, terminal_pane("shell", root)]}


def build_layout(root: Path, extra_dirs: list[Path], model: str = "", links: list[tuple[str, str]] = ()) -> dict:
    """claude on the left and a tab per link on the right, with a terminal at root underneath
    (see with_terminal).

    links is (name, url) pairs; without any, claude takes the whole top.
    """
    top = terminal_pane("claude", root, command=claude_command(extra_dirs, model), focus=True)
    if links:
        right = {"pane": {"surfaces": [{"type": "browser", "name": name, "url": url} for name, url in links]}}
        top = {"direction": "horizontal", "split": 0.5, "children": [top, right]}
    return with_terminal(top, root)


def remote_command(name: str, host: str, remote_dir: str = "", tmux: bool = True, extra: bool = False) -> str:
    """The ssh command for a remote workspace's shell: a login shell on host, in remote_dir.

    With tmux, it attaches to the session called after the workspace, or starts it, so what runs
    there outlives the connection; a host without tmux gets a plain shell. An extra pane takes the
    first of NAME-2, NAME-3, ... that nothing is attached to, so it doesn't mirror another pane
    and one that was closed is picked up again.
    """
    steps = []
    if remote_dir:
        # quoting would stop the far shell expanding ~
        if remote_dir == "~" or remote_dir.startswith("~/"):
            rest = remote_dir[2:]
            steps.append(f"cd ~/{shlex.quote(rest)}" if rest else "cd ~")
        else:
            steps.append(f"cd {shlex.quote(remote_dir)}")
    if tmux:
        # tmux doesn't allow . or : in a session name
        session = re.sub(r"[^A-Za-z0-9_-]", "-", name)
        attach = f"exec tmux new-session -A -s {shlex.quote(session)}"
        if extra:
            # sh, as the login shell may not have this loop syntax; session is safe unquoted
            loop = (
                "n=2; while tmux list-sessions -F '#{session_name} #{session_attached}' 2>/dev/null"
                f' | grep -q "^{session}-$n [1-9]"; do n=$((n+1)); done; exec tmux new-session -A -s "{session}-$n"'
            )
            attach = f"exec sh -c {shlex.quote(loop)}"
        steps.append(f"command -v tmux >/dev/null && {attach}")
    steps.append('exec "$SHELL" -l')
    # a login shell, so PATH has what an interactive login would, such as Homebrew's tmux
    script = shlex.quote("; ".join(steps))
    remote = f'exec "$SHELL" -lc {script}'
    # a host may lack the terminfo entry for a local TERM such as xterm-ghostty, and tmux then fails
    return f"TERM=xterm-256color ssh -t {shlex.quote(clean_host(host))} {shlex.quote(remote)}"


def remote_pane(root: Path, window: str | None = None) -> None:
    """Open remote workspace root and add another ssh shell, to the right of its first one."""
    details = workspace_details(root)
    if details["type"] != "remote":
        raise click.ClickException(f"{root.name} is not a remote workspace")
    command = remote_command(
        root.name, details.get("host", ""), details.get("remote_dir", ""), details.get("tmux", True), extra=True
    )
    open_root(root, window=window)
    binary = cmux.start()
    name = cmux_name(root)
    workspace = cmux.find_workspace(binary, name)
    if workspace is None:
        raise click.ClickException(f"could not find the open cmux workspace {name}")
    cmux.new_pane(binary, workspace, command, str(root), pane=cmux.leftmost_pane(binary, workspace))


def build_remote_layout(root: Path, command: str, links: list[tuple[str, str]] = ()) -> dict:
    """The ssh shell on the left and a tab per link on the right, with a local terminal underneath
    (see with_terminal)."""
    top = terminal_pane("ssh", root, command=command, focus=True)
    if links:
        right = {"pane": {"surfaces": [{"type": "browser", "name": name, "url": url} for name, url in links]}}
        top = {"direction": "horizontal", "split": 0.5, "children": [top, right]}
    return with_terminal(top, root)


def build_web_layout(left: list[str], right: list[str]) -> dict:
    """A browser pane with a tab per url of left, beside one for right; with urls for only one of
    them, a single pane. No terminals. With none at all, one blank tab."""

    def tab(url: str) -> dict:
        return {"type": "browser", "name": urllib.parse.urlsplit(url).netloc or url, "url": url}

    panes = [{"pane": {"surfaces": [tab(url) for url in urls]}} for urls in (left, right) if urls]
    if not panes:
        return {"pane": {"surfaces": [{"type": "browser", "name": "blank", "url": "about:blank"}]}}
    if len(panes) == 1:
        return panes[0]
    return {"direction": "horizontal", "split": 0.5, "children": panes}


def notes_dir() -> Path:
    value, _ = config.resolve("notes.dir")
    return Path(value or "~/notes").expanduser()


NOTES = "notes.md"


def ensure_notes(root: Path) -> Path:
    """Make an empty notes.md at the root of the workspace if it has none; return its path."""
    notes = root / NOTES
    if not notes.exists():
        notes.touch()
    return notes


def workspace_links(root: Path) -> list[tuple[str, str]]:
    """The right pane's tabs, as (name, url) pairs: root's page in the BE UI (unless turned off, see opens),
    its notes, then its saved links."""
    links = []
    if opens(root, "page"):
        base, _ = config.resolve("be.url")
        links.append(("workspace", f"{(base or '').rstrip('/')}/workspaces/{urllib.parse.quote(root.name, safe='')}"))
    if (root / NOTES).is_file():
        links.append(("notes", (root / NOTES).resolve().as_uri()))
    manifest = read_manifest(root)
    titles = manifest.get("url_titles") or {}
    for url in manifest.get("urls") or []:
        links.append((titles.get(url) or urllib.parse.urlsplit(url).netloc or url, url))
    return links


@ws.command()
@click.argument("work_dir", required=False)
@click.argument("repos", required=False, default="")
@click.option(
    "--extra-dirs",
    default="",
    help="Comma separated directories to add as panes and to Claude's context.",
)
@click.option(
    "-d", "--description", default="", help=f"Description saved in {MANIFEST}."
)
@config.option(
    "ws.dir",
    "--dir",
    "parent",
    help="Parent directory for a relative WORK_DIR (default: current directory).",
)
@click.option("--type", "type_", type=click.Choice(TYPES), default="default", help="web opens browser panes on the notes directory, with no terminals; remote opens an ssh shell on --host.")
@click.option("--left-url", "left_urls", multiple=True, help="A web workspace's left pane tab; repeatable.")
@click.option("--right-url", "right_urls", multiple=True, help="A web workspace's right pane tab; repeatable.")
@click.option("--host", default="", help="A remote workspace's ssh host: an alias or user@address.")
@click.option("--remote-dir", default="", help="Where a remote workspace's shell starts on the host.")
@click.option("--no-tmux", is_flag=True, help="Don't run a remote workspace's shell in tmux.")
@click.option("--browser-profile", default="", help="The cmux browser profile, by name, its browser tabs use.")
@config.option("claude.model", "--model", help="Claude model, passed as claude --model.")
@config.option("work_org", "--org", help="GitHub org for the repos.")
@config.option(
    "cmux.window", "--window", help="Unused: cmux 2.0 has no windows."
)
@config.interactive_option(
    "Prompt for the name, repos, extra dirs and description; by default only without WORK_DIR."
)
def create(
    work_dir: str | None,
    repos: str,
    extra_dirs: str,
    description: str,
    type_: str,
    left_urls: tuple[str, ...],
    right_urls: tuple[str, ...],
    host: str,
    remote_dir: str,
    no_tmux: bool,
    browser_profile: str,
    parent: str | None,
    model: str,
    org: str | None,
    window: str | None,
    interactive: bool | None,
) -> None:
    """Clone REPOS (comma separated) into WORK_DIR and open a cmux workspace."""
    # the setting only fills in a missing WORK_DIR, so scripted creates don't prompt
    if interactive is None and work_dir:
        interactive = False
    interactive = config.interactive(interactive)
    if interactive:
        work_dir, repos, extra_dirs, description = prompt_create(
            work_dir, repos, extra_dirs, description
        )
    elif not work_dir:
        raise click.UsageError("missing WORK_DIR; pass it or use -i")
    create_workspace(
        work_dir, repos, extra_dirs, description, parent, model, org, window,
        type=type_, left_pane=list(left_urls), right_pane=list(right_urls),
        host=host, remote_dir=remote_dir, tmux=not no_tmux, browser_profile=browser_profile,
    )


def create_workspace(
    work_dir: str,
    repos: str,
    extra_dirs: str,
    description: str,
    parent: str | None,
    model: str,
    org: str | None,
    window: str | None,
    issue_name: str | None = None,
    type: str = "default",
    left_pane: list[str] = (),
    right_pane: list[str] = (),
    host: str = "",
    remote_dir: str = "",
    tmux: bool = True,
    browser_profile: str = "",
    terminal: bool | None = None,
    page: bool | None = None,
) -> None:
    """Clone repos into work_dir and open it in cmux.

    Without issue_name, it is looked up in Jira when work_dir starts with an issue key. A web
    workspace clones nothing and opens the notes directory with browser panes, no terminals. A
    remote one clones nothing either, and opens an ssh shell on host.
    """
    if type not in TYPES:
        raise click.UsageError(f"type must be one of {', '.join(TYPES)}")
    if type == "remote":
        # check the host before anything is written
        host = clean_host(host)
        root = workspace_root(work_dir, parent)
        root.mkdir(parents=True, exist_ok=True)
        ensure_notes(root)
        if issue_name is None:
            issue_name = fetch_issue_name(root.name)
        write_manifest(root, description, [], issue_name, type, host=host, remote_dir=remote_dir, tmux=tmux, browser_profile=browser_profile, terminal=terminal, page=page)
        layout = build_remote_layout(root, remote_command(root.name, host, remote_dir.strip(), tmux), workspace_links(root))
        cmux.new_workspace(cmux.start(), issue_name or root.name, str(root), layout=layout, profile=browser_profile)
        return
    if host or remote_dir:
        raise click.UsageError("a host and remote dir are only for a remote workspace")
    if type == "web":
        # check the links before anything is written
        clean_urls([*left_pane, *right_pane])
        root = workspace_root(work_dir, parent)
        root.mkdir(parents=True, exist_ok=True)
        ensure_notes(root)
        if issue_name is None:
            issue_name = fetch_issue_name(root.name)
        write_manifest(root, description, [], issue_name, type, left_pane, right_pane, browser_profile=browser_profile)
        cmux.new_workspace(
            cmux.start(), issue_name or root.name, str(notes_dir()),
            layout=build_web_layout(clean_urls(left_pane), clean_urls(right_pane)),
            profile=browser_profile,
        )
        return
    repo_names = parse_csv(repos)
    dirs = extra_dir_paths(extra_dirs)

    root = workspace_root(work_dir, parent)
    root.mkdir(parents=True, exist_ok=True)
    ensure_notes(root)
    if issue_name is None:
        issue_name = fetch_issue_name(root.name)
    write_manifest(root, description, dirs, issue_name, browser_profile=browser_profile, terminal=terminal, page=page)
    os.chdir(root)

    for repo in repo_names:
        if clone(repo_slug(repo, org)) != 0:
            click.echo(f"clone of {repo} failed; continuing", err=True)

    binary = cmux.start()
    cmux.new_workspace(binary, issue_name or root.name, str(root), layout=build_layout(root, dirs, model, workspace_links(root)), profile=browser_profile)


def unsaved_work(checkout: Path) -> bool:
    """Whether checkout has uncommitted changes, or commits on a branch that no remote has."""
    status = subprocess.run(
        ["git", "-C", str(checkout), "status", "--porcelain"], capture_output=True, text=True
    )
    unpushed = subprocess.run(
        ["git", "-C", str(checkout), "log", "--branches", "--not", "--remotes", "--oneline", "-1"],
        capture_output=True,
        text=True,
    )
    if status.returncode != 0 or unpushed.returncode != 0:
        return True
    return bool(status.stdout.strip() or unpushed.stdout.strip())


def edit_workspace(
    root: Path, repos: str, extra_dirs: str, description: str, org: str | None
) -> dict[str, list[str]]:
    """Make root's checkouts match repos (comma separated) and save extra_dirs and description.

    Repos not checked out yet are cloned; checkouts no longer listed are deleted, unless they have
    unsaved work. Returns the checkouts cloned and removed, and the problems with any that weren't.
    """
    # owner/repo clones into a directory named after the repo
    wanted = {repo.rsplit("/", 1)[-1]: repo for repo in parse_csv(repos)}
    current = workspace_details(root)["repos"]
    # resolve every slug first, so a missing org changes nothing
    slugs = {name: repo_slug(repo, org) for name, repo in wanted.items() if name not in current}
    dirs = extra_dir_paths(extra_dirs)

    done: dict[str, list[str]] = {"cloned": [], "removed": [], "failed": []}
    for name, slug in slugs.items():
        if clone(slug, root / name) == 0:
            done["cloned"].append(name)
        else:
            done["failed"].append(f"clone of {slug} failed")
    for name in current:
        if name in wanted:
            continue
        checkout = root / name
        if checkout.is_symlink():
            done["failed"].append(f"{name} is a symlink; not deleted")
        elif unsaved_work(checkout):
            done["failed"].append(f"{name} has uncommitted or unpushed work; not deleted")
        else:
            shutil.rmtree(checkout)
            done["removed"].append(name)

    manifest = read_manifest(root) or {"name": root.name}
    manifest["description"] = description
    manifest["extra_dirs"] = [str(directory) for directory in dirs]
    (root / MANIFEST).write_text(yaml.safe_dump(manifest, sort_keys=False))

    return done


@ws.command(name="open")
@click.argument("name")
@config.option(
    "ws.dir",
    "--dir",
    "parent",
    help="Parent directory for a relative NAME (default: current directory).",
)
@config.option("claude.model", "--model", help="Claude model, passed as claude --model.")
@config.option(
    "cmux.window", "--window", help="Unused: cmux 2.0 has no windows."
)
def open_workspace(name: str, parent: str | None, model: str, window: str | None) -> None:
    """Open workspace NAME in cmux, with Claude in the main pane."""
    open_root(workspace_root(name, parent), model, window)


@ws.command(name="pane")
@click.argument("name", required=False)
@config.option("ws.dir", "--dir", "parent", help="Parent directory for a relative NAME (default: current directory).")
def pane_workspace(name: str | None, parent: str | None) -> None:
    """Add another ssh shell to remote workspace NAME (default: the current directory)."""
    remote_pane(workspace_root(name, parent) if name else Path.cwd())


@ws.command(name="link")
@click.argument("name")
@click.argument("key")
@click.option("--primary", is_flag=True, help="Make KEY the primary issue; the old one becomes secondary.")
@config.option("ws.dir", "--dir", "parent", help="Parent directory for a relative NAME (default: current directory).")
def link_workspace(name: str, key: str, primary: bool, parent: str | None) -> None:
    """Link Jira issue KEY to workspace NAME, as a secondary issue unless --primary."""
    root = workspace_root(name, parent)
    if not root.is_dir():
        raise click.ClickException(f"{root} is not a directory")
    if not jira.ISSUE_KEY.fullmatch(key.upper()):
        raise click.UsageError(f"{key!r} is not an issue key")
    link_issue(root, key.upper(), primary)
    click.echo(f"linked {key.upper()} to {root.name}")


@ws.command(name="unlink")
@click.argument("name")
@click.argument("key")
@config.option("ws.dir", "--dir", "parent", help="Parent directory for a relative NAME (default: current directory).")
def unlink_workspace(name: str, key: str, parent: str | None) -> None:
    """Take Jira issue KEY off workspace NAME."""
    root = workspace_root(name, parent)
    if not root.is_dir():
        raise click.ClickException(f"{root} is not a directory")
    unlink_issue(root, key.upper())
    click.echo(f"unlinked {key.upper()} from {root.name}")


@ws.command(name="jql")
@click.argument("name")
@click.argument("query", required=False)
@click.option("--clear", is_flag=True, help="Forget the workspace's query.")
@config.option("ws.dir", "--dir", "parent", help="Parent directory for a relative NAME (default: current directory).")
def jql_workspace(name: str, query: str | None, clear: bool, parent: str | None) -> None:
    """Show workspace NAME's JQL, or set it to QUERY: the issues it matches are linked to NAME."""
    root = workspace_root(name, parent)
    if not root.is_dir():
        raise click.ClickException(f"{root} is not a directory")
    if query is not None and clear:
        raise click.UsageError("give QUERY or --clear, not both")
    if clear:
        set_jql(root, "")
        click.echo(f"cleared the JQL of {root.name}")
    elif query is not None:
        set_jql(root, query)
        click.echo(f"saved the JQL of {root.name}")
    else:
        click.echo(read_manifest(root).get("jql") or f"{root.name} has no JQL")


@ws.command(name="get")
@click.argument("name")
@config.option(
    "ws.dir",
    "--dir",
    "parent",
    help="Parent directory for a relative NAME (default: current directory).",
)
def get_workspace(name: str, parent: str | None) -> None:
    """Show workspace NAME: its name, description, repos and extra dirs."""
    root = workspace_root(name, parent)
    if not root.is_dir():
        raise click.ClickException(f"{root} is not a directory")
    show_workspace(root)


@ws.command(name="list")
@config.option(
    "ws.dir",
    "--dir",
    "parent",
    help="Directory that holds the workspaces.",
)
@config.interactive_option("Select a workspace; enter opens it, g shows it.")
@config.option(
    "cmux.window", "--window", help="Unused: cmux 2.0 has no windows."
)
def list_workspaces(parent: str | None, interactive: bool | None, window: str | None) -> None:
    """List workspaces. Also available as ls."""
    interactive = config.interactive(interactive)
    entries = workspace_entries(parent)
    if not interactive:
        for entry in entries:
            click.echo(entry.name)
        return
    index = 0
    while entries:
        chosen = choose(workspace_labels(entries), index)
        if chosen is None:
            return
        action, index = chosen
        if action == "open":
            open_root(entries[index], window=window)
            return
        if action == "get":
            show_workspace(entries[index])
            continue
        if action == "jira":
            refresh_issue_name(entries[index])
            continue
        name = entries[index].name
        try:
            root = delete_target(name, parent)
        except click.ClickException as e:
            click.echo(e.message, err=True)
            continue
        if click.confirm(f"Permanently delete workspace {name}?"):
            remove_workspace(root)
            entries = workspace_entries(parent)
            index = min(index, max(len(entries) - 1, 0))
    click.echo("no workspaces")


ws.add_command(list_workspaces, name="ls")


@ws.command(name="sync")
@config.option("ws.dir", "--dir", "parent", help="Directory that holds the workspaces.")
def sync_workspaces(parent: str | None) -> None:
    """Show each open workspace's Jira status in cmux's sidebar."""
    binary = cmux.start()
    entries = workspace_entries(parent)
    for entry in entries:
        ensure_notes(entry)
    done = sync_task_status(binary, entries)
    for name, status in done.items():
        click.echo(f"{name}: {status}")
    if not done:
        click.echo("no open workspaces for Jira issues")


def delete_target(name: str, parent: str | None) -> Path:
    """Resolve NAME to a workspace directory that is safe to remove."""
    base = Path(parent).expanduser() if parent else Path(".")
    # check before resolving, which would follow a symlinked NAME to its target
    if (base / Path(name).expanduser()).is_symlink():
        raise click.ClickException(f"{name} is a symlink, not a workspace directory")
    root = workspace_root(name, parent)
    home = Path.home().resolve()
    protected = {Path("/"), home, *home.parents}
    if parent:
        protected.add(Path(parent).expanduser().resolve())
    if root in protected:
        raise click.ClickException(f"refusing to delete {root}")
    if not root.is_dir():
        raise click.ClickException(f"{root} is not a workspace directory")
    return root


@ws.command()
@click.argument("name")
@config.option(
    "ws.dir",
    "--dir",
    "parent",
    help="Parent directory for a relative NAME (default: current directory).",
)
@click.option("--dry-run", is_flag=True, help="Show what would be deleted and stop.")
@click.option("-y", "--yes", is_flag=True, help="Delete without asking for confirmation.")
def delete(name: str, parent: str | None, dry_run: bool, yes: bool) -> None:
    """Delete workspace NAME: its directory. Also available as rm."""
    root = delete_target(name, parent)
    click.echo(f"directory: {root}")
    if dry_run:
        return
    if not yes:
        click.confirm(f"Permanently delete workspace {root.name}?", abort=True)
    remove_workspace(root)


def archive_notes(root: Path) -> Path | None:
    """Move root's notes.md, if it has anything in it, to <obsidian.dir>/archives/<name>.md.

    Never overwrites an earlier archive: a taken name gets -2, -3... Returns where it went.
    """
    notes = root / NOTES
    if not notes.is_file() or not notes.read_text(errors="replace").strip():
        return None
    vault, _ = config.resolve("obsidian.dir")
    if not vault:
        raise click.ClickException(f"{notes} has notes in it but obsidian.dir is not set to archive them in")
    archives = Path(vault).expanduser() / "archives"
    archives.mkdir(parents=True, exist_ok=True)
    target = archives / f"{root.name}.md"
    n = 2
    while target.exists():
        target = archives / f"{root.name}-{n}.md"
        n += 1
    shutil.move(str(notes), target)
    click.echo(f"archived notes to {target}")
    return target


def remove_workspace(root: Path) -> None:
    """Delete root, after archiving its notes.md if it is not empty."""
    archive_notes(root)
    shutil.rmtree(root)
    click.echo(f"deleted {root}")


ws.add_command(delete, name="rm")
