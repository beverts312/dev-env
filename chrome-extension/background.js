// The be server's address; `be server` listens here unless started with --port
const SERVER = 'http://127.0.0.1:8765'

// The content script can't call the server itself (github.com's page isn't allowed to), but this
// worker can, as host_permissions lets it
const ENDPOINTS = { review: '/api/prs/review', 'comments-review': '/api/prs/comments-review' }

chrome.runtime.onMessage.addListener((msg, _sender, reply) => {
  const endpoint = ENDPOINTS[msg?.type]
  if (!endpoint) return
  fetch(`${SERVER}${endpoint}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ repo: msg.repo, number: msg.number }),
  })
    .then(async (r) => {
      const body = await r.json().catch(() => ({}))
      reply({ ok: r.ok, message: body.message ?? `server answered ${r.status}` })
    })
    .catch(() => reply({ ok: false, message: `can't reach be server at ${SERVER}; is it running?` }))
  return true // the reply is async
})
