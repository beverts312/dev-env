import { useEffect, useMemo, useRef, useState } from 'react'
import { ExternalLink, FolderOpen, Gem, Maximize, Minimize, NotebookPen, Play, RefreshCw, Settings2, SquareCode, Trash2 } from 'lucide-react'
import { useSearchParams } from 'react-router'

import { CalendarPane } from '@/components/CalendarPane'
import { ExtLink } from '@/components/ExtLink'
import { ConfirmButton } from '@/components/ConfirmButton'
import { NewSessionMenu } from '@/components/Layout'
import { MultiFilter } from '@/components/MultiFilter'
import { UsageBar } from '@/components/UsageBar'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { sessionsKey, useAction, useAgent, useClaudeUsage, useCursorUsage, useSessions, useTable } from '@/hooks/queries'
import { ACTION_LABELS, api, prName, type Limit, type MineAction, type Pr, type Workspace } from '@/lib/api'
import { Age } from '@/components/Age'
import { CHECK_STYLES } from '@/lib/filters'
import { usePersistent } from '@/lib/store'
import { cn } from '@/lib/utils'

const TABS = [
  { id: 'reviews', label: 'Reviews' },
  { id: 'mine', label: 'My PRs' },
  { id: 'workspaces', label: 'Workspaces' },
  { id: 'day', label: 'Day' },
] as const
type TabId = (typeof TABS)[number]['id']

const when = (iso: string) =>
  new Date(iso).toLocaleString(undefined, { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' })

// A compact view for a small second screen (1280x480): your review requests, your PRs, and your
// workspaces with their sessions. It sits outside the Layout, so none of the page chrome takes room.
export function Mini() {
  const [params, setParams] = useSearchParams()
  const tab: TabId = TABS.find((t) => t.id === params.get('tab'))?.id ?? 'reviews'

  return (
    <div className="flex h-screen w-screen flex-col overflow-hidden bg-background text-xs text-foreground">
      <nav className="flex h-8 shrink-0 items-center gap-1 border-b px-2">
        {TABS.map((t) => (
          <Button
            key={t.id}
            size="xs"
            variant={t.id === tab ? 'secondary' : 'ghost'}
            aria-current={t.id === tab ? 'page' : undefined}
            onClick={() => setParams({ tab: t.id }, { replace: true })}
          >
            {t.label}
          </Button>
        ))}
        <div className="ml-auto flex items-center gap-1">
          <TopBarButtons />
          <FullscreenButton />
        </div>
      </nav>
      <main className="min-h-0 flex-1">
        {tab === 'reviews' && <Reviews />}
        {tab === 'mine' && <MinePrs />}
        {tab === 'workspaces' && <Workspaces />}
        {tab === 'day' && <Day />}
      </main>
    </div>
  )
}

// Toggles the page's fullscreen, which hides the browser's bars; the browser only allows it from a click
function FullscreenButton() {
  const [full, setFull] = useState(() => !!document.fullscreenElement)
  useEffect(() => {
    const sync = () => setFull(!!document.fullscreenElement)
    document.addEventListener('fullscreenchange', sync)
    return () => document.removeEventListener('fullscreenchange', sync)
  }, [])
  if (!document.fullscreenEnabled) return null
  return (
    <Button
      size="icon-xs"
      variant="ghost"
      className="text-muted-foreground"
      aria-label={full ? 'exit fullscreen' : 'fullscreen'}
      aria-pressed={full}
      onClick={() => void (full ? document.exitFullscreen() : document.documentElement.requestFullscreen())}
    >
      {full ? <Minimize /> : <Maximize />}
    </Button>
  )
}

// Which PRs to show by draft state: all, only ready ones, or only drafts
type DraftPick = 'all' | 'ready' | 'draft'
const DRAFT_PICKS: { id: DraftPick; label: string }[] = [
  { id: 'all', label: 'all' },
  { id: 'ready', label: 'not draft' },
  { id: 'draft', label: 'draft' },
]

const draftShown = (p: Pr, pick: DraftPick) => pick === 'all' || p.draft === (pick === 'draft')

// each tab keeps its own pick, apart from the main app's filters
const useDraftPick = (tab: 'reviews' | 'mine') => usePersistent<DraftPick>(`be.mini.draft.${tab}`, 'all')

function DraftControl({ pick, onChange }: { pick: DraftPick; onChange: (pick: DraftPick) => void }) {
  return (
    <div role="group" aria-label="draft" className="flex items-center gap-1">
      <span className="text-muted-foreground">draft</span>
      {DRAFT_PICKS.map((d) => (
        <Button
          key={d.id}
          size="xs"
          variant={d.id === pick ? 'default' : 'ghost'}
          aria-pressed={d.id === pick}
          onClick={() => onChange(d.id)}
        >
          {d.label}
        </Button>
      ))}
    </div>
  )
}

// A PR table as the server kept it. Only a table never fetched is fetched from GitHub, once; after that it's
// the refresh button's
function usePolled(table: 'review' | 'team' | 'mine') {
  const data = useTable(table)
  const first = useRef(true)
  const empty = data.isSuccess && data.data.rows === null && !data.data.error
  useEffect(() => {
    if (empty && first.current) {
      first.current = false
      data.refresh()
    }
  }, [empty, data])
  return data
}

function Reviews() {
  const direct = usePolled('review')
  const team = usePolled('team')
  const [agent] = useAgent()
  const review = useAction((p: Pr) => api.review(p.repo, p.number, agent))
  // one author filter for both columns, kept apart from the main app's filters
  const [authors, setAuthors] = usePersistent<string[]>('be.mini.authors', [])
  const [draft, setDraft] = useDraftPick('reviews')
  // every author in either table, noting how many PRs each has
  const options = useMemo(() => {
    const counts = new Map<string, number>()
    for (const p of [...(direct.data?.rows ?? []), ...(team.data?.rows ?? [])])
      if (!p.renovate) counts.set(p.author, (counts.get(p.author) ?? 0) + 1)
    // a picked author with no PRs now stays listed, so it can be unpicked
    for (const a of authors) if (!counts.has(a)) counts.set(a, 0)
    return [...counts].sort(([a], [b]) => a.localeCompare(b)).map(([value, n]) => ({ value, note: String(n) }))
  }, [direct.data, team.data, authors])

  return (
    <div className="flex h-full flex-col">
      <div className="flex h-8 shrink-0 items-center gap-2 border-b px-2">
        <MultiFilter label="author" options={options} picked={authors} onChange={setAuthors} />
        <DraftControl pick={draft} onChange={setDraft} />
      </div>
      <div className="grid min-h-0 flex-1 grid-cols-2 grid-rows-1 divide-x">
        <PrColumn title="Direct" data={direct} authors={authors} draft={draft} onReview={(p) => review.mutate([p])} />
        <PrColumn title="Team" data={team} authors={authors} draft={draft} onReview={(p) => review.mutate([p])} />
      </div>
    </div>
  )
}

function MinePrs() {
  const data = usePolled('mine')
  const act = useAction((action: MineAction, p: Pr) => api.mineAction(action, p.repo, p.number), ['mine'])
  const [draft, setDraft] = useDraftPick('mine')
  return (
    <div className="flex h-full flex-col">
      <div className="flex h-8 shrink-0 items-center gap-2 border-b px-2">
        <DraftControl pick={draft} onChange={setDraft} />
      </div>
      <div className="min-h-0 flex-1">
        <PrColumn title="My PRs" data={data} draft={draft} onAct={(action, p) => act.mutate([action, p])} />
      </div>
    </div>
  )
}

type PrData = ReturnType<typeof useTable<'review' | 'team' | 'mine'>>

// One scrolling list of PRs: its title and count, then a dense row for each
function PrColumn({
  title,
  data,
  authors = [],
  draft = 'all',
  onReview,
  onAct,
}: {
  title: string
  data: PrData
  // shows only the PRs by these authors; none shows all
  authors?: string[]
  draft?: DraftPick
  onReview?: (p: Pr) => void
  onAct?: (action: MineAction, p: Pr) => void
}) {
  // Renovate's PRs would fill a screen this small
  const rows = (data.data?.rows ?? []).filter((p) => !p.renovate && (!authors.length || authors.includes(p.author)) && draftShown(p, draft))
  const error = data.error?.message ?? (data.data?.error && `github: ${data.data.error}`)

  return (
    <section className="flex h-full min-w-0 flex-col">
      <header className="flex h-7 shrink-0 items-center gap-2 border-b px-2">
        <span className="font-medium">{title}</span>
        <span className="text-muted-foreground">{data.data?.rows ? rows.length : ''}</span>
        <Age at={data.data?.fetched_at} className="ml-auto text-muted-foreground" />
        <Button
          size="icon-xs"
          variant="ghost"
          aria-label={`refresh ${title}`}
          onClick={data.refresh}
          disabled={data.refreshing}
        >
          <RefreshCw className={cn(data.refreshing && 'animate-spin')} />
        </Button>
      </header>
      <div className="min-h-0 flex-1 overflow-y-auto">
        {error ? (
          <p className="p-2 text-destructive">{error}</p>
        ) : !data.data?.rows ? (
          <p className="p-2 text-muted-foreground">loading…</p>
        ) : !rows.length ? (
          <p className="p-2 text-muted-foreground">{data.data.empty ?? 'nothing here'}</p>
        ) : (
          <ul className="divide-y">
            {rows.map((p) => (
              <PrRow key={prName(p)} pr={p} onReview={onReview} onAct={onAct} />
            ))}
          </ul>
        )}
      </div>
    </section>
  )
}

function PrRow({
  pr,
  onReview,
  onAct,
}: {
  pr: Pr
  onReview?: (p: Pr) => void
  onAct?: (action: MineAction, p: Pr) => void
}) {
  return (
    <li className="flex items-center gap-2 px-2 py-1">
      <Badge variant="secondary" className={cn('shrink-0', CHECK_STYLES[pr.checks])}>
        {pr.checks}
      </Badge>
      <div className="min-w-0 flex-1">
        <div className="truncate" title={pr.title}>
          {pr.draft && <span className="mr-1 text-muted-foreground">[draft]</span>}
          {pr.title}
        </div>
        <div className="truncate text-muted-foreground">
          <ExtLink href={pr.url} className="inline-flex items-center gap-0.5 hover:underline">
            {prName(pr)}
            <ExternalLink className="size-2.5 opacity-60" />
          </ExtLink>
          {onReview && ` · ${pr.author}`}
          {` · ${pr.approvals} approval${pr.approvals === 1 ? '' : 's'}`}
        </div>
      </div>
      {onReview && (
        <Button size="xs" variant="outline" onClick={() => onReview(pr)}>
          review
        </Button>
      )}
      {pr.actions?.map((action) =>
        action === 'merge' ? (
          <ConfirmButton
            key={action}
            size="xs"
            title={`Merge ${prName(pr)}?`}
            description={pr.title}
            confirm="merge"
            onConfirm={() => onAct?.(action, pr)}
          >
            merge
          </ConfirmButton>
        ) : (
          <Button key={action} size="xs" variant="secondary" onClick={() => onAct?.(action, pr)}>
            {ACTION_LABELS[action]}
          </Button>
        ),
      )}
    </li>
  )
}

// The workspaces down the left; the chosen one's sessions fill the right half
function Workspaces() {
  const data = useTable('workspaces')
  const [params, setParams] = useSearchParams()
  const rows = data.data?.rows ?? []
  const selected = rows.find((w) => w.name === params.get('ws')) ?? rows[0]
  const open = useAction(api.openWorkspace)
  const vscode = useAction(api.openVscode)

  return (
    <div className="grid h-full grid-cols-2 grid-rows-1 divide-x">
      <section className="flex h-full min-w-0 flex-col">
        <header className="flex h-7 shrink-0 items-center gap-2 border-b px-2">
          <span className="font-medium">Workspaces</span>
          <span className="text-muted-foreground">{data.data?.rows ? rows.length : ''}</span>
        </header>
        <ul className="min-h-0 flex-1 divide-y overflow-y-auto">
          {rows.map((w) => (
            <WorkspaceRow
              key={w.name}
              ws={w}
              active={w.name === selected?.name}
              onSelect={() => setParams({ tab: 'workspaces', ws: w.name }, { replace: true })}
              onOpen={() => open.mutate([w.name])}
              onVscode={() => vscode.mutate([w.name])}
            />
          ))}
        </ul>
        {data.isPending && <p className="p-2 text-muted-foreground">loading…</p>}
        {data.data?.rows && !rows.length && <p className="p-2 text-muted-foreground">no workspaces</p>}
        {data.error && <p className="p-2 text-destructive">{data.error.message}</p>}
        {data.data?.error && <p className="p-2 text-destructive">{data.data.error}</p>}
      </section>
      {/* a key per workspace, so each loads its own sessions fresh */}
      {selected ? <SessionsPane key={selected.name} workspace={selected.name} /> : <div />}
    </div>
  )
}

function WorkspaceRow({
  ws,
  active,
  onSelect,
  onOpen,
  onVscode,
}: {
  ws: Workspace
  active: boolean
  onSelect: () => void
  onOpen: () => void
  onVscode: () => void
}) {
  return (
    <li className={cn('flex items-center gap-1 px-2 py-1', active && 'bg-muted')}>
      <button type="button" className="min-w-0 flex-1 text-left" aria-current={active} onClick={onSelect}>
        <div className="truncate font-medium">{ws.name}</div>
        <div className="truncate text-muted-foreground">{ws.description || ws.repos.join(', ')}</div>
      </button>
      <Button size="icon-xs" variant="ghost" aria-label={`open ${ws.name}`} title="open in cmux" onClick={onOpen}>
        <FolderOpen />
      </Button>
      <Button size="icon-xs" variant="ghost" aria-label={`vscode ${ws.name}`} title="open in VS Code" onClick={onVscode}>
        <SquareCode />
      </Button>
    </li>
  )
}

// The claude sessions run in a workspace: resume one in its cmux workspace, or delete its transcript
function SessionsPane({ workspace }: { workspace: string }) {
  const data = useSessions(workspace)
  const resume = useAction(api.resumeSession)
  const remove = useAction(api.deleteSession, [sessionsKey(workspace)])
  const sessions = data.data?.sessions
  const busy = resume.isPending || remove.isPending

  return (
    <section className="flex h-full min-w-0 flex-col">
      <header className="flex h-7 shrink-0 items-center gap-2 border-b px-2">
        <span className="font-medium">Sessions</span>
        <span className="truncate font-mono text-muted-foreground">{workspace}</span>
        <Button
          size="icon-xs"
          variant="ghost"
          className="ml-auto"
          aria-label="refresh sessions"
          onClick={() => void data.refetch()}
          disabled={data.isFetching}
        >
          <RefreshCw className={cn(data.isFetching && 'animate-spin')} />
        </Button>
      </header>
      <div className="min-h-0 flex-1 overflow-y-auto">
        {data.error ? (
          <p className="p-2 text-destructive">{data.error.message}</p>
        ) : !sessions ? (
          <p className="p-2 text-muted-foreground">loading…</p>
        ) : !sessions.length ? (
          <p className="p-2 text-muted-foreground">no sessions</p>
        ) : (
          <ul className="divide-y">
            {sessions.map((s) => (
              <li key={s.id} className="flex items-center gap-2 px-2 py-1">
                <div className="min-w-0 flex-1">
                  <div className="truncate font-medium" title={s.id}>
                    {s.subdir && (
                      <Badge variant="secondary" className="mr-1">
                        {s.subdir}
                      </Badge>
                    )}
                    {s.title}
                  </div>
                  <div className="truncate text-muted-foreground">
                    {when(s.updated)}
                    {s.last_prompt && s.last_prompt !== s.title && ` · ${s.last_prompt}`}
                  </div>
                </div>
                <Button
                  size="xs"
                  variant="outline"
                  disabled={busy}
                  aria-label={`resume ${s.title}`}
                  onClick={() => resume.mutate([workspace, s.id])}
                >
                  <Play />
                  resume
                </Button>
                <ConfirmButton
                  size="icon-xs"
                  variant="ghost"
                  className="text-destructive"
                  disabled={busy}
                  aria-label={`delete ${s.title}`}
                  title={`Delete ${s.title}?`}
                  description={`This deletes the transcript ${s.id}.jsonl; the session can't be resumed after.`}
                  confirm="delete"
                  onConfirm={() => remove.mutate([workspace, s.id])}
                >
                  <Trash2 />
                </ConfirmButton>
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  )
}

// The main app's top bar buttons for new sessions, notes, obsidian and configs
function TopBarButtons() {
  const notes = useAction(api.openNotes)
  const obsidian = useAction(api.openObsidian)
  const configs = useAction(api.openConfigs)
  return (
    <>
      <NewSessionMenu />
      <Button size="xs" variant="ghost" className="text-muted-foreground" onClick={() => notes.mutate([])}>
        <NotebookPen />
        notes
      </Button>
      <Button size="xs" variant="ghost" className="text-muted-foreground" onClick={() => obsidian.mutate([])}>
        <Gem />
        obsidian
      </Button>
      <Button size="xs" variant="ghost" className="text-muted-foreground" onClick={() => configs.mutate([])}>
        <Settings2 />
        configs
      </Button>
    </>
  )
}

// Your calendar and plan usage
function Day() {
  return (
    <div className="grid h-full min-h-0 grid-cols-2 grid-rows-1 divide-x">
      <div className="overflow-y-auto p-2">
        <CalendarPane cmuxLinks />
      </div>
      <div className="space-y-3 overflow-y-auto p-2">
        <UsageSection title="Claude" usage={useClaudeUsage()} />
        <UsageSection title="Cursor" usage={useCursorUsage()} />
      </div>
    </div>
  )
}

function UsageSection({
  title,
  usage,
}: {
  title: string
  usage: { data?: { limits: Limit[]; error: string | null }; error: Error | null; isPending: boolean }
}) {
  const error = usage.error?.message ?? usage.data?.error
  const limits = usage.data?.limits ?? []
  return (
    <section aria-label={title} className="space-y-1.5">
      <h2 className="font-medium">{title}</h2>
      {error ? (
        <p className="text-destructive">{error}</p>
      ) : usage.isPending ? (
        <p className="text-muted-foreground">loading…</p>
      ) : !limits.length ? (
        <p className="text-muted-foreground">no limits</p>
      ) : (
        limits.map((l) => (
          <div key={l.label} className="space-y-0.5">
            <div className="flex items-baseline justify-between gap-2">
              <span className="truncate">{l.label}</span>
              <span className="shrink-0 font-mono">{l.percent}%</span>
            </div>
            <UsageBar limit={l} thin />
            <div className="truncate text-muted-foreground">resets {l.resets}</div>
          </div>
        ))
      )}
    </section>
  )
}
