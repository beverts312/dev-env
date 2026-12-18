"""`be dock`: show the shortcuts page in cmux's dock."""

from __future__ import annotations

import click

from be import cmux, config
from be.commands import ws


def shortcuts_url() -> str:
    base, _ = config.resolve("be.url")
    return f"{(base or '').rstrip('/')}/shortcuts"


def open_dock(binary: str, workspace: str, url: str) -> None:
    """Show url in a browser pane docked to the window's right edge, which stays when you switch
    workspaces. The pane is made in workspace, then moved to the dock."""
    panes = cmux.run_json(binary, ["pane", "list", "--workspace", workspace], f"list the panes of {workspace}")
    if not panes:
        raise click.ClickException(f"cmux workspace {workspace} has no panes")
    last = next((p for p in panes if p.get("focused")), panes[-1])
    created = cmux.run_json(binary, ["pane", last["id"], "split", "--right"], "open a pane for the dock")
    cmux.fill_pane(binary, created, {"type": "browser", "url": url, "name": "shortcuts"}, None)
    cmux.run_json(binary, ["action", "run", "window dock-edge-right"], "put the dock on the right")
    cmux.run_json(binary, ["action", "run", "pane move-to-dock", "--target", created["pane_id"]], "move the pane to the dock")


@click.command()
@click.option("--url", default=None, help="Page to show (default: be.url's /shortcuts).")
@click.option("--hide", is_flag=True, help="Show or hide the dock, as ⌥⌘B does, instead of opening the page.")
def dock(url: str | None, hide: bool) -> None:
    """Show the shortcuts page in cmux's right dock, the same in every workspace.

    Set shortcuts with `be config set shortcuts.<label> <link or "$ command">`. Run this once; the
    dock keeps the page. If the dock is hidden, press ⌥⌘B.
    """
    binary = cmux.start()
    if hide:
        cmux.run_json(binary, ["action", "run", "window toggle-dock"], "show or hide the dock")
        click.echo("toggled the dock")
        return
    workspace = cmux.find_workspace(binary, ws.LINK_WORKSPACE)
    if workspace is None:
        raise click.ClickException(f"no cmux workspace named {ws.LINK_WORKSPACE} is open")
    open_dock(binary, workspace, url or shortcuts_url())
    click.echo("opened the shortcuts page in the dock")
