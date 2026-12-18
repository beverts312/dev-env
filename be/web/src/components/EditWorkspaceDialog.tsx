import { useState, type FormEvent } from 'react'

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
import { Field } from '@/components/WorkspaceDialog'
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
  const [primary, setPrimary] = useState(workspace.primary_issue ?? '')
  const [urls, setUrls] = useState(workspace.urls ?? [])
  const web = workspace.type === 'web'
  const [leftPane, setLeftPane] = useState(workspace.left_pane ?? [])
  const [rightPane, setRightPane] = useState(workspace.right_pane ?? [])
  const [issues, setIssues] = useState(workspace.issues ?? [])
  const edit = useAction(api.editWorkspace, ['workspaces', 'jira'])

  // owner/repo is checked out in a directory named after the repo
  const names = repos.map((r) => r.split('/').pop()!)
  const added = repos.filter((_, i) => !workspace.repos.includes(names[i]))
  const removed = workspace.repos.filter((r) => !names.includes(r))
  const panesChange = added.length > 0 || removed.length > 0 || split(extraDirs).join() !== workspace.extra_dirs.join()

  const submit = (e: FormEvent) => {
    e.preventDefault()
    edit.mutate([workspace.dir, { repos: repos.join(','), extra_dirs: extraDirs, description, short_name: shortName, group, primary_issue: primary, issues, urls, ...(web ? { left_pane: leftPane, right_pane: rightPane } : {}) }], { onSuccess: onClose })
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
            {web ? (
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
            {!web && (
              <Field label="urls">
                <ChipInput value={urls} onChange={setUrls} normalize={normalizeLink} label="add a link" />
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
            <Field label="description">
              <Input value={description} onChange={(e) => setDescription(e.target.value)} />
            </Field>
          </div>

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
            <Button type="submit" variant={removed.length ? 'destructive' : 'default'} disabled={edit.isPending}>
              {edit.isPending && added.length ? 'cloning…' : 'save'}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}
