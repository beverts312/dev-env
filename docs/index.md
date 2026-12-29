# Bailey's dev env

Common things I use across machines. The code is in
[beverts312/dev-env](https://github.com/beverts312/dev-env).

| Folder | What it is |
| ------ | ---------- |
| `be/` | [`be`](be/index.md), a workflow CLI and local web app |
| `chrome-extension/` | A [Chrome extension](chrome-extension.md) to review pull requests with `be` |
| `.devcontainer/` | The [dev container](dev-container.md) |
| `aliases/`, `.bash_profile` | Shell aliases and functions |
| `skills/`, `rules/` | Skills and rules for AI assistants |
| `scripts/` | Other setup scripts |

## Setting up a machine

[`configure.py`](https://github.com/beverts312/dev-env/blob/main/configure.py) loads the aliases in your shell, sets your Git name and
email, and installs `be`. The defaults are Bailey's, so check the options first:

```bash
python3 configure.py --help
```

## Changing these docs

They are in `docs/`. Merging a change to `main` publishes it to Backstage. Add new pages to
`mkdocs.yml`. In links to files outside `docs/`, use the full GitHub URL.
