import { useState, type FormEvent } from 'react'
import { Plus, X } from 'lucide-react'

import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { RepoPicker } from '@/components/RepoPicker'
import { ChipInput, normalizeIssueKey, normalizeLink } from '@/components/ChipInput'
import { Input } from '@/components/ui/input'
import { Field, OpenFields, RemoteFields } from '@/components/WorkspaceDialog'
import { useAction } from '@/hooks/queries'
import { api, type Workspace } from '@/lib/api'

const split = (value: string) =>
  value
    .split(',')
    .map((v) => v.trim())
    .filter(Boolean)

// Edits a workspace's repos, extra dirs, and description. Repos added are cloned into it and ones taken
// out are deleted, so it says which before saving. Mount it with a key per workspace, so each opens fresh.
export function EditWorkspaceDialog({ workspace, onClose }: { workspace: Workspace; onClose: () => void }) {
  const [repos, setRepos] = useState(workspace.repos)
  const [extraDirs, setExtraDirs] = useState(workspace.extra_dirs.join(', '))
  const [description, setDescription] = useState(workspace.description)
  const [shortName, setShortName] = useState(workspace.short_name ?? '')
  const [group, setGroup] = useState(workspace.group ?? '')
  const [browserProfile, setBrowserProfile] = useState(workspace.browser_profile ?? '')
  const [terminal, setTerminal] = useState(workspace.terminal)
  const [page, setPage] = useState(workspace.page)
  const [primary, setPrimary] = useState(workspace.primary_issue ?? '')
  // one row per link, its title and url edited together
  const [links, setLinks] = useState(() => (workspace.urls ?? []).map((url) => ({ title: workspace.url_titles?.[url] ?? '', url })))
  const setLink = (i: number, change: Partial<{ title: string; url: string }>) =>
    setLinks(links.map((l, j) => (j === i ? { ...l, ...change } : l)))
  const filled = links.filter((l) => l.url.trim())
  const badLink = filled.some((l) => !normalizeLink(l.url.trim()))
  const web = workspace.type === 'web'
  const remote = workspace.type === 'remote'
  const [host, setHost] = useState(workspace.host ?? '')
  const [remoteDir, setRemoteDir] = useState(workspace.remote_dir ?? '')
  const [tmux, setTmux] = useState(workspace.tmux ?? true)
  const [leftPane, setLeftPane] = useState(workspace.left_pane ?? [])
  const [rightPane, setRightPane] = useState(workspace.right_pane ?? [])
  const [issues, setIssues] = useState(workspace.issues ?? [])
  const [jql, setJql] = useState(workspace.jql ?? '')
  const edit = useAction(api.editWorkspace, ['workspaces', 'jira'])

  // owner/repo is checked out in a directory named after the repo
  const names = repos.map((r) => r.split('/').pop()!)
  const added = repos.filter((_, i) => !workspace.repos.includes(names[i]))
  const removed = workspace.repos.filter((r) => !names.includes(r))
  const panesChange = added.length > 0 || removed.length > 0 || split(extraDirs).join() !== workspace.extra_dirs.join()
  const remoteChange = remote && (host.trim() !== workspace.host || remoteDir.trim() !== workspace.remote_dir || tmux !== workspace.tmux)

  const submit = (e: FormEvent) => {
    e.preventDefault()
    const urls = filled.map((l) => l.url.trim())
    const urlTitles = Object.fromEntries(filled.filter((l) => l.title.trim()).map((l) => [l.url.trim(), l.title.trim()]))
    edit.mutate([workspace.dir, { repos: repos.join(','), extra_dirs: extraDirs, description, short_name: shortName, group, browser_profile: browserProfile, primary_issue: primary, issues, jql, urls, url_titles: urlTitles, ...(web ? {} : { terminal, page }), ...(web ? { left_pane: leftPane, right_pane: rightPane } : {}), ...(remote ? { host, remote_dir: remoteDir, tmux } : {}) }], { onSuccess: onClose })
  }

  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="max-h-[calc(100dvh-2rem)] overflow-y-auto">
        <form onSubmit={submit} className="grid min-w-0 gap-4">
          <DialogHeader>
            <DialogTitle>
              Edit <span className="font-mono">{workspace.dir}</span>
            </DialogTitle>
            {workspace.issue_name && <DialogDescription className="line-clamp-2">{workspace.issue_name}</DialogDescription>}
          </DialogHeader>

          <div className="grid min-w-0 gap-3">
            {remote ? (
              <RemoteFields host={host} setHost={setHost} remoteDir={remoteDir} setRemoteDir={setRemoteDir} tmux={tmux} setTmux={setTmux} />
            ) : web ? (
              <>
                <Field label="left pane">
                  <ChipInput value={leftPane} onChange={setLeftPane} normalize={normalizeLink} label="add a link" />
                </Field>
                <Field label="right pane">
                  <ChipInput value={rightPane} onChange={setRightPane} normalize={normalizeLink} label="add a link" />
                </Field>
              </>
            ) : (
              <>
                <Field label="repos">
                  <RepoPicker value={repos} onChange={setRepos} removed={removed} autoFocus />
                </Field>
                <Field label="extra dirs">
                  <Input value={extraDirs} onChange={(e) => setExtraDirs(e.target.value)} placeholder="comma separated" />
                </Field>
              </>
            )}
            <Field label="primary jira">
              <Input value={primary} onChange={(e) => setPrimary(e.target.value)} placeholder="blank: the one it is named for" />
            </Field>
            <Field label="other jiras">
              <ChipInput value={issues} onChange={setIssues} normalize={normalizeIssueKey} label="add an issue key" />
            </Field>
            <Field label="jql">
              <Input value={jql} onChange={(e) => setJql(e.target.value)} placeholder="also link the issues it matches" aria-label="jql" />
            </Field>
            {!web && (
              <Field label="urls">
                <div className="grid gap-1.5">
                  {links.map((l, i) => (
                    <div key={i} className="flex gap-1.5">
                      <Input
                        className="w-2/5"
                        value={l.title}
                        placeholder="title"
                        aria-label={`title of link ${i + 1}`}
                        onChange={(e) => setLink(i, { title: e.target.value })}
                      />
                      <Input
                        value={l.url}
                        placeholder="https://…"
                        aria-label={`url of link ${i + 1}`}
                        aria-invalid={!!l.url.trim() && !normalizeLink(l.url.trim())}
                        onChange={(e) => setLink(i, { url: e.target.value })}
                      />
                      <Button
                        type="button"
                        size="icon"
                        variant="ghost"
                        aria-label={`remove link ${i + 1}`}
                        onClick={() => setLinks(links.filter((_, j) => j !== i))}
                      >
                        <X />
                      </Button>
                    </div>
                  ))}
                  <Button
                    type="button"
                    size="xs"
                    variant="outline"
                    className="justify-self-start"
                    onClick={() => setLinks([...links, { title: '', url: '' }])}
                  >
                    <Plus />
                    add a link
                  </Button>
                </div>
              </Field>
            )}
            <Field label="short name">
              <Input
                value={shortName}
                placeholder="shown in the dock instead of the name"
                onChange={(e) => setShortName(e.target.value)}
              />
            </Field>
            <Field label="group">
              <Input
                value={group}
                placeholder="cmux group, instead of the cmux.group setting"
                onChange={(e) => setGroup(e.target.value)}
              />
            </Field>
            {!web && <OpenFields terminal={terminal} setTerminal={setTerminal} page={page} setPage={setPage} />}
            <Field label="browser profile">
              <Input
                value={browserProfile}
                placeholder="cmux profile its browser tabs use"
                aria-label="browser profile"
                onChange={(e) => setBrowserProfile(e.target.value)}
              />
            </Field>
            <Field label="description">
              <Input value={description} onChange={(e) => setDescription(e.target.value)} />
            </Field>
          </div>

          {(terminal !== workspace.terminal || page !== workspace.page) && (
            <p className="text-sm text-muted-foreground">What it opens with changes the next time it opens.</p>
          )}

          {remoteChange && <p className="text-sm text-muted-foreground">It connects this way the next time it opens.</p>}

          {panesChange && (
            <div className="grid min-w-0 gap-1 text-sm break-words">
              {added.length > 0 && <p>Clones {added.join(', ')} into the workspace.</p>}
              {removed.length > 0 && (
                <p className="text-destructive">
                  Deletes the clones of {removed.join(', ')}; any with uncommitted or unpushed work are kept.
                </p>
              )}
              <p className="text-muted-foreground">Its cmux panes are rebuilt the next time it opens.</p>
            </div>
          )}

          <DialogFooter>
            <Button type="button" variant="outline" onClick={onClose}>
              cancel
            </Button>
            <Button type="submit" variant={removed.length ? 'destructive' : 'default'} disabled={edit.isPending || badLink}>
              {edit.isPending && added.length ? 'cloning…' : 'save'}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}
