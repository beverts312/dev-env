"""The people in people.dir/details.yml: a `people` map of key to fields, which the server lists and edits.

Saves are round-trip (ruamel.yaml), so the file's comments, quoting and order are kept and only the
edited lines change. The fields, and which are required or limited to choices, come from the person
schema in people.dir/scripts/details.schema.json, when there is one."""

from __future__ import annotations

import io
import json
import os
import tempfile
from pathlib import Path
from typing import Any

import click
from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError

from be import config

DETAILS = "details.yml"
SCHEMA = Path("scripts") / "details.schema.json"


def people_dir(given: str | None = None) -> Path:
    value = given or config.resolve("people.dir")[0]
    return Path(value).expanduser()


def yaml() -> YAML:
    y = YAML()
    y.preserve_quotes = True
    y.indent(mapping=2, sequence=4, offset=2)
    y.width = 4096
    # ruamel writes None as an empty value; the file spells it null
    y.representer.add_representer(type(None), lambda r, _: r.represent_scalar("tag:yaml.org,2002:null", "null"))
    return y


def load(root: Path) -> Any:
    path = root / DETAILS
    if not path.is_file():
        raise click.ClickException(f"{path} not found; set people.dir")
    try:
        doc = yaml().load(path.read_text())
    except YAMLError as e:
        raise click.ClickException(f"could not read {path}: {e}") from e
    if not isinstance(doc, dict) or not isinstance(doc.get("people"), dict):
        raise click.ClickException(f"{path} has no people map")
    return doc


def text(value: Any) -> str | None:
    return None if value is None else str(value)


def fields(root: Path, doc: Any = None) -> list[dict]:
    """Each field a person can have: its name, whether it's required, its choices, and its description."""
    path = root / SCHEMA
    if path.is_file():
        try:
            person = json.loads(path.read_text())["$defs"]["person"]
        except (ValueError, KeyError, TypeError) as e:
            raise click.ClickException(f"could not read the person schema in {path}: {e}") from e
        required = set(person.get("required", ()))
        return [
            {
                "name": name,
                "required": name in required,
                "choices": list(prop.get("enum", ())),
                "description": prop.get("description", ""),
            }
            for name, prop in person.get("properties", {}).items()
        ]
    doc = doc if doc is not None else load(root)
    names = dict.fromkeys(name for person in doc["people"].values() for name in person or {})
    return [{"name": name, "required": False, "choices": [], "description": ""} for name in names]


def row(key: str, person: Any) -> dict:
    return {"key": key, **{name: text(value) for name, value in (person or {}).items()}}


def list_people(root: Path) -> list[dict]:
    return [row(key, person) for key, person in load(root)["people"].items()]


def get(root: Path, key: str) -> dict:
    people = load(root)["people"]
    if key not in people:
        raise click.ClickException(f"no person {key}")
    return row(key, people[key])


def nullable(root: Path, name: str) -> bool:
    """Whether the schema lets name be null."""
    path = root / SCHEMA
    if not path.is_file():
        return True
    schema = json.loads(path.read_text())
    prop = schema["$defs"]["person"]["properties"].get(name, {})
    ref = prop.get("$ref", "").rsplit("/", 1)[-1]
    kind = schema["$defs"].get(ref, {}).get("type") if ref else prop.get("type")
    return isinstance(kind, list) and "null" in kind


def update(root: Path, key: str, changes: dict[str, str | None]) -> dict:
    """Set the fields given on a person; an empty one is removed, or made null if it's required and can be."""
    doc = load(root)
    people = doc["people"]
    if key not in people:
        raise click.ClickException(f"no person {key}")
    known = {f["name"]: f for f in fields(root, doc)}
    person = people[key]
    for name, value in changes.items():
        field = known.get(name)
        if field is None:
            raise click.ClickException(f"unknown field {name!r}")
        value = (value or "").strip()
        if not value:
            if not field["required"]:
                person.pop(name, None)
            elif nullable(root, name):
                person[name] = None
            else:
                raise click.ClickException(f"{name} is required")
            continue
        if field["choices"] and value not in field["choices"]:
            raise click.ClickException(f"{name} must be one of {', '.join(field['choices'])}")
        if text(person.get(name)) != value:
            person[name] = value
    out = io.StringIO()
    yaml().dump(doc, out)
    path = root / DETAILS
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".details-")
    try:
        with os.fdopen(fd, "w") as f:
            f.write(out.getvalue())
        os.replace(tmp, path)
    except BaseException:
        os.unlink(tmp)
        raise
    return row(key, person)
