import { Fragment, useMemo, useState } from 'react'
import { ArrowLeft, Code, ExternalLink, FolderOpen, MessagesSquare, Pencil, RefreshCw, SquareTerminal } from 'lucide-react'
import { Link, useParams } from 'react-router'

import { Age } from '@/components/Age'
import { EditWorkspaceDialog } from '@/components/EditWorkspaceDialog'
import { ExtLink } from '@/components/ExtLink'
import { IssueList, TreeFilters } from '@/components/IssueTree'
import { SessionsDialog } from '@/components/SessionsDialog'
import { SectionState, TableSection } from '@/components/TableSection'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { useAction, useAgents, useGit, useWorkspaceJira } from '@/hooks/queries'
import { api, type GitState, type Issue, type Workspace } from '@/lib/api'
import { countTree, filterTree, useTreePicks } from '@/lib/filters'
import { cn } from '@/lib/utils'

const AGENT_LABEL = { 'needs-you': 'needs you', working: 'working', idle: 'idle' }

// What a checkout has to push or save, e.g. "3± ↑2 ↓1"; nothing when it is clean and level
function gitSummary(g?: GitState) {
  if (!g) return ''
  return [g.changed ? `${g.changed}±` : '', g.ahead ? `↑${g.ahead}` : '', g.behind ? `↓${g.behind}` : '']
    .filter(Boolean)
    .join(' ')
}

function findIssue(issues: Issue[], key?: string): Issue | undefined {
  for (const issue of issues) {
    const found = issue.key === key ? issue : findIssue(issue.children, key)
    if (found) return found
  }
}

function Detail({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="grid grid-cols-[7rem_1fr] items-baseline gap-2 text-sm">
      <dt className="text-muted-foreground">{label}</dt>
      <dd className="min-w-0">{children}</dd>
    </div>
  )
}

// One workspace: its details, and the Jira issues linked to it as a tree with the open PRs you authored on them
export function WorkspacePage() {
  const { name = '' } = useParams()
  const data = useWorkspaceJira(name)
  const agent = useAgents()[name]
  const git = useGit()[name]
  const open = useAction(api.openWorkspace)
  const vscode = useAction(api.openVscode)
  const pane = useAction(api.openRemotePane)
  const [picks, setPicks] = useTreePicks('workspace')
  const [editing, setEditing] = useState(false)
  const [sessions, setSessions] = useState(false)

  const workspace: Workspace | undefined = data.data?.workspace
  const issues = data.data?.rows ?? null
  // the primary issue may sit under another linked one
  const primary = findIssue(issues ?? [], data.data?.primary)
  const shown = useMemo(() => filterTree(issues ?? [], picks), [issues, picks])
  const count = countTree(shown)
  const total = issues ? countTree(issues) : 0
  const error = data.error?.message ?? (data.data?.error && `jira: ${data.data.error}`)

  return (
    <div className="space-y-4">
      <Button variant="ghost" size="sm" className="text-muted-foreground" asChild>
        <Link to="/workspaces">
          <ArrowLeft />
          workspaces
        </Link>
      </Button>
      <div className="flex min-w-0 flex-wrap items-center gap-2">
        <h2 className="font-mono text-lg font-semibold">{name}</h2>
        {workspace?.issue_name && <span className="truncate text-muted-foreground">{workspace.issue_name}</span>}
        {agent && <Badge variant="secondary">{AGENT_LABEL[agent.state]}</Badge>}
        <div className="ml-auto flex gap-1">
          {workspace?.type === 'remote' && (
            <Button size="xs" variant="outline" onClick={() => pane.mutate([name])}>
              <SquareTerminal />
              ssh pane
            </Button>
          )}
          <Button size="xs" variant="outline" onClick={() => vscode.mutate([name])}>
            <Code />
            vscode
          </Button>
          <Button size="xs" variant="outline" disabled={!workspace} onClick={() => setEditing(true)}>
            <Pencil />
            edit
          </Button>
          <Button size="xs" variant="outline" onClick={() => setSessions(true)}>
            <MessagesSquare />
            sessions
          </Button>
          <Button size="xs" variant="outline" onClick={() => open.mutate([name])}>
            <FolderOpen />
            open
          </Button>
        </div>
      </div>

      {workspace && (
        <dl className="grid gap-1.5 rounded-xl border bg-card p-3">
          {workspace.description && <Detail label="description">{workspace.description}</Detail>}
          <Detail label="primary jira">
            {primary ? (
              <ExtLink href={primary.url} tab className="-mx-1.5 rounded-md px-1.5 py-0.5 font-mono text-primary hover:bg-accent hover:underline">
                {primary.key}
              </ExtLink>
            ) : (
              <span className="text-muted-foreground">{workspace.primary_issue || 'none'}</span>
            )}
          </Detail>
          {!!workspace.issues?.length && (
            <Detail label="other jiras">
              <span className="font-mono text-xs">{workspace.issues.join(', ')}</span>
            </Detail>
          )}
          {workspace.jql && (
            <Detail label="jql">
              <span className="font-mono text-xs break-words">{workspace.jql}</span>
            </Detail>
          )}
          <Detail label="repos">
            {workspace.repos.length ? (
              <div className="flex flex-wrap gap-1">
                {workspace.repos.map((r) => (
                  <Badge key={r} variant="secondary" title={git?.[r]?.branch || undefined}>
                    {r}
                    {git?.[r]?.branch && <span className="ml-1 font-normal text-muted-foreground">{git[r].branch}</span>}
                    {gitSummary(git?.[r]) && <span className="ml-1 font-normal text-muted-foreground">{gitSummary(git?.[r])}</span>}
                  </Badge>
                ))}
              </div>
            ) : (
              <span className="text-muted-foreground">none</span>
            )}
          </Detail>
          {!!workspace.urls?.length && (
            <Detail label="urls">
              <div className="flex flex-col">
                {workspace.urls.map((u) => (
                  <ExtLink key={u} href={u} tab title={u} className="-mx-1.5 truncate rounded-md px-1.5 py-1 text-primary hover:bg-accent hover:underline">
                    {workspace.url_titles?.[u] || u}
                  </ExtLink>
                ))}
              </div>
            </Detail>
          )}
          {!!workspace.extra_dirs.length && <Detail label="extra dirs">{workspace.extra_dirs.join(', ')}</Detail>}
        </dl>
      )}

      <TableSection
        id="workspace"
        title="linked issues"
        shown={issues ? count : undefined}
        hidden={total - count}
        actions={
          <>
            {(
              [
                ['jira', data.data?.fetched_at, data.refreshJira, data.refreshingJira],
                ['prs', data.data?.prs_fetched_at, data.refreshPrs, data.refreshingPrs],
              ] as const
            ).map(([part, at, refresh, refreshing]) => (
              <Fragment key={part}>
                <Age at={at} />
                <Button
                  variant="ghost"
                  size="sm"
                  className="text-muted-foreground"
                  aria-label={`refresh ${part}`}
                  onClick={refresh}
                  // one at a time, so neither answer overwrites the other's
                  disabled={data.refreshingJira || data.refreshingPrs}
                >
                  <RefreshCw className={cn(refreshing && 'animate-spin')} />
                  {part}
                </Button>
              </Fragment>
            ))}
          </>
        }
        toolbar={
          issues && (
            <TreeFilters projects={data.data?.projects} statuses={data.data?.statuses} picks={picks} onChange={setPicks} />
          )
        }
      >
        {!issues || !issues.length ? (
          <SectionState loading={data.isPending} error={error} empty="no Jira issue is linked to this workspace" />
        ) : (
          <>
            {data.data?.pr_error && (
              <p className="px-3 pb-2 text-xs text-destructive">your PRs couldn't be read: {data.data.pr_error}</p>
            )}
            <IssueList shown={shown} />
          </>
        )}
      </TableSection>
      <p className="flex items-center gap-1 text-xs text-muted-foreground">
        <ExternalLink className="size-3" />
        PRs shown are the open ones you authored that name a linked issue or one under it, as of the last prs
        refresh.
      </p>

      {editing && workspace && (
        <EditWorkspaceDialog
          key={workspace.dir}
          workspace={workspace}
          onClose={() => {
            setEditing(false)
            data.refreshJira()
          }}
        />
      )}
      {sessions && <SessionsDialog key={name} workspace={name} onClose={() => setSessions(false)} />}
    </div>
  )
}
