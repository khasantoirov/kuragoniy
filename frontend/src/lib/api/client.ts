import axios, { isAxiosError, type AxiosError, type InternalAxiosRequestConfig } from 'axios'

import { IS_ADMIN_HOST, panelSendsFan } from '@/lib/adminHost'
import { idleMs, setRemembered } from '@/lib/auth/idle'
import { deviceHeader, deviceReady } from '@/lib/device'
import { useViewAsUser, viewAsHeaderFor, viewAsUserHeaderFor } from '@/lib/viewAs'
import { useUIStore } from '@/store/uiStore'
import { yearParamFor } from '@/lib/year'

/**
 * Access token is kept in memory only (not localStorage) — the refresh
 * token lives in an httpOnly cookie set by the backend (see
 * backend/accounts/views.py), so a page reload re-derives a fresh access
 * token from /api/auth/refresh/ rather than ever persisting it client-side.
 */
let accessToken: string | null = null

export function setAccessToken(token: string | null) {
  accessToken = token
}

export function getAccessToken() {
  return accessToken
}

/** Fired when the server ends the session on a refresh — detail is its
 * reason code ('expired' after 24 hours, 'idle' after 30 minutes untouched,
 * 'revoked' when signed out elsewhere). AuthContext signs the app out. */
export const SESSION_ENDED_EVENT = 'af:session-ended'

export const api = axios.create({
  baseURL: '/api',
  withCredentials: true, // send the httpOnly refresh cookie on refresh calls
})

api.interceptors.request.use(async (config) => {
  if (accessToken) {
    config.headers.Authorization = `Bearer ${accessToken}`
  }
  // the o'quv yili picked in a year picker, on the lists it narrows
  const year = yearParamFor(config.method, config.url)
  if (year != null) config.params = { year, ...config.params }
  // Ko'rish rejimi → O'quvchi: the student portal's calls run as that pupil (reads only)
  const pupil = viewAsHeaderFor(config.url)
  if (pupil) config.headers['X-View-As-Student'] = pupil
  // Dasturchi → Rol: the whole app runs as the viewed account (reads only)
  const viewed = viewAsUserHeaderFor(config.url)
  if (viewed) config.headers['X-View-As-User'] = viewed
  // Fizika or STEAM — the window this tab is in (backend common/subjects.window)
  // (the panel's Boshqaruv sections send none: they see both fans at once)
  if (!IS_ADMIN_HOST || panelSendsFan(window.location.pathname)) config.headers['X-Fan'] = useUIStore.getState().subject
  // Sign-in and refresh carry the device details for the sessions list;
  // the hints resolve in milliseconds, but never hold a request for long.
  if (config.url?.includes('/auth/') || config.url?.includes('change-password')) {
    await Promise.race([deviceReady, new Promise((r) => setTimeout(r, 300))])
    const device = deviceHeader()
    if (device) config.headers['X-Device'] = device
  }
  return config
})

let refreshPromise: Promise<string | null> | null = null

async function refreshAccessToken(): Promise<string | null> {
  if (!refreshPromise) {
    refreshPromise = api
      .post('/auth/refresh/', { idle: Math.round(idleMs() / 1000) })
      .then((res) => {
        const token = res.data.access as string
        setAccessToken(token)
        return token
      })
      .catch((err: unknown) => {
        setAccessToken(null)
        if (isAxiosError(err) && err.response?.status === 401) {
          const code = (err.response.data as { code?: string } | undefined)?.code ?? ''
          window.dispatchEvent(new CustomEvent(SESSION_ENDED_EVENT, { detail: code }))
        }
        return null
      })
      .finally(() => {
        refreshPromise = null
      })
  }
  return refreshPromise
}

api.interceptors.response.use(
  (res) => {
    // a sign-in or refresh says what kind of session it is (lib/auth/idle.ts)
    if (res.config.url?.includes('/auth/')) setRemembered((res.data as { remember?: unknown } | undefined)?.remember)
    return res
  },
  async (error: AxiosError) => {
    const original = error.config as InternalAxiosRequestConfig & { _retried?: boolean }
    if (error.response?.status === 401 && original && !original._retried && !original.url?.includes('/auth/')) {
      original._retried = true
      const token = await refreshAccessToken()
      if (token) {
        original.headers.Authorization = `Bearer ${token}`
        return api(original)
      }
    }
    // the viewed account is gone (blocked, deleted): back to the developer's own
    const detail = (error.response?.data as { detail?: unknown } | undefined)?.detail
    if (error.response?.status === 403 && original?.headers?.['X-View-As-User']
        && typeof detail === 'string' && detail.startsWith("Bu ko'rinish endi yo'q")) {
      useViewAsUser.getState().clear()
      window.location.assign('/')
    }
    return Promise.reject(error)
  },
)

export { refreshAccessToken }
