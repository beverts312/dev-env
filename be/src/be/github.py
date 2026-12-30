"""Resolving and cloning GitHub repos."""

from __future__ import annotations

import json
import logging
import re
import subprocess
import time
from pathlib import Path

import click

log = logging.getLogger(__name__)


def repo_slug(name: str, org: str | None) -> str:
    if "/" in name:
        return name
    if not org:
        raise click.UsageError(f"{name!r} has no owner and WORK_ORG is not set")
    return f"{org}/{name}"


# how long a org's repo list is reused, in seconds
REPOS_TTL = 600
_repos: dict[str, tuple[float, list[str]]] = {}


def org_repos(org: str) -> list[str]:
    """The names of org's unarchived repos, cached for REPOS_TTL. Not retried, as a person is waiting on it."""
    cached = _repos.get(org)
    if cached and time.monotonic() - cached[0] < REPOS_TTL:
        return cached[1]
    try:
        result = subprocess.run(
            ["gh", "repo", "list", org, "--limit", "1000", "--no-archived", "--json", "name"],
            capture_output=True,
            text=True,
            timeout=30,
        )
    except FileNotFoundError:
        raise click.ClickException("gh not found; install the GitHub CLI") from None
    except subprocess.TimeoutExpired:
        raise click.ClickException(f"listing {org}'s repos timed out") from None
    if result.returncode != 0:
        raise click.ClickException(result.stderr.strip() or f"gh could not list {org}'s repos")
    try:
        names = sorted(r["name"] for r in json.loads(result.stdout))
    except (ValueError, KeyError, TypeError):
        raise click.ClickException(f"gh gave unexpected output listing {org}'s repos") from None
    _repos[org] = (time.monotonic(), names)
    return names


def clone(slug: str, dest: Path | str | None = None) -> int:
    cmd = ["git", "clone", "--recurse-submodules", f"git@github.com:{slug}.git"]
    if dest:
        cmd.append(str(dest))
    return subprocess.run(cmd).returncode


def remote_matches(dest: Path, slug: str) -> bool:
    """Whether dest's origin is slug. GitHub owner and name ignore case."""
    result = subprocess.run(
        ["git", "-C", str(dest), "remote", "get-url", "origin"],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        return False
    url = result.stdout.strip().lower().removesuffix(".git")
    slug = slug.lower()
    return url.endswith(f":{slug}") or url.endswith(f"/{slug}")


def clone_or_reuse(slug: str, dest: Path) -> None:
    if dest.exists():
        if remote_matches(dest, slug):
            click.echo(f"using existing checkout {dest}")
            return
        raise click.ClickException(f"{dest} exists and is not {slug}")
    code = clone(slug, dest)
    if code != 0:
        raise click.exceptions.Exit(code)


# seconds to wait before each retry of a gh call GitHub rate-limited or failed with a 5xx
RETRY_DELAYS = (2, 4, 8, 16)

# rate limits, and the gateway errors and cut-off responses GitHub gives when a query times out
RETRYABLE = (
    "rate limit",
    "too quickly",
    "http 502",
    "http 503",
    "http 504",
    "unexpected end of json input",
)


def retryable(result: subprocess.CompletedProcess) -> bool:
    output = f"{result.stderr or ''} {result.stdout or ''}".lower()
    return any(marker in output for marker in RETRYABLE)


def run_gh(*args: str) -> subprocess.CompletedProcess:
    """Run gh, waiting and retrying while GitHub reports a rate limit or a gateway error."""
    for delay in (*RETRY_DELAYS, None):
        log.debug("running gh %s", " ".join(args[:2]))
        try:
            result = subprocess.run(["gh", *args], capture_output=True, text=True)
        except FileNotFoundError:
            raise click.ClickException("gh not found; install the GitHub CLI") from None
        if result.returncode == 0 or delay is None or not retryable(result):
            return result
        log.warning("GitHub: %s; retrying in %ss", result.stderr.strip(), delay)
        time.sleep(delay)


# what a PR row is read from, by search and by name
PR_FIELDS = """
fragment PrFields on PullRequest {
  number
  state
  title
  isDraft
  reviewDecision
  autoMergeRequest { enabledAt }
  author { login }
  repository { nameWithOwner squashMergeAllowed mergeCommitAllowed rebaseMergeAllowed }
  commits(last: 1) { nodes { commit { statusCheckRollup { state } } } }
  latestOpinionatedReviews(first: 20) { nodes { state } }
}
"""

# a PR's fields plus those, besides its title, that can name an issue
ISSUE_PR_FIELDS = "... on PullRequest { ...PrFields headRefName body }"

PR_SEARCH = """
query($q: String!, $after: String) {
  search(query: $q, type: ISSUE, first: 25, after: $after) {
    pageInfo { hasNextPage endCursor }
    nodes { ... on PullRequest { ...PrFields } }
  }
}
""" + PR_FIELDS

CHECK_STATES = {
    "SUCCESS": "pass",
    "FAILURE": "fail",
    "ERROR": "fail",
    "PENDING": "pending",
    "EXPECTED": "pending",
}


def review_requests() -> list[dict]:
    """Open PRs that request your review by name."""
    return search_prs("user-review-requested:@me")


def team_review_requests() -> list[dict]:
    """Open PRs that request your review only through a team."""
    return search_prs("review-requested:@me -user-review-requested:@me")


def authored_prs() -> list[dict]:
    """Open PRs you opened."""
    return search_prs("author:@me")


def search_prs(qualifier: str) -> list[dict]:
    """Open PRs matching qualifier: number, repo, title, checks, approvals, draft, author,
    whether it's approved, whether auto-merge is enabled, and the repo's merge flag."""
    prs = [pr_from_node(node) for node in search_nodes(qualifier, PR_SEARCH)]
    return sorted(prs, key=lambda pr: (pr["repo"], pr["number"]))


def search_nodes(qualifier: str, search_query: str) -> list[dict]:
    """The open PRs matching qualifier, as search_query reads them, a page at a time."""
    query = f"is:pr is:open archived:false {qualifier}"
    nodes = []
    after = None
    # small pages, so no one request is heavy enough for GitHub to time out
    while True:
        cursor = ["-f", f"after={after}"] if after else []
        result = run_gh("api", "graphql", "-f", f"query={search_query}", *cursor, "-f", f"q={query}")
        if result.returncode != 0:
            raise click.ClickException(f"gh api graphql failed: {result.stderr.strip()}")
        try:
            search = json.loads(result.stdout)["data"]["search"]
            nodes += search["nodes"]
        except (json.JSONDecodeError, KeyError, TypeError):
            raise click.ClickException("gh returned unreadable search results") from None
        page = search.get("pageInfo") or {}
        if not page.get("hasNextPage"):
            break
        after = page["endCursor"]
    # the search index lags GitHub, so a PR merged or closed moments ago can still turn up as open
    return [node for node in nodes if node and node.get("state", "OPEN") == "OPEN"]


def pr_from_node(node: dict) -> dict:
    """A PR row from its PrFields."""
    commits = node["commits"]["nodes"]
    rollup = commits[0]["commit"]["statusCheckRollup"] if commits else None
    state = rollup["state"] if rollup else None
    # each reviewer's latest approve or request-changes review, so a retracted approval doesn't count
    reviews = (node.get("latestOpinionatedReviews") or {}).get("nodes") or []
    return {
        "number": node["number"],
        "repo": node["repository"]["nameWithOwner"],
        "title": node["title"],
        "checks": CHECK_STATES.get(state, "none"),
        "approvals": sum(1 for r in reviews if r and r["state"] == "APPROVED"),
        "draft": bool(node.get("isDraft")),
        "author": (node.get("author") or {}).get("login", ""),
        "approved": node.get("reviewDecision") == "APPROVED",
        "auto_merge": bool(node.get("autoMergeRequest")),
        "merge_flag": merge_flag(node["repository"]),
    }


def pr_states(names: list[tuple[str, int]]) -> tuple[list[dict], list[str]]:
    """The (repo, number) PRs looked up by name, in one request: the rows of those not merged, and the
    "repo#number" names of those merged. One GitHub can't find is in neither."""
    if not names:
        return [], []
    fields = []
    for i, (slug, number) in enumerate(names):
        owner, _, name = slug.partition("/")
        fields.append(
            f"p{i}: repository(owner: {json.dumps(owner)}, name: {json.dumps(name)}) "
            f"{{ pullRequest(number: {number}) {{ ...PrFields merged }} }}"
        )
    query = "query {\n" + "\n".join(fields) + "\n}\n" + PR_FIELDS
    result = run_gh("api", "graphql", "-f", f"query={query}")
    # a PR GitHub can't find fails its alias alone, with data still holding the rest
    try:
        data = json.loads(result.stdout).get("data") or {}
    except json.JSONDecodeError:
        data = None
    if result.returncode != 0 and not data:
        raise click.ClickException(f"gh api graphql failed: {result.stderr.strip()}")
    if not isinstance(data, dict):
        raise click.ClickException("gh returned unreadable pull requests")
    rows, merged = [], []
    for i, (slug, number) in enumerate(names):
        node = (data.get(f"p{i}") or {}).get("pullRequest")
        if not node:
            continue
        if node.get("merged"):
            merged.append(f"{slug}#{number}")
        else:
            rows.append(pr_from_node(node))
    return rows, merged


# GitHub search allows at most five OR operators, so each search names this many issue keys
KEYS_PER_SEARCH = 6

def issue_prs(keys: list[str], org: str | None = None) -> dict[str, list[dict]]:
    """The open PRs naming each issue key in their title, branch or body, by key, in one request;
    org, when given, limits the search to it. A PR naming several keys is under each."""
    if not keys:
        return {}
    scope = f" org:{org}" if org else ""
    chunks = [keys[i : i + KEYS_PER_SEARCH] for i in range(0, len(keys), KEYS_PER_SEARCH)]
    fields = []
    for i, chunk in enumerate(chunks):
        terms = " OR ".join(f'"{key}"' for key in chunk)
        q = f"is:pr is:open archived:false{scope} {terms} in:title,body"
        fields.append(f"s{i}: search(query: {json.dumps(q)}, type: ISSUE, first: 50) {{ nodes {{ {ISSUE_PR_FIELDS} }} }}")
    query = "query {\n" + "\n".join(fields) + "\n}\n" + PR_FIELDS
    result = run_gh("api", "graphql", "-f", f"query={query}")
    if result.returncode != 0:
        raise click.ClickException(f"gh api graphql failed: {result.stderr.strip()}")
    try:
        data = json.loads(result.stdout)["data"]
        nodes = [node for i in range(len(chunks)) for node in data[f"s{i}"]["nodes"] if node]
    except (json.JSONDecodeError, KeyError, TypeError):
        raise click.ClickException("gh returned unreadable search results") from None
    return prs_by_key(nodes, keys)


def authored_issue_prs(keys: list[str], org: str | None = None) -> dict[str, list[dict]]:
    """issue_prs for the PRs you opened only. It lists them once and matches the keys here, so the
    cost doesn't grow with the number of keys."""
    if not keys:
        return {}
    qualifier = "author:@me" + (f" org:{org}" if org else "")
    search_query = PR_SEARCH.replace("... on PullRequest { ...PrFields }", ISSUE_PR_FIELDS)
    return prs_by_key(search_nodes(qualifier, search_query), keys)


def prs_by_key(nodes: list[dict], keys: list[str]) -> dict[str, list[dict]]:
    """The nodes' PR rows under each of keys their title, branch or body names."""
    # search matches ADC-12 in ADC-123 too, so match each key as a whole word
    patterns = {key: re.compile(rf"\b{re.escape(key)}\b", re.IGNORECASE) for key in keys}
    found: dict[str, dict[str, dict]] = {}
    for node in nodes:
        text = f"{node.get('title') or ''} {node.get('headRefName') or ''} {node.get('body') or ''}"
        row = pr_from_node(node)
        for key, pattern in patterns.items():
            if pattern.search(text):
                found.setdefault(key, {})[f"{row['repo']}#{row['number']}"] = row
    return {
        key: sorted(rows.values(), key=lambda pr: (pr["repo"], pr["number"])) for key, rows in found.items()
    }


def gh(*args: str) -> str:
    """Run gh and return its stdout, raising ClickException on failure."""
    result = run_gh(*args)
    if result.returncode != 0:
        message = result.stderr.strip() or result.stdout.strip()
        raise click.ClickException(f"gh {args[0]} {args[1]} failed: {message}")
    return result.stdout


def mark_ready(slug: str, number: int) -> None:
    """Mark a draft PR ready for review."""
    gh("pr", "ready", str(number), "--repo", slug)


def approve(slug: str, number: int) -> None:
    """Approve someone else's PR."""
    gh("pr", "review", str(number), "--repo", slug, "--approve")


# merge methods in order of preference, keyed by the repo setting that allows each
MERGE_METHODS = (
    ("squashMergeAllowed", "--squash"),
    ("mergeCommitAllowed", "--merge"),
    ("rebaseMergeAllowed", "--rebase"),
)


def merge_flag(repo: dict) -> str | None:
    """The gh pr merge flag for the repo's preferred allowed merge method, from its search
    result, so merging needs no extra lookup."""
    for field, flag in MERGE_METHODS:
        if repo.get(field):
            return flag
    return None


def require_flag(slug: str, flag: str | None) -> str:
    if not flag:
        raise click.ClickException(f"{slug} allows no merge method")
    return flag


def enable_auto_merge(slug: str, number: int, flag: str | None) -> None:
    """Merge the PR once its requirements pass, with the merge flag from merge_flag."""
    gh("pr", "merge", str(number), "--repo", slug, "--auto", require_flag(slug, flag))


def merge(slug: str, number: int, flag: str | None) -> None:
    """Merge the PR now, with the merge flag from merge_flag."""
    gh("pr", "merge", str(number), "--repo", slug, require_flag(slug, flag))


def same_login(a: str, b: str) -> bool:
    """Compare logins, ignoring case and the [bot] suffix REST adds to apps."""
    return a.lower().removesuffix("[bot]") == b.lower().removesuffix("[bot]")
