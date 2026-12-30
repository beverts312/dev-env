import { useMemo, useState } from 'react'
import { Link } from 'react-router'
import { ChevronRight, Code, UserPlus, FolderOpen, FolderPlus, GitPullRequest, GitPullRequestDraft, Play, Plus, RefreshCw } from 'lucide-react'

import { CloudIssueDialog } from '@/components/CloudIssueDialog'
import { ExtLink } from '@/components/ExtLink'
import { MultiFilter } from '@/components/MultiFilter'
import { SectionState, TableSection } from '@/components/TableSection'
import { WorkspaceDialog } from '@/components/WorkspaceDialog'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { useAction, useTable } from '@/hooks/queries'
import { api, prName, type Issue, type Pr } from '@/lib/api'
import { CHECK_STYLES, STATUS_STYLES, countTree, filterTree, isOverdue, overdueIssues, useTreePicks, type ShownIssue, type TreePicks } from '@/lib/filters'
import { usePersistent } from '@/lib/store'
import { cn } from '@/lib/utils'

// the issue type whose summary links to its page
const FEATURE = 'Feature'

// The Jira issues assigned to you, as `jira ls` nests them, each with its open PRs under it. Opening an issue opens its workspace,
// or offers to create one or link one; an issue with a workspace can open it in VS Code too. Your To Do issues with a
// workspace can also start work: a new pane there running claude in plan mode on the issue. A feature's summary opens its
// page. New cloud issue asks for a description and runs claude's /cloud-issue on it
export function IssueTree() {
  const data = useTable('jira')
  const [picks, setPicks] = useTreePicks()
  const [filing, setFiling] = useState(false)

  const issues = data.data?.rows ?? null
  const shown = useMemo(() => filterTree(issues ?? [], picks), [issues, picks])
  const total = issues ? countTree(issues) : 0
  const count = countTree(shown)

  const toolbar = issues && (
    <TreeFilters projects={data.data?.projects} statuses={data.data?.statuses} picks={picks} onChange={setPicks} />
  )

  return (
    <TableSection
      id="jira"
      title="jira issues"
      shown={issues ? count : undefined}
      hidden={total - count}
      updated={data.data?.fetched_at}
      actions={
        <>
          <Button variant="ghost" size="sm" className="text-muted-foreground" onClick={() => setFiling(true)}>
            <Plus />
            new cloud issue
          </Button>
          {(['jira', 'prs'] as const).map((part) => (
            <Button
              key={part}
              variant="ghost"
              size="sm"
              className="text-muted-foreground"
              onClick={() => data.refreshPart(part)}
              disabled={data.refreshing}
            >
              <RefreshCw className={cn(data.refreshingPart === part && 'animate-spin')} />
              refresh {part === 'prs' ? 'PRs' : 'jira'}
            </Button>
          ))}
        </>
      }
      toolbar={toolbar}
    >
      {!issues || !issues.length ? (
        <SectionState
          loading={data.isPending}
          error={data.error?.message ?? (data.data?.error && `jira: ${data.data.error}`)}
          empty="no open issues assigned to you"
        />
      ) : (
        <IssueList shown={shown} />
      )}
      {filing && <CloudIssueDialog onClose={() => setFiling(false)} />}
    </TableSection>
  )
}

// Your Jira issues past their due date, whatever the tree's filters say; nothing when there are none
export function OverdueIssues() {
  const data = useTable('jira')
  const shown = useMemo(() => overdueIssues(data.data?.rows ?? []), [data.data?.rows])
  if (!shown.length) return null
  return (
    <TableSection id="overdue" title="overdue" shown={shown.length} updated={data.data?.fetched_at}>
      <IssueList shown={shown} />
    </TableSection>
  )
}

// A Jira tree's filters: by project and status, to your issues only, and hiding the PRs
export function TreeFilters({
  projects = [],
  statuses = [],
  picks,
  onChange,
}: {
  projects?: { key: string; note: string }[]
  statuses?: string[]
  picks: TreePicks
  onChange: (picks: TreePicks) => void
}) {
  return (
    <>
      <MultiFilter
        label="projects"
        options={projects.map((p) => ({ value: p.key, note: p.note }))}
        picked={picks.project}
        onChange={(project) => onChange({ ...picks, project })}
      />
      <MultiFilter
        label="status"
        options={statuses.map((value) => ({ value }))}
        picked={picks.status}
        onChange={(status) => onChange({ ...picks, status })}
      />
      <label className="flex items-center gap-2 text-xs text-muted-foreground">
        <Checkbox checked={!!picks.mine} onCheckedChange={(on) => onChange({ ...picks, mine: on === true })} />
        assigned to me
      </label>
      <label className="flex items-center gap-2 text-xs text-muted-foreground">
        <Checkbox checked={!!picks.noPrs} onCheckedChange={(on) => onChange({ ...picks, noPrs: on === true })} />
        hide PRs
      </label>
    </>
  )
}

// The rows of a Jira tree, whose issues open, start work in or open in VS Code their workspaces, or create one
export function IssueList({ shown }: { shown: ShownIssue[] }) {
  const spaces = useTable('workspaces')
  const [closed, setClosed] = usePersistent<string[]>('be.tree.closed', [])
  const [creating, setCreating] = useState<Issue | null>(null)
  const open = useAction(api.openWorkspace)
  const start = useAction(api.startWork)
  const vscode = useAction(api.openVscode)
  const assign = useAction(api.assignIssue, ['jira'])

  const toggle = (key: string, on: boolean) =>
    setClosed((prev) => (on ? prev.filter((k) => k !== key) : [...prev.filter((k) => k !== key), key]))
  const openIssue = (issue: Issue) => {
    if (issue.workspace) open.mutate([issue.workspace])
    else setCreating(issue)
  }
  const startIssue = (issue: Issue) => start.mutate([issue.workspace, issue.key])
  const codeIssue = (issue: Issue) => vscode.mutate([issue.workspace])
  const assignIssue = (issue: Issue) => assign.mutate([issue.key])

  return (
    <>
      <ul className="py-1 text-sm" role="tree">
        {shown.map((node) => (
          <IssueNode
            key={node.issue.key}
            node={node}
            depth={0}
            closed={closed}
            onToggle={toggle}
            onOpen={openIssue}
            onStart={startIssue}
            onCode={codeIssue}
            onAssign={assignIssue}
          />
        ))}
      </ul>
      {creating && (
        <WorkspaceDialog
          key={creating.key}
          issue={creating}
          workspaces={(spaces.data?.rows ?? []).map((w) => w.dir)}
          onClose={() => setCreating(null)}
        />
      )}
    </>
  )
}

function IssueNode({
  node,
  depth,
  closed,
  onToggle,
  onOpen,
  onStart,
  onCode,
  onAssign,
  parentKey,
}: {
  node: ShownIssue
  depth: number
  closed: string[]
  onToggle: (key: string, open: boolean) => void
  onOpen: (issue: Issue) => void
  onStart: (issue: Issue) => void
  onCode: (issue: Issue) => void
  onAssign: (issue: Issue) => void
  parentKey?: string
}) {
  const { issue, context, children } = node
  const isOpen = !closed.includes(issue.key)
  const nested = children.length > 0 || issue.prs.length > 0
  const top = depth === 0
  const unassigned = !issue.mine && !issue.assignee
  const startable = issue.mine && issue.category === 'new' && !!issue.workspace
  const reveal = 'shrink-0 opacity-0 group-hover:opacity-100 group-data-[selected=true]:opacity-100 focus-visible:opacity-100'
  return (
    <li role="treeitem" aria-expanded={nested ? isOpen : undefined}>
      <div
        data-nav-row
        data-key={issue.key}
        data-parent-key={parentKey}
        onDoubleClick={(e) => {
          // the key links to Jira and the arrow collapses; neither opens a workspace
          if (!(e.target as HTMLElement).closest('a, button')) onOpen(issue)
        }}
        className={cn(
          'group flex min-w-0 items-center gap-2 py-1 pr-3 hover:bg-muted/50',
          context && 'opacity-50',
          !issue.mine && 'text-muted-foreground',
        )}
        style={{ paddingLeft: `${0.75 + depth * 1.25}rem` }}
      >
        {nested ? (
          <Button
            variant="ghost"
            size="icon-xs"
            data-nav-twist
            aria-expanded={isOpen}
            aria-label={`${isOpen ? 'collapse' : 'expand'} ${issue.key}`}
            onClick={() => onToggle(issue.key, !isOpen)}
          >
            <ChevronRight className={cn('transition-transform', isOpen && 'rotate-90')} />
          </Button>
        ) : (
          <span className="size-6 shrink-0" />
        )}
        <ExtLink
          data-nav-link
          href={issue.url}
          tab
          className="-mx-1 shrink-0 rounded px-1 py-0.5 font-mono text-xs text-primary hover:bg-accent hover:underline"
        >
          {issue.key}
        </ExtLink>
        <span className="shrink-0 text-xs text-muted-foreground">{issue.type}</span>
        <Badge variant="secondary" className={cn('shrink-0', STATUS_STYLES[issue.category])}>
          {issue.status}
        </Badge>
        {issue.type === FEATURE ? (
          <Link to={`/jira/${issue.key}`} className="truncate hover:underline" title={`open ${issue.key}'s page`}>
            {issue.summary}
          </Link>
        ) : (
          <span className="truncate">{issue.summary}</span>
        )}
        {isOverdue(issue) && (
          <Badge variant="destructive" className="shrink-0">
            due {issue.due}
          </Badge>
        )}
        {issue.workspace && (
          <Badge variant="outline" className="shrink-0" title={`workspace ${issue.workspace}`}>
            ws
          </Badge>
        )}
        {!issue.mine ? (
          <span className="shrink-0 text-xs italic">{issue.assignee || 'unassigned'}</span>
        ) : (
          top && issue.parent && <span className="shrink-0 text-xs text-muted-foreground">in {issue.parent}</span>
        )}
        {unassigned && (
          <Button variant="ghost" size="xs" className={cn('ml-auto', reveal)} onClick={() => onAssign(issue)}>
            <UserPlus />
            assign to me
          </Button>
        )}
        {startable && (
          <Button variant="ghost" size="xs" className={cn(!unassigned && 'ml-auto', reveal)} onClick={() => onStart(issue)}>
            <Play />
            start work
          </Button>
        )}
        {issue.workspace && (
          <Button variant="ghost" size="xs" className={cn(!startable && !unassigned && 'ml-auto', reveal)} onClick={() => onCode(issue)}>
            <Code />
            vscode
          </Button>
        )}
        <Button
          variant="ghost"
          size="xs"
          data-nav-primary
          className={cn(!startable && !unassigned && !issue.workspace && 'ml-auto', reveal)}
          onClick={() => onOpen(issue)}
        >
          {issue.workspace ? <FolderOpen /> : <FolderPlus />}
          {issue.workspace ? 'open workspace' : 'new workspace'}
        </Button>
      </div>
      {nested && isOpen && (
        <ul role="group">
          {children.map((child) => (
            <IssueNode
              key={child.issue.key}
              node={child}
              depth={depth + 1}
              closed={closed}
              onToggle={onToggle}
              onOpen={onOpen}
              onStart={onStart}
              onCode={onCode}
              onAssign={onAssign}
              parentKey={issue.key}
            />
          ))}
          {issue.prs.map((pr) => (
            <PrLeaf key={prName(pr)} pr={pr} depth={depth + 1} dim={context} parentKey={issue.key} />
          ))}
        </ul>
      )}
    </li>
  )
}

// an open PR under the issue its title, branch or body names
function PrLeaf({ pr, depth, dim, parentKey }: { pr: Pr; depth: number; dim: boolean; parentKey: string }) {
  const Icon = pr.draft ? GitPullRequestDraft : GitPullRequest
  return (
    <li role="treeitem">
      <div
        data-nav-row
        data-parent-key={parentKey}
        className={cn('flex min-w-0 items-center gap-2 py-1 pr-3 hover:bg-muted/50', dim && 'opacity-50')}
        style={{ paddingLeft: `${0.75 + depth * 1.25}rem` }}
      >
        <span className="flex size-6 shrink-0 items-center justify-center text-muted-foreground">
          <Icon className="size-3.5" />
        </span>
        <ExtLink
          data-nav-link
          href={pr.url}
          tab
          className="-mx-1 shrink-0 rounded px-1 py-0.5 font-mono text-xs text-primary hover:bg-accent hover:underline"
        >
          {prName(pr)}
        </ExtLink>
        <Badge variant="secondary" className={cn('shrink-0', CHECK_STYLES[pr.checks])}>
          {pr.checks}
        </Badge>
        {pr.draft && (
          <Badge variant="outline" className="shrink-0">
            draft
          </Badge>
        )}
        <span className="truncate">{pr.title}</span>
        <span className="ml-auto shrink-0 text-xs text-muted-foreground">
          {pr.approvals} approval{pr.approvals === 1 ? '' : 's'} · {pr.author}
        </span>
      </div>
    </li>
  )
}
