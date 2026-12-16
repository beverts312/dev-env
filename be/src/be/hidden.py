"""The PRs marked hidden on each PR table, kept in hidden.json beside the config file.

A table maps to the "repo#number" names hidden on it. The app reads and replaces one table's list."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

import click

from be import config


def hidden_path() -> Path:
    return config.config_path().parent / "hidden.json"


def load() -> dict[str, list[str]]:
    path = hidden_path()
    try:
        data = json.loads(path.read_text())
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:
        raise click.ClickException(f"could not read {path}: {e}") from None
    if not isinstance(data, dict):
        raise click.ClickException(f"{path} is not a table map")
    return {t: [n for n in names if isinstance(n, str)] for t, names in data.items() if isinstance(names, list)}


def save(table: str, names: list[str]) -> list[str]:
    """Replace table's hidden PRs with names, without repeats; returns what was kept."""
    data = load()
    kept = list(dict.fromkeys(names))
    if kept:
        data[table] = kept
    else:
        data.pop(table, None)
    path = hidden_path()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".hidden-")
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(data, f, indent=2)
        os.replace(tmp, path)
    except BaseException:
        os.unlink(tmp)
        raise
    return kept
