# Development

```bash
cd be && python3 -m pytest
pnpm -C be/web test
pnpm -C be/web typecheck
pnpm -C be/web lint
```

To work on the web app with hot reload, run the API and Vite's dev server side by
side; Vite proxies `/api` to `be server` on port 8765:

```bash
be server --dev
```

```bash
pnpm -C be/web dev
```

`be server --dev` opens `http://localhost:5173`. The API's schema is at
`/api/docs` on either server. shadcn/ui components live in `web/src/components/ui`;
add more with `pnpm -C be/web dlx shadcn@latest add <name>`.

`tests/test_layout.py` checks that `be ws create` builds the same cmux layout
as `scripts/workspace_setup.py`.
