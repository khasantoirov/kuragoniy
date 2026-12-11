import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import { Avatar } from '@/components/Avatar'
import { EmptyState } from '@/components/EmptyState'
import { PageTabs } from '@/components/PageTabs'
import { Skeleton } from '@/components/Skeleton'
import { PageHead, Segmented } from '@/features/portal/ui'
import { IC } from '@/icons'
import { isObserver, isOversight, useAuth } from '@/lib/auth/AuthContext'

import { type Board as BoardData, type BoardRow, type Period, useLeaderboard } from './api'
import { BadgeGrid } from './BadgeGrid'
import './achievements.css'

const PARTS: { key: string; label: string }[] = [
  { key: 'hisobot', label: 'Dars hisoboti' },
  { key: 'alo_dars', label: "A'lo dars (5 ball)" },
  { key: 'tayyor', label: 'Darsga tayyorgarlik' },
  { key: 'vazifa', label: 'Vazifa' },
  { key: 'jurnal', label: 'Jurnaldagi dars kuni' },
  { key: 'modul', label: 'Malaka oshirish moduli' },
  { key: 'malaka', label: 'Sertifikat' },
  { key: 'mehmon', label: 'Mehmon ustoz' },
]

const MONTHS = ['yanvar', 'fevral', 'mart', 'aprel', 'may', 'iyun', 'iyul', 'avgust', 'sentyabr', 'oktyabr', 'noyabr', 'dekabr']

function monthKey(offset: number) {
  const d = new Date()
  d.setDate(1)
  d.setMonth(d.getMonth() - offset)
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`
}

/** "8–14-dekabr", "29-noyabr – 5-dekabr", "dekabr 2026", "2026–2027 o'quv yili". */
function periodText(data: BoardData, t: (k: string) => string) {
  if (data.period === 'umumiy' || !data.start || !data.end) return t('Barcha vaqt')
  const [ys, ms, ds] = data.start.split('-').map(Number)
  const [, me, de] = data.end.split('-').map(Number)
  if (data.period === 'yil') return `${data.label.replace('-', '–')} ${t("o'quv yili")}`
  if (data.period === 'oy') return `${t(MONTHS[ms - 1])} ${ys}`
  if (data.period === 'kun') return `${ds}-${t(MONTHS[ms - 1])}`
  return ms === me ? `${ds}–${de}-${t(MONTHS[me - 1])}` : `${ds}-${t(MONTHS[ms - 1])} – ${de}-${t(MONTHS[me - 1])}`
}

/** One's points broken down by what they came from. */
function Parts({ row, points }: { row: BoardRow; points: Record<string, number> }) {
  const { t } = useTranslation()
  return (
    <ul className="board__parts">
      {PARTS.filter((p) => row.counts[p.key]).map((p) => (
        <li key={p.key}><span>{t(p.label)}</span><span>{row.counts[p.key]} × {points[p.key]} = <b>{row.counts[p.key] * (points[p.key] ?? 0)}</b></span></li>
      ))}
    </ul>
  )
}

/** The top three on steps: the first in the middle, raised. */
function Podium({ rows, me, open, onOpen }: { rows: BoardRow[]; me?: string; open: string | null; onOpen: (id: string) => void }) {
  const { t } = useTranslation()
  const seats = [rows[1], rows[0], rows[2]]
  return (
    <ol className="podium" aria-label={t('Eng faol uchlik')}>
      {seats.map((r, i) => {
        const place = [2, 1, 3][i]
        if (!r) return <li key={`e${place}`} className={`podium__seat podium__seat--${place} is-empty`} aria-hidden="true"><span className="podium__step">{place}</span></li>
        return (
          <li key={r.user} className={`podium__seat podium__seat--${place} ${r.user === me ? 'is-me' : ''}`}>
            <button type="button" className="podium__who" onClick={() => onOpen(r.user)} aria-expanded={open === r.user}>
              <span className="podium__av">
                <Avatar name={r.name} photo={r.photo} className="board__av" />
                <span className="podium__medal" aria-hidden="true">{place}</span>
              </span>
              <span className="podium__name">{r.name}</span>
              <b className="podium__pts">{r.points} <small>{t('ball')}</small></b>
            </button>
            <span className="podium__step">{place}-{t("o'rin")}</span>
          </li>
        )
      })}
    </ol>
  )
}

const PERIOD_TABS: { value: Period; label: string }[] = [
  { value: 'kun', label: 'Bugun' },
  { value: 'hafta', label: 'Shu hafta' },
  { value: 'oy', label: 'Oy' },
  { value: 'yil', label: "O'quv yili" },
  { value: 'umumiy', label: 'Umumiy' },
]

function Board() {
  const { t } = useTranslation()
  const { user } = useAuth()
  const [period, setPeriod] = useState<Period>('oy')
  const [month, setMonth] = useState(monthKey(0))
  const { data, isLoading } = useLeaderboard(period, month)
  const [open, setOpen] = useState<string | null>(null)
  const rows = data?.rows ?? []
  const podium = rows.slice(0, 3)
  const rest = rows.slice(3, 20)
  const me = rows.find((r) => r.user === user?.id)
  const shown = me && me.rank > 20 ? [...rest, me] : rest
  const openRow = podium.find((r) => r.user === open)
  const toggle = (id: string) => setOpen(open === id ? null : id)

  return (
    <div className="board-wrap">
      <div className="achv__bar">
        <Segmented value={period} onChange={(p) => { setPeriod(p); setOpen(null) }}
          options={PERIOD_TABS.map((o) => ({ value: o.value, label: t(o.label) }))} />
        {period === 'oy' && (
          <select className="input input--sm achv__month" value={month} onChange={(e) => setMonth(e.target.value)} aria-label={t('Oy')}>
            {[0, 1, 2, 3, 4, 5].map((k) => {
              const key = monthKey(k)
              const [y, m] = key.split('-').map(Number)
              return <option key={key} value={key}>{k === 0 ? t('Shu oy') : k === 1 ? t("O'tgan oy") : `${t(MONTHS[m - 1])} ${y}`}</option>
            })}
          </select>
        )}
      </div>

      {data && (
        <>
          <p className="board-per">{IC.calendar} {periodText(data, t)}</p>
          <div className="board-stats">
            <div><b>{rows.length}<small>/{data.teachers}</small></b><span>{t('ball olgan ustozlar')}</span></div>
            <div><b>{rows[0]?.points ?? 0}</b><span>{t('yetakchining balli')}</span></div>
            {!isObserver(user) && (me
              ? <div className="is-me"><b>{me.rank}<small>-{t("o'rin")}</small></b><span>{t('sizda')} {me.points} {t('ball')}</span></div>
              : <div><b>—</b><span>{t("siz hali ball olmagansiz")}</span></div>)}
          </div>
        </>
      )}

      {isLoading && <Skeleton lines={6} />}
      {!isLoading && !rows.length && <EmptyState title={t("Bu davrda hali ball yo'q")} hint={t("Dars hisoboti, darsga tayyorgarlik, vazifa va jurnal yuritish ball beradi.")} />}
      {!!podium.length && <Podium rows={podium} me={user?.id} open={open} onOpen={toggle} />}
      {openRow && data && <div className="board__row board__row--open"><Parts row={openRow} points={data.points} /></div>}
      {!!shown.length && (
        <ol className="board" start={4}>
          {shown.map((r) => (
            <li key={r.user} className={`board__row ${r.user === user?.id ? 'is-me' : ''}`}>
              <button type="button" className="board__main" onClick={() => toggle(r.user)} aria-expanded={open === r.user}>
                <span className="board__rank">{r.rank}</span>
                <Avatar name={r.name} photo={r.photo} className="board__av" />
                <span className="board__name">{r.name}{r.user === user?.id ? ` · ${t('siz')}` : ''}</span>
                <b className="board__pts">{r.points} {t('ball')}</b>
              </button>
              {open === r.user && data && <Parts row={r} points={data.points} />}
            </li>
          ))}
        </ol>
      )}

      <details className="achv__rules">
        <summary>{t('Ball qanday hisoblanadi?')}</summary>
        <ul>{PARTS.map((p) => <li key={p.key}>{t(p.label)}: <b>+{data?.points[p.key] ?? '…'}</b></li>)}</ul>
        <p className="form__note">{t("Reyting faollikni ko'rsatadi: tanlangan davrda qilingan ishlar hisoblanadi. Sifat bahosi faqat «a'lo dars» bonusi orqali qo'shiladi.")}</p>
      </details>
    </div>
  )
}

/** Reyting va nishonlar — the month's most active teachers, and one's badges. */
export function AchievementsPage() {
  const { t } = useTranslation()
  const { user } = useAuth()
  const teacher = !isObserver(user)
  return (
    <div>
      <PageHead title={t('Reyting va nishonlar')}
        sub={t("Ustozlarning faollik reytingi — bugun, hafta, oy, o'quv yili va umumiy — hamda platformadagi ishingiz uchun beriladigan nishonlar: bronza, kumush, oltin.")} />
      <PageTabs tabs={[
        { key: 'reyting', label: 'Ustozlar reytingi', element: <Board />, show: teacher || isOversight(user) },
        { key: 'nishonlar', label: 'Nishonlarim', element: <section className="panel"><BadgeGrid /></section>, show: teacher },
      ]} />
    </div>
  )
}
