import { isAxiosError } from 'axios'
import { useSyncExternalStore } from 'react'

import { api } from '@/lib/api/client'

import type { AttendanceStatus, Grid, GridDay } from './types'

/* Internetsiz jurnal (owner, 2026-11-29: «Davomat va baholar»): a day
   page save made without a connection waits here — in this browser's
   storage, so a closed tab doesn't lose it — and goes to the server by
   itself once the connection is back (JournalSync). One entry per class
   and date; a later save of the same day merges into it. Each entry is
   its teacher's: another account signed in on the device never sends it. */

export interface DayChanges {
  date: string
  chorak: number
  topic: string
  period?: number | null
  marks: { student_id: number; mark: number | null }[]
  attendance: { student_id: number; status: AttendanceStatus | null }[]
}

export interface QueuedDay {
  key: string
  user: string
  classId: number
  label: string
  payload: DayChanges
  at: number
  /** the server refused it (a closed day, …): kept until the teacher drops it */
  error?: string
}

const STORE = 'ke-journal-queue'
let items: QueuedDay[] = load()
const listeners = new Set<() => void>()

function load(): QueuedDay[] {
  try {
    const raw = JSON.parse(localStorage.getItem(STORE) || '[]')
    return Array.isArray(raw) ? raw : []
  } catch {
    return []
  }
}

function commit(next: QueuedDay[]) {
  items = next
  try {
    localStorage.setItem(STORE, JSON.stringify(items))
  } catch {
    // storage full or blocked: the queue still lives while the page is open
  }
  listeners.forEach((l) => l())
}

function subscribe(listener: () => void) {
  listeners.add(listener)
  const onStorage = (e: StorageEvent) => {
    if (e.key === STORE) {
      items = load()
      listener()
    }
  }
  window.addEventListener('storage', onStorage)
  return () => {
    listeners.delete(listener)
    window.removeEventListener('storage', onStorage)
  }
}

/** The entries waiting for this account (all when `user` is empty). */
export function useQueued(user: string | undefined): QueuedDay[] {
  const all = useSyncExternalStore(subscribe, () => items)
  return user ? all.filter((x) => x.user === user) : []
}

function merge(a: DayChanges, b: DayChanges): DayChanges {
  const att = new Map(a.attendance.map((x) => [x.student_id, x]))
  b.attendance.forEach((x) => att.set(x.student_id, x))
  const marks = new Map(a.marks.map((x) => [x.student_id, x]))
  b.marks.forEach((x) => marks.set(x.student_id, x))
  return { ...b, attendance: [...att.values()], marks: [...marks.values()] }
}

export function queueDay(user: string, classId: number, label: string, payload: DayChanges) {
  const key = `${user}:${classId}:${payload.date}`
  const old = items.find((x) => x.key === key)
  const entry: QueuedDay = { key, user, classId, label, payload: old ? merge(old.payload, payload) : payload, at: Date.now() }
  commit([...items.filter((x) => x.key !== key), entry])
}

export function dropQueued(key: string) {
  commit(items.filter((x) => x.key !== key))
}

/** No connection at all (as opposed to the server saying no). */
export function isOfflineError(err: unknown): boolean {
  if (typeof navigator !== 'undefined' && navigator.onLine === false) return true
  return isAxiosError(err) && !err.response
}

/** The saved day as the server would show it — so the page shows what
 *  was entered while it waits. */
export function applyToGrid(grid: Grid, p: DayChanges): Grid {
  const days = [...grid.days]
  const i = days.findIndex((d) => d.date === p.date)
  const base: GridDay = i >= 0 ? days[i] : { id: -Date.now(), date: p.date, chorak: p.chorak, topic: '', period: null, marks: {}, attendance: {} }
  const day: GridDay = { ...base, chorak: p.chorak, topic: p.topic, period: p.period ?? null, marks: { ...base.marks }, attendance: { ...base.attendance } }
  for (const a of p.attendance) {
    if (a.status) day.attendance[a.student_id] = a.status
    else delete day.attendance[a.student_id]
  }
  for (const m of p.marks) {
    if (m.mark == null) delete day.marks[m.student_id]
    else day.marks[m.student_id] = m.mark
  }
  if (i >= 0) days[i] = day
  else days.push(day)
  days.sort((a, b) => a.date.localeCompare(b.date))
  return { ...grid, days }
}

let flushing = false

/** Sends this account's waiting days, oldest first; stops at the first
 *  "no connection". Returns how many went through. */
export async function flushQueue(user: string, onSaved: (classId: number, grid: Grid) => void): Promise<number> {
  if (flushing || !user) return 0
  flushing = true
  let sent = 0
  try {
    const mine = items.filter((x) => x.user === user && !x.error).sort((a, b) => a.at - b.at)
    for (const entry of mine) {
      try {
        const res = await api.post<Grid>(`/journal/classes/${entry.classId}/bulk-marks/`, entry.payload)
        commit(items.filter((x) => x.key !== entry.key))
        onSaved(entry.classId, res.data)
        sent += 1
      } catch (err) {
        if (isOfflineError(err)) break
        const detail = isAxiosError(err) ? (err.response?.data as { detail?: string } | undefined)?.detail : undefined
        commit(items.map((x) => (x.key === entry.key ? { ...x, error: detail || 'Server qabul qilmadi' } : x)))
      }
    }
  } finally {
    flushing = false
  }
  return sent
}
