import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { api } from '@/lib/api/client'
import { useUIStore } from '@/store/uiStore'

import type { Drawing } from './model'

export type Circuit = {
  id: number
  title: string
  fan: 'fizika' | 'steam'
  data: Drawing
  shared: boolean
  owner: { id: number; name: string }
  mine: boolean
  copied_from: number | null
  created_at: string
  updated_at: string
}

/** One's own circuits of this window, or (shared) colleagues' shared ones. */
export function useCircuits(shared = false) {
  const fan = useUIStore((s) => s.subject)
  return useQuery({
    queryKey: ['circuits', fan, shared ? 'shared' : 'mine'],
    queryFn: async () => (await api.get<Circuit[]>('/circuits/', { params: shared ? { shared: 1 } : {} })).data,
  })
}

export function useCircuit(id: number | null) {
  return useQuery({
    queryKey: ['circuit', id],
    queryFn: async () => (await api.get<Circuit>(`/circuits/${id}/`)).data,
    enabled: id != null,
  })
}

export function useSaveCircuit() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (c: { id?: number; title?: string; data?: Drawing; shared?: boolean }) => {
      const { id, ...body } = c
      return id ? (await api.patch<Circuit>(`/circuits/${id}/`, body)).data : (await api.post<Circuit>('/circuits/', body)).data
    },
    onSuccess: (c) => {
      qc.setQueryData(['circuit', c.id], c)
      qc.invalidateQueries({ queryKey: ['circuits'] })
    },
  })
}

export function useCopyCircuit() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (id: number) => (await api.post<Circuit>(`/circuits/${id}/copy/`)).data,
    onSuccess: () => qc.invalidateQueries({ queryKey: ['circuits'] }),
  })
}

export function useDeleteCircuit() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (id: number) => api.delete(`/circuits/${id}/`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['circuits'] }),
  })
}

/** Puts a circuit on the Ustozlar lentasi: its picture, a few words and a
 *  link that opens it (it becomes shared so colleagues can). */
export async function postToFeed(c: { id: number }, body: string, picture: Blob) {
  await api.patch(`/circuits/${c.id}/`, { shared: true })
  const form = new FormData()
  form.append('body', body)
  form.append('link_url', `${window.location.origin}/lab/sxema/${c.id}`)
  form.append('image', new File([picture], 'sxema.png', { type: 'image/png' }))
  await api.post('/feed/', form)
}
