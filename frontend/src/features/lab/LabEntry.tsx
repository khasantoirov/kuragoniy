import { lazy, Suspense } from 'react'

import { Skeleton } from '@/components/Skeleton'
import { useUIStore } from '@/store/uiStore'

import { LabHub } from './LabHub'

// the virtual lab (~250 KB, the Fizika window's) — never loaded in STEAM
const LabPage = lazy(() => import('./LabPage').then((m) => ({ default: m.LabPage })))

/** /lab: the Fizika window opens straight into the virtual laboratory (the
 *  hub cards on top were removed, owner 2026-12-08); STEAM keeps its hub
 *  (kits, videos, materials). */
export function LabEntry() {
  const fan = useUIStore((s) => s.subject)
  if (fan !== 'fizika') return <LabHub />
  return <Suspense fallback={<Skeleton lines={5} />}><LabPage /></Suspense>
}
