import { useEffect, useMemo, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useNavigate, useParams } from 'react-router-dom'

import { useToast } from '@/components/Toast'
import { errText, PageHead } from '@/features/portal/ui'
import { isOversight, useAuth } from '@/lib/auth/AuthContext'

import { fmtScore, scoreTone, useCriteria, useObservation, useObsTeachers, useSaveObservation } from './api'
import './observations.css'

const SCORES = [1, 2, 3, 4, 5]
const today = () => {
  const d = new Date()
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}

/** /kuzatuv/yangi and /kuzatuv/:id/tahrir — the visit's form: whom, which
 *  class, every criterion 1–5, what went well and what to improve. */
export function ObservationForm() {
  const { t } = useTranslation()
  const toast = useToast()
  const navigate = useNavigate()
  const { user } = useAuth()
  const { id } = useParams()
  const editId = id ? Number(id) : null
  const existing = useObservation(editId)
  const criteria = useCriteria()
  const teachers = useObsTeachers(!editId)
  const save = useSaveObservation(editId)

  const [teacher, setTeacher] = useState('')
  const [date, setDate] = useState(today())
  const [classId, setClassId] = useState<number | null>(null)
  const [classLabel, setClassLabel] = useState('')
  const [topic, setTopic] = useState('')
  const [scores, setScores] = useState<Record<string, number>>({})
  const [strengths, setStrengths] = useState('')
  const [recs, setRecs] = useState('')
  const [loaded, setLoaded] = useState(false)

  useEffect(() => {
    const o = existing.data
    if (!o || loaded) return
    setTeacher(o.teacher.id)
    setDate(o.date)
    setClassId(o.journal_class)
    setClassLabel(o.class_label)
    setTopic(o.topic)
    setScores(Object.fromEntries(o.items.map((i) => [String(i.id), i.score])))
    setStrengths(o.strengths)
    setRecs(o.recommendations)
    setLoaded(true)
  }, [existing.data, loaded])

  // editing: the visit's own checklist (as it was then); a new one: today's
  const lines = editId ? (existing.data?.items ?? []).map((i) => ({ id: i.id, text: i.text })) : (criteria.data ?? [])
  const classes = useMemo(() => teachers.data?.find((x) => x.id === teacher)?.classes ?? [], [teachers.data, teacher])
  const scored = lines.filter((c) => scores[String(c.id)])
  const average = scored.length ? scored.reduce((s, c) => s + scores[String(c.id)], 0) / scored.length : null
  const ready = (editId || teacher) && date && lines.length > 0 && scored.length === lines.length

  if (!isOversight(user) && !existing.data?.can_edit) {
    return <div className="panel"><p className="prose">{t('Darsni ma\'muriyat kuzatadi.')}</p></div>
  }

  const onSave = async () => {
    try {
      const res = await save.mutateAsync({
        ...(editId ? {} : { teacher }), date, journal_class: classId, class_label: classId ? '' : classLabel.trim(),
        topic: topic.trim(), scores, strengths: strengths.trim(), recommendations: recs.trim(),
      })
      toast(t('Saqlandi'))
      navigate(`/kuzatuv/${res.id}`, { replace: true })
    } catch (err) {
      toast(t(errText(err)), 'error')
    }
  }

  return (
    <div className="obs obs--form">
      <PageHead title={editId ? t('Kuzatuvni tahrirlash') : t('Yangi kuzatuv')}
        sub={t("Har bir mezonni 1 dan 5 gacha baholang: 5 — a'lo, 1 — juda past")} />

      <section className="panel">
        <h3 className="panel__title">{t('Dars')}</h3>
        <div className="obs__grid">
          {editId ? (
            <div className="field"><span className="field__label">{t("O'qituvchi")}</span>
              <div className="obs__fixed">{existing.data?.teacher.name}</div></div>
          ) : (
            <label className="field"><span className="field__label">{t("O'qituvchi")}</span>
              <select className="input" value={teacher} onChange={(e) => { setTeacher(e.target.value); setClassId(null) }}>
                <option value="">{t('Tanlang')}</option>
                {(teachers.data ?? []).map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
              </select>
            </label>
          )}
          <label className="field"><span className="field__label">{t('Sana')}</span>
            <input className="input" type="date" value={date} max={today()} onChange={(e) => setDate(e.target.value)} />
          </label>
          {classes.length > 0 || classId ? (
            <label className="field"><span className="field__label">{t('Sinf')}</span>
              <select className="input" value={classId ?? ''} onChange={(e) => setClassId(e.target.value ? Number(e.target.value) : null)}>
                <option value="">{t('Tanlang')}</option>
                {classes.map((c) => <option key={c.id} value={c.id}>{c.label}</option>)}
                {classId && !classes.some((c) => c.id === classId) && <option value={classId}>{classLabel}</option>}
              </select>
            </label>
          ) : (
            <label className="field"><span className="field__label">{t('Sinf')}</span>
              <input className="input" value={classLabel} maxLength={200} placeholder={t('Masalan: 8-A, Iftixor')}
                onChange={(e) => setClassLabel(e.target.value)} />
            </label>
          )}
          <label className="field"><span className="field__label">{t('Mavzu')}</span>
            <input className="input" value={topic} maxLength={300} onChange={(e) => setTopic(e.target.value)} />
          </label>
        </div>
      </section>

      <section className="panel">
        <div className="obs__crit-head">
          <h3 className="panel__title">{t('Mezonlar')}</h3>
          <span className={`obs__score obs__score--${scoreTone(average)}`} title={t("O'rtacha ball")}>{fmtScore(average)}</span>
        </div>
        <ol className="obs__rate">
          {lines.map((c, i) => {
            const v = scores[String(c.id)]
            return (
              <li key={c.id} className="obs__rate-row">
                <span className="obs__rate-txt"><b>{i + 1}.</b> {c.text}</span>
                <span className="obs__dots" role="radiogroup" aria-label={c.text}>
                  {SCORES.map((n) => (
                    <button key={n} type="button" role="radio" aria-checked={v === n}
                      className={`obs__dot ${v === n ? 'is-on' : ''} obs__dot--${n}`}
                      onClick={() => setScores((prev) => ({ ...prev, [String(c.id)]: n }))}>{n}</button>
                  ))}
                </span>
              </li>
            )
          })}
        </ol>
      </section>

      <section className="panel">
        <label className="field"><span className="field__label">{t('Yutuqlar')}</span>
          <textarea className="input" rows={3} maxLength={5000} value={strengths} placeholder={t("Darsda nimalar yaxshi chiqdi")}
            onChange={(e) => setStrengths(e.target.value)} />
        </label>
        <label className="field"><span className="field__label">{t('Tavsiyalar')}</span>
          <textarea className="input" rows={3} maxLength={5000} value={recs} placeholder={t("Nimani yaxshilash kerak")}
            onChange={(e) => setRecs(e.target.value)} />
        </label>
      </section>

      <div className="obs__acts">
        <Link className="btn btn--ghost" to={editId ? `/kuzatuv/${editId}` : '/kuzatuv'}>{t('Bekor qilish')}</Link>
        <button type="button" className="btn btn--primary" disabled={!ready || save.isPending} onClick={onSave}>
          {t('Saqlash')}
        </button>
      </div>
      {!ready && lines.length > 0 && (
        <p className="obs__hint">{t('Saqlash uchun o\'qituvchini tanlang va barcha mezonlarni baholang')} ({scored.length}/{lines.length})</p>
      )}
    </div>
  )
}
