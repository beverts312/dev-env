# be

Personal workflow CLI built on [Click](https://click.palletsprojects.com/),
plus a local web app (`be server`) built on React and served by FastAPI.
It wraps the `wclone`/`gauthor` shell functions in `aliases/git.sh`,
`scripts/pr_review.py`, and `scripts/workspace_setup.py`. Those originals are
left as they are. `be backup` replaces `backup_util.py`, `be convert` replaces
`scripts/json_to_csv.py` and `scripts/to_base64.py`, `be dns` replaces
`scripts/r53_to_cf.py`, and `be compare` replaces `scripts/compare_dirs.py`;
those have been removed.

## Layout

```
be/
├── pyproject.toml
├── src/be/
│   ├── cli.py, config.py, ...  # the CLI and what it wraps
│   ├── commands/               # one module per command group
│   └── server/                 # `be server`: the FastAPI app and its JSON API (/api)
│       └── static/             # the web app's build (gitignored)
├── web/                        # the React app: Vite, TypeScript, Tailwind, shadcn/ui
└── tests/
```

## Install

`be server` serves the web app from `src/be/server/static`, which is built, not
committed. `configure.py` builds it before installing; by hand (needs Node and pnpm):

```bash
pnpm -C be/web install && pnpm -C be/web build
uv tool install --editable ./be
```

Rebuild the web app after pulling changes to `be/web`.

Or into a virtualenv:

```bash
python3 -m pip install -e './be[test]'   # needs Python 3.11+
```

Some commands need an extra for their cloud clients:

- `be backup upload` and `download`: `uv tool install --editable './be[backup]'`
- `be dns r53-cf`: `uv tool install --editable './be[dns]'`
- `be kube`: `uv tool install --editable './be[kube]'`

Combine them as `'./be[backup,dns]'`.


## More

- [Commands](commands.md): what each command does.
- [`be server`](server.md): the web app, its pages, and what it keeps.
- [Configuration](configuration.md): every setting, and how to change them.
- [Development](development.md): tests, and running the web app with hot reload.
