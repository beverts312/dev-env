import { useState, type FormEvent } from "react";

import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { RepoPicker } from "@/components/RepoPicker";
import { ChipInput, normalizeLink } from "@/components/ChipInput";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { useAction, useMeta } from "@/hooks/queries";
import { api, type Issue } from "@/lib/api";

const ON = "data-[state=on]:bg-primary data-[state=on]:text-primary-foreground";

// Asks before creating a workspace for an issue that has none, as `jira ls -i` does, or linking it to
// one that exists. The new one is named after the issue, or its Feature or Epic parent, and takes that
// one's summary. Mount it with a key per issue, so each opens fresh. Without an issue it only creates a
// workspace, named by you.
export function WorkspaceDialog({
  issue,
  workspaces = [],
  onClose,
}: {
  issue?: Issue;
  workspaces?: string[];
  onClose: () => void;
}) {
  const [forParent, setForParent] = useState(false);
  const [mode, setMode] = useState<"create" | "link">("create");
  const [name, setName] = useState(issue?.key ?? "");
  const [type, setType] = useState<"default" | "web" | "remote">("default");
  const [host, setHost] = useState("");
  const [remoteDir, setRemoteDir] = useState("");
  const [tmux, setTmux] = useState(true);
  const [leftPane, setLeftPane] = useState<string[]>([]);
  const [rightPane, setRightPane] = useState<string[]>([]);
  const [repos, setRepos] = useState<string[]>([]);
  const [extraDirs, setExtraDirs] = useState("");
  const [description, setDescription] = useState("");
  const [browserProfile, setBrowserProfile] = useState("");
  // left unset unless ticked or unticked, so the workspace follows the settings
  const [terminal, setTerminal] = useState<boolean>();
  const [page, setPage] = useState<boolean>();
  const [linkTo, setLinkTo] = useState(workspaces[0] ?? "");
  const create = useAction(api.createWorkspace, ["workspaces", "jira"]);
  const link = useAction(api.linkWorkspace, ["workspaces", "jira"]);
  const busy = create.isPending || link.isPending;

  const key = forParent ? issue?.parent : issue?.key;
  const pickFor = (parent: boolean) => {
    setForParent(parent);
    setName((parent ? issue?.parent : issue?.key) ?? "");
  };

  const submit = (e: FormEvent) => {
    e.preventDefault();
    const done = { onSuccess: onClose };
    if (mode === "link" && key) {
      link.mutate([linkTo, key], done);
      return;
    }
    create.mutate(
      [
        {
          name: name.trim(),
          repos: type === "default" ? repos.join(",") : "",
          extra_dirs: type === "default" ? extraDirs : "",
          description,
          browser_profile: browserProfile.trim(),
          type,
          ...(type !== "web" ? { terminal, page } : {}),
          left_pane: type === "web" ? leftPane : [],
          right_pane: type === "web" ? rightPane : [],
          ...(type === "remote"
            ? { host: host.trim(), remote_dir: remoteDir.trim(), tmux }
            : {}),
          issue_name:
            (forParent ? issue?.parent_summary : issue?.summary) ?? "",
        },
      ],
      done,
    );
  };

  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent>
        <form onSubmit={submit} className="grid gap-4">
          <DialogHeader>
            {issue ? (
              <>
                <DialogTitle>
                  No workspace for{" "}
                  <span className="font-mono">{issue.key}</span>
                </DialogTitle>
                <DialogDescription className="line-clamp-2">
                  {issue.summary}
                </DialogDescription>
              </>
            ) : (
              <DialogTitle>New workspace</DialogTitle>
            )}
          </DialogHeader>

          {issue?.parent_offer && (
            <fieldset className="grid gap-2">
              <legend className="mb-2 text-xs text-muted-foreground">
                workspace for
              </legend>
              <RadioGroup
                value={forParent ? "parent" : "issue"}
                onValueChange={(v) => pickFor(v === "parent")}
              >
                <Label className="font-normal">
                  <RadioGroupItem value="issue" /> {issue.key} only
                </Label>
                <Label className="font-normal">
                  <RadioGroupItem value="parent" /> its {issue.parent_type}{" "}
                  {issue.parent}
                  {issue.parent_summary && (
                    <span className="text-muted-foreground">
                      ({issue.parent_summary})
                    </span>
                  )}
                </Label>
              </RadioGroup>
            </fieldset>
          )}

          {issue && workspaces.length > 0 && (
            <ToggleGroup
              type="single"
              variant="outline"
              size="sm"
              value={mode}
              onValueChange={(v) => v && setMode(v as "create" | "link")}
              aria-label="new or existing workspace"
            >
              <ToggleGroupItem value="create" className={ON}>
                create a new one
              </ToggleGroupItem>
              <ToggleGroupItem value="link" className={ON}>
                link an existing one
              </ToggleGroupItem>
            </ToggleGroup>
          )}

          {mode === "create" ? (
            <div className="grid gap-3">
              <Field label="name">
                <Input
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  required
                  autoFocus={!issue}
                />
              </Field>
              <ToggleGroup
                type="single"
                variant="outline"
                size="sm"
                value={type}
                onValueChange={(v) => v && setType(v as "default" | "web" | "remote")}
                aria-label="workspace type"
              >
                <ToggleGroupItem value="default" className={ON}>
                  default
                </ToggleGroupItem>
                <ToggleGroupItem value="web" className={ON}>
                  web
                </ToggleGroupItem>
                <ToggleGroupItem value="remote" className={ON}>
                  remote
                </ToggleGroupItem>
              </ToggleGroup>
              {type === "remote" ? (
                <RemoteFields
                  host={host}
                  setHost={setHost}
                  remoteDir={remoteDir}
                  setRemoteDir={setRemoteDir}
                  tmux={tmux}
                  setTmux={setTmux}
                />
              ) : type === "web" ? (
                <>
                  <Field label="left pane">
                    <ChipInput
                      value={leftPane}
                      onChange={setLeftPane}
                      normalize={normalizeLink}
                      label="add a link"
                    />
                  </Field>
                  <Field label="right pane">
                    <ChipInput
                      value={rightPane}
                      onChange={setRightPane}
                      normalize={normalizeLink}
                      label="add a link"
                    />
                  </Field>
                </>
              ) : (
                <>
                  <Field label="repos">
                    <RepoPicker
                      value={repos}
                      onChange={setRepos}
                      autoFocus={!!issue}
                    />
                  </Field>
                  <Field label="extra dirs">
                    <Input
                      value={extraDirs}
                      onChange={(e) => setExtraDirs(e.target.value)}
                      placeholder="comma separated"
                    />
                  </Field>
                </>
              )}
              {type !== "web" && (
                <OpenFields
                  terminal={terminal}
                  setTerminal={setTerminal}
                  page={page}
                  setPage={setPage}
                />
              )}
              <Field label="browser profile">
                <Input
                  value={browserProfile}
                  onChange={(e) => setBrowserProfile(e.target.value)}
                  placeholder="cmux profile name, or blank"
                  aria-label="browser profile"
                />
              </Field>
              <Field label="description">
                <Input
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                />
              </Field>
            </div>
          ) : (
            <Field label="workspace">
              <Select value={linkTo} onValueChange={setLinkTo}>
                <SelectTrigger className="w-full">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {workspaces.map((w) => (
                    <SelectItem key={w} value={w}>
                      {w}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </Field>
          )}

          <DialogFooter>
            <Button type="button" variant="outline" onClick={onClose}>
              cancel
            </Button>
            <Button type="submit" disabled={busy}>
              {mode === "link" ? `link ${key} and open` : "create"}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

// What opening the workspace includes; one left unset shows the ws.terminal or ws.page setting
export function OpenFields({
  terminal,
  setTerminal,
  page,
  setPage,
}: {
  terminal?: boolean;
  setTerminal: (value: boolean) => void;
  page?: boolean;
  setPage: (value: boolean) => void;
}) {
  const meta = useMeta().data;
  return (
    <Field label="opens with">
      <Label className="font-normal">
        <input
          type="checkbox"
          checked={terminal ?? meta?.terminal ?? true}
          onChange={(e) => setTerminal(e.target.checked)}
        />{" "}
        a terminal pane
      </Label>
      <Label className="font-normal">
        <input
          type="checkbox"
          checked={page ?? meta?.page ?? true}
          onChange={(e) => setPage(e.target.checked)}
        />{" "}
        the workspace page in the browser
      </Label>
    </Field>
  );
}

export function RemoteFields({
  host,
  setHost,
  remoteDir,
  setRemoteDir,
  tmux,
  setTmux,
}: {
  host: string;
  setHost: (value: string) => void;
  remoteDir: string;
  setRemoteDir: (value: string) => void;
  tmux: boolean;
  setTmux: (value: boolean) => void;
}) {
  return (
    <>
      <Field label="host">
        <Input
          value={host}
          onChange={(e) => setHost(e.target.value)}
          placeholder="user@address or ssh alias"
          aria-label="host"
          required
        />
      </Field>
      <Field label="remote dir">
        <Input
          value={remoteDir}
          onChange={(e) => setRemoteDir(e.target.value)}
          placeholder="blank: the home directory"
          aria-label="remote dir"
        />
      </Field>
      <Label className="font-normal">
        <input
          type="checkbox"
          checked={tmux}
          onChange={(e) => setTmux(e.target.checked)}
        />{" "}
        keep the shell in tmux
      </Label>
    </>
  );
}

export function Field({
  label,
  children,
}: {
  label: string;
  children: React.ReactNode;
}) {
  return (
    <div className="grid min-w-0 gap-1.5">
      <Label className="text-xs text-muted-foreground">{label}</Label>
      {children}
    </div>
  );
}
