# be PR comments review

A Chrome extension (works in Dia and other Chromium browsers) that adds a button to pull requests
on github.com: **Review comments** on your own, **Review PR** on everyone else's. It asks the local
`be server` to open a cmux workspace running `/pr-comments-review` or `/pr-review <repo> <number>`
beside the PR, the same way the PR tables' review buttons do.

## Install

1. Open `chrome://extensions` (Dia: `dia://extensions`) and turn on Developer mode.
2. Load unpacked, and pick this repo's `chrome-extension` folder.
3. Keep `be server` running; the extension calls it at `http://127.0.0.1:8765`. If you start it on another
   port, change `SERVER` in `background.js` and `host_permissions` in `manifest.json`.

The page shows **Review PR** when its author differs from the account you're signed in as, else **Review
comments**. The `/pr-comments-review` workspace is named `prc-<repo>-<number>` and goes in the `prs` group.
