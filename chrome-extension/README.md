# be PR comments review

A Chrome extension (works in Dia and other Chromium browsers) that adds a **Review comments** button to
your own pull requests on github.com. It asks the local `be server` to open a cmux workspace running
`/pr-comments-review <repo> <number>` beside the PR, the same way the PR tables' review button does.

## Install

1. Open `chrome://extensions` (Dia: `dia://extensions`) and turn on Developer mode.
2. Load unpacked, and pick this folder.
3. Keep `be server` running; the extension calls it at `http://127.0.0.1:8765`. If you start it on another
   port, change `SERVER` in `background.js` and `host_permissions` in `manifest.json`.

The button shows on every pull request page unless the page shows a different author than the account
you're signed in as. The workspace is named `prc-<repo>-<number>` and goes in the `prs` group.
