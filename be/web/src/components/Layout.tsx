import { useCallback, useState } from "react";
import {
  ChevronsLeft,
  ChevronsRight,
  Folder,
  FolderPlus,
  Gem,
  Keyboard,
  Moon,
  NotebookPen,
  Plus,
  Settings2,
  Sun,
  type LucideIcon,
} from "lucide-react";
import { DynamicIcon, iconNames, type IconName } from "lucide-react/dynamic";
import { useTheme } from "next-themes";
import { NavLink, Outlet, useLocation } from "react-router";

import { WorkspaceDialog } from "@/components/WorkspaceDialog";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Kbd } from "@/components/ui/kbd";
import { Separator } from "@/components/ui/separator";
import {
  Sidebar,
  SidebarContent,
  SidebarFooter,
  SidebarGroup,
  SidebarGroupContent,
  SidebarHeader,
  SidebarInset,
  SidebarMenu,
  SidebarMenuBadge,
  SidebarMenuButton,
  SidebarMenuItem,
  SidebarProvider,
  SidebarRail,
  SidebarSeparator,
  SidebarTrigger,
  useSidebar,
} from "@/components/ui/sidebar";
import { useAction, useFolders, useMeta, useTable } from "@/hooks/queries";
import { useKeyboardNav } from "@/hooks/useKeyboardNav";
import { api, type FolderRoot, type PrTableId } from "@/lib/api";
import {
  countTree,
  filterTree,
  prShown,
  usePrFilters,
  useTreePicks,
} from "@/lib/filters";
import { KEYS, PAGES, type CountId, type NavSection } from "@/lib/pages";
import { usePersistent } from "@/lib/store";
import { cn } from "@/lib/utils";

export function Layout() {
  const [open, setOpen] = usePersistent("be.sidebar", true);
  const [help, setHelp] = useState(false);
  const { pathname } = useLocation();
  useKeyboardNav(useCallback(() => setHelp(true), []));
  const skillPages = (useMeta().data?.pages ?? []).map((p) => ({
    path: `/p/${encodeURIComponent(p.name)}`,
    label: p.name,
    icon: p.icon,
  }));
  // a page's own subpages, such as a person under /people, count as it
  const at = (path: string) =>
    pathname === path || (path !== "/" && pathname.startsWith(`${path}/`));
  const page = [...PAGES, ...skillPages].find((p) => at(p.path));
  const notes = useAction(api.openNotes);
  const configs = useAction(api.openConfigs);
  const obsidian = useAction(api.openObsidian);
  const navItems = (section: NavSection) =>
    PAGES.filter((p) => p.nav === section).map((p) => (
      <NavItem key={p.path} page={p} active={at(p.path)} />
    ));

  return (
    <SidebarProvider open={open} onOpenChange={setOpen}>
      <Sidebar collapsible="icon">
        <SidebarHeader>
          <NavLink
            to="/"
            aria-label="home"
            className="flex items-center gap-2 px-1 py-1"
          >
            <div className="flex size-7 shrink-0 items-center justify-center rounded-md bg-primary text-sm font-bold text-primary-foreground">
              be
            </div>
            <span className="truncate text-sm font-medium group-data-[collapsible=icon]:hidden">
              dev env
            </span>
          </NavLink>
        </SidebarHeader>
        <SidebarContent className="gap-0">
          <NavGroup>{navItems("prs")}</NavGroup>
          <SidebarSeparator />
          <NavGroup>{navItems("tools")}</NavGroup>
          {!!skillPages.length && (
            <>
              <SidebarSeparator />
              <NavGroup>
                {skillPages.map((p) => (
                  <NavItem key={p.path} page={p} active={pathname === p.path} />
                ))}
              </NavGroup>
            </>
          )}
        </SidebarContent>
        <SidebarFooter>
          <SidebarMenu>
            {navItems("footer")}
            <CollapseItem />
          </SidebarMenu>
        </SidebarFooter>
        <SidebarRail />
      </Sidebar>
      <SidebarInset>
        <header className="sticky top-0 z-10 flex h-12 items-center gap-2 border-b bg-background/80 px-3 backdrop-blur">
          {/* on desktop the sidebar's footer arrow toggles it; a phone's sidebar is a sheet, so it needs this */}
          <SidebarTrigger className="md:hidden" />
          <Separator orientation="vertical" className="h-4 md:hidden" />
          <h1 className="text-sm font-medium">
            {page?.label ??
              (pathname.startsWith("/jira/") ? "feature" : "not found")}
          </h1>
          <div className="ml-auto flex items-center gap-1">
            <NewSessionMenu />
            <Button
              variant="ghost"
              size="sm"
              onClick={() => notes.mutate([])}
              className="text-muted-foreground"
            >
              <NotebookPen />
              notes
            </Button>
            <Button
              variant="ghost"
              size="sm"
              onClick={() => obsidian.mutate([])}
              className="text-muted-foreground"
            >
              <Gem />
              obsidian
            </Button>
            <Button
              variant="ghost"
              size="sm"
              onClick={() => configs.mutate([])}
              className="text-muted-foreground"
            >
              <Settings2 />
              configs
            </Button>
            <Button
              variant="ghost"
              size="sm"
              onClick={() => setHelp(true)}
              className="text-muted-foreground"
            >
              <Keyboard />
              keys
            </Button>
            <ThemeToggle />
          </div>
        </header>
        {/* home is wider, for its calendar pane; mail is full width, its list against the sidebar, and skill
            pages are too, for their reports, as are feature pages, for their tree and PRs side by side */}
        <div
          className={cn(
            "mx-auto w-full space-y-4 p-4",
            pathname === "/"
              ? "max-w-[96rem]"
              : pathname === "/mail"
                ? "max-w-none pl-0"
                : pathname.startsWith("/p/") || pathname.startsWith("/jira/")
                  ? "max-w-none"
                  : "max-w-7xl",
          )}
        >
          <Outlet />
        </div>
      </SidebarInset>
      <Dialog open={help} onOpenChange={setHelp}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Keys</DialogTitle>
          </DialogHeader>
          <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-2 text-sm">
            {KEYS.map(([keys, what]) => (
              <div key={keys} className="contents">
                <dt>
                  <Kbd>{keys}</Kbd>
                </dt>
                <dd className="text-muted-foreground">{what}</dd>
              </div>
            ))}
          </dl>
        </DialogContent>
      </Dialog>
    </SidebarProvider>
  );
}

function NavGroup({ children }: { children: React.ReactNode }) {
  return (
    <SidebarGroup>
      <SidebarGroupContent>
        <SidebarMenu>{children}</SidebarMenu>
      </SidebarGroupContent>
    </SidebarGroup>
  );
}

function CollapseItem() {
  const { state, toggleSidebar } = useSidebar();
  const label = state === "expanded" ? "collapse" : "expand";
  return (
    <SidebarMenuItem>
      <SidebarMenuButton
        onClick={toggleSidebar}
        tooltip={label}
        className="text-muted-foreground"
      >
        {state === "expanded" ? <ChevronsLeft /> : <ChevronsRight />}
        <span>{label}</span>
      </SidebarMenuButton>
    </SidebarMenuItem>
  );
}

// a skill page's icon is a lucide name, loaded when first drawn
type NavPage = {
  path: string;
  label: string;
  icon: LucideIcon | string;
  tables?: CountId[];
};

function NavItem({ page, active }: { page: NavPage; active: boolean }) {
  const Icon = page.icon;
  return (
    <SidebarMenuItem>
      <SidebarMenuButton asChild isActive={active} tooltip={page.label}>
        <NavLink to={page.path}>
          {typeof Icon === "string" ? <SkillIcon name={Icon} /> : <Icon />}
          <span>{page.label}</span>
        </NavLink>
      </SidebarMenuButton>
      {!!page.tables?.length && <PageCount tables={page.tables} />}
    </SidebarMenuItem>
  );
}

// each page's badge counts the rows its filters show, across its tables
function PageCount({ tables }: { tables: CountId[] }) {
  const n = useShownCount(tables);
  return n ? (
    <SidebarMenuBadge className="tabular-nums">{n}</SidebarMenuBadge>
  ) : null;
}

function useShownCount(tables: CountId[]) {
  const review = useTable("review").data?.rows;
  const team = useTable("team").data?.rows;
  const mine = useTable("mine").data?.rows;
  const jira = useTable("jira").data?.rows;
  const workspaces = useTable("workspaces").data?.rows;
  const [reviewFilters] = usePrFilters("review");
  const [teamFilters] = usePrFilters("team");
  const [mineFilters] = usePrFilters("mine");
  const [picks] = useTreePicks();
  const prs = (
    rows: typeof review,
    filters: typeof reviewFilters,
    table: PrTableId,
  ) => (rows ?? []).filter((p) => prShown(p, filters, table === "mine")).length;
  const counts: Record<CountId, () => number> = {
    review: () => prs(review, reviewFilters, "review"),
    team: () => prs(team, teamFilters, "team"),
    mine: () => prs(mine, mineFilters, "mine"),
    jira: () => (jira ? countTree(filterTree(jira, picks)) : 0),
    workspaces: () => workspaces?.length ?? 0,
  };
  return tables.reduce((n, t) => n + counts[t](), 0);
}

// an unknown name gets file-text
function SkillIcon({ name }: { name: string }) {
  return (
    <DynamicIcon
      name={
        (iconNames as string[]).includes(name)
          ? (name as IconName)
          : "file-text"
      }
    />
  );
}

// a new workspace, or a new claude session, in a cmux workspace, in one of notes.dir's or obsidian.dir's folders
export function NewSessionMenu() {
  const [open, setOpen] = useState(false);
  const [creating, setCreating] = useState(false);
  const run = useAction(api.newSession);
  return (
    <>
      <DropdownMenu open={open} onOpenChange={setOpen}>
        <DropdownMenuTrigger asChild disabled={run.isPending}>
          <Button
            variant="ghost"
            size="icon-sm"
            aria-label="new claude session"
            className="text-muted-foreground"
          >
            <Plus />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end">
          <DropdownMenuLabel>new</DropdownMenuLabel>
          <DropdownMenuItem onSelect={() => setCreating(true)}>
            <FolderPlus />
            workspace
          </DropdownMenuItem>
          <DropdownMenuSeparator />
          <DropdownMenuLabel>new claude session in</DropdownMenuLabel>
          <FolderItems
            root="notes"
            open={open}
            onPick={(f) => run.mutate(["notes", f])}
          />
          <FolderItems
            root="obsidian"
            open={open}
            onPick={(f) => run.mutate(["obsidian", f])}
          />
        </DropdownMenuContent>
      </DropdownMenu>
      {creating && <WorkspaceDialog onClose={() => setCreating(false)} />}
    </>
  );
}

function FolderItems({
  root,
  open,
  onPick,
}: {
  root: FolderRoot;
  open: boolean;
  onPick: (folder: string) => void;
}) {
  const folders = useFolders(root, open);
  return (
    <>
      <DropdownMenuSeparator />
      <DropdownMenuLabel className="text-xs font-normal text-muted-foreground">
        {root}
      </DropdownMenuLabel>
      {folders.isPending ? (
        <DropdownMenuItem disabled>loading…</DropdownMenuItem>
      ) : folders.error ? (
        <DropdownMenuItem disabled className="text-destructive">
          {folders.error.message}
        </DropdownMenuItem>
      ) : !folders.data.folders.length ? (
        <DropdownMenuItem disabled>no folders</DropdownMenuItem>
      ) : (
        folders.data.folders.map((f) => (
          <DropdownMenuItem key={f} onSelect={() => onPick(f)}>
            <Folder />
            {f}
          </DropdownMenuItem>
        ))
      )}
    </>
  );
}

function ThemeToggle() {
  const { resolvedTheme, setTheme } = useTheme();
  const dark = resolvedTheme !== "light";
  return (
    <Button
      variant="ghost"
      size="icon-sm"
      aria-label={dark ? "switch to light" : "switch to dark"}
      onClick={() => setTheme(dark ? "light" : "dark")}
    >
      {dark ? <Sun /> : <Moon />}
    </Button>
  );
}
