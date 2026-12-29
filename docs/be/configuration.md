# Configuration

Each setting is resolved in this order, first match wins:

1. command-line flag
2. environment variable
3. config file
4. built-in default

The config file is TOML at `~/.be/config`. Set `BE_CONFIG` to use a different path.

```toml
work_org = "acme"
interactive = "true"

[git]
email = "me@acme.com"
name = "Bailey Everts"

[pr]
dir = "~/prs"

[ws]
dir = "~/workspaces"

[claude]
model = "claude-opus-5-5"

[cmux]
bin = "/Applications/cmux.app/Contents/Resources/bin/cmux"

[jira]
url = "https://acme.atlassian.net"

[jira.projects]
ACME = "Acme"
OPS = "Operations"
```

## Settings

| Config key              | Env var                 | Used by                                               | Purpose                                                                                            | Default                                                                     |
| ----------------------- | ----------------------- | ----------------------------------------------------- | -------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------- |
| `work_org`              | `WORK_ORG`              | `git clone`, `pr review`, `ws create`, `jira list -i` (`--org`) | GitHub org for bare repo names                                                                     | none; needed for bare names                                                 |
| `interactive` | `BE_INTERACTIVE` | `pr list`, `jira list`, `ws list`, `ws create` (`-i`/`-I`) | `true` makes `-i` the default when stdin and stdout are a terminal, so piped or scripted runs stay plain. `-I`/`--no-interactive` turns it off for one run. `ws create` only prompts by default when `WORK_DIR` is missing. Accepts `true`/`false`, `yes`/`no`, `on`/`off`, `1`/`0` | `false` |
| `git.email`             | `GIT_EMAIL`             | `git author` (`--email`)                              | Value for `git config user.email`                                                                  | none; required                                                              |
| `git.name`              | `GIT_NAME`              | `git author` (`--name`)                               | Value for `git config user.name`                                                                   | none; required                                                              |
| `pr.dir`                | `PRS_DIR`               | `pr review`, `pr clean` (`--parent`)                  | Parent directory for PR checkouts                                                                  | current directory for `review`; `clean` requires it                         |
| `pr.refresh.mine` | `BE_PR_REFRESH_MINE` | `server` | Seconds between automatic refreshes of your PRs; `0` turns it off | `300` |
| `pr.refresh.review` | `BE_PR_REFRESH_REVIEW` | `server` | Seconds between automatic refreshes of direct review requests; `0` turns it off | `300` |
| `pr.refresh.team` | `BE_PR_REFRESH_TEAM` | `server` | Seconds between automatic refreshes of team review requests; `0` turns it off | `300` |
| `pr.agent`              | `BE_PR_AGENT`           | `pr review`, `pr list -i`, `server` (`--agent`)       | Agent CLI that runs `/pr-review`: `claude` or `cursor` (Cursor's `agent`)                               | `claude`                                                                    |
| `claude.pr.model`       | `BE_CLAUDE_PR_MODEL`    | `pr review`, `pr list -i`, `server` (`--claude-model`) | Model passed as `claude --model` when the review agent is Claude                                      | none; Claude starts without `--model`                                       |
| `cursor.pr.model`       | `BE_CURSOR_PR_MODEL`    | `pr review`, `pr list -i`, `server` (`--cursor-model`) | Model passed as `agent --model` when the review agent is Cursor                                       | none; Cursor starts without `--model`                                       |
| `ws.dir`                | `WS_DIR`                | `ws create`, `ws open`, `ws get`, `ws list`, `jira list -i` (`--dir`) | Parent directory for a relative workspace path. `list` requires it                                 | current directory for `create`, `open`, and `get`; `list` requires it       |
| `ws.terminal` | `BE_WS_TERMINAL` | `ws create`, `ws open`, `ws list -i`, `jira list -i` | Open a terminal pane under claude (or ssh) when opening a workspace: `true` or `false`; `terminal` in a workspace's `workspace.yml` (set in the server's create and edit dialogs) wins | `true` |
| `ws.page` | `BE_WS_PAGE` | `ws create`, `ws open`, `ws list -i`, `jira list -i` | Open the workspace's `be server` page in a browser tab when opening a workspace: `true` or `false`; notes and saved links still open; `page` in a workspace's `workspace.yml` (set in the server's create and edit dialogs) wins | `true` |
| `todo.dir`              | `BE_TODO_DIR`           | `todo`, `server` (`--dir`)                            | Directory that holds the todo markdown files                                                       | `~/notes/todos`                                                             |
| `notes.dir` | `BE_NOTES_DIR` | `server` | Notes directory the server's notes button opens in VS Code; its folders are listed in the + menu for a new claude session | `~/notes` |
| `people.dir` | `BE_PEOPLE_DIR` | `server` | Directory that holds a folder of notes for each person, and the `details.yml` the server's people page lists and edits | `~/notes/brain/people` |
| `obsidian.dir` | `BE_OBSIDIAN_DIR` | `server` | Obsidian vault the server's obsidian button opens; its folders are listed in the + menu for a new claude session | none; the button says to set it |
| `configs.workspace` | `BE_CONFIGS_WORKSPACE` | `server` | VS Code workspace file the server's configs button opens | `<notes.dir>/workspaces/configs.code-workspace` |
| `claude.model`          | `BE_CLAUDE_MODEL`       | `ws create`, `ws open`, `jira list -i` (`--model`)    | Model passed as `claude --model`                                                                   | `claude-opus-5-5`                                                           |
| `cmux.bin`              | `BE_CMUX_BIN`           | `pr review`, `ws create`, `ws open`, `ws list -i`     | Path to the cmux binary                                                                            | `cmux` on `PATH`, then `/Applications/cmux.app/Contents/Resources/bin/cmux` |
| `cmux.group` | `BE_CMUX_GROUP` | `ws create`, `ws open`, `ws list -i`, `jira list -i` | cmux workspace group every new workspace opens in (created if missing); `pr review` workspaces use `prs` instead | `ws` |
| `cmux.window` | `BE_CMUX_WINDOW` | `ws create`, `ws open`, `ws list -i`, `jira list -i` (`--window`) | Unused since cmux 2.0, which has no windows to choose between. Kept so existing configs and flags still work | ignored |
| `server.log_level` | `BE_SERVER_LOG_LEVEL` | `server` (`--log-level`) | What `be server` logs to stderr: `debug` (also each table fetch and `gh` call), `info` (also each request, fetched table and action), `warning` (failed fetches and actions, and GitHub rate-limit or gateway-error retries) or `error` | `warning` |
| `cloudflare.account_id` | `CLOUDFLARE_ACCOUNT_ID` | `dns r53-cf` (`--account-id`)                         | Cloudflare account that new zones are created in                                                   | none; Cloudflare picks the token's account                                  |
| `jira.url`              | `JIRA_URL`              | `ws create`, `jira ls`, `server`                      | Base URL of the Jira site, e.g. `https://example.atlassian.net`                                    | none                                                                        |
| `jira.email`            | `JIRA_EMAIL`            | `ws create`, `jira ls`, `server`                      | Atlassian account email for the Jira API                                                           | none                                                                        |
| `jira.token`            | `JIRA_API_TOKEN`        | `ws create`, `jira ls`, `server`                      | Atlassian API token for the Jira API. Masked in `be config list`                                   | none                                                                        |
| `jira.projects`         | `JIRA_PROJECTS`         | `ws create`                                           | Map of Jira project key to description. The env var is a JSON object, e.g. `{"OPS": "Operations"}` | none                                                                        |
| `shortcuts`             | `BE_SHORTCUTS`          | `dock`, `server`                                      | Map of label to an http(s) link, or to a command written after `$ ` (e.g. `{"logs": "$ tail -f app.log"}`). Set one with `be config set shortcuts.<label> <value>` | none |
| `shortcut_dirs`         | `BE_SHORTCUT_DIRS`      | `dock`, `server`                                      | Map of a command shortcut's label to the directory it runs in, `~` allowed (e.g. `be config set shortcut_dirs.logs ~/src/app`). Without an entry it runs in your home directory | none |
| `pages`                 | `BE_PAGES`              | `server`                                              | Skill pages: a table per page, see [Skill pages](#skill-pages). The env var is a JSON object, e.g. `{"finops": {"skill": "gcp-spend-anomaly-analyzer", "output": "~/reports/*.html"}}` | none |
| –                       | `BE_CONFIG`             | everything                                            | Path to the config file                                                                            | `~/.be/config`                                                              |

Running `be` outside cmux (e.g. from iTerm) needs cmux to accept outside
processes on its control socket. The default mode, `cmuxOnly`, refuses them. Set
it in `~/.config/cmux/cmux.json` and run `cmux reload-config`:

```json
"automation": { "socketControlMode": "allowAll" }
```

## `be config` commands

| Command                        | What it does                                                                                      |
| ------------------------------ | ------------------------------------------------------------------------------------------------- |
| `be config path`               | Print the config file path                                                                        |
| `be config list`               | Show every setting, its effective value, and its source (`env:<VAR>`, `file`, `default`, `unset`) |
| `be config get KEY [--source]` | Print a setting's effective value; exits 1 if unset                                               |
| `be config set KEY VALUE`      | Write a value to the file; warns if an env var will override it                                   |
| `be config unset KEY`          | Remove a value from the file                                                                      |
| `be config init [--force]`     | Write a commented template, prefilled from current env vars                                       |
| `be config edit`               | Open the file in `$EDITOR` (creating it from the template) and validate it                        |

Map settings such as `jira.projects` are edited one entry at a time:
`be config set jira.projects.OPS "Operations"`, `be config unset jira.projects.OPS`.
`be config get jira.projects` prints every entry as `KEY<tab>description`.

Tables settings such as `pages` are edited one field at a time:
`be config set pages.finops.skill gcp-spend-anomaly-analyzer`, `be config unset pages.finops` (the whole page).

The settings can also be edited in the browser on `be server`'s config page (`/config`), except `pages`,
which it only lists.

`set` and `unset` rewrite the file, which drops any comments in it. So does saving on the config page. Use
`be config edit` if you want to keep hand-written comments.

## Skill pages

Each table under `pages` adds a sidebar page to `be server`, at `/p/<name>`, showing the newest file a
Claude skill wrote. Its refresh button runs `claude -p "/<skill> <prompt>" --model <claude.model>` in the
background, logging its stream-json output to `~/.be/pages/<name>/last-run.log`; the page polls while it runs
and reloads the file when it's done, or shows why it failed (its final result, else the end of the log),
including when claude exits cleanly without writing a new file matching `output`. The
page also links any claude.ai artifacts the last run published, found in that log.

```toml
[pages.finops]
skill = "gcp-spend-anomaly-analyzer"   # required
output = "~/reports/gcp-spend-*.html"  # required: a glob; the newest match is shown
icon = "circle-dollar-sign"            # a lucide icon name; default file-text
prompt = "last 7 days"                 # more for the skill, after /<skill>
cwd = "~/notes/finops"                 # where claude runs; default ~/.be/pages/<name>
permission_mode = "auto"               # claude's --permission-mode for the run; default claude's own
```

The run can't answer permission prompts, so unless `permission_mode` lets it through, it can only use what your Claude settings allow (`~/.claude/settings.json`,
plus `cwd`'s `.claude/settings.json`); publishing an artifact needs the Artifact tool allowed there. The file shows in a sandboxed frame: its scripts run, but can't call `be server`'s API.

## Jira

`ws create` and `jira ls` look up Jira issues with an Atlassian API token and
Basic auth. They need `jira.url`, `jira.email`, and `jira.token`; `ws create`
also needs `jira.projects`. Create a
token at id.atlassian.com under Security > API tokens, copy it, then:

```bash
be config set jira.token "$(pbpaste)" && pbcopy </dev/null
```

The token is stored in plain text in the config file, which `be` keeps
readable only by you (mode 600). `be config list` masks it; `be config get
jira.token` prints it.

`WORK_ORG`, `GIT_EMAIL`, `GIT_NAME`, and `PRS_DIR` are the same variables the
shell aliases and scripts already read, so an existing shell config works
without changes.
