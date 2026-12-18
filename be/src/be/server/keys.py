"""Single-key commands in the terminal `be server` runs in: r rebuilds the web app, o opens it, d docks it."""

from __future__ import annotations

import subprocess
import sys
import threading
from collections.abc import Callable
from pathlib import Path

import click

from be import cmux
from be.commands import dock, ws

# be/web, when be runs from a checkout (an installed wheel has no sources to rebuild)
WEB = Path(__file__).resolve().parents[3] / "web"


def rebuild(web: Path = WEB) -> None:
    """Run the web app's build, which writes into the folder the server serves from."""
    if not (web / "package.json").is_file():
        click.echo(f"can't rebuild: no web sources at {web}", err=True)
        return
    click.echo("rebuilding the web app…")
    try:
        result = subprocess.run(["pnpm", "-C", str(web), "build"], capture_output=True, text=True)
    except FileNotFoundError:
        click.echo("can't rebuild: pnpm isn't installed", err=True)
        return
    if result.returncode:
        click.echo((result.stdout + result.stderr).strip(), err=True)
        click.echo("rebuild failed", err=True)
    else:
        click.echo("rebuilt; reload the page")


def open_dock(url: str) -> None:
    """Show the shortcuts page, served at url, in cmux's dock, as `be dock` does."""
    try:
        binary = cmux.start()
        workspace = cmux.find_workspace(binary, ws.LINK_WORKSPACE)
        if workspace is None:
            raise click.ClickException(f"no cmux workspace named {ws.LINK_WORKSPACE} is open")
        dock.open_dock(binary, workspace, f"{url.rstrip('/')}/shortcuts")
    except click.ClickException as e:
        click.echo(f"can't open the dock: {e.message}", err=True)
        return
    click.echo("opened the shortcuts page in the dock")


def listen(
    url: str,
    build: Callable[[], None] = rebuild,
    launch: Callable[[str], object] = click.launch,
    dock_: Callable[[str], None] = open_dock,
) -> None:
    """Read keys from the terminal until the process ends. Does nothing unless stdin is a terminal."""
    if not sys.stdin.isatty():
        return
    import termios
    import tty

    fd = sys.stdin.fileno()
    saved = termios.tcgetattr(fd)

    def loop() -> None:
        # cbreak delivers keys unbuffered but leaves ctrl-C working
        tty.setcbreak(fd)
        while True:
            key = sys.stdin.read(1)
            if not key:
                return
            if key == "r":
                build()
            elif key == "o":
                launch(url)
            elif key == "d":
                dock_(url)

    def run() -> None:
        try:
            loop()
        finally:
            termios.tcsetattr(fd, termios.TCSADRAIN, saved)

    threading.Thread(target=run, daemon=True).start()
    import atexit

    atexit.register(termios.tcsetattr, fd, termios.TCSADRAIN, saved)
    click.echo("press r to rebuild the web app, o to open it, d to open the dock, ctrl-C to stop")
