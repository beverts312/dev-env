import { useMemo } from 'react'
import { ArrowLeft, ExternalLink } from 'lucide-react'
import { Link, useParams } from 'react-router'

import { IssueList, TreeFilters } from '@/components/IssueTree'
import { SectionState, TableSection } from '@/components/TableSection'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { useAction, useAgent, useFeature } from '@/hooks/queries'
import { api, prName, type Issue, type Pr } from '@/lib/api'
import { CHECK_STYLES, STATUS_STYLES, countTree, filterTree, useTreePicks } from '@/lib/filters'
import { cn } from '@/lib/utils'

// A Jira feature: the tree of everything under it, done or not, and the open PRs naming it or any issue under it
export function Feature() {
  const { key = '' } = useParams()
  const data = useFeature(key)
  const [picks, setPicks] = useTreePicks('feature')
  const refresh = data.refresh

  const issues = data.data?.rows ?? null
  const feature = issues?.[0]
  const shown = useMemo(() => filterTree(issues ?? [], picks), [issues, picks])
  const total = issues ? countTree(issues) : 0
  const count = countTree(shown)
  const prs = useMemo(() => featurePrs(issues ?? []), [issues])
  const error = data.error?.message ?? (data.data?.error && `jira: ${data.data.error}`)

  return (
    <div className="space-y-4">
      <Button variant="ghost" size="sm" className="text-muted-foreground" asChild>
        <Link to="/">
          <ArrowLeft />
          home
        </Link>
      </Button>
      {feature && (
        <div className="flex min-w-0 flex-wrap items-center gap-2">
          <a
            href={feature.url}
            target="_blank"
            rel="noreferrer"
            className="inline-flex items-center gap-1 font-mono text-sm text-primary hover:underline"
          >
            {feature.key}
            <ExternalLink className="size-3 opacity-60" />
          </a>
          <Badge variant="secondary" className={cn(STATUS_STYLES[feature.category])}>
            {feature.status}
          </Badge>
          <h2 className="truncate text-lg font-semibold">{feature.summary}</h2>
          <span className="text-xs text-muted-foreground">{feature.assignee || 'unassigned'}</span>
        </div>
      )}
      {/* side by side once there's room, each scrolling sideways rather than squeezing the other */}
      <div className="grid items-start gap-4 lg:grid-cols-2 [&>*]:min-w-0">
        <TableSection
          id="feature"
          title="issues"
          shown={issues ? count : undefined}
          hidden={total - count}
          onRefresh={refresh}
          refreshing={data.refreshing}
          updated={data.data?.fetched_at}
          toolbar={
            issues && (
              <TreeFilters projects={data.data?.projects} statuses={data.data?.statuses} picks={picks} onChange={setPicks} />
            )
          }
        >
          {!issues ? <SectionState loading={data.isPending} error={error} /> : <IssueList shown={shown} />}
        </TableSection>
        <FeaturePrs prs={issues ? prs : null} loading={data.isPending} error={error} onRefresh={refresh} refreshing={data.refreshing} />
      </div>
    </div>
  )
}

// each open PR in the tree once, with the keys of the issues it names
type FeaturePr = { pr: Pr; keys: string[] }

function featurePrs(issues: Issue[]): FeaturePr[] {
  const found = new Map<string, FeaturePr>()
  const walk = (issue: Issue) => {
    for (const pr of issue.prs) {
      const row = found.get(prName(pr)) ?? { pr, keys: [] }
      row.keys.push(issue.key)
      found.set(prName(pr), row)
    }
    issue.children.forEach(walk)
  }
  issues.forEach(walk)
  return [...found.values()].sort((a, b) => prName(a.pr).localeCompare(prName(b.pr)))
}

function FeaturePrs({
  prs,
  loading,
  error,
  onRefresh,
  refreshing,
}: {
  prs: FeaturePr[] | null
  loading: boolean
  error?: string | null
  onRefresh: () => void
  refreshing: boolean
}) {
  const [agent] = useAgent()
  const review = useAction((p: Pr) => api.review(p.repo, p.number, agent))
  return (
    <TableSection id="feature-prs" title="open PRs" shown={prs?.length} onRefresh={onRefresh} refreshing={refreshing}>
      {!prs || !prs.length ? (
        <SectionState loading={loading} error={error} empty="no open PRs name this feature or its issues" />
      ) : (
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>PR</TableHead>
              <TableHead>repo</TableHead>
              <TableHead>author</TableHead>
              <TableHead>checks</TableHead>
              <TableHead className="text-right">approvals</TableHead>
              <TableHead>title</TableHead>
              <TableHead>issues</TableHead>
              <TableHead />
            </TableRow>
          </TableHeader>
          <TableBody>
            {prs.map(({ pr, keys }) => (
              <TableRow key={prName(pr)} data-nav-row data-pr={prName(pr)}>
                <TableCell>
                  <a
                    data-nav-link
                    href={pr.url}
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex items-center gap-1 font-mono text-primary hover:underline"
                  >
                    #{pr.number}
                    <ExternalLink className="size-3 opacity-60" />
                  </a>
                </TableCell>
                <TableCell className="text-muted-foreground">{pr.repo}</TableCell>
                <TableCell className="text-muted-foreground">{pr.author}</TableCell>
                <TableCell>
                  <Badge variant="secondary" className={cn(CHECK_STYLES[pr.checks])}>
                    {pr.checks}
                  </Badge>
                </TableCell>
                <TableCell className="text-right tabular-nums">{pr.approvals}</TableCell>
                <TableCell className="w-full max-w-0 truncate" title={pr.title}>
                  {pr.draft && (
                    <Badge variant="outline" className="mr-2">
                      draft
                    </Badge>
                  )}
                  {pr.title}
                </TableCell>
                <TableCell className="font-mono text-xs text-muted-foreground">{keys.join(', ')}</TableCell>
                <TableCell>
                  <div className="flex justify-end">
                    <Button size="xs" variant="outline" data-nav-primary onClick={() => review.mutate([pr])}>
                      review
                    </Button>
                  </div>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      )}
    </TableSection>
  )
}
