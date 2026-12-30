// The client for `be server`'s JSON API (be/src/be/server/api.py). Every error answers
// {message}: 400 for bad input, 422 for an action that ran and failed.

export type MineAction = 'ready' | 'automerge' | 'merge'

export const ACTION_LABELS: Record<MineAction, string> = { ready: 'ready', automerge: 'auto-merge', merge: 'merge' }

// what a PR table's bulk bar can do: your PRs' actions, or approving review requests
export type BulkAction = MineAction | 'approve'

export type Pr = {
  number: number
  repo: string
  title: string
  checks: string
  approvals: number
  draft: boolean
  author: string
  approved: boolean
  auto_merge: boolean
  url: string
  renovate: boolean
  // only on your PRs: what can be done to it now
  actions?: MineAction[]
}

export type Issue = {
  key: string
  type: string
  summary: string
  status: string
  // the status category's key: new, indeterminate or done
  category: string
  assignee: string
  parent: string
  parent_type: string
  parent_summary: string
  // the due date as YYYY-MM-DD, or ""; missing from trees kept before it was read
  due?: string
  mine: boolean
  url: string
  project: string
  // the workspace named after or linked to it or its parent, else ""
  workspace: string
  // whether a new workspace could be for its Feature or Epic parent instead
  parent_offer: boolean
  // the open PRs naming its key in their title, branch or body
  prs: Pr[]
  children: Issue[]
}

export type Workspace = {
  dir: string
  name: string
  description: string
  repos: string[]
  extra_dirs: string[]
  // default; web: browser panes on the notes directory, with no terminals; or remote: an ssh shell
  type?: 'default' | 'web' | 'remote'
  // a remote workspace's ssh host, the folder its shell starts in, and whether it uses tmux
  host?: string
  remote_dir?: string
  tmux?: boolean
  left_pane?: string[]
  right_pane?: string[]
  issue_name?: string
  // what the dock calls it, when set
  short_name?: string
  // the cmux group it opens in instead of cmux.group, when set
  group?: string
  // the cmux browser profile its browser tabs use, when set
  browser_profile?: string
  // set when it says whether it opens with a terminal and its page
  terminal?: boolean
  page?: boolean
  // set when the primary issue isn't the one the workspace is named for
  primary_issue?: string
  // the secondary issues
  issues?: string[]
  // issues this query matches are linked too
  jql?: string
  // links opened as extra browser tabs
  urls?: string[]
  url_titles?: Record<string, string>
}

// What the coding agents in an open cmux workspace are doing: needs-you is an agent that finished
// or waits on a dialog, with cmux's reason
export type AgentState = { state: 'needs-you' | 'working' | 'idle'; reason: string | null }

// A workspace checkout's branch, commits ahead of and behind its upstream, and files with uncommitted changes
export type GitState = { branch: string; ahead: number; behind: number; changed: number }

// A Claude Code session run in a workspace, or a folder under it (subdir)
export type ClaudeSession = {
  id: string
  title: string
  last_prompt: string
  cwd: string
  subdir: string
  updated: string
  size: number
}

export type TableId = 'review' | 'team' | 'mine' | 'jira' | 'workspaces'
export type PrTableId = 'review' | 'team' | 'mine'
// the settings, notes.dir and obsidian.dir, whose folders a new claude session can open in
export type FolderRoot = 'notes' | 'obsidian'
// the PR tables shown, with the starred PRs, which the browser keeps rather than the server
export type PrViewId = PrTableId | 'starred'

type RowsOf = { review: Pr; team: Pr; mine: Pr; jira: Issue; workspaces: Workspace }

export type TableData<T extends TableId = TableId> = {
  table: T
  // null until a PR table is refreshed
  rows: RowsOf[T][] | null
  error: string | null
  // seconds since the epoch the rows were fetched, null until a PR table is
  fetched_at: number | null
  // what an empty PR table says
  empty?: string
  // the Jira tree's filter options
  projects?: { key: string; note: string }[]
  statuses?: string[]
}

// a feature and everything under it, done or not, with their open PRs; rows is just the feature, or null
// when it couldn't be read
export type FeatureData = {
  key: string
  rows: Issue[] | null
  error: string | null
  fetched_at: number
  projects?: { key: string; note: string }[]
  statuses?: string[]
}

// A workspace's page: its details, and its linked issues as a tree with the open PRs you authored on them;
// rows is null with error when Jira couldn't be read, and pr_error says why your PRs are missing
export type WorkspaceJira = {
  workspace: Workspace
  rows: Issue[] | null
  error: string | null
  pr_error: string | null
  // the primary issue's key, or ""
  primary?: string
  fetched_at: number
  // when your PRs were last read; null until you refresh them
  prs_fetched_at?: number | null
  projects?: { key: string; note: string }[]
  statuses?: string[]
}

export type Meta = {
  agent: string
  agents: string[]
  config_path: string
  // the pages setting's pages, each showing what its skill last wrote
  pages: { name: string; icon: string }[]
  // whether a workspace that doesn't say opens with a terminal and its page
  terminal: boolean
  page: boolean
}

// A page showing the newest file its skill wrote, and how the skill's last run went
export type SkillPage = {
  name: string
  skill: string
  icon: string
  output: string
  cwd: string
  // the newest file output matches, and its mtime in seconds; null before the skill writes one
  file: string | null
  updated_at: number | null
  running: boolean
  started_at: number | null
  exit_code: number | null
  // the end of a failed run's log
  error: string | null
  // the claude.ai artifacts the last run published
  links: string[]
}

export type Setting = {
  key: string
  env: string
  help: string
  default: string | null
  kind: string
  secret: boolean
  choices: string[]
  source: string
  notes: string[]
  value?: string
  // a map's entries; a tables setting's tables, each name to its fields
  entries?: Record<string, string> | Record<string, Record<string, string>>
  // the fields a tables setting's tables take
  fields?: string[]
}

export type ConfigData = { path: string; settings: Setting[]; error: string | null }

// one of the plan's limits, as `claude /usage` prints it
export type Limit = { label: string; percent: number; resets: string }

export type ClaudeUsage = {
  limits: Limit[]
  // which account pays: the subscription or an API key
  plan_note: string
  // what /usage says is behind the usage, as printed
  details: string
  raw: string
  error: string | null
  // seconds since the epoch
  fetched_at: number
}

// one of your Google Calendar events; start and end are dates when all_day, else RFC 3339 times
export type CalEvent = {
  id: string
  title: string
  start: string
  end: string
  all_day: boolean
  html_link: string | null
  meet_url: string | null
  doc_url: string | null
  location: string
  // your RSVP: accepted (also your own event), tentative or needsAction; declined ones are left out
  response: string
  attendees: number
}

export type CalendarDay = {
  day: string
  events: CalEvent[]
  error: string | null
  // seconds since the epoch
  fetched_at: number
}

// on-demand spend past the plan, as the Cursor agent's /usage shows it
export type OnDemand = {
  kind: 'fixed' | 'unlimited' | 'disabled' | 'unavailable'
  used_dollars: number
  // only when fixed
  limit_dollars: number | null
}

export type CursorUsage = {
  plan: string
  limits: Limit[]
  on_demand: OnDemand | null
  // why there are no limits, when there aren't
  message: string
  error: string | null
  // seconds since the epoch
  fetched_at: number
}

export type Priority = 'high' | 'med' | 'low'

// a todo, kept as a markdown file in todo.dir; its id is the file's name
export type Todo = {
  id: string
  title: string
  status: 'open' | 'done'
  priority: Priority | null
  // YYYY-MM-DD dates
  due: string | null
  created: string | null
  completed: string | null
  jira: string | null
  // the Jira issue's link, or "" without one
  url: string
  tags: string[]
  // the file's body
  notes: string
  overdue: boolean
}

// what can be changed on a todo; an empty value clears it
export type TodoFields = {
  title?: string
  due?: string
  priority?: string
  jira?: string
  tags?: string[]
  notes?: string
}

export type TodosData = { rows: Todo[] | null; error: string | null; dir: string }
export type TodoDone = Done & { todo: Todo }

// a person in people.dir/details.yml: its key in the people map, and its fields as text
export type Person = { key: string } & Record<string, string | null>

// a field a person can have, from the person schema when there is one
export type PersonField = { name: string; required: boolean; choices: string[]; description: string }

export type PeopleData = { rows: Person[] | null; error: string | null; dir: string; fields: PersonField[] }
export type PersonData = { person: Person; fields: PersonField[] }
export type PersonDone = Done & { person: Person }

// the starred PRs as they are now: rows for those not merged, and the names of those merged
export type StarredData = { rows: Pr[] | null; merged: string[]; error: string | null }

// a Gmail thread in the mail list; date is milliseconds since the epoch, as a string
export type MailThread = {
  id: string
  from: string
  subject: string
  snippet: string
  date: string
  unread: boolean
  labels: string[]
  count: number
}

export type MailList = {
  threads: MailThread[]
  next_page: string | null
  error: string | null
  // seconds since the epoch
  fetched_at: number
}

export type MailMessage = {
  id: string
  from: string
  to: string
  cc: string
  subject: string
  date: string
  date_ms: string
  unread: boolean
  text: string
  html: string
}

export type MailThreadDetail = { id: string; subject: string; messages: MailMessage[]; fetched_at: number }

export type MailAction = { key: string; label: string; prompt: string }

export type Done = { message: string }
export type BulkDone = Done & { results: { pr: string; ok: boolean; message: string }[] }

export class ApiError extends Error {
  status: number

  constructor(message: string, status: number) {
    super(message)
    this.status = status
  }
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const res = await fetch(`/api${path}`, {
    method,
    headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  const data = await res.json().catch(() => ({}))
  if (!res.ok) throw new ApiError(data.message ?? res.statusText, res.status)
  return data as T
}

const segment = encodeURIComponent

export type Shortcut = { name: string; kind: 'url' | 'command'; value: string }

export const api = {
  meta: () => request<Meta>('GET', '/meta'),
  table: <T extends TableId>(table: T, refresh = false, part?: 'jira' | 'prs') =>
    request<TableData<T>>('GET', `/tables/${table}${refresh ? `?refresh=true${part ? `&part=${part}` : ''}` : ''}`),
  review: (repo: string, number: number, agent: string) =>
    request<Done>('POST', '/prs/review', { repo, number, agent }),
  mineAction: (action: MineAction, repo: string, number: number) =>
    request<Done>('POST', `/prs/${action}`, { repo, number }),
  bulk: (table: PrTableId, action: BulkAction, prs: string[]) =>
    request<BulkDone>('POST', '/prs/bulk', { action, prs, table }),
  starred: (prs: string[]) => request<StarredData>('POST', '/prs/starred', { prs }),
  hidden: (table: PrViewId) => request<{ prs: string[] }>('GET', `/prs/hidden/${table}`),
  setHidden: (table: PrViewId, prs: string[]) => request<{ prs: string[] }>('PUT', `/prs/hidden/${table}`, { prs }),
  agents: () => request<{ agents: Record<string, AgentState> }>('GET', '/workspaces/agents'),
  git: () => request<{ git: Record<string, Record<string, GitState>> }>('GET', '/workspaces/git'),
  syncWorkspaces: () => request<Done & { synced: Record<string, string> }>('POST', '/workspaces/sync'),
  pinnedWorkspaces: () => request<{ dirs: string[] }>('GET', '/workspaces/pinned'),
  setPinnedWorkspaces: (dirs: string[]) => request<{ dirs: string[] }>('PUT', '/workspaces/pinned', { dirs }),
  openWorkspace: (name: string) => request<Done>('POST', `/workspaces/${segment(name)}/open`),
  openRemotePane: (name: string) => request<Done>('POST', `/workspaces/${segment(name)}/pane`),
  shortcuts: () => request<{ shortcuts: Shortcut[]; error: string | null }>('GET', '/shortcuts'),
  runShortcut: (name: string) => request<Done>('POST', `/shortcuts/${segment(name)}/run`),
  openUrl: (url: string, tab = false) => request<Done>('POST', '/open-url', { url, tab }),
  openNotes: () => request<Done>('POST', '/notes/vscode'),
  openLogs: () => request<Done>('POST', '/logs/open'),
  openConfigs: () => request<Done>('POST', '/configs/vscode'),
  openObsidian: () => request<Done>('POST', '/obsidian/open'),
  folders: (root: FolderRoot) => request<{ folders: string[] }>('GET', `/${root}/folders`),
  repos: () => request<{ repos: string[]; error: string | null }>('GET', '/repos'),
  newSession: (root: FolderRoot, folder: string) =>
    request<Done>('POST', `/${root}/folders/${segment(folder)}/claude`),
  assignIssue: (key: string) => request<Done>('POST', `/jira/${segment(key)}/assign`),
  openVscode: (name: string) => request<Done>('POST', `/workspaces/${segment(name)}/vscode`),
  createWorkspace: (fields: {
    name: string
    repos: string
    extra_dirs: string
    description: string
    issue_name: string
    type?: 'default' | 'web' | 'remote'
    left_pane?: string[]
    right_pane?: string[]
    host?: string
    remote_dir?: string
    tmux?: boolean
    browser_profile?: string
    terminal?: boolean
    page?: boolean
  }) => request<Done>('POST', '/workspaces', fields),
  linkWorkspace: (name: string, key: string) =>
    request<Done>('POST', `/workspaces/${segment(name)}/link`, { key }),
  startWork: (name: string, key: string) =>
    request<Done>('POST', `/workspaces/${segment(name)}/start`, { key }),
  deleteWorkspace: (name: string) => request<Done>('DELETE', `/workspaces/${segment(name)}`),
  editWorkspace: (name: string, fields: {
    repos: string
    extra_dirs: string
    description: string
    primary_issue: string
    issues: string[]
    jql?: string
    urls: string[]
    url_titles?: Record<string, string>
    short_name?: string
    group?: string
    left_pane?: string[]
    right_pane?: string[]
    host?: string
    remote_dir?: string
    tmux?: boolean
    browser_profile?: string
    terminal?: boolean
    page?: boolean
  }) => request<Done>('PUT', `/workspaces/${segment(name)}`, fields),
  workspaceSessions: (name: string) =>
    request<{ sessions: ClaudeSession[] }>('GET', `/workspaces/${segment(name)}/sessions`),
  resumeSession: (name: string, id: string) =>
    request<Done>('POST', `/workspaces/${segment(name)}/sessions/${segment(id)}/resume`),
  deleteSession: (name: string, id: string) =>
    request<Done>('DELETE', `/workspaces/${segment(name)}/sessions/${segment(id)}`),
  workspaceJira: (name: string, part?: 'jira' | 'prs') =>
    request<WorkspaceJira>('GET', `/workspaces/${segment(name)}/jira${part ? `?refresh=true&part=${part}` : ''}`),
  feature: (key: string, refresh = false) =>
    request<FeatureData>('GET', `/jira/features/${segment(key)}${refresh ? '?refresh=true' : ''}`),
  cloudIssue: (text: string) => request<Done>('POST', '/jira/cloud-issue', { text }),
  config: () => request<ConfigData>('GET', '/config'),
  setConfig: (key: string, value: string, name = '') =>
    request<Done>('PUT', `/config/${segment(key)}`, { value, name }),
  unsetConfig: (key: string) => request<Done>('DELETE', `/config/${segment(key)}`),
  claudeUsage: (refresh = false) => request<ClaudeUsage>('GET', `/claude-usage${refresh ? '?refresh=true' : ''}`),
  cursorUsage: (refresh = false) => request<CursorUsage>('GET', `/cursor-usage${refresh ? '?refresh=true' : ''}`),
  calendar: (day: string, tz: string, refresh = false) =>
    request<CalendarDay>('GET', `/calendar?day=${segment(day)}&tz=${segment(tz)}${refresh ? '&refresh=true' : ''}`),
  mail: (q: string, refresh = false) => request<MailList>('GET', `/mail?q=${segment(q)}${refresh ? '&refresh=true' : ''}`),
  mailThread: (id: string, refresh = false) =>
    request<MailThreadDetail>('GET', `/mail/${segment(id)}${refresh ? '?refresh=true' : ''}`),
  mailActions: () => request<{ actions: MailAction[] }>('GET', '/mail/actions'),
  modifyMail: (id: string, labels: { add?: string[]; remove?: string[] }) =>
    request<Done>('POST', `/mail/${segment(id)}/modify`, labels),
  trashMails: (ids: string[]) => request<Done>('POST', '/mail/trash', { ids }),
  trashMail: (id: string) => request<Done>('POST', `/mail/${segment(id)}/trash`),
  mailAction: (id: string, ask: { action: string } | { prompt: string }) =>
    request<Done>('POST', `/mail/${segment(id)}/action`, ask),
  people: () => request<PeopleData>('GET', '/people'),
  person: (key: string) => request<PersonData>('GET', `/people/${segment(key)}`),
  updatePerson: (key: string, fields: Record<string, string>) =>
    request<PersonDone>('PUT', `/people/${segment(key)}`, { fields }),
  todos: (done = false) => request<TodosData>('GET', `/todos${done ? '?done=true' : ''}`),
  addTodo: (fields: TodoFields) => request<TodoDone>('POST', '/todos', fields),
  updateTodo: (id: string, fields: TodoFields) => request<TodoDone>('PUT', `/todos/${segment(id)}`, fields),
  doneTodo: (id: string) => request<TodoDone>('POST', `/todos/${segment(id)}/done`),
  reopenTodo: (id: string) => request<TodoDone>('POST', `/todos/${segment(id)}/reopen`),
  deleteTodo: (id: string) => request<Done>('DELETE', `/todos/${segment(id)}`),
  skillPage: (name: string) => request<SkillPage>('GET', `/pages/${segment(name)}`),
  refreshSkillPage: (name: string) => request<Done>('POST', `/pages/${segment(name)}/refresh`),
}

// the newest file a skill page's skill wrote, served as is; v busts the cache when it changes
export const skillPageContent = (name: string, v: number | null) =>
  `/api/pages/${segment(name)}/content?v=${v ?? 0}`

export const prName = (p: Pr) => `${p.repo}#${p.number}`
