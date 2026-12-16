// A button on pull requests that opens a cmux workspace running a review skill on them: your own get
// /pr-comments-review, everyone else's get /pr-review.
// GitHub swaps pages without reloading, so the button is kept in step with the URL as it changes.
const ID = 'be-pr-button'
const PR_PATH = /^\/([^/]+\/[^/]+)\/pull\/(\d+)(?:\/|$)/

const prFromPath = () => {
  const m = PR_PATH.exec(location.pathname)
  return m ? { repo: m[1], number: Number(m[2]) } : null
}

// False only when the page shows both who you are and who opened the PR, and they differ
const isMine = () => {
  const me = document.querySelector('meta[name="user-login"]')?.content
  // The title ends "... by <author> · Pull Request #N · owner/repo"; the old header markup is the fallback
  const author =
    /\bby (\S+) · Pull Request #\d+/.exec(document.title)?.[1] ??
    document.querySelector('.gh-header-meta .author')?.textContent?.trim()
  return !me || !author || me.toLowerCase() === author.toLowerCase()
}

function makeButton(type, label) {
  const button = document.createElement('button')
  button.id = ID
  button.type = 'button'
  button.dataset.type = type
  button.textContent = label
  Object.assign(button.style, {
    position: 'fixed',
    right: '16px',
    bottom: '16px',
    zIndex: '2147483647',
    padding: '6px 12px',
    font: '600 12px -apple-system, system-ui, sans-serif',
    color: '#fff',
    background: '#1f6feb',
    border: '0',
    borderRadius: '6px',
    boxShadow: '0 2px 8px rgba(0,0,0,.3)',
    cursor: 'pointer',
  })
  button.addEventListener('click', () => {
    const pr = prFromPath()
    if (!pr) return
    button.disabled = true
    button.textContent = 'Opening…'
    chrome.runtime.sendMessage({ type, ...pr }, (res) => {
      const failed = chrome.runtime.lastError || !res?.ok
      button.textContent = failed ? 'Failed' : 'Opened in cmux'
      button.title = chrome.runtime.lastError?.message ?? res?.message ?? ''
      button.style.background = failed ? '#cf222e' : '#1a7f37'
      setTimeout(() => {
        button.disabled = false
        button.textContent = label
        button.style.background = '#1f6feb'
      }, 4000)
    })
  })
  return button
}

function sync() {
  const existing = document.getElementById(ID)
  if (!prFromPath()) return existing?.remove()
  const type = isMine() ? 'comments-review' : 'review'
  if (existing?.dataset.type === type) return
  existing?.remove()
  document.body.append(makeButton(type, type === 'review' ? 'Review PR' : 'Review comments'))
}

sync()
new MutationObserver(sync).observe(document.documentElement, { childList: true, subtree: true })
