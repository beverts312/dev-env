import { useEffect } from 'react'
import { useMutation, useQuery, useQueryClient, type QueryKey, type UseQueryOptions } from '@tanstack/react-query'
import { toast } from 'sonner'

import { api, prName, type AgentState, type GitState, type Done, type FolderRoot, type Pr, type PrViewId, type TableId } from '@/lib/api'
import { toggleHidden } from '@/lib/filters'
import { readPersistent, usePersistent, writePersistent } from '@/lib/store'

// A query for data the server keeps on disk until asked for fresh: refresh asks, and the answer replaces
// what the query holds. Other windows pick it up the next time they read.
function useKept<T>(options: Pick<UseQueryOptions<T, Error>, 'queryKey' | 'enabled' | 'placeholderData'> & {
  fetch: (refresh: boolean) => Promise<T>
}) {
  const qc = useQueryClient()
  const { fetch, ...rest } = options
  const query = useQuery({ ...rest, queryFn: () => fetch(false) })
  const refresh = useMutation({
    mutationFn: () => fetch(true),
    onSuccess: (data) => qc.setQueryData(options.queryKey, data),
    onError: (e) => toast.error(e.message),
  })
  return { ...query, refresh: () => refresh.mutate(), refreshing: refresh.isPending }
}

const PR_TABLES: TableId[] = ['mine', 'review', 'team']

export const tableKey = (table: TableId) => ['table', table] as const

// A table as the server has it: reading it doesn't fetch a PR table from GitHub; refresh does
export function useTable<T extends TableId>(table: T) {
  const qc = useQueryClient()
  const query = useQuery({ queryKey: tableKey(table), queryFn: () => api.table(table) })
  // part rereads only the Jira tree's issues or its PRs
  const refresh = useMutation({
    mutationFn: (part?: 'jira' | 'prs') => api.table(table, true, part),
    onSuccess: (data) => qc.setQueryData(tableKey(table), data),
    onError: (e) => toast.error(e.message),
  })
  return {
    ...query,
    refresh: () => refresh.mutate(undefined),
    refreshPart: (part: 'jira' | 'prs') => refresh.mutate(part),
    refreshing: refresh.isPending,
    refreshingPart: refresh.isPending ? (refresh.variables ?? null) : null,
  }
}

// What the agents in each open cmux workspace are doing, by workspace name, reread every few
// seconds while the page is showing
export function useAgents(): Record<string, AgentState> {
  const query = useQuery({ queryKey: ['agents'], queryFn: api.agents, refetchInterval: 5000 })
  return query.data?.agents ?? {}
}

// The git state of each workspace's checkouts, by workspace dir then repo, reread every half minute
export function useGit(): Record<string, Record<string, GitState>> {
  const query = useQuery({ queryKey: ['git'], queryFn: api.git, refetchInterval: 30000 })
  return query.data?.git ?? {}
}

// Shows each open workspace's Jira status in cmux's sidebar. Called with quiet it says nothing,
// for the syncs the page does itself.
export function useSyncStatus() {
  return useMutation({
    mutationFn: (_quiet?: boolean) => api.syncWorkspaces(),
    onSuccess: (done, quiet) => {
      if (!quiet) toast.success(done.message)
    },
    onError: (e, quiet) => {
      if (!quiet) toast.error(e.message)
    },
  })
}

export function useMeta() {
  return useQuery({ queryKey: ['meta'], queryFn: api.meta, staleTime: Infinity })
}

// The PRs hidden on a PR table, kept by the server on disk. Names hidden before then, in the
// browser's filters, are moved over the first time the table has none
export function useHidden(table: PrViewId) {
  const qc = useQueryClient()
  const key = ['hidden', table] as const
  const query = useQuery({
    queryKey: key,
    queryFn: async () => {
      const { prs } = await api.hidden(table)
      const filtersKey = `be.filters.${table}`
      const old = readPersistent<{ hidden?: string[] }>(filtersKey, {})
      if (!old.hidden) return prs
      const { hidden, ...rest } = old
      const merged = [...new Set([...prs, ...hidden])]
      const saved = merged.length === prs.length ? prs : (await api.setHidden(table, merged)).prs
      writePersistent(filtersKey, rest)
      return saved
    },
  })
  const save = useMutation({
    mutationFn: (prs: string[]) => api.setHidden(table, prs),
    onMutate: (prs) => qc.setQueryData(key, prs),
    onSuccess: (data) => qc.setQueryData(key, data.prs),
    onError: (e) => {
      toast.error(e.message)
      void qc.invalidateQueries({ queryKey: key })
    },
  })
  const hidden = query.data ?? []
  return {
    hidden,
    toggle: (p: Pr) => save.mutate(toggleHidden(hidden, p)),
    hideAll: (prs: Pr[]) => save.mutate([...new Set([...hidden, ...prs.map(prName)])]),
  }
}

// The PRs starred from your PRs or reviews, kept by the browser as they last looked, so the
// starred table draws without waiting on GitHub
export function useStarred() {
  const [starred, setStarred] = usePersistent<Pr[]>('be.starred', [])
  const isStarred = (p: Pr) => starred.some((s) => prName(s) === prName(p))
  const toggle = (p: Pr) =>
    setStarred((prev) =>
      prev.some((s) => prName(s) === prName(p)) ? prev.filter((s) => prName(s) !== prName(p)) : // your PR's actions are the my PRs page's; the starred table only reviews
          [...prev, { ...p, actions: undefined }],
    )
  return { starred, isStarred, toggle }
}

// The starred PRs, reread from GitHub when the table shows and on refresh: merged ones are unstarred,
// the rest saved as they are now
export function useStarredTable() {
  const [starred, setStarred] = usePersistent<Pr[]>('be.starred', [])
  const names = starred.map(prName).sort()
  const query = useQuery({
    queryKey: ['starred', names],
    queryFn: async () => {
      const data = await api.starred(names)
      if (data.rows) {
        const fresh = new Map(data.rows.map((p) => [prName(p), p]))
        // stars changed while this was asked keep theirs
        setStarred((prev) =>
          prev.filter((p) => !data.merged.includes(prName(p))).map((p) => ({ ...p, ...fresh.get(prName(p)) })),
        )
      }
      return data
    },
    enabled: names.length > 0,
    // the key changes as the fresh rows are saved; keep showing the last answer meanwhile
    placeholderData: (prev) => prev,
  })
  return {
    rows: starred,
    error: query.error?.message ?? (query.data?.error && `github: ${query.data.error}`) ?? null,
    refresh: () => void query.refetch(),
    refreshing: query.isFetching,
  }
}

// The reviews page's agent: the one last picked, else --agent or pr.agent
export function useAgent(): [string, (agent: string) => void] {
  const meta = useMeta()
  const [saved, setSaved] = usePersistent<string>('be.agent', '')
  const agents = meta.data?.agents ?? ['claude', 'cursor']
  return [agents.includes(saved) ? saved : (meta.data?.agent ?? 'claude'), setSaved]
}

// An action that toasts what happened, then rereads the tables (or other queries) it changes
export function useAction<A extends unknown[]>(
  run: (...args: A) => Promise<Done>,
  changes: (TableId | QueryKey)[] = [],
) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (args: A) => run(...args),
    onSuccess: (done) => toast.success(done.message),
    onError: (e) => toast.error(e.message),
    onSettled: () =>
      Promise.all(
        changes.map((c) => qc.invalidateQueries({ queryKey: typeof c === 'string' ? tableKey(c) : c })),
      ),
  })
}

export const todosKey = ['todos'] as const

// The todos, read afresh from their files; with done, the done ones too
export function useTodos(done = false) {
  return useQuery({ queryKey: [...todosKey, done], queryFn: () => api.todos(done) })
}

// A Jira feature's tree from Jira and GitHub, kept until refreshed
export function useFeature(key: string) {
  return useKept({ queryKey: ['feature', key], fetch: (r) => api.feature(key, r) })
}

// A workspace's details and linked issue tree, kept until refreshed. Its issues and your PRs are
// refreshed apart; reading it never fetches PRs from GitHub
export function useWorkspaceJira(name: string) {
  const qc = useQueryClient()
  const queryKey = ['workspace-jira', name]
  const query = useQuery({ queryKey, queryFn: () => api.workspaceJira(name) })
  const useRefresh = (part: 'jira' | 'prs') =>
    useMutation({
      mutationFn: () => api.workspaceJira(name, part),
      onSuccess: (data) => qc.setQueryData(queryKey, data),
      onError: (e) => toast.error(e.message),
    })
  const jira = useRefresh('jira')
  const prs = useRefresh('prs')
  return {
    ...query,
    refreshJira: () => jira.mutate(),
    refreshingJira: jira.isPending,
    refreshPrs: () => prs.mutate(),
    refreshingPrs: prs.isPending,
  }
}

export const peopleKey = ['people'] as const

// The people in people.dir/details.yml, read afresh from the file
export function usePeople() {
  return useQuery({ queryKey: peopleKey, queryFn: api.people })
}

export function usePerson(key: string) {
  return useQuery({ queryKey: [...peopleKey, key], queryFn: () => api.person(key) })
}

// The folders in notes.dir or obsidian.dir, read when the top bar's new session menu opens
export function useFolders(root: FolderRoot, enabled: boolean) {
  return useQuery({ queryKey: ['folders', root], queryFn: () => api.folders(root), enabled })
}

// The repos in the work org, for the workspace dialogs' autocomplete
export function useRepos() {
  return useQuery({ queryKey: ['repos'], queryFn: api.repos, staleTime: 5 * 60_000 })
}

export const sessionsKey =(workspace: string) => ['sessions', workspace] as const

// The claude sessions run in a workspace, read afresh from their transcripts
export function useSessions(workspace: string) {
  return useQuery({ queryKey: sessionsKey(workspace), queryFn: () => api.workspaceSessions(workspace) })
}

// Plan usage, on the usage page and the reviews page's agent picker; kept until refreshed
export function useClaudeUsage() {
  return useKept({ queryKey: ['claude-usage'], fetch: api.claudeUsage })
}

export function useCursorUsage() {
  return useKept({ queryKey: ['cursor-usage'], fetch: api.cursorUsage })
}

// A day's events, in the browser's time zone, kept until refreshed
export function useCalendar(day: string) {
  const tz = Intl.DateTimeFormat().resolvedOptions().timeZone
  return useKept({
    queryKey: ['calendar', day, tz],
    fetch: (r) => api.calendar(day, tz, r),
    // keep showing the last day while the next loads
    placeholderData: (prev) => prev,
  })
}

export const mailKey = ['mail']

export function useMail(q: string) {
  return useKept({
    queryKey: [...mailKey, 'list', q],
    fetch: (r) => api.mail(q, r),
    placeholderData: (prev) => prev,
  })
}

export function useMailThread(id: string | null) {
  return useKept({
    queryKey: [...mailKey, 'thread', id],
    fetch: (r) => api.mailThread(id!, r),
    enabled: !!id,
  })
}

export function useMailActions() {
  return useQuery({ queryKey: [...mailKey, 'actions'], queryFn: api.mailActions, staleTime: Infinity })
}

export const skillPageKey = (name: string) => ['skill-page', name] as const
// how often a skill page is reread while its skill runs
const SKILL_RUN_EVERY = 3_000

export function useSkillPage(name: string) {
  return useQuery({
    queryKey: skillPageKey(name),
    queryFn: () => api.skillPage(name),
    refetchInterval: (q) => (q.state.data?.running ? SKILL_RUN_EVERY : false),
  })
}

// The workspaces pinned to the dock page, kept by the server on disk
export function usePinned() {
  const qc = useQueryClient()
  const key = ['pinned'] as const
  const query = useQuery({ queryKey: key, queryFn: api.pinnedWorkspaces })
  const save = useMutation({
    mutationFn: (dirs: string[]) => api.setPinnedWorkspaces(dirs),
    onMutate: (dirs) => qc.setQueryData(key, { dirs }),
    onSuccess: (data) => qc.setQueryData(key, data),
    onError: (e) => {
      toast.error(e.message)
      void qc.invalidateQueries({ queryKey: key })
    },
  })
  const pinned = query.data?.dirs ?? []
  return {
    pinned,
    toggle: (dir: string) => save.mutate(pinned.includes(dir) ? pinned.filter((d) => d !== dir) : [...pinned, dir]),
  }
}

// The shortcuts the dock page shows, from the shortcuts setting
export function useShortcuts() {
  return useQuery({ queryKey: ['shortcuts'], queryFn: api.shortcuts })
}

// Rereads a PR table when the server says its rows changed, which it does after refreshing one by itself,
// and every PR table when the stream reconnects, in case a change came while it was down. Mount it once.
export function useServerEvents() {
  const qc = useQueryClient()
  useEffect(() => {
    const source = new EventSource('/api/events')
    let opened = false
    source.onopen = () => {
      if (opened) for (const table of PR_TABLES) void qc.invalidateQueries({ queryKey: tableKey(table) })
      opened = true
    }
    source.onmessage = (e) => {
      try {
        const { table } = JSON.parse(e.data) as { table: TableId }
        void qc.invalidateQueries({ queryKey: tableKey(table) })
      } catch {
        // not an event of ours
      }
    }
    return () => source.close()
  }, [qc])
}
