import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import { Skeleton } from '@/components/Skeleton'
import { Meter, Segmented } from '@/features/portal/ui'
import { IC } from '@/icons'

import { type Badge, useBadges } from './api'
import './achievements.css'

const TIER_LABEL = ['', 'Bronza', 'Kumush', 'Oltin']
type Filter = 'all' | 'held' | 'near' | 'none'

/** How far along to the next tier (0…1); a maxed badge is done. */
const ratio = (b: Badge) => (b.next ? b.value / b.next : 1)

function thisMonth(iso: string | null) {
  if (!iso) return false
  const d = new Date(iso)
  const now = new Date()
  return d.getFullYear() === now.getFullYear() && d.getMonth() === now.getMonth()
}

/** The badges one holds and how far to the next tier — staff (Reyting va
 * nishonlar) and pupils (profile) alike: a summary (badges, tiers, medals,
 * this month), the nearest next tier, filters, and each badge with its
 * three steps (2026-12-11, after uchqun.app's «Yutuqlar»). */
export function BadgeGrid({ student = false }: { student?: boolean }) {
  const { t } = useTranslation()
  const { data, isLoading } = useBadges(student)
  const [filter, setFilter] = useState<Filter>('all')
  if (isLoading) return <Skeleton lines={4} />
  if (!data?.length) return null

  const held = data.filter((b) => b.tier > 0)
  const tiers = data.reduce((s, b) => s + b.tier, 0)
  const medals = [1, 2, 3].map((n) => data.filter((b) => b.tier === n).length)
  const fresh = held.filter((b) => thisMonth(b.earned_at)).length
  const open = data.filter((b) => b.next != null)
  const nearest = [...open].sort((a, b) => ratio(b) - ratio(a))[0]
  const shown = filter === 'held' ? held
    : filter === 'none' ? data.filter((b) => b.tier === 0)
      : filter === 'near' ? [...open].sort((a, b) => ratio(b) - ratio(a))
        : data

  return (
    <>
      <div className="achv-sum">
        <div className="achv-sum__tile">
          <span>{t('Nishonlar')}</span>
          <b>{held.length}<small>/{data.length}</small></b>
        </div>
        <div className="achv-sum__tile">
          <span>{t('Darajalar')}</span>
          <b>{tiers}<small>/{data.length * 3}</small></b>
          <span className="achv-sum__medals">
            {medals.map((n, i) => (
              <i key={i} className={`achv-sum__m achv-sum__m--t${i + 1}`} title={t(TIER_LABEL[i + 1])}>{n}</i>
            ))}
          </span>
        </div>
        <div className="achv-sum__tile">
          <span>{t('Shu oy')}</span>
          <b>{fresh}</b>
          <small>{t('yangi daraja')}</small>
        </div>
        {nearest && (
          <div className="achv-sum__near">
            <span>{t('Eng yaqin nishon')}</span>
            <b>{t(nearest.label)} — {t(TIER_LABEL[nearest.tier + 1])}</b>
            <Meter value={nearest.value} max={nearest.next ?? 1} label={t(nearest.label)} />
            <small>{nearest.value} / {nearest.next} {t(nearest.unit)} · {(nearest.next ?? 0) - nearest.value} {t('qoldi')}</small>
          </div>
        )}
      </div>

      <div className="achv__filters">
        <Segmented value={filter} onChange={setFilter} options={[
          { value: 'all', label: `${t('Hammasi')} · ${data.length}` },
          { value: 'held', label: `${t('Olinganlar')} · ${held.length}` },
          { value: 'near', label: t('Yaqin qolganlar') },
          { value: 'none', label: `${t('Olinmaganlar')} · ${data.length - held.length}` },
        ]} />
      </div>

      {!shown.length && <p className="achv__empty">{filter === 'held' ? t("Hali nishon olinmagan — birinchisi yaqin!") : t("Bu yerda hozircha nishon yo'q.")}</p>}
      <ul className="achv">
        {shown.map((b) => (
          <li key={b.key} className={`achv__b achv__b--t${b.tier}`}>
            <span className="achv__ic" aria-hidden="true">{IC[b.icon] ?? IC.star}</span>
            <div className="achv__body">
              <b>{t(b.label)}</b>
              <small>{b.tier ? t(TIER_LABEL[b.tier]) : t('Hali olinmagan')}</small>
              <ol className="achv__steps" aria-label={t('Darajalar')}>
                {b.tiers.map((need, i) => (
                  <li key={i} className={`achv__step achv__step--t${i + 1} ${b.tier > i ? 'is-on' : ''}`} title={`${t(TIER_LABEL[i + 1])}: ${need} ${t(b.unit)}`}>
                    <i aria-hidden="true" />{need}
                  </li>
                ))}
              </ol>
              {b.next != null ? (
                <>
                  <Meter value={b.value} max={b.next} label={t(b.label)} />
                  <small className="achv__next">{b.value} / {b.next} {t(b.unit)} — {t(TIER_LABEL[b.tier + 1])}</small>
                </>
              ) : (
                <small className="achv__next">✓ {b.value} {t(b.unit)} — {t('eng yuqori daraja')}</small>
              )}
            </div>
          </li>
        ))}
      </ul>
    </>
  )
}
