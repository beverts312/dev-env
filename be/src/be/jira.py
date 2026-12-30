"""Looking up Jira issues with an Atlassian API token."""

from __future__ import annotations

import base64
import json
import re
import urllib.error
import urllib.parse
import urllib.request

from be import config

ISSUE_KEY = re.compile(r"^([A-Za-z][A-Za-z0-9_]*)-(\d+)")


class JiraError(Exception):
    pass


def issue_key(name: str, projects: dict) -> str | None:
    """Return KEY-123 if name starts with an issue in a configured project."""
    match = ISSUE_KEY.match(name)
    if not match:
        return None
    project = match.group(1).upper()
    if project not in {key.upper() for key in projects}:
        return None
    return f"{project}-{match.group(2)}"


def site_url() -> str:
    url, _ = config.resolve("jira.url")
    if not url:
        raise JiraError("jira.url must be set")
    return url.rstrip("/")


def issue_url(key: str) -> str:
    return f"{site_url()}/browse/{key}"


def get_json(path: str, not_found: str = "", method: str = "GET", body: dict | None = None) -> object:
    """Call path on the Jira REST API (GET unless method says); not_found is appended to a 404 error.
    Returns {} for an empty response, such as a 204."""
    url, _ = config.resolve("jira.url")
    email, _ = config.resolve("jira.email")
    token, _ = config.resolve("jira.token")
    if not url or not email or not token:
        raise JiraError("jira.url, jira.email and jira.token must be set")
    auth = base64.b64encode(f"{email}:{token}".encode()).decode()
    request = urllib.request.Request(
        f"{url.rstrip('/')}{path}",
        headers={"Authorization": f"Basic {auth}", "Accept": "application/json", "Content-Type": "application/json"},
        method=method,
        data=json.dumps(body).encode() if body is not None else None,
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            raw = response.read()
            return json.loads(raw) if raw.strip() else {}
    except urllib.error.HTTPError as e:
        hint = f"; {not_found}" if e.code == 404 and not_found else ""
        raise JiraError(f"HTTP {e.code} from {url}{hint}") from None
    except urllib.error.URLError as e:
        raise JiraError(f"could not reach {url}: {e.reason}") from None
    except (json.JSONDecodeError, TimeoutError) as e:
        raise JiraError(str(e)) from None


def issue_summary(key: str) -> str:
    data = get_json(
        f"/rest/api/3/issue/{urllib.parse.quote(key)}?fields=summary",
        # Jira answers 404, not 401, when it rejects the credentials
        not_found="the issue is missing or the token was rejected",
    )
    summary = data.get("fields", {}).get("summary") if isinstance(data, dict) else None
    if not isinstance(summary, str) or not summary:
        raise JiraError(f"no summary in the response for {key}")
    return summary


def assign_to_me(key: str) -> str:
    """Assign the issue to you if nobody has it, and return your display name; JiraError if it's taken."""
    path = f"/rest/api/3/issue/{urllib.parse.quote(key)}"
    issue = get_json(f"{path}?fields=assignee", not_found="the issue is missing or the token was rejected")
    current = ((issue.get("fields") or {}).get("assignee") or {}) if isinstance(issue, dict) else {}
    if current:
        raise JiraError(f"{key} is already assigned to {current.get('displayName') or 'someone'}")
    me = get_json("/rest/api/3/myself")
    if not isinstance(me, dict) or not me.get("accountId"):
        raise JiraError("could not tell who you are in Jira")
    get_json(f"{path}/assignee", method="PUT", body={"accountId": me["accountId"]})
    return me.get("displayName") or ""


IN_PROGRESS_JQL = 'assignee = currentUser() AND statusCategory = "In Progress" ORDER BY updated DESC'
# everything assigned to you that isn't done, for the page's tree
ASSIGNED_JQL = "assignee = currentUser() AND statusCategory != Done ORDER BY updated DESC"
SEARCH_FIELDS = "summary,issuetype,parent,status,assignee,duedate"
# Jira's status category keys: To Do is "new", In Progress is "indeterminate"
IN_PROGRESS = "indeterminate"


def task_status(issue: dict) -> str | None:
    """The cmux task status an issue from search maps to, or None when it has no known status.

    A status named like "In Review" is review whatever its category; else the category decides.
    """
    if "review" in issue.get("status", "").lower():
        return "review"
    return {"new": "todo", IN_PROGRESS: "working", "done": "done"}.get(issue.get("category", ""))


def issue_row(issue: dict) -> dict:
    """An issue from the REST API, fetched with SEARCH_FIELDS, as search returns it."""
    fields = issue.get("fields") or {}
    parent = fields.get("parent") or {}
    parent_fields = parent.get("fields") or {}
    status = fields.get("status") or {}
    return {
        "key": issue.get("key", ""),
        "type": (fields.get("issuetype") or {}).get("name") or "",
        "summary": fields.get("summary") or "",
        "status": status.get("name") or "",
        "category": (status.get("statusCategory") or {}).get("key") or "",
        "assignee": (fields.get("assignee") or {}).get("displayName") or "",
        "parent": parent.get("key") or "",
        "parent_type": (parent_fields.get("issuetype") or {}).get("name") or "",
        "parent_summary": parent_fields.get("summary") or "",
        "due": fields.get("duedate") or "",
    }


def search(jql: str, limit: int = 0) -> list[dict]:
    """Every issue jql matches, in its order; JiraError when there are more than limit (0 for no limit).

    Each is {"key", "type", "summary", "status", "category", "assignee", "parent",
    "parent_type", "parent_summary", "due"}; category is the status category's key, assignee
    is a display name, due is YYYY-MM-DD or "", and the parent fields are "" when there is no parent.
    """
    issues: list[dict] = []
    token = None
    while True:
        params = {"jql": jql, "fields": SEARCH_FIELDS, "maxResults": "100"}
        if token:
            params["nextPageToken"] = token
        data = get_json(f"/rest/api/3/search/jql?{urllib.parse.urlencode(params)}")
        if not isinstance(data, dict):
            raise JiraError("unexpected response from the Jira search")
        issues.extend(issue_row(issue) for issue in data.get("issues") or [])
        if limit and len(issues) > limit:
            raise JiraError(f"the JQL matches more than {limit} issues; narrow it")
        token = data.get("nextPageToken")
        if not token or data.get("isLast", True):
            return issues


def in_progress_issues() -> list[dict]:
    """Issues assigned to you in an In Progress status, newest first, as search returns them."""
    return search(IN_PROGRESS_JQL)


def issue_tree() -> list[dict]:
    """Issues assigned to you that aren't done, each nested under its parent.

    Under each of yours that's in progress are its children that aren't done, whoever they're
    assigned to. Every ancestor of those is shown too, whoever it's assigned to and whether or
    not it's done. Each issue is as search returns it, plus "mine" (assigned to you) and
    "children"; the top level is in progress first, then newest first, as are children.
    """
    assigned = search(ASSIGNED_JQL)
    for issue in assigned:
        issue["mine"] = True
    keys = {issue["key"] for issue in assigned}
    active = [issue["key"] for issue in assigned if issue["category"] == IN_PROGRESS]
    others: list[dict] = []
    if active:
        # the JQL is only built from keys Jira returned, which never need quoting
        jql = f"parent in ({', '.join(active)}) AND statusCategory != Done ORDER BY updated DESC"
        others = [issue for issue in search(jql) if issue["key"] not in keys]
        for issue in others:
            issue["mine"] = False
    found = assigned + others
    found += ancestors(found)
    roots = nest(sorted(found, key=lambda i: i["category"] != IN_PROGRESS))
    # an ancestor that isn't in progress itself still leads when work under it is
    return sorted(roots, key=lambda r: not any(i["category"] == IN_PROGRESS for i in tree_nodes(r)))


def tree_nodes(node: dict) -> list[dict]:
    """node and every issue under it."""
    return [node, *(found for child in node["children"] for found in tree_nodes(child))]


def ancestors(issues: list[dict]) -> list[dict]:
    """The parents, grandparents and so on of issues that aren't in issues, with "mine" False."""
    keys = {issue["key"] for issue in issues}
    missing = {issue["parent"] for issue in issues if issue["parent"]} - keys
    found: list[dict] = []
    while missing:
        # the JQL is only built from keys Jira returned, which never need quoting
        added = [i for i in search(f"key in ({', '.join(sorted(missing))})") if i["key"] not in keys]
        for issue in added:
            issue["mine"] = False
        keys.update(i["key"] for i in added)
        found += added
        missing = {i["parent"] for i in added if i["parent"]} - keys
    return found


def nest(issues: list[dict]) -> list[dict]:
    """issues, in their order, each with "children": those whose parent it is; the rest are roots."""
    by_key = {issue["key"]: {**issue, "children": []} for issue in issues}
    roots = []
    for node in by_key.values():
        parent = by_key.get(node["parent"])
        (parent["children"] if parent else roots).append(node)
    return roots


# the order a feature's issues sort in: In Progress, then To Do, then Done and any other
FEATURE_ORDER = (IN_PROGRESS, "new")


def feature_tree(key: str) -> dict:
    """The issue key with every issue under it at any depth, done or not, nested as issue_tree nests
    them, with "mine" set on those assigned to you. Children are in progress first, then to do, then
    the rest, each newest first."""
    root = issue_row(
        get_json(
            f"/rest/api/3/issue/{urllib.parse.quote(key)}?fields={SEARCH_FIELDS}",
            not_found="the issue is missing or the token was rejected",
        )
    )
    return under([root])[0]


# the most issues a workspace's JQL may match, since everything under each is read too
JQL_LIMIT = 200


def jql_search(jql: str) -> list[dict]:
    """The issues a workspace's jql matches, at most JQL_LIMIT of them."""
    return search(jql, limit=JQL_LIMIT)


def jql_trees(jql: str) -> list[dict]:
    """The issues jql matches, each with everything under it, as feature_tree shapes them; a match
    under another one shows there. The top level is in jql's order."""
    return under(jql_search(jql))


def under(tops: list[dict]) -> list[dict]:
    """tops and every issue under them, nested, as feature_tree describes."""
    if not tops:
        return []
    me = get_json("/rest/api/3/myself")
    name = me.get("displayName") if isinstance(me, dict) else None
    issues = list(tops)
    seen = {i["key"] for i in tops}
    level = [i["key"] for i in tops]
    while level:
        found: list[dict] = []
        for start in range(0, len(level), 100):
            # the JQL is only built from keys Jira returned, which never need quoting
            jql = f"parent in ({', '.join(level[start:start + 100])}) ORDER BY updated DESC"
            found += [i for i in search(jql) if i["key"] not in seen]
        seen.update(i["key"] for i in found)
        issues += found
        level = [i["key"] for i in found]
    rank = {category: n for n, category in enumerate(FEATURE_ORDER)}
    count = len(tops)
    issues = [*issues[:count], *sorted(issues[count:], key=lambda i: rank.get(i["category"], len(rank)))]
    for issue in issues:
        issue["mine"] = bool(name) and issue["assignee"] == name
    return nest(issues)
