import { useEffect, useState } from 'react'
import { Code, FolderOpen, MessagesSquare, Pencil, Pin, RefreshCcwDot, Trash2 } from 'lucide-react'

import { Link } from 'react-router'

import { ConfirmButton } from '@/components/ConfirmButton'
import { EditWorkspaceDialog } from '@/components/EditWorkspaceDialog'
import { SessionsDialog } from '@/components/SessionsDialog'
import { SectionState, TableSection } from '@/components/TableSection'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { useAction, useAgents, useGit, usePinned, useSyncStatus, useTable } from '@/hooks/queries'
import { api, type AgentState, type GitState, type Workspace } from '@/lib/api'

const AGENT_DOT = { 'needs-you': 'bg-amber-500', working: 'bg-emerald-500 animate-pulse', idle: 'bg-muted-foreground/40' }
const AGENT_LABEL = { 'needs-you': 'needs you', working: 'working', idle: 'idle' }

// What the agents in the workspace's open cmux workspace are doing; nothing when it isn't open
function AgentCell({ agent }: { agent?: AgentState }) {
  if (!agent) return null
  return (
    <span className="flex items-center gap-1.5 text-xs text-muted-foreground" title={agent.reason ?? undefined}>
      <span className={`size-2 rounded-full ${AGENT_DOT[agent.state]}`} />
      {AGENT_LABEL[agent.state]}
    </span>
  )
}

// What a checkout has to push or save, e.g. "3± ↑2 ↓1"; nothing when it is clean and level
function gitSummary(g?: GitState) {
  if (!g) return ''
  return [g.changed ? `${g.changed}±` : '', g.ahead ? `↑${g.ahead}` : '', g.behind ? `↓${g.behind}` : '']
    .filter(Boolean)
    .join(' ')
}

// The workspaces in ws.dir; clicking one opens it, as `ws open` does; sessions lists its claude sessions;
// edit changes its repos, extra dirs, and description
export function WorkspaceTable() {
  const data = useTable('workspaces')
  const agents = useAgents()
  const git = useGit()
  const open = useAction(api.openWorkspace)
  const pins = usePinned()
  const sync = useSyncStatus()
  const { mutate: syncQuietly } = sync
  // the page's own syncs: when it loads, and after opening a workspace, which may start one
  useEffect(() => syncQuietly(true), [syncQuietly])
  const openWorkspace = (dir: string) => open.mutate([dir], { onSuccess: () => syncQuietly(true) })
  const vscode = useAction(api.openVscode)
  const remove = useAction(api.deleteWorkspace, ['workspaces', 'jira'])
  const [sessionsFor, setSessionsFor] = useState<string | null>(null)
  const [editing, setEditing] = useState<Workspace | null>(null)
  const rows = data.data?.rows ?? null
  return (
    <TableSection
      id="workspaces"
      title="workspaces"
      shown={rows?.length}
      onRefresh={data.refresh}
      refreshing={data.refreshing}
      actions={
        <Button
          variant="ghost"
          size="sm"
          className="text-muted-foreground"
          title="show each open workspace's Jira status in cmux"
          onClick={() => sync.mutate(false)}
          disabled={sync.isPending}
        >
          <RefreshCcwDot className={sync.isPending ? 'animate-spin' : undefined} />
          sync status
        </Button>
      }
    >
      {!rows || !rows.length ? (
        <SectionState
          loading={data.isPending}
          error={data.error?.message ?? (data.data?.error && `workspaces: ${data.data.error}`)}
          empty="no workspaces"
        />
      ) : (
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>name</TableHead>
              <TableHead>agent</TableHead>
              <TableHead>issue</TableHead>
              <TableHead>description</TableHead>
              <TableHead>repos</TableHead>
              <TableHead>extra</TableHead>
              <TableHead />
            </TableRow>
          </TableHeader>
          <TableBody>
            {rows.map((w) => (
              <TableRow
                key={w.dir}
                data-nav-row
                className="cursor-pointer"
                onClick={(e) => {
                  if (!(e.target as HTMLElement).closest('button'))
                    openWorkspace(w.dir)
                }}
              >
                <TableCell className="font-medium">
                  <Link to={`/workspaces/${encodeURIComponent(w.dir)}`} className="hover:underline" onClick={(e) => e.stopPropagation()}>
                    {w.dir}
                  </Link>
                </TableCell>
                <TableCell>
                  <AgentCell agent={agents[w.short_name || w.issue_name || w.dir]} />
                </TableCell>
                <TableCell className="max-w-56 truncate text-muted-foreground">
                  {w.issues?.length ? <span className="mr-1 font-mono text-xs">{w.issues.join(', ')}</span> : null}
                  {w.issue_name}
                </TableCell>
                <TableCell className="max-w-72 truncate text-muted-foreground">{w.description}</TableCell>
                <TableCell>
                  <div className="flex flex-wrap gap-1">
                    {w.repos.map((r) => {
                      const g = git[w.dir]?.[r]
                      return (
                        <Badge key={r} variant="secondary" title={g?.branch || undefined}>
                          {r}
                          {gitSummary(g) && <span className="ml-1 font-normal text-muted-foreground">{gitSummary(g)}</span>}
                        </Badge>
                      )
                    })}
                  </div>
                </TableCell>
                <TableCell className="text-xs text-muted-foreground">{w.extra_dirs.join(', ')}</TableCell>
                <TableCell className="text-right whitespace-nowrap">
                  <Button
                    size="xs"
                    variant={pins.pinned.includes(w.dir) ? 'secondary' : 'outline'}
                    className="mr-1"
                    aria-pressed={pins.pinned.includes(w.dir)}
                    aria-label={`${pins.pinned.includes(w.dir) ? 'unpin' : 'pin'} ${w.dir}`}
                    title="pin to the dock"
                    onClick={() => pins.toggle(w.dir)}
                  >
                    <Pin />
                    {pins.pinned.includes(w.dir) ? 'pinned' : 'pin'}
                  </Button>
                  <Button size="xs" variant="outline" className="mr-1" onClick={() => vscode.mutate([w.dir])}>
                    <Code />
                    vscode
                  </Button>
                  <Button size="xs" variant="outline" className="mr-1" onClick={() => setEditing(w)}>
                    <Pencil />
                    edit
                  </Button>
                  <Button size="xs" variant="outline" className="mr-1" onClick={() => setSessionsFor(w.dir)}>
                    <MessagesSquare />
                    sessions
                  </Button>
                  <Button size="xs" variant="outline" data-nav-primary onClick={() => openWorkspace(w.dir)}>
                    <FolderOpen />
                    open
                  </Button>
                  <ConfirmButton
                    size="xs"
                    variant="ghost"
                    className="ml-1 text-destructive"
                    disabled={remove.isPending}
                    aria-label={`delete ${w.dir}`}
                    title={`Delete workspace ${w.dir}?`}
                    description={
                      w.repos.length
                        ? `This deletes the folder, its clones of ${w.repos.join(', ')} with any unpushed work, its saved cmux layout, and its claude sessions.`
                        : 'This deletes the folder, its saved cmux layout, and its claude sessions.'
                    }
                    confirm="delete"
                    onConfirm={() => remove.mutate([w.dir])}
                  >
                    <Trash2 />
                  </ConfirmButton>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      )}
      {editing && <EditWorkspaceDialog key={editing.dir} workspace={editing} onClose={() => setEditing(null)} />}
      {sessionsFor && <SessionsDialog key={sessionsFor} workspace={sessionsFor} onClose={() => setSessionsFor(null)} />}
    </TableSection>
  )
}
