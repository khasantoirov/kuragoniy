/**
 * Inactivity tracking for the auto-logout (owner, 2026-12-08): a session
 * with «Eslab qolish» never ends for idleness; one without it ends after
 * 12 hours untouched (backend accounts/sessions.py idle_limit). The last moment the
 * user touched the screen (pointer, keys, scroll) is kept in localStorage,
 * so every open tab of the site shares it: working in one tab keeps the
 * others signed in, and when the limit passes they all sign out together.
 * The same number goes to the server with each token refresh
 * (lib/api/client.ts), which refuses a session reported idle for too long.
 */
const KEY = 'af-last-active'
const IDLE_LIMIT_MS = 12 * 60 * 60_000

/** The session's kind as the server last said (login / refresh answers). */
let remembered = true
export function setRemembered(value: unknown) {
  if (typeof value === 'boolean') remembered = value
}
/** null: no idle logout for this session. */
export const idleLimitMs = () => (remembered ? null : IDLE_LIMIT_MS)
/** The warning with a countdown appears this long before the logout. */
export const IDLE_WARN_MS = 2 * 60_000
const WRITE_EVERY_MS = 5_000

let memory = 0
let written = 0

export function markActive(force = false) {
  const now = Date.now()
  memory = now
  if (!force && now - written < WRITE_EVERY_MS) return
  written = now
  try {
    localStorage.setItem(KEY, String(now))
  } catch {
    // Storage blocked — this tab still tracks itself in memory.
  }
}

export function lastActive(): number {
  let stored = 0
  try {
    stored = Number(localStorage.getItem(KEY)) || 0
  } catch {
    // ignore
  }
  return Math.max(stored, memory) || Date.now()
}

export function idleMs() {
  return Math.max(0, Date.now() - lastActive())
}
