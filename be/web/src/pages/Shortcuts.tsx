import type { ReactNode } from 'react'
import { toast } from 'sonner'
import {
  ChevronDown,
  ChevronRight,
  CircleDot,
  Copy,
  FolderOpen,
  ScrollText,
  Eye,
  EyeOff,
  Gem,
  Link as LinkIcon,
  NotebookPen,
  RefreshCw,
  Settings2,
  SquareTerminal,
} from 'lucide-react'

import { CalendarPane } from '@/components/CalendarPane'
import { NewSessionMenu } from '@/components/Layout'
import { Button } from '@/components/ui/button'
import { Age } from '@/components/Age'
import { ExtLink } from '@/components/ExtLink'
import { Checkbox } from '@/components/ui/checkbox'
import { todosKey, useAction, useAgent, useHidden, usePinned, useShortcuts, useTable, useTodos } from '@/hooks/queries'
import { api, prName, type Issue, type Pr, type PrTableId } from '@/lib/api'
import { usePersistent } from '@/lib/store'
import { cn } from '@/lib/utils'

// Your shortcuts as a narrow list of buttons, for a cmux dock (`be dock`) that shows the same
// links and commands in every workspace, after the top bar's new session menu, notes, obsidian and
// configs. Set the shortcuts with `be config set shortcuts.<label> <value>`.
export function Shortcuts() {
  const { data, isPending } = useShortcuts()
  const run = useAction(api.runShortcut)
  const notes = useAction(api.openNotes)
  const obsidian = useAction(api.openObsidian)
  const configs = useAction(api.openConfigs)
  const logs = useAction(api.openLogs)
  const openWorkspace = useAction(api.openWorkspace)
  const workspaces = useTable('workspaces')
  const { pinned } = usePinned()
  // pinned workspaces that still exist, in the order pinned
  const existing = new Set(workspaces.data?.rows?.map((w) => w.dir))
  const pinnedShown = pinned.filter((d) => existing.has(d))
  // what the dock calls a workspace: its short name, if set
  const label = (dir: string) => workspaces.data?.rows?.find((w) => w.dir === dir)?.short_name || dir
  // workspaces of issues that are in progress, whose buttons the toggle by the + shows or hides
  const [showActive, setShowActive] = usePersistent('be.dock.active', true)
  const jira = useTable('jira')
  const active = showActive ? activeWorkspaces(jira.data?.rows ?? [], existing).filter((a) => !pinnedShown.includes(a.dir)) : []
  const tools = [
    { name: 'notes', icon: <NotebookPen />, open: () => notes.mutate([]) },
    { name: 'obsidian', icon: <Gem />, open: () => obsidian.mutate([]) },
    { name: 'configs', icon: <Settings2 />, open: () => configs.mutate([]) },
  ]

  return (
    <div className="flex h-screen w-screen flex-col gap-1 overflow-y-auto bg-background p-1 text-xs text-foreground min-[140px]:p-2">
      <div className="grid grid-cols-2 gap-1">
        <div className="col-span-2 flex flex-wrap items-center gap-1">
          <NewSessionMenu />
          <Button
            variant="ghost"
            size="icon-sm"
            className="text-muted-foreground"
            aria-label={`${showActive ? 'hide' : 'show'} in-progress workspaces`}
            aria-pressed={showActive}
            title={`${showActive ? 'hide' : 'show'} workspaces with in-progress jiras`}
            onClick={() => setShowActive(!showActive)}
          >
            {showActive ? <Eye /> : <EyeOff />}
          </Button>
          <Button
            variant="ghost"
            size="icon-sm"
            className="text-muted-foreground"
            aria-label="be logs"
            title="tail be's server log"
            onClick={() => logs.mutate([])}
          >
            <ScrollText />
          </Button>
        </div>
        {tools.map((t) => (
          <Button
            key={t.name}
            size="sm"
            variant="outline"
            className="justify-center px-0 min-[140px]:justify-start min-[140px]:px-2.5"
            title={t.name}
            aria-label={t.name}
            onClick={t.open}
          >
            <span aria-hidden className="font-semibold uppercase min-[140px]:hidden">
              {t.name.charAt(0)}
            </span>
            <span aria-hidden className="hidden min-[140px]:contents">
              {t.icon}
            </span>
            <span className="hidden min-[140px]:inline">{t.name}</span>
          </Button>
        ))}
        {isPending && <p className="col-span-2 text-muted-foreground">loading…</p>}
        {data?.error && <p className="col-span-2 text-destructive">{data.error}</p>}
        {data && !data.error && data.shortcuts.length === 0 && (
          <p className="col-span-2 text-muted-foreground">
            no shortcuts yet: set one with <code>be config set shortcuts.docs https://…</code> or{' '}
            <code>be config set shortcuts.logs "$ tail -f app.log"</code>
          </p>
        )}
        {data?.shortcuts.map((s) => (
          <Button
            key={s.name}
            size="sm"
            variant="outline"
            className="justify-center px-0 min-[140px]:justify-start min-[140px]:px-2.5"
            title={`${s.name}: ${s.value}`}
            aria-label={s.name}
            onClick={() => run.mutate([s.name])}
          >
            {/* a narrow pane shows only the label's first letter */}
            <span aria-hidden className="font-semibold uppercase min-[140px]:hidden">
              {s.name.charAt(0)}
            </span>
            <span aria-hidden className="hidden min-[140px]:contents">
              {s.kind === 'url' ? <LinkIcon /> : <SquareTerminal />}
            </span>
            <span className="hidden min-[140px]:inline">{s.name}</span>
          </Button>
        ))}
        {active.map(({ dir, keys }) => (
          <Button
            key={`active:${dir}`}
            size="sm"
            variant="secondary"
            className="justify-center px-0 min-[140px]:justify-start min-[140px]:px-2.5"
            title={`open workspace ${dir} (${keys.join(', ')} in progress)`}
            aria-label={`open in-progress ${dir}`}
            onClick={() => openWorkspace.mutate([dir])}
          >
            <span aria-hidden className="font-semibold uppercase min-[140px]:hidden">
              {label(dir).charAt(0)}
            </span>
            <span aria-hidden className="hidden min-[140px]:contents">
              <CircleDot />
            </span>
            <span className="hidden min-[140px]:inline">{label(dir)}</span>
          </Button>
        ))}
        {pinnedShown.map((dir) => (
          <Button
            key={`pinned:${dir}`}
            size="sm"
            variant="secondary"
            className="justify-center px-0 min-[140px]:justify-start min-[140px]:px-2.5"
            title={`open workspace ${dir}`}
            aria-label={`open ${dir}`}
            onClick={() => openWorkspace.mutate([dir])}
          >
            <span aria-hidden className="font-semibold uppercase min-[140px]:hidden">
              {label(dir).charAt(0)}
            </span>
            <span aria-hidden className="hidden min-[140px]:contents">
              <FolderOpen />
            </span>
            <span className="hidden min-[140px]:inline">{label(dir)}</span>
          </Button>
        ))}
      </div>
      <DockSection title="calendar">
        <CalendarPane cmuxLinks compact />
      </DockSection>
      <PrListCompact table="mine" label="my prs" copyLinks />
      <PrListCompact table="review" label="direct reviews" onReview />
      <PrListCompact table="team" label="team reviews" onReview />
      <DockSection title="todos">
        <TodosCompact />
      </DockSection>
    </div>
  )
}

// The existing workspaces holding an in-progress issue of yours in the Jira tree, with those issues' keys
function activeWorkspaces(rows: Issue[], existing: Set<string>) {
  const found = new Map<string, string[]>()
  const walk = (issues: Issue[]) => {
    for (const i of issues) {
      if (i.mine && i.category === 'indeterminate' && i.workspace && existing.has(i.workspace))
        found.set(i.workspace, [...(found.get(i.workspace) ?? []), i.key])
      walk(i.children)
    }
  }
  walk(rows)
  return [...found].map(([dir, keys]) => ({ dir, keys }))
}

const DOT: Record<string, string> = {
  pass: 'bg-emerald-500',
  fail: 'bg-red-500',
  pending: 'bg-amber-500',
}

// A PR table as one line each, a dot and the title, for the narrow dock: the ready PRs with passing
// checks, not hidden on that table's page. A review table also leaves out ones already approved and
// gets a review button on each. Reads what the server kept; the refresh button fetches from GitHub.
function PrListCompact({
  table,
  label,
  onReview = false,
  copyLinks = false,
}: {
  table: PrTableId
  label: string
  onReview?: boolean
  copyLinks?: boolean
}) {
  const data = useTable(table)
  const { hidden } = useHidden(table)
  const [agent] = useAgent()
  const review = useAction((p: Pr) => api.review(p.repo, p.number, agent))
  const rows = (data.data?.rows ?? []).filter(
    (p) => !p.renovate && !p.draft && p.checks === 'pass' && !hidden.includes(prName(p)) && (!onReview || !p.approved),
  )
  const error = data.error?.message ?? (data.data?.error && `github: ${data.data.error}`)
  // the shown PRs' links, one a line, onto the clipboard
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(rows.map((p) => p.url).join('\n'))
      toast.success(`copied ${rows.length} link${rows.length === 1 ? '' : 's'}`)
    } catch (e) {
      toast.error(e instanceof Error ? e.message : String(e))
    }
  }
  const aside = (
    <>
      <span className="text-muted-foreground">{data.data?.rows ? rows.length : ''}</span>
      {copyLinks && (
        <Button
          size="icon-xs"
          variant="ghost"
          aria-label={`copy ${label} links`}
          title="copy links"
          onClick={copy}
          disabled={!rows.length}
        >
          <Copy />
        </Button>
      )}
      <Button
        size="icon-xs"
        variant="ghost"
        aria-label={`refresh ${label}`}
        onClick={data.refresh}
        disabled={data.refreshing}
      >
        <RefreshCw className={cn(data.refreshing && 'animate-spin')} />
      </Button>
      <Age at={data.data?.fetched_at} className="text-muted-foreground" />
    </>
  )
  return (
    <DockSection title={label} aside={aside}>
      <section aria-label={label} className="rounded-xl border bg-card text-card-foreground shadow-xs">
        {error ? (
          <p className="p-2 text-destructive">{error}</p>
        ) : !data.data?.rows ? (
          <p className="p-2 text-muted-foreground">{data.isPending ? 'loading…' : 'refresh to load'}</p>
        ) : !rows.length ? (
          <p className="p-2 text-muted-foreground">{data.data.empty ?? 'no ready prs'}</p>
        ) : (
          <ul className="divide-y">
            {rows.map((p) => (
              <li key={prName(p)} className="flex items-start gap-1.5 px-2 py-1">
                <span
                  aria-label={`checks ${p.checks}`}
                  title={p.checks}
                  className={cn('mt-1 size-2 shrink-0 rounded-full bg-muted-foreground', DOT[p.checks])}
                />
                <ExtLink
                  tab
                  href={p.url}
                  title={`${prName(p)}: ${p.title}`}
                  className="min-w-0 flex-1 break-words hover:underline"
                >
                  {p.title}
                </ExtLink>
                {onReview && (
                  <Button
                    size="xs"
                    variant="outline"
                    aria-label={`review ${prName(p)}`}
                    onClick={() => review.mutate([p])}
                  >
                    review
                  </Button>
                )}
              </li>
            ))}
          </ul>
        )}
      </section>
    </DockSection>
  )
}

// A titled section of the dock that folds away, open to begin with, and remembered across refreshes. Folded, it's just its title.
function DockSection({ title, aside, children }: { title: string; aside?: ReactNode; children: ReactNode }) {
  const [folded, setFolded] = usePersistent(`be.dock.folded.${title}`, false)
  const open = !folded
  const Chevron = open ? ChevronDown : ChevronRight
  return (
    <div className="mt-1 flex flex-col gap-1">
      <div className="flex items-center gap-1">
        <button
          type="button"
          aria-expanded={open}
          aria-label={`${open ? 'collapse' : 'expand'} ${title}`}
          onClick={() => setFolded(open)}
          className="flex items-center gap-1 text-left font-semibold text-muted-foreground hover:text-foreground"
        >
          <Chevron className="size-3.5" aria-hidden />
          {title}
        </button>
        {aside}
      </div>
      {open && children}
    </div>
  )
}

// Your open todos as a name and a checkbox each; checking one off marks it done
function TodosCompact() {
  const data = useTodos()
  const done = useAction(api.doneTodo, [todosKey])
  const rows = data.data?.rows ?? null
  const error = data.error?.message ?? (data.data?.error && `todos: ${data.data.error}`)
  return (
    <section aria-label="todos" className="rounded-xl border bg-card text-card-foreground shadow-xs">
      {error ? (
        <p className="p-2 text-destructive">{error}</p>
      ) : !rows ? (
        <p className="p-2 text-muted-foreground">loading…</p>
      ) : !rows.length ? (
        <p className="p-2 text-muted-foreground">no todos</p>
      ) : (
        <ul className="divide-y">
          {rows.map((t) => (
            <li key={t.id} className="flex items-start gap-1.5 px-2 py-1">
              <Checkbox
                className="mt-0.5"
                checked={false}
                aria-label={`check off ${t.title}`}
                onCheckedChange={() => done.mutate([t.id])}
              />
              <span className={cn('min-w-0 break-words', t.overdue && 'text-destructive')} title={t.title}>
                {t.title}
              </span>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
