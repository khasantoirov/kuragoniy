import { useQuery } from '@tanstack/react-query'

import type { IC } from '@/icons'
import { api } from '@/lib/api/client'

/* Reyting va nishonlar (backend achievements/). */

export interface Badge {
  key: string
  label: string
  icon: keyof typeof IC
  unit: string
  tiers: number[]
  tier: number
  tier_name: string
  value: number
  next: number | null
  earned_at: string | null
}

export interface BoardRow {
  user: string
  name: string
  photo: string | null
  points: number
  counts: Record<string, number>
  rank: number
}

export type Period = 'kun' | 'hafta' | 'oy' | 'yil' | 'umumiy'

export interface Board {
  period: Period
  month: string | null
  label: string
  /** first and last day of the period (ISO); null for all time */
  start: string | null
  end: string | null
  /** the window's teachers taking part (those with no points too) */
  teachers: number
  rows: BoardRow[]
  points: Record<string, number>
}

export function useBadges(student = false) {
  return useQuery({
    queryKey: ['achievements', 'badges', student],
    queryFn: async () => (await api.get<Badge[]>(student ? '/student/badges/' : '/achievements/badges/')).data,
  })
}

export function useLeaderboard(period: Period, month: string) {
  return useQuery({
    queryKey: ['achievements', 'board', period, period === 'oy' ? month : ''],
    queryFn: async () => (await api.get<Board>('/achievements/leaderboard/', {
      params: period === 'oy' ? { period, month } : { period },
    })).data,
    placeholderData: (prev) => prev,
  })
}
