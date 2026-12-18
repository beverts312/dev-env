"""The workspaces pinned to the dock page, kept in pinned.json beside the config file as a list of
workspace directory names, in the order they were pinned."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

import click

from be import config


def pinned_path() -> Path:
    return config.config_path().parent / "pinned.json"


def load() -> list[str]:
    path = pinned_path()
    try:
        data = json.loads(path.read_text())
    except FileNotFoundError:
        return []
    except (OSError, ValueError) as e:
        raise click.ClickException(f"could not read {path}: {e}") from None
    if not isinstance(data, list):
        raise click.ClickException(f"{path} is not a list")
    return [n for n in data if isinstance(n, str)]


def save(names: list[str]) -> list[str]:
    """Replace the pinned workspaces with names, without repeats; returns what was kept."""
    kept = list(dict.fromkeys(names))
    path = pinned_path()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".pinned-")
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(kept, f, indent=2)
        os.replace(tmp, path)
    except BaseException:
        os.unlink(tmp)
        raise
    return kept
