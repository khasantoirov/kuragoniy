import { useEffect, useMemo, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'

import { useToast } from '@/components/Toast'
import { errText, fmtDate, PageHead, Segmented, StatTile, StatusPill } from '@/features/portal/ui'
import { IC } from '@/icons'
import { isAdmin, isOversight, useAuth } from '@/lib/auth/AuthContext'

import { type Criterion, fmtScore, scoreTone, useCriteria, useObservations, useObsTeachers, useSaveCriteria } from './api'
import './observations.css'

/** Dars kuzatuvi: the administration's visits (Rahbar and Kuzatuvchi on
 *  kuragoniy.uz, an Admin in the panel) or — for a teacher — the visits to
 *  their own lessons. */
export function ObservationsPage() {
  const { t } = useTranslation()
  const { user } = useAuth()
  // isAdmin() is false for an Admin on kuragoniy.uz (there they only teach)
  const observing = isOversight(user)
  const editsCriteria = isAdmin(user)
  const [tab, setTab] = useState<'list' | 'criteria'>('list')

  return (
    <div className="obs">
      <PageHead
        title={t('Dars kuzatuvi')}
        sub={observing
          ? t("Darslarni kuzatish, mezonlar bo'yicha baholash va tavsiyalar")
          : t('Darslaringiz kuzatuvi natijalari va tavsiyalar')}
        actions={observing && tab === 'list' && (
          <Link className="btn btn--primary" to="/kuzatuv/yangi">{IC.edit} {t('Yangi kuzatuv')}</Link>
        )}
      />
      {editsCriteria && (
        <div className="obs__tabs">
          <Segmented value={tab} onChange={setTab}
            options={[{ value: 'list', label: t('Kuzatuvlar') }, { value: 'criteria', label: t('Mezonlar') }]} />
        </div>
      )}
      {tab === 'criteria' && editsCriteria ? <CriteriaEditor /> : <ObservationList observing={observing} />}
    </div>
  )
}

function ObservationList({ observing }: { observing: boolean }) {
  const { t } = useTranslation()
  const [teacher, setTeacher] = useState('')
  const list = useObservations(!observing, teacher)
  const teachers = useObsTeachers(observing)
  const rows = list.data ?? []

  const stats = useMemo(() => {
    const scored = rows.filter((r) => r.average != null)
    const avg = scored.length ? scored.reduce((s, r) => s + (r.average ?? 0), 0) / scored.length : null
    return { count: rows.length, avg, replied: rows.filter((r) => r.reply).length, unseen: rows.filter((r) => !r.seen_at).length }
  }, [rows])

  return (
    <>
      {rows.length > 0 && (
        <div className="obs__tiles">
          <StatTile label={t('Kuzatuvlar')} value={stats.count} />
          <StatTile label={t("O'rtacha ball")} value={fmtScore(stats.avg)} hint={t('5 balldan')}
            tone={stats.avg == null ? undefined : stats.avg >= 4.5 ? 'ok' : stats.avg >= 3.5 ? 'warn' : 'bad'} />
          {observing
            ? <StatTile label={t('Javob berilgan')} value={`${stats.replied}/${stats.count}`} />
            : <StatTile label={t("Ko'rilmagan")} value={stats.unseen} />}
        </div>
      )}

      {observing && (teachers.data?.length ?? 0) > 0 && (
        <div className="obs__filter">
          <select className="input" value={teacher} onChange={(e) => setTeacher(e.target.value)} aria-label={t("O'qituvchi")}>
            <option value="">{t("Barcha o'qituvchilar")}</option>
            {teachers.data!.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
          </select>
        </div>
      )}

      {list.isLoading ? (
        <div className="panel"><p className="prose prose--note">{t('Yuklanmoqda…')}</p></div>
      ) : rows.length === 0 ? (
        <div className="panel obs__empty">
          <span className="obs__empty-ic">{IC.eye}</span>
          <p>{observing ? t("Hali kuzatuv yo'q. «Yangi kuzatuv» bilan birinchisini qo'shing.") : t('Darslaringiz hali kuzatilmagan.')}</p>
        </div>
      ) : (
        <ul className="obs__list">
          {rows.map((o) => (
            <li key={o.id}>
              <Link to={`/kuzatuv/${o.id}`} className="obs__row">
                <span className={`obs__score obs__score--${scoreTone(o.average)}`}>{fmtScore(o.average)}</span>
                <span className="obs__main">
                  <span className="obs__who">{observing ? o.teacher.name : o.observer.name}</span>
                  <span className="obs__meta">
                    {fmtDate(o.date)}{o.class_label ? ` · ${o.class_label}` : ''}{o.topic ? ` · ${o.topic}` : ''}
                  </span>
                </span>
                <span className="obs__state">
                  {observing
                    ? (o.reply ? <StatusPill tone="info">{t('Javob bor')}</StatusPill> : !o.seen_at && <StatusPill tone="muted">{t("Ko'rilmagan")}</StatusPill>)
                    : !o.seen_at && <StatusPill tone="mid">{t('Yangi')}</StatusPill>}
                </span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </>
  )
}

type Row = { id?: number; text: string; active: boolean; key: string }

/** The checklist (Admin, Rahbar, the developer): the order is the list's,
 *  a removed line is switched off — old visits keep their own copy. */
function CriteriaEditor() {
  const { t } = useTranslation()
  const toast = useToast()
  const criteria = useCriteria(true)
  const save = useSaveCriteria()
  const [rows, setRows] = useState<Row[] | null>(null)

  useEffect(() => {
    if (criteria.data && rows === null) {
      setRows(criteria.data.filter((c: Criterion) => c.active).map((c) => ({ id: c.id, text: c.text, active: true, key: `c${c.id}` })))
    }
  }, [criteria.data, rows])

  if (!rows) return <div className="panel"><p className="prose prose--note">{t('Yuklanmoqda…')}</p></div>
  const set = (i: number, patch: Partial<Row>) => setRows(rows.map((r, j) => (j === i ? { ...r, ...patch } : r)))
  const move = (i: number, d: -1 | 1) => {
    const next = [...rows]
    const [x] = next.splice(i, 1)
    next.splice(i + d, 0, x)
    setRows(next)
  }
  const onSave = async () => {
    try {
      const res = await save.mutateAsync(rows.filter((r) => r.text.trim()).map(({ id, text, active }) => ({ id, text: text.trim(), active })))
      setRows(res.filter((c) => c.active).map((c) => ({ id: c.id, text: c.text, active: true, key: `c${c.id}` })))
      toast(t('Saqlandi'))
    } catch (err) {
      toast(t(errText(err)), 'error')
    }
  }

  return (
    <section className="panel">
      <h3 className="panel__title">{t('Kuzatuv mezonlari')}</h3>
      <p className="prose prose--note">{t("Har bir mezon 1 dan 5 gacha baholanadi. O'zgartirish eski kuzatuvlarga ta'sir qilmaydi.")}</p>
      <ol className="obs__crit">
        {rows.map((r, i) => (
          <li key={r.key} className="obs__crit-row">
            <span className="obs__crit-n">{i + 1}</span>
            <input className="input" value={r.text} maxLength={200} onChange={(e) => set(i, { text: e.target.value })}
              aria-label={`${t('Mezon')} ${i + 1}`} />
            <button type="button" className="icon-btn" disabled={i === 0} onClick={() => move(i, -1)} aria-label={t('Yuqoriga')}>
              <span className="obs__up">{IC.chevron}</span>
            </button>
            <button type="button" className="icon-btn" disabled={i === rows.length - 1} onClick={() => move(i, 1)} aria-label={t('Pastga')}>
              <span className="obs__down">{IC.chevron}</span>
            </button>
            <button type="button" className="icon-btn" disabled={rows.length === 1} onClick={() => setRows(rows.filter((_, j) => j !== i))}
              aria-label={t("O'chirish")}>{IC.trash}</button>
          </li>
        ))}
      </ol>
      <div className="obs__crit-acts">
        <button type="button" className="btn" disabled={rows.length >= 20}
          onClick={() => setRows([...rows, { text: '', active: true, key: `n${Date.now()}` }])}>{t("Mezon qo'shish")}</button>
        <button type="button" className="btn btn--primary" disabled={save.isPending || !rows.some((r) => r.text.trim())} onClick={onSave}>
          {t('Saqlash')}
        </button>
      </div>
    </section>
  )
}
