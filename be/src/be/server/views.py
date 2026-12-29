"""The data `be server`'s web app shows, shaped for it: the tables' rows and the config page's settings."""

from __future__ import annotations

import logging

import click

from be import config, github, jira
from be.commands import pr, ws
from be.commands.jira import TOP_LEVEL
from be.github import same_login

log = logging.getLogger(__name__)

# the flag that fixes each setting the server reads, until it restarts, when given
FLAGS = {
    "pr.dir": "--parent",
    "server.log_level": "--log-level",
    "pr.agent": "--agent",
    "claude.pr.model": "--claude-model",
    "cursor.pr.model": "--cursor-model",
}

# the tables the app shows; a PR table's id is its pr.KINDS kind
TABLES = (*pr.KINDS, "jira", "workspaces")

# button label for each action on your own PRs
MINE_BUTTONS = {"ready": "ready", "automerge": "auto-merge", pr.MERGE_ACTION: "merge"}


class SettingError(Exception):
    """A setting couldn't be saved; the message says why."""


def mine_actions(p: dict) -> list[str]:
    """The actions offered on your PR p: only drafts can be marked ready, GitHub won't
    auto-merge a draft, and nothing is offered once auto-merge is on; approved PRs
    can be merged now."""
    if p["draft"]:
        return ["ready"]
    if p["auto_merge"]:
        return []
    return ["automerge", pr.MERGE_ACTION] if p["approved"] else ["automerge"]


def review_agent(agent: str | None) -> str:
    """claude or cursor; anything else falls back to claude, the pr.agent default."""
    name = str(agent or "").lower()
    return name if name in pr.AGENTS else "claude"


def workspace_rows() -> list[dict]:
    """Each workspace in ws.dir, with dir set to the directory `ws open` takes."""
    parent, _ = config.resolve("ws.dir")
    return [
        {**ws.workspace_details(entry), "dir": entry.name}
        for entry in ws.workspace_entries(parent)
    ]


def fetch_table(table: str, part: str = "", old: list[dict] | str | None = None) -> list[dict] | str:
    """The table's rows, or the error message from looking them up. For the Jira tree, part "prs" rereads
    only the issues' PRs and "jira" only the issues, keeping the PRs already found for those it knew,
    both from the old rows; with no old rows, or no part, it reads both."""
    log.debug("fetching %s %s", table, part)
    try:
        if table == "jira" and part == "prs" and isinstance(old, list):
            rows = old
            attach_prs(rows)
        elif table == "jira":
            rows = jira.issue_tree()
            known = {i["key"]: i["prs"] for i in tree_issues(old)} if part == "jira" and isinstance(old, list) else {}
            attach_prs(rows, known)
        elif table == "workspaces":
            rows = workspace_rows()
        else:
            rows = pr.fetch_prs(table)
    except click.ClickException as e:
        message = e.format_message()
    except jira.JiraError as e:
        message = str(e)
    else:
        log.info("fetched %d rows for %s", len(rows), table)
        return rows
    log.warning("fetching %s failed: %s", table, message)
    return message


def attach_prs(issues: list[dict], known: dict[str, list[dict]] | None = None) -> None:
    """Set each issue's "prs" to the open PRs naming its key, or to what known has for it; a GitHub
    failure leaves them empty, so the tree still shows."""
    known = known or {}
    nodes = [issue for issue in tree_issues(issues) if issue["key"] not in known]
    for issue in tree_issues(issues):
        if issue["key"] in known:
            issue["prs"] = known[issue["key"]]
    try:
        org, _ = config.resolve("work_org")
        found = github.issue_prs([issue["key"] for issue in nodes], org or None) if nodes else {}
    except click.ClickException as e:
        log.warning("finding the issues' PRs failed: %s", e.format_message())
        found = {}
    for issue in nodes:
        issue["prs"] = found.get(issue["key"], [])


def pr_row(p: dict, mine: bool) -> dict:
    """p as the app shows it: with its GitHub link and, on your PRs, the actions it offers."""
    row = {key: value for key, value in p.items() if key != "merge_flag"}
    row["url"] = pr.pr_url(p["repo"], p["number"])
    row["renovate"] = same_login(p["author"], pr.RENOVATE_USER)
    if mine:
        row["actions"] = mine_actions(p)
    return row


def issue_workspace(issue: dict, workspaces: dict[str, str]) -> str:
    """The workspace named after or linked to the issue's key, else its parent's key, ignoring case, as
    `jira ls -i` finds it; workspaces is as ws.issue_workspaces maps it. "" when there's none."""
    for key in (issue["key"], issue["parent"]):
        if key and key.upper() in workspaces:
            return workspaces[key.upper()]
    return ""


def issue_project(issue: dict) -> str:
    """The project key an issue key starts with: ACME for ACME-12."""
    return issue["key"].rpartition("-")[0].upper()


def tree_issues(issues: list[dict]) -> list[dict]:
    """Every issue in the tree, parents before their children."""
    return [found for issue in issues for found in (issue, *tree_issues(issue["children"]))]


# the order status categories sort in: To Do, then In Progress, then Done
CATEGORY_ORDER = ("new", "indeterminate", "done")


def tree_statuses(issues: list[dict]) -> list[str]:
    """Every status in the tree, To Do ones first, then In Progress, then any other, each by name."""
    found = {(issue["category"], issue["status"]) for issue in tree_issues(issues) if issue["status"]}
    rank = {category: n for n, category in enumerate(CATEGORY_ORDER)}
    return [status for _, status in sorted(found, key=lambda c: (rank.get(c[0], len(rank)), c[1].lower()))]


def project_notes() -> dict[str, str]:
    """Each project's jira.projects description, by upper-cased key."""
    try:
        described, _ = config.resolve("jira.projects")
    except click.ClickException:
        return {}
    return {key.upper(): str(value) for key, value in described.items()} if isinstance(described, dict) else {}


def issue_node(issue: dict, workspaces: dict[str, str]) -> dict:
    """The issue with its Jira link, project, workspace (or ""), whether a new workspace could be for its
    Feature or Epic parent instead (as `jira ls -i` asks), and its children likewise."""
    return {
        **issue,
        "url": jira.issue_url(issue["key"]),
        "project": issue_project(issue),
        "workspace": issue_workspace(issue, workspaces),
        "parent_offer": issue["type"] not in TOP_LEVEL and issue["parent_type"] in TOP_LEVEL,
        "prs": [pr_row(p, False) for p in issue.get("prs", [])],
        "children": [issue_node(child, workspaces) for child in issue["children"]],
    }


def row_issues(row: dict) -> list[str]:
    """The issue keys a workspace row is linked to: its primary one if set, then the secondary ones."""
    return [k for k in [row.get("primary_issue"), *(row.get("issues") or [])] if k]


def issue_tree(issues: list[dict], workspaces: list[dict]) -> dict:
    """The tree for the app, with the projects and statuses its filters offer; workspaces is as
    workspace_rows gives them."""
    # an issue linked by hand beats one a JQL query matches
    names = ws.issue_workspaces(
        [(row["dir"], row_issues(row)) for row in workspaces]
        + ws.jql_links([(row["dir"], row.get("jql")) for row in workspaces])
    )
    notes = project_notes()
    projects = sorted({issue_project(issue) for issue in tree_issues(issues)})
    return {
        "issues": [issue_node(issue, names) for issue in issues],
        "projects": [{"key": key, "note": notes.get(key, "")} for key in projects],
        "statuses": tree_statuses(issues),
    }


def feature_tree(key: str, workspaces: list[dict]) -> dict:
    """The feature (or any issue) key and everything under it, with their open PRs, as issue_tree shapes it."""
    root = jira.feature_tree(key)
    attach_prs([root])
    return issue_tree([root], workspaces)


def workspace_tree(row: dict, workspaces: list[dict]) -> dict:
    """The tree of the issues a workspace row is linked to, each with everything under it, as
    issue_tree shapes it. PRs are left to workspace_prs.

    The primary issue is first, then the other linked ones, then those its JQL matches; "primary" is
    the primary issue's key, or "".
    """
    root = ws.workspace_root(row["dir"], config.resolve("ws.dir")[0])
    primary = ws.primary_key(root)
    keys = [k for k in dict.fromkeys([primary, *(row.get("issues") or [])]) if k]
    trees = [jira.feature_tree(key) for key in keys]
    if row.get("jql"):
        listed = {tree["key"] for tree in trees}
        trees += [tree for tree in jira.jql_trees(row["jql"]) if tree["key"] not in listed]
    # a linked issue that sits under another linked one shows there, not twice
    inside = {i["key"] for tree in trees for child in tree["children"] for i in tree_issues([child])}
    trees = [tree for tree in trees if tree["key"] not in inside]
    return {**issue_tree(trees, workspaces), "primary": primary or ""}


def workspace_prs(rows: list[dict]) -> None:
    """Set each issue's "prs" in a shaped tree to the open PRs you authored that name it, leaving the
    tree as it was when GitHub can't be read."""
    nodes = tree_issues(rows)
    org, _ = config.resolve("work_org")
    found = github.issue_prs([node["key"] for node in nodes], org or None) if nodes else {}
    mine = {f"{p['repo']}#{p['number']}" for p in pr.authored_prs()} if nodes else set()
    for node in nodes:
        node["prs"] = [pr_row(p, False) for p in found.get(node["key"], []) if f"{p['repo']}#{p['number']}" in mine]


def keep_prs(rows: list[dict], old: list[dict]) -> None:
    """Carry the PRs already found in the old shaped tree over to the same issues in rows."""
    known = {node["key"]: node["prs"] for node in tree_issues(old)}
    for node in tree_issues(rows):
        node["prs"] = known.get(node["key"], [])


def save_setting(key: str, value: str, name: str = "", unset: bool = False) -> str:
    """Set or unset key (a map setting's key with a name adds that entry), and say what happened;
    raises SettingError when it can't."""
    value, name = value.strip(), name.strip()
    try:
        s = config.setting(key)
        if s.kind == "map" and key == s.key:
            if not name or "." in name:
                raise SettingError(f"{key}: give the new entry a name, without dots")
            key = f"{key}.{name}"
        if unset or not value:
            config.unset_value(key)
            log.info("removed %s from the config", key)
            return f"removed {key}"
        if s.choices and value not in s.choices:
            raise SettingError(f"{key} must be one of {', '.join(s.choices)}, not {value!r}")
        overridden = config.set_value(key, value)
    except click.ClickException as e:
        raise SettingError(f"{key}: {e.message}") from e
    log.info("set %s in the config", key)
    return f"saved {key}" + (f"; {s.env} is set and overrides it" if overridden else "")


def override_note(s: config.Setting, effective) -> str:
    """The note on a setting whose env var wins over the file, with the value it gives (masked if secret)."""
    if s.secret:
        shown = "********"
    elif isinstance(effective, dict):
        shown = ", ".join(effective) or "no entries"
    else:
        shown = effective
    return f"{s.env} overrides the file: {shown}"


def flag_note(key: str) -> str:
    if key == "pr.agent":
        return f"{FLAGS[key]} was given, so the reviews page starts on it; its toggle picks the agent for a review"
    return f"{FLAGS[key]} was given, so `be server` uses it until restarted"


def config_settings(fixed: tuple[str, ...]) -> list[dict]:
    """Every setting with its file value (a map's or tables' as entries), source, and any notes on what overrides it."""
    data = config.load_file()
    out = []
    for s in config.SETTINGS.values():
        effective, source = config.resolve(s.key)
        file = config.file_value(s.key, data)
        notes = [override_note(s, effective)] if source.startswith("env:") else []
        if s.key in fixed:
            notes.append(flag_note(s.key))
        row = {
            "key": s.key,
            "env": s.env,
            "help": s.help,
            "default": s.default,
            "kind": s.kind,
            "secret": s.secret,
            "choices": list(s.choices),
            "source": source,
            "notes": notes,
        }
        if s.kind == "map":
            row["entries"] = {str(k): str(v) for k, v in file.items()} if isinstance(file, dict) else {}
        elif s.kind == "tables":
            row["fields"] = list(s.fields)
            tables = file if isinstance(file, dict) else {}
            row["entries"] = {
                str(k): {str(f): str(v) for f, v in t.items()} for k, t in tables.items() if isinstance(t, dict)
            }
        else:
            row["value"] = "" if file is None else str(file)
        out.append(row)
    return out
