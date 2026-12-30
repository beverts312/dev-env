"""`be server`'s JSON API, under /api. A failed action answers 422 with its message; bad input, 400."""

from __future__ import annotations

import logging
import os
import shlex
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

import click
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel

from be import cache, claude_sessions, claude_usage, cmux, config, cursor_usage, gcal, github, gmail, hidden, jira, people, pinned, skill_pages, todo
from be.commands import pr, ws
from be.server import refresh, views
from be.server.views import MINE_BUTTONS, SettingError

log = logging.getLogger(__name__)

LOG_LEVELS = config.SETTINGS["server.log_level"].choices
# run_mine_action says what it did, or why it didn't; these start what it did
DONE = ("marked ", "enabled ", "merged ")


class ActionFailed(Exception):
    """An action that ran but failed; the app shows the message."""


@dataclass
class State:
    """What `be server` was started with, and the tables it has fetched.

    fixed names the settings in views.FLAGS given as flags, which keep their value; the rest are
    reread when used. lock serializes requests, as the actions share loaded and the working directory."""

    parent: str | None = None
    fixed: tuple[str, ...] = ()
    agent: str = "claude"
    claude_model: str | None = None
    cursor_model: str | None = None
    # each PR table is fetched only when refreshed, then kept
    loaded: dict[str, list[dict] | str] = field(default_factory=dict)
    # when each loaded table was fetched, by anyone: another server or window may have refreshed it since
    loaded_at: dict[str, float] = field(default_factory=dict)
    lock: threading.RLock = field(default_factory=threading.RLock)
    # each skill page's latest run
    runs: dict[str, skill_pages.Run] = field(default_factory=dict)
    # who hears when a PR table changes
    broker: refresh.Broker = field(default_factory=refresh.Broker)

    def setting(self, key: str, given):
        """given if its flag was, else the setting as it's set now."""
        return given if key in self.fixed else config.resolve(key)[0]

    def review_agent(self, chosen: str | None) -> str:
        """The reviews page's toggle when it's claude or cursor, else --agent or pr.agent."""
        chosen = (chosen or "").strip().lower()
        return chosen if chosen in pr.AGENTS else views.review_agent(self.setting("pr.agent", self.agent))

    def sync(self, table: str) -> None:
        """Take the table from disk when it was fetched since this server last had it."""
        found = cache.get(f"table:{table}")
        if found and found["fetched_at"] > self.loaded_at.get(table, 0):
            changed = self.loaded.get(table) != found["data"]
            self.loaded[table] = found["data"]
            self.loaded_at[table] = found["fetched_at"]
            if changed:
                self.broker.publish(table)

    def store(self, table: str, rows: list[dict] | str, changed: bool | None = None) -> None:
        """Keep a fetched table, on disk too unless it's an error, so other windows and servers read it.

        Whoever listens (the dock, the sidebar) is told when a PR table's rows differ from what was kept,
        or always when changed says they do, as for an action that edited the rows in place."""
        if changed is None:
            changed = self.loaded.get(table) != rows
        self.loaded[table] = rows
        if isinstance(rows, list) and table != "workspaces":
            self.loaded_at[table] = cache.put(f"table:{table}", rows)["fetched_at"]
        if changed and table in pr.KINDS:
            self.broker.publish(table)

    def persist(self, table: str) -> None:
        """Save a table an action changed in place."""
        if isinstance(self.loaded.get(table), list):
            self.store(table, self.loaded[table], changed=True)

    def mine_prs(self) -> list[dict]:
        self.sync("mine")
        if not isinstance(self.loaded.get("mine"), list):
            self.store("mine", views.fetch_table("mine"))
        return self.loaded["mine"] if isinstance(self.loaded["mine"], list) else []

    def run_action(self, action: str, repo: str, number: int, bulk: bool = False) -> tuple[bool, str]:
        """Run action on your PR; in bulk, a PR the action isn't offered on is skipped."""
        mine = self.mine_prs()
        found = [p for p in mine if p["repo"] == repo and p["number"] == number]
        if not found:
            return False, f"{repo}#{number} is not one of your open PRs"
        if bulk and action not in views.mine_actions(found[0]):
            return False, f"skipped {repo}#{number}: no {MINE_BUTTONS[action]} on it"
        try:
            message = pr.run_mine_action(action, found[0])
        except click.ClickException as e:
            log.warning("%s on %s#%s failed: %s", action, repo, number, e.format_message())
            return False, f"{repo}#{number}: {e.format_message()}"
        if not message.startswith(DONE):
            return False, message
        log.info("%s#%s: %s", repo, number, message)
        # run_mine_action updates the row in place rather than us refetching the table, so a PR
        # marked ready offers auto-merge next, and one set to auto-merge offers nothing; a merged
        # one is dropped
        if message.startswith("merged"):
            mine.remove(found[0])
        self.persist("mine")
        return True, message

    def approve(self, table: str, repo: str, number: int) -> tuple[bool, str]:
        """Approve a PR in the review or team table, which must be loaded."""
        self.sync(table)
        rows = self.loaded.get(table)
        found = [p for p in rows if p["repo"] == repo and p["number"] == number] if isinstance(rows, list) else []
        if not found:
            return False, f"{repo}#{number} is not in your {pr.TITLES[table]}"
        try:
            github.approve(repo, number)
        except click.ClickException as e:
            log.warning("approving %s#%s failed: %s", repo, number, e.format_message())
            return False, f"{repo}#{number}: {e.format_message()}"
        log.info("approved %s#%s", repo, number)
        # it no longer waits on your review, so it's dropped rather than refetching the table
        rows.remove(found[0])
        self.persist(table)
        return True, f"approved {repo}#{number}"


def state(request: Request) -> State:
    return request.app.state.be


router = APIRouter(prefix="/api")


def valid_name(name: str) -> str:
    if not name or "/" in name or name in (".", ".."):
        raise HTTPException(400, "not a workspace name")
    return name


def find_workspace(name: str):
    parent, _ = config.resolve("ws.dir")
    root = {entry.name: entry for entry in ws.workspace_entries(parent)}.get(name)
    if root is None:
        raise click.ClickException(f"{name} is not a workspace")
    return root


@router.get("/meta")
def meta(request: Request) -> dict:
    """The reviews page's starting agent, the agents it offers, where the config is saved, and the
    skill pages."""
    s = state(request)
    try:
        pages = [{"name": p["name"], "icon": p["icon"]} for p in skill_pages.pages().values()]
    except click.ClickException as e:
        log.warning("reading the pages setting failed: %s", e.format_message())
        pages = []
    opens = {}
    for key in ("terminal", "page"):
        try:
            opens[key] = config.enabled(f"ws.{key}")
        except click.ClickException as e:
            log.warning("reading the ws.%s setting failed: %s", key, e.format_message())
            opens[key] = True
    return {
        # what a workspace that doesn't say opens with
        **opens,
        "agent": s.review_agent(None),
        "agents": list(pr.AGENTS),
        "config_path": str(config.config_path()),
        "pages": pages,
    }


@router.get("/events")
async def events(request: Request):
    """A stream of server-sent events: {"table": name} each time a PR table changes, so the app rereads it."""
    return StreamingResponse(
        refresh.stream(state(request).broker, request.is_disconnected),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/tables/{table}")
def table(table: str, request: Request, refresh: bool = False, part: str = "") -> dict:
    """The table's rows, or its error, with fetched_at. Workspaces are always read afresh; the others are kept
    on disk and fetched only on refresh (the Jira tree also the first time), or with part "jira" or "prs" only
    that half of the tree; a PR table's rows are null until it is first refreshed."""
    if table not in views.TABLES:
        raise HTTPException(404, f"no table {table}")
    s = state(request)
    with s.lock:
        if table != "workspaces":
            s.sync(table)
        if table == "workspaces" or refresh or (table == "jira" and table not in s.loaded):
            s.store(table, views.fetch_table(table, part, s.loaded.get(table)))
        found = s.loaded.get(table)
        out: dict = {"table": table, "rows": None, "error": None, "fetched_at": s.loaded_at.get(table)}
        if isinstance(found, str):
            out["error"] = found
        elif found is not None:
            if table == "jira":
                # the tree finds issues' workspaces, so read those too
                spaces = views.fetch_table("workspaces")
                s.loaded["workspaces"] = spaces
                tree = views.issue_tree(found, spaces if isinstance(spaces, list) else [])
                out["rows"] = tree.pop("issues")
                out.update(tree)
            elif table == "workspaces":
                out["rows"] = found
            else:
                out["rows"] = [views.pr_row(p, table == "mine") for p in found]
        if table in pr.EMPTY:
            out["empty"] = pr.EMPTY[table]
        return out


class PrRef(BaseModel):
    repo: str
    number: int
    agent: str | None = None


def open_pr_skill(body: PrRef, request: Request, skill: str) -> dict:
    s = state(request)
    with s.lock:
        try:
            pr.open_review(
                body.repo,
                body.number,
                s.setting("pr.dir", s.parent),
                s.review_agent(body.agent),
                s.setting("claude.pr.model", s.claude_model),
                s.setting("cursor.pr.model", s.cursor_model),
                *([skill] if skill != "pr-review" else []),
            )
        except click.ClickException as e:
            log.warning("running %s on %s#%s failed: %s", skill, body.repo, body.number, e.format_message())
            raise ActionFailed(f"{body.repo}#{body.number}: {e.format_message()}") from e
    log.info("opened %s#%s for %s", body.repo, body.number, skill)
    return {"message": f"opened {body.repo}#{body.number}"}


@router.post("/prs/review")
def review(body: PrRef, request: Request) -> dict:
    return open_pr_skill(body, request, "pr-review")


@router.post("/prs/comments-review")
def comments_review(body: PrRef, request: Request) -> dict:
    """Open the PR in a workspace with the agent running /pr-comments-review on it."""
    return open_pr_skill(body, request, "pr-comments-review")


class Bulk(BaseModel):
    action: str
    prs: list[str]
    table: str = "mine"


# the actions each PR table can run in bulk: your PRs' buttons, and approving review requests
BULK_ACTIONS = {"mine": tuple(MINE_BUTTONS), "review": ("approve",), "team": ("approve",)}


@router.post("/prs/bulk")
def bulk(body: Bulk, request: Request) -> dict:
    """Run the action on each of the "repo#number" PRs in the table, carrying on past failures."""
    picked = [value.rpartition("#") for value in body.prs]
    if body.action not in BULK_ACTIONS.get(body.table, ()) or any(not n.isdigit() or not r for r, _, n in picked):
        raise HTTPException(400, "bad bulk action")
    if not picked:
        raise ActionFailed("no PRs selected")
    s = state(request)
    with s.lock:
        results = []
        for r, _, n in picked:
            if body.table == "mine":
                ok, message = s.run_action(body.action, r, int(n), bulk=True)
            else:
                ok, message = s.approve(body.table, r, int(n))
            results.append({"pr": f"{r}#{n}", "ok": ok, "message": message})
    return {"message": "; ".join(x["message"] for x in results), "results": results}


class Starred(BaseModel):
    prs: list[str]


@router.post("/prs/starred")
def starred(body: Starred) -> dict:
    """The starred "repo#number" PRs as they are now: rows for those not merged, and the names of those
    merged, which the app drops. Stars are the browser's; the server only looks them up."""
    picked = [value.rpartition("#") for value in body.prs]
    if any(not n.isdigit() or "/" not in r for r, _, n in picked):
        raise HTTPException(400, "bad PR name")
    try:
        rows, merged = github.pr_states([(r, int(n)) for r, _, n in picked])
    except click.ClickException as e:
        log.warning("looking up starred PRs failed: %s", e.format_message())
        return {"rows": None, "merged": [], "error": e.format_message()}
    return {"rows": [views.pr_row(p, False) for p in rows], "merged": merged, "error": None}


# the PR tables a PR can be hidden on: the server's, and the starred one
HIDING_TABLES = (*pr.KINDS, "starred")


class HiddenPrs(BaseModel):
    prs: list[str]


@router.get("/prs/hidden/{table}")
def get_hidden(table: str) -> dict:
    """The "repo#number" PRs hidden on a PR table, which are kept in hidden.json."""
    if table not in HIDING_TABLES:
        raise HTTPException(404, f"no table {table}")
    try:
        return {"prs": hidden.load().get(table, [])}
    except click.ClickException as e:
        raise ActionFailed(e.format_message()) from e


@router.put("/prs/hidden/{table}")
def put_hidden(table: str, body: HiddenPrs) -> dict:
    """Replace the PRs hidden on a PR table."""
    if table not in HIDING_TABLES:
        raise HTTPException(404, f"no table {table}")
    try:
        return {"prs": hidden.save(table, body.prs)}
    except OSError as e:
        raise ActionFailed(f"could not save hidden PRs: {e}") from e


@router.post("/prs/{action}")
def mine_action(action: str, body: PrRef, request: Request) -> dict:
    if action not in MINE_BUTTONS:
        raise HTTPException(404, f"no action {action}")
    s = state(request)
    with s.lock:
        ok, message = s.run_action(action, body.repo, body.number)
    if not ok:
        raise ActionFailed(message)
    return {"message": message}


class PinnedWorkspaces(BaseModel):
    dirs: list[str]


@router.get("/workspaces/pinned")
def get_pinned_workspaces() -> dict:
    """The workspaces pinned to the dock page, by directory name, which are kept in pinned.json."""
    try:
        return {"dirs": pinned.load()}
    except click.ClickException as e:
        raise ActionFailed(e.format_message()) from e


@router.put("/workspaces/pinned")
def put_pinned_workspaces(body: PinnedWorkspaces) -> dict:
    """Replace the pinned workspaces."""
    try:
        return {"dirs": pinned.save(body.dirs)}
    except OSError as e:
        raise ActionFailed(f"could not save pinned workspaces: {e}") from e


@router.get("/workspaces/agents")
def workspace_agents() -> dict:
    """What the coding agents in each open cmux workspace are doing, by workspace name.

    It never starts cmux: with cmux closed or unreachable the answer is empty.
    """
    try:
        binary = cmux.find_cmux()
        if not cmux.cmux_ready(binary):
            return {"agents": {}}
        return {"agents": cmux.agent_states(binary)}
    except click.ClickException as e:
        log.warning("reading cmux agents failed: %s", e.format_message())
        return {"agents": {}}


@router.get("/workspaces/git")
def workspace_git() -> dict:
    """The branch, ahead and behind counts and changed files of each checkout in each workspace in
    ws.dir, as {workspace dir: {repo: state}}. Like the agents it is empty with cmux closed."""
    try:
        binary = cmux.find_cmux()
        parent, _ = config.resolve("ws.dir")
        if not parent or not cmux.cmux_ready(binary):
            return {"git": {}}
        checkouts = [
            (entry.name, repo, str(entry / repo))
            for entry in ws.workspace_entries(parent)
            for repo in ws.workspace_details(entry)["repos"]
        ]

        def read(item: tuple[str, str, str]) -> dict | None:
            if not cmux.is_checkout(item[2]):
                return None  # e.g. a worktree whose repository is gone
            try:
                return cmux.git_state(binary, item[2])
            except click.ClickException:
                return None  # a checkout cmux can't read shows nothing

        with ThreadPoolExecutor(max_workers=8) as pool:
            states = list(pool.map(read, checkouts))
    except click.ClickException as e:
        log.warning("reading workspace git state failed: %s", e.format_message())
        return {"git": {}}
    out: dict[str, dict] = {}
    for (name, repo, _), found in zip(checkouts, states):
        if found:
            out.setdefault(name, {})[repo] = found
    return {"git": out}


@router.post("/workspaces/sync")
def sync_workspaces(request: Request) -> dict:
    """Show each open workspace's Jira status in cmux's sidebar, as `ws sync` does."""
    with state(request).lock:
        try:
            parent, _ = config.resolve("ws.dir")
            binary = cmux.find_cmux()
            if not cmux.cmux_ready(binary):
                return {"message": "cmux isn't running", "synced": {}}
            done = ws.sync_task_status(binary, ws.workspace_entries(parent))
        except click.ClickException as e:
            raise ActionFailed(e.format_message()) from e
    return {"message": f"updated {len(done)} workspace(s)", "synced": done}


@router.post("/workspaces/{name}/open")
def open_workspace(name: str, request: Request) -> dict:
    """Open a workspace directory in ws.dir, as `ws open` does."""
    valid_name(name)
    with state(request).lock:
        try:
            root = find_workspace(name)
            window, _ = config.resolve("cmux.window")
            ws.open_root(root, window=window)
        except click.ClickException as e:
            log.warning("opening workspace %s failed: %s", name, e.format_message())
            raise ActionFailed(f"{name}: {e.format_message()}") from e
    log.info("opened workspace %s", name)
    return {"message": f"opened {name}"}


@router.post("/workspaces/{name}/pane")
def open_remote_pane(name: str, request: Request) -> dict:
    """Add another ssh shell to a remote workspace, as `ws pane` does."""
    valid_name(name)
    with state(request).lock:
        try:
            window, _ = config.resolve("cmux.window")
            ws.remote_pane(find_workspace(name), window=window)
        except click.ClickException as e:
            log.warning("opening an ssh pane in %s failed: %s", name, e.format_message())
            raise ActionFailed(f"{name}: {e.format_message()}") from e
    log.info("opened an ssh pane in %s", name)
    return {"message": f"opened an ssh pane in {name}"}


@router.post("/workspaces/{name}/vscode")
def open_vscode(name: str) -> dict:
    """Open a workspace directory in ws.dir in VS Code."""
    valid_name(name)
    try:
        ws.open_vscode(find_workspace(name))
    except click.ClickException as e:
        log.warning("opening workspace %s in VS Code failed: %s", name, e.format_message())
        raise ActionFailed(f"{name}: {e.format_message()}") from e
    log.info("opened workspace %s in VS Code", name)
    return {"message": f"opened {name} in VS Code"}


def notes_dir() -> Path:
    value, _ = config.resolve("notes.dir")
    return Path(value).expanduser()


def open_in_vscode(what: str, path: Path, ok: bool, setting: str) -> dict:
    try:
        if not ok:
            raise click.ClickException(f"{path} not found; set {setting}")
        ws.open_vscode(path)
    except click.ClickException as e:
        log.warning("opening %s in VS Code failed: %s", what, e.format_message())
        raise ActionFailed(f"{what}: {e.format_message()}") from e
    log.info("opened %s in VS Code", what)
    return {"message": f"opened {path} in VS Code"}


@router.post("/notes/vscode")
def open_notes() -> dict:
    """Open notes.dir in VS Code."""
    notes = notes_dir()
    return open_in_vscode("notes", notes, notes.is_dir(), "notes.dir")


@router.post("/obsidian/open")
def open_obsidian() -> dict:
    """Open obsidian.dir in Obsidian."""
    value, _ = config.resolve("obsidian.dir")
    try:
        if not value:
            raise click.ClickException("obsidian.dir is not set")
        vault = Path(value).expanduser()
        if not vault.is_dir():
            raise click.ClickException(f"{vault} not found; set obsidian.dir")
        ws.open_obsidian(vault)
    except click.ClickException as e:
        log.warning("opening obsidian failed: %s", e.format_message())
        raise ActionFailed(f"obsidian: {e.format_message()}") from e
    log.info("opened obsidian")
    return {"message": f"opened {vault} in Obsidian"}


def folder_root(what: str) -> Path:
    """notes.dir or obsidian.dir, the directory whose folders the new session menu lists."""
    setting = f"{what}.dir"
    value, _ = config.resolve(setting)
    if not value:
        raise ActionFailed(f"{what}: {setting} is not set")
    root = Path(value).expanduser()
    if not root.is_dir():
        raise ActionFailed(f"{what}: {root} not found; set {setting}")
    return root


def folders_in(what: str) -> dict:
    root = folder_root(what)
    return {"folders": sorted(e.name for e in root.iterdir() if e.is_dir() and not e.name.startswith("."))}


def session_in(what: str, name: str, request: Request) -> dict:
    valid_name(name)
    path = folder_root(what) / name
    if name.startswith(".") or not path.is_dir():
        raise HTTPException(400, f"{name} is not a {what} folder")
    with state(request).lock:
        try:
            window, _ = config.resolve("cmux.window")
            ws.new_session(path, window=window)
        except click.ClickException as e:
            log.warning("opening claude in %s failed: %s", name, e.format_message())
            raise ActionFailed(f"{name}: {e.format_message()}") from e
        except click.exceptions.Exit as e:
            log.warning("opening claude in %s failed: cmux could not open a workspace", name)
            raise ActionFailed(f"{name}: cmux could not open a workspace") from e
    log.info("opened claude in %s", name)
    return {"message": f"opened claude in {name}"}


@router.get("/notes/folders")
def notes_folders() -> dict:
    """The folders directly in notes.dir, hidden ones left out."""
    return folders_in("notes")


@router.post("/notes/folders/{name}/claude")
def notes_session(name: str, request: Request) -> dict:
    """Open a cmux workspace running a new claude session in a folder of notes.dir."""
    return session_in("notes", name, request)


@router.get("/obsidian/folders")
def obsidian_folders() -> dict:
    """The folders directly in obsidian.dir, hidden ones left out."""
    return folders_in("obsidian")


@router.post("/obsidian/folders/{name}/claude")
def obsidian_session(name: str, request: Request) -> dict:
    """Open a cmux workspace running a new claude session in a folder of obsidian.dir."""
    return session_in("obsidian", name, request)


@router.post("/configs/vscode")
def open_configs() -> dict:
    """Open the configs VS Code workspace: configs.workspace, else notes.dir's workspaces/configs.code-workspace."""
    value, _ = config.resolve("configs.workspace")
    path = Path(value).expanduser() if value else notes_dir() / "workspaces" / "configs.code-workspace"
    return open_in_vscode("configs", path, path.is_file(), "configs.workspace")


class NewWorkspace(BaseModel):
    name: str
    repos: str = ""
    extra_dirs: str = ""
    description: str = ""
    issue_name: str = ""
    type: str = "default"
    # a web workspace's tabs, in its left and right panes
    left_pane: list[str] = []
    right_pane: list[str] = []
    # where a remote workspace's shell goes
    host: str = ""
    remote_dir: str = ""
    tmux: bool = True
    # the cmux browser profile its browser tabs use
    browser_profile: str = ""
    # whether it opens with a terminal and its page; unset follows ws.terminal and ws.page
    terminal: bool | None = None
    page: bool | None = None


@router.post("/workspaces")
def create_workspace(body: NewWorkspace, request: Request) -> dict:
    """Create a workspace in ws.dir and open it, as `ws create` does; issue_name is the summary of the
    issue it's for."""
    name = valid_name(body.name.strip())
    with state(request).lock:
        try:
            parent, _ = config.resolve("ws.dir")
            if any(entry.name == name for entry in ws.workspace_entries(parent)):
                raise click.ClickException(f"{name} already exists")
            model, _ = config.resolve("claude.model")
            org, _ = config.resolve("work_org")
            window, _ = config.resolve("cmux.window")
            # create_workspace changes into the new workspace, which the server shouldn't stay in
            cwd = os.getcwd()
            try:
                ws.create_workspace(
                    name,
                    body.repos.strip(),
                    body.extra_dirs.strip(),
                    body.description.strip(),
                    parent,
                    model,
                    org,
                    window,
                    body.issue_name.strip() or None,
                    body.type,
                    body.left_pane,
                    body.right_pane,
                    body.host.strip(),
                    body.remote_dir.strip(),
                    body.tmux,
                    body.browser_profile.strip(),
                    body.terminal,
                    body.page,
                )
            finally:
                os.chdir(cwd)
        except click.ClickException as e:
            log.warning("creating workspace %s failed: %s", name, e.format_message())
            raise ActionFailed(f"{name}: {e.format_message()}") from e
        except click.exceptions.Exit as e:
            log.warning("creating workspace %s failed: cmux could not open it", name)
            raise ActionFailed(f"{name}: created, but cmux could not open it") from e
    log.info("created workspace %s", name)
    return {"message": f"created {name}"}


class Link(BaseModel):
    key: str


@router.post("/workspaces/{name}/link")
def link_workspace(name: str, body: Link, request: Request) -> dict:
    """Link the issue key to an existing workspace in ws.dir, then open it."""
    valid_name(name)
    key = body.key.strip().upper()
    if not jira.ISSUE_KEY.fullmatch(key):
        raise HTTPException(400, f"{body.key!r} is not an issue key")
    with state(request).lock:
        try:
            root = find_workspace(name)
            ws.link_issue(root, key)
            log.info("linked %s to workspace %s", key, name)
            window, _ = config.resolve("cmux.window")
            ws.open_root(root, window=window)
        except click.ClickException as e:
            log.warning("linking %s to workspace %s failed: %s", key, name, e.format_message())
            raise ActionFailed(f"{name}: {e.format_message()}") from e
        except OSError as e:
            log.warning("linking %s to workspace %s failed: %s", key, name, e)
            raise ActionFailed(f"{name}: could not save the link: {e.strerror or e}") from e
    return {"message": f"linked {key} to {name}; opened {name}"}


@router.post("/workspaces/{name}/start")
def start_work(name: str, body: Link, request: Request) -> dict:
    """Open the workspace in ws.dir and start claude in plan mode on the issue, in a new pane."""
    valid_name(name)
    key = body.key.strip().upper()
    if not jira.ISSUE_KEY.fullmatch(key):
        raise HTTPException(400, f"{body.key!r} is not an issue key")
    with state(request).lock:
        try:
            root = find_workspace(name)
            window, _ = config.resolve("cmux.window")
            ws.start_work(root, key, window=window)
        except click.ClickException as e:
            log.warning("starting %s in workspace %s failed: %s", key, name, e.format_message())
            raise ActionFailed(f"{name}: {e.format_message()}") from e
    log.info("started %s in workspace %s", key, name)
    return {"message": f"started {key} in {name}"}


@router.delete("/workspaces/{name}")
def delete_workspace(name: str, request: Request) -> dict:
    """Delete a workspace in ws.dir, as `ws delete` does: its directory;
    then the claude sessions run in it."""
    valid_name(name)
    with state(request).lock:
        try:
            find_workspace(name)
            parent, _ = config.resolve("ws.dir")
            root = ws.delete_target(name, parent)
            ws.remove_workspace(root)
            sessions = claude_sessions.delete_all(root)
        except click.ClickException as e:
            log.warning("deleting workspace %s failed: %s", name, e.format_message())
            raise ActionFailed(f"{name}: {e.format_message()}") from e
    log.info("deleted workspace %s and %d claude sessions", name, sessions)
    return {"message": f"deleted {name} and {sessions} claude session{'' if sessions == 1 else 's'}"}


class EditedWorkspace(BaseModel):
    repos: str = ""
    extra_dirs: str = ""
    description: str = ""
    # the issues linked to it, saved when given; an empty primary goes back to the one it is named for
    primary_issue: str | None = None
    issues: list[str] | None = None
    # the JQL whose matches are linked too, saved when given; empty clears it
    jql: str | None = None
    # the links it opens as extra browser tabs, saved when given
    urls: list[str] | None = None
    # titles for those links by url, saved with them when given
    url_titles: dict[str, str] | None = None
    # what the dock calls it, saved when given; empty clears it
    short_name: str | None = None
    # the cmux group it opens in instead of cmux.group, saved when given; empty clears it
    group: str | None = None
    # a web workspace's tabs in each pane, saved when given
    left_pane: list[str] | None = None
    right_pane: list[str] | None = None
    # where a remote workspace's shell goes, saved when given; an empty remote_dir clears it
    host: str | None = None
    remote_dir: str | None = None
    tmux: bool | None = None
    # the cmux browser profile its browser tabs use, saved when given; empty clears it
    browser_profile: str | None = None
    # whether it opens with a terminal and its page, saved when given
    terminal: bool | None = None
    page: bool | None = None


@router.put("/workspaces/{name}")
def edit_workspace(name: str, body: EditedWorkspace, request: Request) -> dict:
    """Change a workspace in ws.dir: clone the repos added, delete the checkouts removed (not ones with
    unsaved work), and save its extra dirs and description. A partial edit fails with what it did."""
    valid_name(name)
    with state(request).lock:
        try:
            root = find_workspace(name)
            org, _ = config.resolve("work_org")
            for key in [body.primary_issue or "", *(body.issues or [])]:
                if key.strip() and not jira.ISSUE_KEY.fullmatch(key.strip().upper()):
                    raise HTTPException(400, f"{key!r} is not an issue key")
            if body.host is not None or body.remote_dir is not None or body.tmux is not None:
                ws.set_remote(root, body.host, body.remote_dir, body.tmux)
            if body.jql is not None:
                # like a bad link, a bad query fails before anything is cloned or deleted
                ws.set_jql(root, body.jql)
            if body.urls is not None:
                # a bad link fails before anything is cloned or deleted
                ws.set_urls(root, body.urls, body.url_titles)
            if body.left_pane is not None or body.right_pane is not None:
                ws.set_panes(root, body.left_pane, body.right_pane)
            if body.short_name is not None:
                ws.set_short_name(root, body.short_name)
            if body.group is not None:
                ws.set_group(root, body.group)
            if body.browser_profile is not None:
                ws.set_browser_profile(root, body.browser_profile)
            if body.terminal is not None or body.page is not None:
                ws.set_opens(root, body.terminal, body.page)
            done = ws.edit_workspace(root, body.repos.strip(), body.extra_dirs.strip(), body.description.strip(), org)
            if body.primary_issue is not None or body.issues is not None:
                manifest = ws.read_manifest(root)
                ws.set_issues(
                    root,
                    manifest.get("primary_issue") if body.primary_issue is None else body.primary_issue,
                    manifest.get("issues") or [] if body.issues is None else body.issues,
                )
        except click.ClickException as e:
            log.warning("editing workspace %s failed: %s", name, e.format_message())
            raise ActionFailed(f"{name}: {e.format_message()}") from e
        except OSError as e:
            log.warning("editing workspace %s failed: %s", name, e)
            raise ActionFailed(f"{name}: {e.strerror or e}") from e
    parts = [f"cloned {', '.join(done['cloned'])}"] if done["cloned"] else []
    parts += [f"removed {', '.join(done['removed'])}"] if done["removed"] else []
    message = f"saved {name}" + (f"; {'; '.join(parts)}" if parts else "")
    if done["failed"]:
        log.warning("editing workspace %s: %s", name, "; ".join(done["failed"]))
        raise ActionFailed(f"{message}; but {'; '.join(done['failed'])}")
    log.info("edited workspace %s", name)
    return {"message": message}


@router.get("/workspaces/{name}/jira")
def workspace_jira(name: str, refresh: bool = False, part: Literal["jira", "prs"] | None = None) -> dict:
    """A workspace's linked issues as a tree, each with its issues underneath and the open PRs you
    authored on them, plus the workspace's own details; or why they couldn't be read. Both are kept on
    disk: Jira is read the first time and on refresh, GitHub only on refresh. part "jira" or "prs"
    refreshes just that one. The workspace's details are read afresh."""
    valid_name(name)
    spaces = views.fetch_table("workspaces")
    row = next((r for r in spaces if r["dir"] == name), None) if isinstance(spaces, list) else None
    if row is None:
        raise HTTPException(404, f"no workspace named {name}")
    # the tree depends on which issues the workspace links, so a change to them is a new key
    key = f"workspace-jira:{name}:{','.join(views.row_issues(row))}:{row.get('jql', '')}"
    entry = cache.get(key)
    old = {"prs_fetched_at": None, **entry["data"]} if entry else None
    if old and not refresh:
        return {"fetched_at": entry["fetched_at"], **old, "workspace": row}

    if old and part == "prs":
        data = {"fetched_at": entry["fetched_at"], **old, "pr_error": None}
    else:
        data = {"rows": None, "error": None, "pr_error": None, "prs_fetched_at": None, "fetched_at": time.time()}
        try:
            tree = views.workspace_tree(row, spaces)
        except (jira.JiraError, click.ClickException) as e:
            message = str(e) if isinstance(e, jira.JiraError) else e.format_message()
            log.warning("fetching the issues of workspace %s failed: %s", name, message)
            return {**data, "error": message, "workspace": row}
        data["rows"] = tree.pop("issues")
        data.update(tree)
        if old:
            views.keep_prs(data["rows"], old["rows"])
            data["prs_fetched_at"] = old["prs_fetched_at"]

    if refresh and part != "jira":
        try:
            views.workspace_prs(data["rows"])
            data["prs_fetched_at"] = time.time()
        except click.ClickException as e:
            log.warning("finding the PRs of workspace %s failed: %s", name, e.format_message())
            data["pr_error"] = e.format_message()
    cache.put(key, data)
    return {**data, "workspace": row}


@router.get("/workspaces/{name}/sessions")
def workspace_sessions(name: str) -> dict:
    """The claude sessions run in the workspace or folders under it, the most recent first."""
    valid_name(name)
    try:
        root = find_workspace(name)
        return {"sessions": claude_sessions.list_sessions(root)}
    except click.ClickException as e:
        raise ActionFailed(f"{name}: {e.format_message()}") from e


@router.post("/workspaces/{name}/sessions/{session_id}/resume")
def resume_session(name: str, session_id: str, request: Request) -> dict:
    """Open the workspace and resume the claude session in a new pane, from the folder it ran in."""
    valid_name(name)
    with state(request).lock:
        try:
            root = find_workspace(name)
            session = claude_sessions.get_session(root, session_id)
            window, _ = config.resolve("cmux.window")
            ws.resume_session(root, Path(session["cwd"]), session_id, window=window)
        except click.ClickException as e:
            log.warning("resuming %s in workspace %s failed: %s", session_id, name, e.format_message())
            raise ActionFailed(f"{name}: {e.format_message()}") from e
    log.info("resumed %s in workspace %s", session_id, name)
    return {"message": f"resumed {session['title']}"}


@router.delete("/workspaces/{name}/sessions/{session_id}")
def delete_session(name: str, session_id: str, request: Request) -> dict:
    valid_name(name)
    with state(request).lock:
        try:
            session = claude_sessions.delete_session(find_workspace(name), session_id)
        except click.ClickException as e:
            raise ActionFailed(f"{name}: {e.format_message()}") from e
    log.info("deleted session %s in workspace %s", session_id, name)
    return {"message": f"deleted {session['title']}"}


def mark_assigned(issues: list[dict], key: str, name: str) -> bool:
    """Set key's assignee to name in the nested issues, as assigned to you; whether it was there."""
    for issue in issues:
        if issue["key"] == key:
            issue["assignee"], issue["mine"] = name, True
            return True
        if mark_assigned(issue.get("children") or [], key, name):
            return True
    return False


@router.post("/jira/{key}/assign")
def assign_issue(key: str, request: Request) -> dict:
    """Assign the issue to you when it has no assignee, and show that in the kept Jira tree."""
    key = key.strip().upper()
    if not jira.ISSUE_KEY.fullmatch(key):
        raise HTTPException(400, f"{key!r} is not an issue key")
    s = state(request)
    with s.lock:
        try:
            name = jira.assign_to_me(key)
        except jira.JiraError as e:
            log.warning("assigning %s failed: %s", key, e)
            raise ActionFailed(f"{key}: {e}") from e
        s.sync("jira")
        tree = s.loaded.get("jira")
        if isinstance(tree, list) and mark_assigned(tree, key, name):
            s.persist("jira")
    log.info("assigned %s to %s", key, name)
    return {"message": f"assigned {key} to you"}


class CloudIssue(BaseModel):
    text: str


@router.post("/jira/cloud-issue")
def cloud_issue(body: CloudIssue, request: Request) -> dict:
    """Open a cmux workspace running claude's /cloud-issue on the text."""
    text = body.text.strip()
    if not text:
        raise HTTPException(400, "describe the issue")
    with state(request).lock:
        try:
            window, _ = config.resolve("cmux.window")
            ws.cloud_issue(text, window=window)
        except click.ClickException as e:
            log.warning("opening /cloud-issue failed: %s", e.format_message())
            raise ActionFailed(f"cloud issue: {e.format_message()}") from e
        except click.exceptions.Exit as e:
            log.warning("opening /cloud-issue failed: cmux could not open a workspace")
            raise ActionFailed("cloud issue: cmux could not open a workspace") from e
    log.info("opened /cloud-issue")
    return {"message": "opened claude to file a cloud issue"}


class OpenUrl(BaseModel):
    url: str
    tab: bool = False  # a new tab in the workspace's leftmost pane, not a new pane


@router.post("/open-url")
def open_url(body: OpenUrl, request: Request) -> dict:
    """Open a link in a new browser pane of the general cmux workspace, or as a tab in its leftmost pane."""
    url = body.url.strip()
    if urlsplit(url).scheme not in ("http", "https"):
        raise HTTPException(400, "only http and https links open")
    with state(request).lock:
        try:
            name = ws.open_url(url, body.tab)
        except click.ClickException as e:
            log.warning("opening %s failed: %s", url, e.format_message())
            raise ActionFailed(f"{url}: {e.format_message()}") from e
        except click.exceptions.Exit as e:
            log.warning("opening %s failed: cmux could not open a workspace", url)
            raise ActionFailed(f"{url}: cmux could not open a workspace") from e
    log.info("opened %s in cmux as %s", url, name)
    return {"message": f"opened {name} in cmux"}


def shortcut_list() -> list[dict]:
    """The shortcuts setting as {name, kind, value} rows; kind is url or command."""
    value, _ = config.resolve("shortcuts")
    rows = []
    for name, target in (value or {}).items():
        target = target.strip()
        if target.startswith("$"):
            rows.append({"name": name, "kind": "command", "value": target[1:].strip()})
        else:
            rows.append({"name": name, "kind": "url", "value": target})
    return rows


def shortcut_dir(name: str) -> str:
    """The directory a command shortcut runs in: its shortcut_dirs entry, else home."""
    dirs, _ = config.resolve("shortcut_dirs")
    chosen = (dirs or {}).get(name, "").strip()
    if not chosen:
        return str(Path.home())
    path = Path(chosen).expanduser()
    if not path.is_dir():
        raise click.ClickException(f"{path} is not a directory")
    return str(path)


@router.get("/shortcuts")
def get_shortcuts() -> dict:
    """The shortcuts the dock page shows."""
    try:
        return {"shortcuts": shortcut_list(), "error": None}
    except click.ClickException as e:
        return {"shortcuts": [], "error": e.format_message()}


@router.post("/shortcuts/{name}/run")
def run_shortcut(name: str, request: Request) -> dict:
    """Open a shortcut's link, or run its command, in the general cmux workspace."""
    found = next((r for r in shortcut_list() if r["name"] == name), None)
    if found is None:
        raise HTTPException(404, f"no shortcut named {name}")
    with state(request).lock:
        try:
            if found["kind"] == "url":
                if urlsplit(found["value"]).scheme not in ("http", "https"):
                    raise click.ClickException("only http and https links open")
                where = ws.open_url(found["value"])
            else:
                where = ws.run_in_general(found["value"], shortcut_dir(name))
        except click.ClickException as e:
            log.warning("shortcut %s failed: %s", name, e.format_message())
            raise ActionFailed(f"{name}: {e.format_message()}") from e
        except click.exceptions.Exit as e:
            log.warning("shortcut %s failed: cmux could not open a workspace", name)
            raise ActionFailed(f"{name}: cmux could not open a workspace") from e
    log.info("ran shortcut %s in %s", name, where)
    return {"message": f"{name}: opened in {where}"}


@router.post("/logs/open")
def open_logs(request: Request) -> dict:
    """Tail be's server log in the general cmux workspace."""
    from be.server import log_file

    path = log_file()
    with state(request).lock:
        try:
            where = ws.run_in_general(f"tail -n 200 -F {shlex.quote(str(path))}", str(path.parent))
        except click.ClickException as e:
            log.warning("opening logs failed: %s", e.format_message())
            raise ActionFailed(f"logs: {e.format_message()}") from e
        except click.exceptions.Exit as e:
            log.warning("opening logs failed: cmux could not open a workspace")
            raise ActionFailed("logs: cmux could not open a workspace") from e
    log.info("tailing logs in %s", where)
    return {"message": f"logs: tailing {path} in {where}"}


@router.get("/jira/features/{key}")
def get_feature(key: str, refresh: bool = False) -> dict:
    """A feature's tree, everything under it whether done or not, with their open PRs, or why it couldn't be
    read. Kept on disk until refresh."""
    if not jira.ISSUE_KEY.fullmatch(key):
        raise HTTPException(400, f"{key} is not an issue key")
    key = key.upper()

    def fetch() -> dict:
        out: dict = {"key": key, "rows": None, "error": None}
        spaces = views.fetch_table("workspaces")
        try:
            tree = views.feature_tree(key, spaces if isinstance(spaces, list) else [])
        except jira.JiraError as e:
            log.warning("fetching feature %s failed: %s", key, e)
            out["error"] = str(e)
            return out
        out["rows"] = tree.pop("issues")
        out.update(tree)
        return out

    return cache.cached(f"feature:{key}", fetch, refresh)


def todo_row(t: dict) -> dict:
    """t with its Jira issue's link, or "" when it has none or jira.url isn't set."""
    url = ""
    if t["jira"]:
        try:
            url = jira.issue_url(t["jira"])
        except jira.JiraError:
            pass
    return {**t, "url": url}


@router.get("/todos")
def get_todos(done: bool = False) -> dict:
    """The open todos (and done ones, when done), as `todo ls` orders them, or why they couldn't be read."""
    out: dict = {"rows": None, "error": None, "dir": ""}
    try:
        root = todo.todo_dir()
        out["dir"] = str(root)
        out["rows"] = [todo_row(t) for t in todo.list_todos(root, include_done=done)]
    except click.ClickException as e:
        out["error"] = e.format_message()
    except OSError as e:
        out["error"] = f"could not read the todos: {e.strerror or e}"
    return out


class TodoFields(BaseModel):
    title: str | None = None
    due: str | None = None
    priority: str | None = None
    jira: str | None = None
    tags: list[str] | None = None
    notes: str | None = None


def todo_action(request: Request, what: str, run) -> dict:
    """Run a change to the todos, saying what it did, or failing with why it couldn't."""
    with state(request).lock:
        try:
            changed = run(todo.todo_dir())
        except click.ClickException as e:
            log.warning("%s failed: %s", what, e.format_message())
            raise ActionFailed(e.format_message()) from e
        except OSError as e:
            log.warning("%s failed: %s", what, e)
            raise ActionFailed(f"could not save the todo: {e.strerror or e}") from e
    log.info("%s %s", what, changed["id"])
    return {"message": f"{what} {changed['title']}", "todo": todo_row(changed)}


@router.post("/todos")
def add_todo(body: TodoFields, request: Request) -> dict:
    return todo_action(
        request,
        "added",
        lambda root: todo.add(root, body.title or "", body.due, body.priority, body.tags or (), body.jira, body.notes or ""),
    )


@router.put("/todos/{ref}")
def update_todo(ref: str, body: TodoFields, request: Request) -> dict:
    """Change the fields given; an empty one clears it."""
    return todo_action(request, "saved", lambda root: todo.update(root, ref, **body.model_dump(exclude_unset=True)))


@router.post("/todos/{ref}/done")
def done_todo(ref: str, request: Request) -> dict:
    return todo_action(request, "done", lambda root: todo.set_done(root, ref))


@router.post("/todos/{ref}/reopen")
def reopen_todo(ref: str, request: Request) -> dict:
    return todo_action(request, "reopened", lambda root: todo.set_done(root, ref, False))


@router.delete("/todos/{ref}")
def delete_todo(ref: str, request: Request) -> dict:
    with state(request).lock:
        try:
            removed = todo.remove(todo.todo_dir(), ref)
        except click.ClickException as e:
            raise ActionFailed(e.format_message()) from e
    log.info("deleted todo %s", removed)
    return {"message": f"deleted {removed}"}


@router.get("/people")
def get_people() -> dict:
    """The people in people.dir/details.yml, in file order, and their fields, or why they couldn't be read."""
    out: dict = {"rows": None, "error": None, "dir": "", "fields": []}
    try:
        root = people.people_dir()
        out["dir"] = str(root)
        out["rows"] = people.list_people(root)
        out["fields"] = people.fields(root)
    except click.ClickException as e:
        out["error"] = e.format_message()
    except OSError as e:
        out["error"] = f"could not read the people: {e.strerror or e}"
    return out


@router.get("/people/{key}")
def get_person(key: str) -> dict:
    root = people.people_dir()
    try:
        return {"person": people.get(root, key), "fields": people.fields(root)}
    except click.ClickException as e:
        if e.format_message() == f"no person {key}":
            raise HTTPException(404, e.format_message()) from e
        raise ActionFailed(e.format_message()) from e


class PersonFields(BaseModel):
    fields: dict[str, str | None]


@router.put("/people/{key}")
def update_person(key: str, body: PersonFields, request: Request) -> dict:
    """Set the fields given; an empty one clears it."""
    with state(request).lock:
        try:
            person = people.update(people.people_dir(), key, body.fields)
        except click.ClickException as e:
            log.warning("saving %s failed: %s", key, e.format_message())
            raise ActionFailed(e.format_message()) from e
        except OSError as e:
            log.warning("saving %s failed: %s", key, e)
            raise ActionFailed(f"could not save {key}: {e.strerror or e}") from e
    log.info("saved person %s", key)
    return {"message": f"saved {person.get('name') or key}", "person": person}


@router.get("/config")
def get_config(request: Request) -> dict:
    """Every setting to edit, or why the file couldn't be read."""
    out = {"path": str(config.config_path()), "settings": [], "error": None}
    try:
        out["settings"] = views.config_settings(state(request).fixed)
    except click.ClickException as e:
        # e.g. the file isn't valid TOML: say why instead of the settings
        out["error"] = e.format_message()
    return out


@router.get("/claude-usage")
def get_claude_usage(refresh: bool = False) -> dict:
    """Your Claude plan's limits from `claude /usage`, or why it couldn't be read. Kept on disk until refresh."""

    def fetch() -> dict:
        out = {"limits": [], "plan_note": "", "details": "", "raw": "", "error": None}
        try:
            out.update(claude_usage.parse(claude_usage.fetch()))
        except click.ClickException as e:
            log.warning("reading claude usage failed: %s", e.format_message())
            out["error"] = e.format_message()
        return out

    return cache.cached("claude-usage", fetch, refresh)


@router.get("/cursor-usage")
def get_cursor_usage(refresh: bool = False) -> dict:
    """Your Cursor plan's usage this period from Cursor's API, or why it couldn't be read. Kept on disk until refresh."""

    def fetch() -> dict:
        out = {"plan": "", "limits": [], "on_demand": None, "message": "", "error": None}
        try:
            out.update(cursor_usage.summarize(*cursor_usage.fetch()))
        except click.ClickException as e:
            log.warning("reading cursor usage failed: %s", e.format_message())
            out["error"] = e.format_message()
        return out

    return cache.cached("cursor-usage", fetch, refresh)


@router.get("/calendar")
def get_calendar(day: str, tz: str = "UTC", refresh: bool = False) -> dict:
    """Your events on day (YYYY-MM-DD) in the browser's time zone, or why they couldn't be read. Kept on
    disk until refresh."""
    try:
        parsed = date.fromisoformat(day)
    except ValueError:
        raise HTTPException(400, f"day must be YYYY-MM-DD, not {day!r}") from None

    def fetch() -> dict:
        out = {"day": day, "events": [], "error": None}
        try:
            out["events"] = gcal.events(parsed, tz)
        except gcal.CalendarError as e:
            log.warning("reading the calendar failed: %s", e)
            out["error"] = str(e)
        return out

    return cache.cached(f"calendar:{day}:{tz}", fetch, refresh)


@router.get("/mail")
def get_mail(q: str = "in:inbox", page: str | None = None, refresh: bool = False) -> dict:
    """The threads the Gmail query q finds, or why they couldn't be read. Kept on disk until refresh."""

    def fetch() -> dict:
        out = {"threads": [], "next_page": None, "error": None}
        try:
            out["threads"], out["next_page"] = gmail.list_threads(q, page)
        except gmail.MailError as e:
            log.warning("reading mail failed: %s", e)
            out["error"] = str(e)
        return out

    return cache.cached(f"mail:list:{q}:{page or ''}", fetch, refresh)


@router.get("/repos")
def get_repos() -> dict:
    """The repos in the work org, for the workspace dialogs' autocomplete, or why they couldn't be listed."""
    out = {"repos": [], "error": None}
    org, _ = config.resolve("work_org")
    if not org:
        out["error"] = "WORK_ORG is not set"
        return out
    try:
        out["repos"] = github.org_repos(org)
    except click.ClickException as e:
        log.warning("listing %s's repos failed: %s", org, e.format_message())
        out["error"] = e.format_message()
    return out


@router.get("/mail/actions")
def mail_actions() -> dict:
    return {"actions": gmail.ACTIONS}


def mail_call(what: str, run, changes: bool = False):
    """run(), turning a mail failure into ActionFailed. A call that changes mail drops the kept lists and
    threads, so the app's reread finds the change."""
    try:
        result = run()
        if changes:
            cache.drop("mail:")
        return result
    except gmail.MailError as e:
        log.warning("%s failed: %s", what, e)
        raise ActionFailed(f"{what}: {e}") from e


@router.get("/mail/{thread_id}")
def get_thread(thread_id: str, refresh: bool = False) -> dict:
    return cache.cached(
        f"mail:thread:{thread_id}",
        lambda: {**mail_call("reading the thread", lambda: gmail.get_thread(thread_id)), "error": None},
        refresh,
    )


class Labels(BaseModel):
    add: list[str] = []
    remove: list[str] = []


@router.post("/mail/{thread_id}/modify")
def modify_thread(thread_id: str, body: Labels) -> dict:
    if not body.add and not body.remove:
        raise HTTPException(400, "give labels to add or remove")
    mail_call("changing the thread", lambda: gmail.modify(thread_id, body.add, body.remove), changes=True)
    return {"message": "updated the thread"}


class Threads(BaseModel):
    ids: list[str]


@router.post("/mail/trash")
def trash_threads(body: Threads) -> dict:
    """Move each thread to Trash; says how many failed, if any did."""
    if not body.ids:
        raise HTTPException(400, "pick threads to delete")

    def one(id: str) -> str | None:
        try:
            gmail.trash(id)
        except gmail.MailError as e:
            log.warning("deleting mail thread %s failed: %s", id, e)
            return str(e)
        return None

    with ThreadPoolExecutor(8) as pool:
        errors = [e for e in pool.map(one, body.ids) if e]
    done = len(body.ids) - len(errors)
    cache.drop("mail:")
    if errors:
        raise ActionFailed(f"moved {done} of {len(body.ids)} threads to Trash; {errors[0]}")
    return {"message": f"moved {done} thread{'' if done == 1 else 's'} to Trash"}


@router.post("/mail/{thread_id}/trash")
def trash_thread(thread_id: str) -> dict:
    mail_call("deleting the thread", lambda: gmail.trash(thread_id), changes=True)
    return {"message": "moved the thread to Trash"}


class MailAction(BaseModel):
    action: str | None = None
    prompt: str | None = None


@router.post("/mail/{thread_id}/action")
def mail_action(thread_id: str, body: MailAction, request: Request) -> dict:
    """Open a cmux workspace running claude on the thread, with a built-in action's prompt or your own."""
    if body.action:
        found = next((a for a in gmail.ACTIONS if a["key"] == body.action), None)
        if not found:
            raise HTTPException(400, f"no mail action {body.action!r}")
        prompt, label = found["prompt"], found["label"].lower()
    else:
        prompt, label = (body.prompt or "").strip(), "claude"
        if not prompt:
            raise HTTPException(400, "say what to ask claude")
    thread = mail_call("reading the thread", lambda: gmail.get_thread(thread_id))
    with state(request).lock:
        try:
            window, _ = config.resolve("cmux.window")
            ws.mail_action(gmail.save_thread(thread), prompt, f"mail: {thread['subject'][:40]}", window=window)
        except click.ClickException as e:
            log.warning("opening a mail action failed: %s", e.format_message())
            raise ActionFailed(f"mail: {e.format_message()}") from e
        except click.exceptions.Exit as e:
            log.warning("opening a mail action failed: cmux could not open a workspace")
            raise ActionFailed("mail: cmux could not open a workspace") from e
    log.info("opened %s on mail thread %s", label, thread_id)
    return {"message": f"opened claude: {label}"}


class Value(BaseModel):
    value: str = ""
    # names the new entry when key is a map setting
    name: str = ""


def save_setting(s: State, key: str, value: str, name: str = "", unset: bool = False) -> str:
    """views.save_setting, then apply a saved log level now; raises SettingError when it can't save."""
    with s.lock:
        message = views.save_setting(key, value, name, unset)
        if "server.log_level" not in s.fixed:
            # a saved log level applies now, unless its env var still wins
            level, _ = config.resolve("server.log_level")
            if str(level).lower() in LOG_LEVELS:
                logging.getLogger("be").setLevel(str(level).upper())
    return message


def saved(request: Request, key: str, value: str, name: str, unset: bool) -> dict:
    try:
        return {"message": save_setting(state(request), key, value, name, unset)}
    except SettingError as e:
        raise ActionFailed(str(e)) from e


@router.put("/config/{key}")
def set_config(key: str, body: Value, request: Request) -> dict:
    """Save the value; an empty one removes it."""
    return saved(request, key, body.value, body.name, unset=False)


@router.delete("/config/{key}")
def unset_config(key: str, request: Request) -> dict:
    return saved(request, key, "", "", unset=True)


def skill_page(name: str) -> dict:
    try:
        found = skill_pages.pages().get(name)
    except click.ClickException as e:
        raise ActionFailed(e.format_message()) from e
    if found is None:
        raise HTTPException(404, f"no page {name}")
    return found


@router.get("/pages/{name}")
def get_skill_page(name: str, request: Request) -> dict:
    """The page's settings, the newest file its output matches, how its last refresh went, and the
    claude.ai artifacts it published."""
    page = skill_page(name)
    s = state(request)
    with s.lock:
        run = s.runs.get(name)
    file = skill_pages.latest(page["output"])
    return {
        **{k: page[k] for k in ("name", "skill", "icon", "output", "cwd")},
        "file": str(file) if file else None,
        "updated_at": file.stat().st_mtime if file else None,
        **skill_pages.status(run),
        # read from the log, so they outlast a restart
        "links": skill_pages.read_log(skill_pages.page_dir(name) / "last-run.log")["links"],
    }


@router.get("/pages/{name}/content")
def skill_page_content(name: str):
    file = skill_pages.latest(skill_page(name)["output"])
    if file is None:
        raise HTTPException(404, f"{name} has no output yet")
    return FileResponse(file, headers={"Cache-Control": "no-cache"})


@router.post("/pages/{name}/refresh")
def refresh_skill_page(name: str, request: Request) -> dict:
    """Rerun the page's skill in the background; the page polls until it's done."""
    page = skill_page(name)
    s = state(request)
    with s.lock:
        if skill_pages.status(s.runs.get(name))["running"]:
            log.info("not refreshing page %s: it is already refreshing", name)
            raise ActionFailed(f"{name} is already refreshing")
        model, _ = config.resolve("claude.model")
        try:
            s.runs[name] = skill_pages.start(page, model)
        except click.ClickException as e:
            log.warning("refreshing %s failed: %s", name, e.format_message())
            raise ActionFailed(f"{name}: {e.format_message()}") from e
    return {"message": f"refreshing {name} with /{page['skill']}"}
