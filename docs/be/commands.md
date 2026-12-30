# Commands

`be <command> --help` lists every option, its env var, and its config key.

## `be git`

| Command                                      | Replaces  | What it does                                                                       |
| -------------------------------------------- | --------- | ---------------------------------------------------------------------------------- |
| `be git clone REPO [DEST]`                   | `wclone`  | Clone `REPO` (bare name under `WORK_ORG`, or `owner/repo`) with submodules         |
| `be git author [--email] [--name] [--local]` | `gauthor` | Set `user.email` / `user.name` (global by default, `--local` for the current repo) |

## `be pr`

| Command                                       | Replaces               | What it does                                                                                                                                                                                                                                                                     |
| --------------------------------------------- | ---------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `be pr review REPO NUMBER [--parent DIR] [--agent claude\|cursor] [--claude-model M] [--cursor-model M]` | `scripts/pr_review.py` | Clone or reuse a checkout (alias: `be pr r`), then open a cmux workspace running `claude '/pr-review <slug> <number>'` (or Cursor's `agent '/pr-review <slug> <number>'` with `--agent cursor`), with the pull request open in a browser pane beside it. When `claude.pr.model` or `--claude-model` is set, Claude is started with `--model`; when `cursor.pr.model` or `--cursor-model` is set, Cursor's `agent` is. The other agent's model is ignored. The workspace goes in the `prs` workspace group, which is created on first use. If a workspace named `pr-<repo>-<number>` is already open in cmux, it switches to that one instead, without touching the checkout                   |
| `be pr clean [--parent DIR] [--dry-run] [-y]` |                        | Delete everything inside the PR directory, keeping the directory itself. It lists what it will remove and asks first. It refuses to run if no PR directory is configured, or if the directory is `/`, your home directory, or a parent of it. Symlinks are removed, not followed |
| `be pr list [-i\|-I] [-a] [-m\|-t] [--parent DIR] [--agent claude\|cursor] [--claude-model M] [--cursor-model M]` | | List open PRs that request your review by name (alias: `be pr ls`); `-t`/`--team` lists PRs that request your review only through a team, and `-m`/`--mine` lists open PRs you opened, with the same filters. By default only ready (non-draft) PRs with passing checks that aren't by Renovate (`renovate`) are shown, with a count of the hidden ones on stderr; `-a`/`--all` shows every PR. Shows columns for number, repo, author, combined check status (`pass`, `fail`, `pending`, `none`), approvals (reviewers whose latest review approves), whether it's a draft (only with `--all`, or after `a` in `-i`), and title. Uses `gh`. `-i` moves through the list; enter runs `be pr review` on the selected PR, using this command's `--agent` and model flags, `o` opens it on GitHub, tab cycles through review requests, team review requests, and your PRs, `a` toggles the filters (like `--all`), `q` quits. On your PRs, `r` marks a draft ready for review, `u` enables auto-merge, and `m` merges an approved PR, using the first merge method the repo allows of squash, merge, rebase (auto-merge needs the repo to allow it) |

## `be jira`

| Command                 | What it does                                                                                                                                                                                                                                                                  |
| ----------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `be jira list [-i\|-I] [-a] [--dir DIR] [--model] [--org] [--window W]` | List Jira issues assigned to you whose status is in the In Progress category (alias: `be jira ls`), most recently updated first, showing the issue key, type, and summary. Features are hidden by default, with a count of them on stderr; `-a`/`--all` shows them. Needs `jira.url`, `jira.email`, and `jira.token`; see [Jira](configuration.md#jira). `-i` moves through the list; enter opens the selected issue's workspace (a directory in `ws.dir` named after the issue key, or else after its parent's key, ignoring case; as `ws open` does). If there is none, it offers to create one: unless the issue is a Feature or Epic, and when its parent is one, it asks whether the workspace is for the issue only or for that parent, then prompts for the name (default: that key), repos, extra dirs, and description as `ws create -i` does, saving that issue's summary as `issue_name`. `o` opens the issue in your browser, `a` toggles the filter (like `--all`), `q` quits |

## `be todo`

Todos kept as markdown files in `todo.dir` (default `~/notes/todos`), one per todo, so they can
also be read, grepped, and edited by hand. A todo's id is its file name without `.md`, made from
its title; commands take the id or any unique start of one. Done todos move to `todo.dir/done/`.

```markdown
---
title: Renew the prod cert
status: open
priority: high
due: 2026-11-03
jira: ADC-12345
tags: [infra, oncall]
created: 2026-10-28
---

Notes: anything, in markdown.
```

Only `title` matters in a hand-written file (without it, the file name is the title; a file
without frontmatter is all notes). Other keys you add are kept.

| Command | What it does |
| ------- | ------------ |
| `be todo add TITLE… [-d DUE] [-p high\|med\|low] [-t TAG]… [-j KEY] [-n NOTE]` | Add a todo and print its id. `DUE` is `YYYY-MM-DD`, `today`, `tomorrow`, `+Nd`, or `+Nw` |
| `be todo list [--done\|-a] [-t TAG] [-j KEY]` | List open todos (alias: `be todo ls`): overdue first (marked `!`), then by due date, priority, and created. `--done` lists only done ones (marked `x`), `-a` both |
| `be todo show REF` | Print the todo's file |
| `be todo done REF…` / `be todo reopen REF` | Mark done (moving it to `done/`), or open again |
| `be todo edit REF` | Open the file in `$EDITOR` |
| `be todo rm REF [-y]` | Delete the file, after asking unless `-y` |
| `be todo path` | Print `todo.dir` |

Each takes `--dir` to use another directory. `be server`'s home page shows the same list beneath the Jira tree:
check one off, add one by title, filter by tag, show done ones, or click one to edit its fields
and notes (or delete it). Its Jira key links to the issue when `jira.url` is set.

`be server` also serves an [MCP](https://modelcontextprotocol.io) server at `/mcp` (streamable
HTTP, stateless) with tools for the same todos: `list_todos`, `get_todo`, `add_todo`,
`update_todo`, `complete_todo`, `reopen_todo`, and `delete_todo`, and for the config file, as
`be config` and the config page do: `list_config` (every setting with its help, effective value, and
source), `get_config`, `set_config` (an empty value removes the key), and `unset_config`. Secrets such
as `jira.token` are masked. Saving `server.log_level` applies at once, as on the config page. Add it to
Claude Code with:

```bash
claude mcp add --transport http be http://127.0.0.1:8765/mcp
```

It works only while `be server` is running. On a local address (the default `--host`) it
accepts only `localhost`/`127.0.0.1` Host and Origin headers, to block DNS rebinding.

## `be server`

Serves the web app. See [`be server`](server.md).

## `be ws`

| Command                                                                                      | Replaces                     | What it does                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                   |
| -------------------------------------------------------------------------------------------- | ---------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `be ws create [WORK_DIR] [REPOS] [--dir DIR] [--extra-dirs] [-d DESCRIPTION] [--model] [--window W] [--type default\|web\|remote] [--left-url URL] [--right-url URL] [--host H] [--remote-dir DIR] [--no-tmux] [--browser-profile NAME] [-i\|-I]` | `scripts/workspace_setup.py` | Clone comma-separated `REPOS` into `WORK_DIR`, open a split cmux workspace with Claude. A relative `WORK_DIR` is created under `--dir`. Writes `workspace.yml` at the root with the workspace `name`, `description`, and `extra_dirs`. If `WORK_DIR`'s name starts with an issue key in a `jira.projects` project (e.g. `ACME-123-login`), it fetches the issue summary, saves it as `issue_name`, and uses it as the cmux workspace name; if the lookup fails it prints a warning and continues. See [Jira](configuration.md#jira). `-i` prompts for the name, repos, extra dirs, and description, offering any you passed as defaults; `WORK_DIR` is required without it |
| `be ws open NAME [--dir DIR] [--model MODEL] [--window W]` |                              | Open `NAME` in cmux, with Claude in the main pane and a pane per checkout and extra dir, as `ws create` builds it. The cmux workspace is named after `issue_name` when `workspace.yml` has one. If a workspace with that name is already open in cmux, it selects that workspace instead of opening a duplicate (this also applies to enter in `ws list -i` and `jira list -i`)                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                         |
| `be ws jql NAME [QUERY] [--clear] [--dir DIR]` | | Show a workspace's JQL query, set it to `QUERY`, or clear it. It is saved as `jql` in `workspace.yml`, and the issues it matches (at most 200) are linked to the workspace on top of its `primary_issue` and `issues`: its page shows them with everything under them, and they open it from the Jira tree and `be jira ls -i`. An issue linked by name or by hand beats one a query matches. A new query is run before it is saved |
| `be ws get NAME [--dir DIR]`                                                                 |                              | Show a workspace's name, description, repos, and extra dirs as YAML. The name, description, and extra dirs come from `workspace.yml`; repos are the git checkouts directly under the workspace                                                                                                                                                                                                                                                                                                                                                                                                                                                                                 |
| `be ws list [-i\|-I] [--dir DIR] [--window W]` |                              | List workspace directories in `ws.dir` (alias: `be ws ls`). Needs `ws.dir` or `--dir`. `-i` shows each workspace with its `issue_name` and description from `workspace.yml`, and moves through the list; enter opens the selected workspace, `g` shows it (as `ws get` does), `j` looks up its Jira issue again and saves the summary as `issue_name` in `workspace.yml` (used as the cmux name on the next `ws open`), `d` deletes it after you confirm, and `q` quits                                                                                                                                                                                                                                                                         |
| `be ws delete NAME [--dir DIR] [--dry-run] [-y]`                             |                              | Delete a workspace directory (alias: `be ws rm`). It shows what it will remove and asks first. It refuses the `--dir` parent, `/`, your home directory or a parent of it, and symlinks.                                                                                                                                                                                                                                                                                                                                                                     |

### Remote workspaces

`--type remote` makes a workspace whose shell is on another machine, over plain `ssh`:

```bash
be ws create macmini --type remote --host user@192.168.1.10
```

It opens the ssh shell on the left, the workspace's links on the right, and a local terminal
underneath. Claude isn't started for you; run it in the remote shell when you want it. Nothing is
cloned, and "start work" and "resume session" are refused, as they would run Claude on this
machine. The cmux sidebar doesn't show what a remote Claude is doing.

`workspace.yml` keeps `type: remote`, `host` (`user@address` or a `~/.ssh/config` alias, which is
where to set a port or key), `remote_dir` (default: the home directory) and `tmux: false` for
`--no-tmux`. With tmux, the shell attaches to a session named after the workspace (characters
other than letters, digits, `-` and `_` become `-`), so what's running survives sleep or a dropped
connection: open the workspace again to reattach. A host without tmux gets a plain shell. Without
an ssh key on the host, `ssh` asks for the password in the pane; `ssh-copy-id user@host` stops that.

`be ws pane [NAME]` adds another ssh shell beside the first, starting in `remote_dir`, and opens the
workspace first if it isn't open. Without `NAME` it uses the current directory, so it works as is
from the workspace's local terminal. The workspace's page has an **ssh pane** button that does the
same. With tmux, each extra pane has its own session (`NAME-2`, `NAME-3`, ...), and a new pane
reattaches to one that nothing is attached to. An existing session stays in the directory it was in,
so a changed `remote_dir` applies to new sessions only.

### Browser profiles

`browser_profile` in `workspace.yml` names a cmux browser profile (or gives its id). `be` makes it
the workspace's default before opening any browser tab, so its links, and tabs you open there
later, use that profile's cookies and sign-ins. Set it with `ws create --browser-profile NAME` or
in the web app's new and edit dialogs. Tabs already open keep the profile they were made with.
Clearing it in the edit dialog clears the open workspace's default too; removing the line by hand
takes effect once the workspace is closed and reopened. `cmux browser profile list` shows the names.

## `be kube`

Ported from the `bk` CLI (left as is in `~/notes/bk`). Uses the current
kubeconfig context, as kubectl does. Needs the `kube` extra (see
[Install](index.md#install)).

| Command                              | What it does                                                                                                                                                                                                                                     |
| ------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `be kube pool NODE_POOL`             | Table of the pods on every node in the GKE node pool (`cloud.google.com/gke-nodepool` label), with namespace and ready containers                                                                                                                |
| `be kube secret NAME [-n NAMESPACE]` | Print a secret's keys with base64-decoded values. The namespace defaults to the current context's namespace (as set by `kns`), then `default`                                                                                                    |
| `be kube rm-fin RESOURCE...`         | Remove `metadata.finalizers` from a resource stuck deleting (alias: `rm_fin`). Arguments go straight to `kubectl patch`, so `pod/foo`, `pod foo -n ns`, or any CRD works. Shells out to `kubectl`, so it doesn't need the `kube` extra           |
| `be kube get-all [KUBECTL_ARGS...]`  | Run `kubectl get` for every listable namespaced resource type in the current namespace (alias: `kall`). Extra arguments, such as `-n ns` or `-l app=foo`, go to each `kubectl get`. Shells out to `kubectl`, so it doesn't need the `kube` extra |

## `be backup`

Replaces `backup_util.py`. These commands read their own YAML config,
`./encrypted_backup.yml` by default, not `~/.be/config`. GCS auth uses Application Default Credentials and
S3 uses the standard AWS credential chain. `upload` and `download` need the
`backup` extra (see [Install](index.md#install)).

| Command                                                         | What it does                                                                                                                                                             |
| --------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `be backup setup [--config PATH]`                               | Prompt for the key path, source dir, `storage_uri` (`gs://bucket/object` or `s3://bucket/object`), and ignore globs; write the config YAML and optionally generate a key |
| `be backup gen-key [--config PATH] [--key-path PATH] [--force]` | Write a Fernet key (mode 600) to `--key-path` or the config's `key_path`                                                                                                 |
| `be backup upload [--config PATH] [--dry-run]`                  | Archive `source_dir` as tar.gz (skipping the `ignore` globs, the config, and the key), encrypt it, and upload it to `storage_uri`. `--dry-run` lists the files instead   |
| `be backup download [--config PATH] [--dest DIR]`               | Download, decrypt, and extract the archive into `--dest` (default: current directory)                                                                                    |

## `be compare`

| Command                              | Replaces                  | What it does                                                                                                                                                                                                                                                |
| ------------------------------------ | ------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `be compare dirs SOURCE TARGET [-m]` | `scripts/compare_dirs.py` | List files in `TARGET` that aren't in `SOURCE`, by path relative to each root; `-m` lists files in both instead. `SOURCE` and `TARGET` fall back to the `SOURCE` and `TARGET` env vars. The list goes to stdout and progress to stderr, so it pipes cleanly |

## `be convert`

| Command                               | Replaces                 | What it does                                                                                                                                                                                                   |
| ------------------------------------- | ------------------------ | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `be convert json-csv SRC [-o OUTPUT]` | `scripts/json_to_csv.py` | Convert a JSON array of objects to CSV with a header row. Columns are the union of every object's keys, and values are quoted as needed. Writes `SRC` with a `.csv` suffix by default; `-o -` writes to stdout |
| `be convert base64 SRC [-d]`          | `scripts/to_base64.py`   | Print `SRC` (a file, or `-` for stdin) base64-encoded; `-d` decodes instead                                                                                                                                    |

## `be dns`

| Command                                                                                               | Replaces               | What it does                                                                                                                                                                                                                                                                                                                                                                                                              |
| ----------------------------------------------------------------------------------------------------- | ---------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `be dns r53-cf DOMAIN [--dry-run] [--skip-nameserver-update] [--hosted-zone-id ID] [--account-id ID]` | `scripts/r53_to_cf.py` | Migrate `DOMAIN` from Route53 to Cloudflare: create the Cloudflare zone if needed, copy the Route53 records into it (skipping NS, SOA, and records Cloudflare already has), then point the Route53 Domains registration at Cloudflare's nameservers. Aliases become CNAMEs, except `dualstack.` and `s3-website` targets, which are skipped for manual review. `--dry-run` creates and changes nothing, not even the zone |
| `be dock [--url URL]` |  | Show the shortcuts page (`be.url`'s `/shortcuts`, served by `be server`) in cmux's right dock, which stays in view when you switch workspaces (⌥⌘B shows or hides it). The page lists your `shortcuts` as buttons: a link opens as a browser pane in the `general` workspace, and a command (a value starting with `$`) runs in a new terminal pane there, in your home directory unless `shortcut_dirs` names one for it. Run it once; it moves a new browser pane into the dock |
| `be dns flush-local`                                                                                  |                        | Flush the local DNS cache with `sudo dscacheutil -flushcache` and `sudo killall -HUP mDNSResponder`. macOS only; errors on other systems                                                                                                                                                                                                                                                                                  |

`r53-cf` needs `CLOUDFLARE_API_TOKEN` with Zone > DNS Read and Edit. AWS uses
the standard credential chain. It also needs the `dns` extra (see [Install](index.md#install)).

## `be config`

Inspect and edit the config file. See [`be config` commands](configuration.md#be-config-commands).
