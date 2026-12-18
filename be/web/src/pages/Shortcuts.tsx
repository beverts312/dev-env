import { Gem, Link as LinkIcon, NotebookPen, Settings2, SquareTerminal } from 'lucide-react'

import { NewSessionMenu } from '@/components/Layout'
import { Button } from '@/components/ui/button'
import { useAction, useShortcuts } from '@/hooks/queries'
import { api } from '@/lib/api'

// Your shortcuts as a narrow list of buttons, for a cmux dock (`be dock`) that shows the same
// links and commands in every workspace, after the top bar's new session menu, notes, obsidian and
// configs. Set the shortcuts with `be config set shortcuts.<label> <value>`.
export function Shortcuts() {
  const { data, isPending } = useShortcuts()
  const run = useAction(api.runShortcut)
  const notes = useAction(api.openNotes)
  const obsidian = useAction(api.openObsidian)
  const configs = useAction(api.openConfigs)
  const tools = [
    { name: 'notes', icon: <NotebookPen />, open: () => notes.mutate([]) },
    { name: 'obsidian', icon: <Gem />, open: () => obsidian.mutate([]) },
    { name: 'configs', icon: <Settings2 />, open: () => configs.mutate([]) },
  ]

  return (
    <div className="flex h-screen w-screen flex-col gap-1 overflow-y-auto bg-background p-1 text-xs text-foreground min-[140px]:p-2">
      <div className="flex flex-wrap items-center gap-1">
        <NewSessionMenu />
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
      {isPending && <p className="text-muted-foreground">loading…</p>}
      {data?.error && <p className="text-destructive">{data.error}</p>}
      {data && !data.error && data.shortcuts.length === 0 && (
        <p className="text-muted-foreground">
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
    </div>
  )
}
