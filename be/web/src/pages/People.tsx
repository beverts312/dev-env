import { Link, useNavigate } from 'react-router'

import { SectionState, TableSection } from '@/components/TableSection'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { usePeople } from '@/hooks/queries'

const COLUMNS = ['title', 'role', 'team', 'my_relation', 'email'] as const

// The people in people.dir/details.yml; clicking one opens their page
export function People() {
  const data = usePeople()
  const navigate = useNavigate()
  const rows = data.data?.rows ?? null
  return (
    <TableSection
      id="people"
      title="people"
      shown={rows?.length}
      onRefresh={() => data.refetch()}
      refreshing={data.isFetching}
    >
      {!rows || !rows.length ? (
        <SectionState
          loading={data.isPending}
          error={data.error?.message ?? (data.data?.error && `people: ${data.data.error}`)}
          empty="no people"
        />
      ) : (
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>name</TableHead>
              {COLUMNS.map((c) => (
                <TableHead key={c}>{c === 'my_relation' ? 'relation' : c}</TableHead>
              ))}
            </TableRow>
          </TableHeader>
          <TableBody>
            {rows.map((p) => (
              <TableRow
                key={p.key}
                data-nav-row
                className="cursor-pointer"
                onClick={(e) => {
                  if (!(e.target as HTMLElement).closest('a')) navigate(`/people/${encodeURIComponent(p.key)}`)
                }}
              >
                <TableCell className="font-medium">
                  <Link to={`/people/${encodeURIComponent(p.key)}`} data-nav-primary className="hover:underline">
                    {p.name || p.key}
                  </Link>
                </TableCell>
                {COLUMNS.map((c) => (
                  <TableCell key={c} className="max-w-64 truncate text-muted-foreground">
                    {p[c]}
                  </TableCell>
                ))}
              </TableRow>
            ))}
          </TableBody>
        </Table>
      )}
    </TableSection>
  )
}
