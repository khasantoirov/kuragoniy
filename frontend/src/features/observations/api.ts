import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { api } from '@/lib/api/client'

/* Dars kuzatuvi (backend observations/). */

export interface ObsItem {
  id: number
  text: string
  score: number
}

export interface Observation {
  id: number
  teacher: { id: string; name: string }
  observer: { id: string | null; name: string }
  date: string
  journal_class: number | null
  class_label: string
  topic: string
  fan: string
  items: ObsItem[]
  average: number | null
  strengths: string
  recommendations: string
  reply: string
  replied_at: string | null
  seen_at: string | null
  created_at: string
  updated_at: string
  can_edit: boolean
  can_delete: boolean
  can_reply: boolean
}

export interface Criterion {
  id: number
  text: string
  order: number
  active: boolean
}

export interface ObsTeacher {
  id: string
  name: string
  classes: { id: number; label: string; fan: string }[]
}

export interface ObsInput {
  teacher?: string
  date: string
  journal_class: number | null
  class_label: string
  topic: string
  scores: Record<string, number>
  strengths: string
  recommendations: string
}

const KEY = ['observations'] as const

/** `mine`: the visits to one's own lessons (a teacher; an Admin on
 *  kuragoniy.uz, where they only teach). */
export function useObservations(mine: boolean, teacher = '') {
  return useQuery({
    queryKey: [...KEY, 'list', mine, teacher],
    queryFn: async () => (await api.get<Observation[]>('/observations/', {
      params: { ...(mine ? { mine: 1 } : {}), ...(teacher ? { teacher } : {}) },
    })).data,
  })
}

export function useObservation(id: number | null) {
  return useQuery({
    queryKey: [...KEY, 'one', id],
    enabled: !!id,
    queryFn: async () => (await api.get<Observation>(`/observations/${id}/`)).data,
  })
}

export function useCriteria(all = false) {
  return useQuery({
    queryKey: [...KEY, 'criteria', all],
    staleTime: 5 * 60_000,
    queryFn: async () => (await api.get<Criterion[]>('/observations/criteria/', { params: all ? { all: 1 } : {} })).data,
  })
}

export function useObsTeachers(enabled = true) {
  return useQuery({
    queryKey: [...KEY, 'teachers'],
    enabled,
    staleTime: 5 * 60_000,
    queryFn: async () => (await api.get<ObsTeacher[]>('/observations/teachers/')).data,
  })
}

export function useSaveObservation(id: number | null) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (body: ObsInput) => (id
      ? await api.patch<Observation>(`/observations/${id}/`, body)
      : await api.post<Observation>('/observations/', body)).data,
    onSuccess: () => qc.invalidateQueries({ queryKey: KEY }),
  })
}

export function useDeleteObservation() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (id: number) => api.delete(`/observations/${id}/`),
    onSuccess: () => qc.invalidateQueries({ queryKey: KEY }),
  })
}

export function useReplyObservation(id: number) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (reply: string) => (await api.post<Observation>(`/observations/${id}/reply/`, { reply })).data,
    onSuccess: (data) => {
      qc.setQueryData([...KEY, 'one', id], data)
      void qc.invalidateQueries({ queryKey: [...KEY, 'list'] })
    },
  })
}

export function useSaveCriteria() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (items: { id?: number; text: string; active: boolean }[]) =>
      (await api.put<Criterion[]>('/observations/criteria/', { items })).data,
    onSuccess: () => qc.invalidateQueries({ queryKey: [...KEY, 'criteria'] }),
  })
}

/** 4.5 and up good, 3.5 and up fine, below that weak — the pill's colour. */
export function scoreTone(v: number | null | undefined): 'ok' | 'mid' | 'bad' | 'muted' {
  if (v == null) return 'muted'
  return v >= 4.5 ? 'ok' : v >= 3.5 ? 'mid' : 'bad'
}

export const fmtScore = (v: number | null | undefined) => (v == null ? '—' : (Math.round(v * 10) / 10).toFixed(1))
