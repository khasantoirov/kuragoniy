/* admin.kuragoniy.uz — the administration's own panel. The same build is
   served at both addresses; the address decides which app this is
   (routes/index.tsx). Only an Admin or the developer signs in there
   (backend common/adminhost.py); the session is separate per address. */

const { protocol, hostname, port } = window.location
const portPart = port ? `:${port}` : ''

/** The panel has its own address only once admin.kuragoniy.uz resolves and
 *  has its certificate: the build is made with VITE_ADMIN_PANEL=1 then.
 *  Until that, Boshqaruv stays at kuragoniy.uz/admin (routes/legacyAdmin). */
export const PANEL_ENABLED = import.meta.env.VITE_ADMIN_PANEL === '1'

/** This tab is the Boshqaruv paneli (admin.kuragoniy.uz, admin.localhost). */
export const IS_ADMIN_HOST = hostname.startsWith('admin.')

/** kuragoniy.uz — the platform itself. */
export const MAIN_ORIGIN = IS_ADMIN_HOST
  ? `${protocol}//${hostname.slice('admin.'.length)}${portPart}`
  : window.location.origin

/** admin.kuragoniy.uz — the panel. */
export const ADMIN_ORIGIN = IS_ADMIN_HOST
  ? window.location.origin
  : `${protocol}//admin.${hostname.replace(/^www\./, '')}${portPart}`

/** The panel's sections, by the old Boshqaruv tab keys (?bolim=) that
 *  bookmarks and notifications still carry. */
const OLD_TABS: Record<string, string> = {
  users: 'foydalanuvchilar',
  malumot: 'malumot',
  security: 'xavfsizlik',
  modules: 'modullar',
  himoya: 'himoya',
  litsenziya: 'litsenziyalar',
  yillar: 'yillar',
  sayt: 'sayt',
}

/** A panel address; `bolim` may be an old Boshqaruv tab key. */
export function panelUrl(bolim?: string | null): string {
  if (!PANEL_ENABLED && !IS_ADMIN_HOST) {
    // the panel's section as a tab of kuragoniy.uz/admin
    const key = bolim ? Object.entries(OLD_TABS).find(([, s]) => s === bolim)?.[0] ?? bolim : ''
    return `/admin${key ? `?bolim=${key}` : ''}`
  }
  const slug = bolim ? OLD_TABS[bolim] ?? bolim : ''
  return `${ADMIN_ORIGIN}/${slug}`
}

/** The panel's pages that work inside a fan window (Fizika or STEAM):
 *  they send it as X-Fan. The Boshqaruv sections see both fans at once. */
const PANEL_FAN_PATHS = ['/monitoring', '/statistics', '/timetable', '/manage', '/equipment-sheet', '/reports', '/obuna',
  '/shop', '/lessons', '/kits', '/library', '/qollanmalar', '/training', '/guide', '/help', '/mehmon', '/feed',
  '/achievements', '/notifications', '/journal', '/korinish', '/kuzatuv']

export function panelSendsFan(pathname: string): boolean {
  return PANEL_FAN_PATHS.some((p) => pathname === p || pathname.startsWith(`${p}/`))
}

/** The administration's links (its notifications') that live in the panel:
 *  on kuragoniy.uz, where an Admin and the developer only teach, they open
 *  admin.kuragoniy.uz instead (owner, 2026-11-27). Null for any other link. */
export function panelLinkFor(url: string | null | undefined): string | null {
  if (!url || IS_ADMIN_HOST || !PANEL_ENABLED) return null
  const [path, query = ''] = url.split('?')
  const has = (k: string, v: string) => new URLSearchParams(query).get(k) === v
  if (path === '/admin') return panelUrl(new URLSearchParams(query).get('bolim'))
  if (path === '/manage/reports') return `${ADMIN_ORIGIN}/reports`
  if (path === '/staffroom' && has('bolim', 'sorovlar')) return `${ADMIN_ORIGIN}/mehmon`
  const panelOnly = path.startsWith('/manage/') || path === '/statistics' || path === '/obuna'
    || (path === '/help' && has('bolim', 'murojaatlar')) || (path === '/shop' && has('bolim', 'sotuv'))
    || (path === '/reports' && has('bolim', 'baholash')) || (path === '/lessons' && has('sub', 'sorovlar'))
    // an answer to one's visit: the observer's side is the panel's (Dars kuzatuvi)
    || (path.startsWith('/kuzatuv') && has('rol', 'kuzatuvchi'))
  return panelOnly ? `${ADMIN_ORIGIN}${url}` : null
}

/** kuragoniy.uz opened in someone's view (panel → Ko'rinish): `korinish`
 *  a view key (a person's id, role:admin, role:boshliq) or `oquvchi` a
 *  pupil's id, with the fan window. lib/viewAs.ts picks it up there. */
export function viewLink(params: Record<string, string>): string {
  return `${MAIN_ORIGIN}/?${new URLSearchParams(params).toString()}`
}

/** A page of the platform, from inside the panel. */
export function siteUrl(path: string): string {
  return `${MAIN_ORIGIN}${path}`
}
