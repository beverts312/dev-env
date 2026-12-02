// A button on your own pull requests that opens a cmux workspace running /pr-comments-review on them.
// GitHub swaps pages without reloading, so the button is kept in step with the URL as it changes.
const ID = 'be-comments-review'
const PR_PATH = /^\/([^/]+\/[^/]+)\/pull\/(\d+)(?:\/|$)/

const prFromPath = () => {
  const m = PR_PATH.exec(location.pathname)
  return m ? { repo: m[1], number: Number(m[2]) } : null
}

// False only when the page shows both who you are and who opened the PR, and they differ
const isMine = () => {
  const me = document.querySelector('meta[name="user-login"]')?.content
  const author = document.querySelector('.gh-header-meta .author')?.textContent?.trim()
  return !me || !author || me.toLowerCase() === author.toLowerCase()
}

function makeButton() {
  const button = document.createElement('button')
  button.id = ID
  button.type = 'button'
  button.textContent = 'Review comments'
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
    chrome.runtime.sendMessage({ type: 'comments-review', ...pr }, (res) => {
      const failed = chrome.runtime.lastError || !res?.ok
      button.textContent = failed ? 'Failed' : 'Opened in cmux'
      button.title = chrome.runtime.lastError?.message ?? res?.message ?? ''
      button.style.background = failed ? '#cf222e' : '#1a7f37'
      setTimeout(() => {
        button.disabled = false
        button.textContent = 'Review comments'
        button.style.background = '#1f6feb'
      }, 4000)
    })
  })
  return button
}

function sync() {
  const existing = document.getElementById(ID)
  if (!prFromPath() || !isMine()) return existing?.remove()
  if (!existing) document.body.append(makeButton())
}

sync()
new MutationObserver(sync).observe(document.documentElement, { childList: true, subtree: true })
