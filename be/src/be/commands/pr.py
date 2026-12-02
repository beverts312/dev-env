"""`be pr`: pull request helpers (replaces scripts/pr_review.py)."""

from __future__ import annotations

import json
import shlex
import shutil
from pathlib import Path

import click

from be import cmux, config
from be.commands.ws import choose
from be.github import (
    authored_prs,
    clone_or_reuse,
    enable_auto_merge,
    mark_ready,
    merge,
    repo_slug,
    review_requests,
    same_login,
    team_review_requests,
)

PR_GROUP = "prs"
# GraphQL reports the Renovate app as "renovate"; its PRs are hidden by default
RENOVATE_USER = "renovate"
# the lists pr ls shows, in the order tab cycles through them in pr ls -i
KINDS = ("review", "team", "mine")
# what pr ls says when a list is empty, keyed by kind
EMPTY = {
    "review": "no review requests",
    "team": "no team review requests",
    "mine": "no open PRs by you",
}
# each list's name in the pr ls -i hint
TITLES = {"review": "review requests", "team": "team review requests", "mine": "your PRs"}
# the command each review agent is started with, keyed by the pr.agent setting
AGENTS = {"claude": "claude", "cursor": "agent"}


def agent_option():
    return config.option(
        "pr.agent",
        "--agent",
        type=click.Choice(tuple(AGENTS), case_sensitive=False),
        help="Agent CLI to run /pr-review in.",
    )


def model_options(fn):
    """--claude-model and --cursor-model, from claude.pr.model and cursor.pr.model."""
    fn = config.option(
        "cursor.pr.model",
        "--cursor-model",
        help="Model for Cursor pr reviews, passed as agent --model.",
    )(fn)
    return config.option(
        "claude.pr.model",
        "--claude-model",
        help="Model for Claude pr reviews, passed as claude --model.",
    )(fn)


def agent_command(agent: str, prompt: str, model: str = "") -> str:
    """The review agent's command: its CLI, --model when set, then the prompt."""
    parts = [AGENTS[agent]]
    if model:
        parts += ["--model", shlex.quote(model)]
    parts.append(shlex.quote(prompt))
    return " ".join(parts)


def review_model(agent: str, claude_model: str | None, cursor_model: str | None) -> str:
    """The model for this agent; the other agent's model is left unused."""
    chosen = {"claude": claude_model, "cursor": cursor_model}.get(agent)
    return chosen or ""


# the skills a PR workspace can run, each with the prefix of the workspace's name
SKILLS = {"pr-review": "pr", "pr-comments-review": "prc"}


@click.group()
def pr() -> None:
    """Pull request helpers."""


def pr_url(slug: str, number: int) -> str:
    return f"https://github.com/{slug}/pull/{number}"


def review_layout(
    dest: Path, prompt: str, url: str, agent: str = "claude", model: str = ""
) -> dict:
    """The agent on the left, the pull request in a browser pane on the right."""
    return {
        "direction": "horizontal",
        "split": 0.5,
        "children": [
            {
                "pane": {
                    "surfaces": [
                        {
                            "type": "terminal",
                            "name": agent,
                            "cwd": str(dest),
                            "command": agent_command(agent, prompt, model),
                            "focus": True,
                        }
                    ]
                }
            },
            {"pane": {"surfaces": [{"type": "browser", "name": "pr", "url": url}]}},
        ],
    }


@pr.command()
@click.argument("repo")
@click.argument("number", type=int)
@config.option(
    "pr.dir",
    "--parent",
    help="Parent folder to clone the repo into (default: current directory).",
)
@config.option("work_org", "--org", help="GitHub org used when REPO has no owner.")
@agent_option()
@model_options
def review(
    repo: str,
    number: int,
    parent: str | None,
    org: str | None,
    agent: str,
    claude_model: str | None,
    cursor_model: str | None,
) -> None:
    """Clone REPO and open cmux with an agent running /pr-review and the PR in a browser pane.

    The workspace goes in the `prs` workspace group, created on first use. If the
    review is already open, cmux switches to it instead.
    """
    open_review(repo_slug(repo, org), number, parent, agent, claude_model, cursor_model)


def open_review(
    slug: str,
    number: int,
    parent: str | None,
    agent: str = "claude",
    claude_model: str | None = None,
    cursor_model: str | None = None,
    skill: str = "pr-review",
) -> None:
    root = Path(parent or ".").expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    short = slug.rsplit("/", 1)[-1]
    dest = root / short
    name = f"{SKILLS[skill]}-{short}-{number}"
    binary = cmux.start()
    # a review that is already open is shown as is, without updating the checkout
    if cmux.focus_existing(binary, name):
        return
    clone_or_reuse(slug, dest)

    prompt = f"/{skill} {slug} {number}"
    agent = agent.lower()
    group = cmux.find_group(binary, PR_GROUP)
    args = [
        "--name",
        name,
        "--cwd",
        str(dest),
        "--focus",
        "true",
        "--layout",
        json.dumps(
            review_layout(
                dest,
                prompt,
                pr_url(slug, number),
                agent,
                review_model(agent, claude_model, cursor_model),
            )
        ),
    ]
    if group:
        args += ["--group", group]
    output = cmux.new_workspace(binary, args)
    if group:
        return
    # no group yet: anchor a new one on this workspace instead of an empty generated one
    ref = cmux.workspace_ref(output)
    if ref is None:
        click.echo(f"warning: could not find the new workspace; not adding it to {PR_GROUP}", err=True)
        return
    cmux.create_group(binary, PR_GROUP, ref)


pr.add_command(review, name="r")


PR_HEADER = ("PR", "REPO", "AUTHOR", "CHECKS", "APPROVALS", "TITLE")


def pr_header(drafts: bool) -> tuple[str, ...]:
    """PR_HEADER, with DRAFT before the title if drafts can be listed."""
    return PR_HEADER[:-1] + ("DRAFT",) * drafts + PR_HEADER[-1:]


def pr_cells(p: dict, drafts: bool) -> tuple[str, ...]:
    """The pr_header(drafts) cells for p, unescaped."""
    draft = ("yes" if p["draft"] else "no",) * drafts
    return (f"#{p['number']}", p["repo"], p["author"], p["checks"], str(p["approvals"]), *draft, p["title"])


def pr_rows(prs: list[dict], header: bool = False, drafts: bool = False) -> list[str]:
    """One aligned line per PR: number, repo, author, checks, approvals, draft (if drafts), title."""
    cells = [pr_cells(p, drafts) for p in prs]
    if header:
        cells.insert(0, pr_header(drafts))
    # the title is last and left ragged
    widths = [max(len(row[i]) for row in cells) for i in range(len(cells[0]) - 1)]
    return [
        "  ".join(cell.ljust(width) for cell, width in zip(row, widths)) + "  " + row[-1]
        for row in cells
    ]


def filter_prs(prs: list[dict], show_all: bool) -> tuple[list[dict], int]:
    """Ready PRs with passing checks, not by Renovate, unless show_all; returns (prs, hidden)."""
    if show_all:
        return prs, 0
    shown = [
        p
        for p in prs
        if p["checks"] == "pass" and not p["draft"] and not same_login(p["author"], RENOVATE_USER)
    ]
    return shown, len(prs) - len(shown)


def fetch_prs(kind: str) -> list[dict]:
    if kind == "mine":
        return authored_prs()
    if kind == "team":
        return team_review_requests()
    return review_requests()


MERGE_ACTION = "merge"
# actions on your own PRs, offered in pr ls -i --mine and be server
MINE_ACTIONS = ("ready", "automerge", MERGE_ACTION)


def run_mine_action(action: str, p: dict) -> str:
    """Mark p ready, enable auto-merge on it, or merge it; returns what happened.

    p is updated in place so callers needn't refetch; removing a merged PR is theirs."""
    name = f"{p['repo']}#{p['number']}"
    if action == "ready":
        if not p["draft"]:
            return f"{name} is not a draft"
        mark_ready(p["repo"], p["number"])
        p["draft"] = False
        return f"marked {name} ready for review"
    # GitHub won't auto-merge or merge a draft
    if p["draft"]:
        return f"{name} is a draft; mark it ready first"
    if action == MERGE_ACTION:
        if not p["approved"]:
            return f"{name} is not approved"
        merge(p["repo"], p["number"], p["merge_flag"])
        return f"merged {name}"
    if p["auto_merge"]:
        return f"auto-merge is already enabled on {name}"
    enable_auto_merge(p["repo"], p["number"], p["merge_flag"])
    p["auto_merge"] = True
    return f"enabled auto-merge on {name}"


def hidden_note(hidden: int) -> str:
    return f"{hidden} hidden (draft, not passing, or by {RENOVATE_USER}); --all shows them"


@pr.command(name="list")
@config.option(
    "pr.dir",
    "--parent",
    help="Parent folder to clone into when reviewing (default: current directory).",
)
@config.interactive_option(
    "Select a PR; enter opens pr review, o opens it on GitHub, tab cycles review requests,"
    " team review requests and mine, a toggles --all; on your PRs, r marks a draft ready,"
    " u enables auto-merge and m merges."
)
@click.option(
    "-a",
    "--all",
    "show_all",
    is_flag=True,
    help="Include drafts, PRs whose checks don't pass, and Renovate's PRs.",
)
@click.option("-m", "--mine", is_flag=True, help="List PRs you opened instead.")
@click.option(
    "-t", "--team", is_flag=True, help="List PRs that request your review only through a team."
)
@agent_option()
@model_options
def list_prs(
    parent: str | None,
    interactive: bool | None,
    show_all: bool,
    mine: bool,
    team: bool,
    agent: str,
    claude_model: str | None,
    cursor_model: str | None,
) -> None:
    """List open PRs that request your review by name. Also available as ls.

    Only ready PRs with passing checks, not by Renovate, are shown unless you
    pass --all; the same applies with --mine and --team.
    """
    if mine and team:
        raise click.UsageError("--mine and --team can't be used together")
    kind = "mine" if mine else "team" if team else "review"
    interactive = config.interactive(interactive)
    if not interactive:
        prs, hidden = filter_prs(fetch_prs(kind), show_all)
        if hidden:
            click.echo(hidden_note(hidden), err=True)
        if not prs:
            click.echo(EMPTY[kind])
            return
        for row in pr_rows(prs, header=True, drafts=show_all):
            click.echo(row)
        return
    # each list is fetched once, so cycling back is instant
    fetched: dict[str, list[dict]] = {}
    index = 0
    while True:
        if kind not in fetched:
            fetched[kind] = fetch_prs(kind)
        prs, hidden = filter_prs(fetched[kind], show_all)
        title = TITLES[kind]
        if hidden:
            title += f" ({hidden} hidden)"
        following = KINDS[(KINDS.index(kind) + 1) % len(KINDS)]
        keys = f"tab {TITLES[following]}, a {'filter' if show_all else 'show all'}"
        if prs:
            rows = pr_rows(prs, drafts=show_all)
            mine_keys = "r ready, u auto-merge, m merge, " if kind == "mine" else ""
            hint = f"{title} · enter review, o open on GitHub, {mine_keys}{keys}, q quit"
            actions = ("open", "browse", "toggle", "all")
            if kind == "mine":
                actions += MINE_ACTIONS
        else:
            rows = [EMPTY[kind]]
            hint = f"{title} · {keys}, q quit"
            actions = ("toggle", "all")
        chosen = choose(rows, min(index, len(rows) - 1), hint=hint, actions=actions)
        if chosen is None:
            return
        action, index = chosen
        if action == "toggle":
            kind = following
            index = 0
            continue
        if action == "all":
            show_all = not show_all
            index = 0
            continue
        if action == "browse":
            click.launch(pr_url(prs[index]["repo"], prs[index]["number"]))
            continue
        if action in MINE_ACTIONS:
            try:
                message = run_mine_action(action, prs[index])
            except click.ClickException as e:
                click.echo(f"error: {e.format_message()}", err=True)
                # the list may be stale
                del fetched[kind]
                continue
            click.echo(message)
            # rows are updated in place, so only a merged PR needs dropping
            if message.startswith("merged"):
                fetched[kind].remove(prs[index])
            continue
        if action == "open":
            open_review(
                prs[index]["repo"], prs[index]["number"], parent, agent, claude_model, cursor_model
            )
            return


pr.add_command(list_prs, name="ls")


def guard_clean_target(parent: str | None) -> Path:
    """Resolve the PR directory, refusing anything that isn't clearly it."""
    if not parent:
        raise click.UsageError(
            "no PR directory configured; set pr.dir, PRS_DIR, or pass --parent"
        )
    root = Path(parent).expanduser().resolve()
    if not root.is_dir():
        raise click.ClickException(f"{root} is not a directory")
    if root in {Path("/"), Path.home().resolve()} or root in Path.home().resolve().parents:
        raise click.ClickException(f"refusing to clean {root}")
    return root


@pr.command()
@config.option("pr.dir", "--parent", help="PR directory to empty.")
@click.option("--dry-run", is_flag=True, help="List what would be deleted and stop.")
@click.option("-y", "--yes", is_flag=True, help="Delete without asking for confirmation.")
def clean(parent: str | None, dry_run: bool, yes: bool) -> None:
    """Delete everything inside the PR directory (the directory itself is kept)."""
    root = guard_clean_target(parent)
    entries = sorted(root.iterdir())
    if not entries:
        click.echo(f"{root} is already empty")
        return

    click.echo(f"{len(entries)} item(s) in {root}:")
    for entry in entries:
        click.echo(f"  {entry.name}{'/' if entry.is_dir() and not entry.is_symlink() else ''}")
    if dry_run:
        return
    if not yes:
        click.confirm(f"Permanently delete everything in {root}?", abort=True)

    for entry in entries:
        # symlinks are removed, never followed
        if entry.is_dir() and not entry.is_symlink():
            shutil.rmtree(entry)
        else:
            entry.unlink()
    click.echo(f"deleted {len(entries)} item(s) from {root}")
