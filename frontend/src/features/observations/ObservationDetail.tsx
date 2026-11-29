import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useNavigate, useParams } from 'react-router-dom'

import { useConfirm } from '@/components/ConfirmProvider'
import { useToast } from '@/components/Toast'
import { errText, fmtDate, fmtDateTime, PageHead } from '@/features/portal/ui'
import { IC } from '@/icons'

import { fmtScore, scoreTone, useDeleteObservation, useObservation, useReplyObservation } from './api'
import './observations.css'

/** /kuzatuv/:id — one visit: the scores, what went well, what to improve,
 *  and the teacher's answer. */
export function ObservationDetail() {
  const { t } = useTranslation()
  const { id } = useParams()
  const navigate = useNavigate()
  const toast = useToast()
  const confirm = useConfirm()
  const obsId = Number(id)
  const q = useObservation(obsId)
  const del = useDeleteObservation()
  const reply = useReplyObservation(obsId)
  const [text, setText] = useState<string | null>(null)
  const o = q.data

  if (q.isLoading) return <div className="panel"><p className="prose prose--note">{t('Yuklanmoqda…')}</p></div>
  if (!o) return <div className="panel"><p className="prose">{t('Kuzatuv topilmadi.')}</p></div>

  const draft = text ?? o.reply
  const onDelete = async () => {
    if (!(await confirm({ title: t("Kuzatuvni o'chirish"), text: t("Bu kuzatuv butunlay o'chiriladi."), danger: true }))) return
    try {
      await del.mutateAsync(o.id)
      toast(t("O'chirildi"))
      navigate('/kuzatuv', { replace: true })
    } catch (err) {
      toast(t(errText(err)), 'error')
    }
  }
  const onReply = async () => {
    try {
      await reply.mutateAsync(draft.trim())
      setText(null)
      toast(t('Javob yuborildi'))
    } catch (err) {
      toast(t(errText(err)), 'error')
    }
  }

  return (
    <div className="obs obs--detail">
      <PageHead
        title={o.teacher.name}
        sub={[fmtDate(o.date), o.class_label, o.topic].filter(Boolean).join(' · ')}
        actions={(
          <>
            <Link className="btn btn--ghost" to="/kuzatuv">{IC.back} {t('Ro\'yxat')}</Link>
            {o.can_edit && <Link className="btn" to={`/kuzatuv/${o.id}/tahrir`}>{IC.edit} {t('Tahrirlash')}</Link>}
            {o.can_delete && <button type="button" className="btn btn--ghost" onClick={onDelete}>{IC.trash}</button>}
          </>
        )}
      />

      <section className="panel obs__summary">
        <span className={`obs__big obs__score--${scoreTone(o.average)}`}>{fmtScore(o.average)}<small>/5</small></span>
        <span className="obs__summary-txt">
          <span>{t("O'rtacha ball")}</span>
          <span className="obs__meta">{t('Kuzatuvchi')}: {o.observer.name || '—'}</span>
        </span>
      </section>

      <section className="panel">
        <h3 className="panel__title">{t('Mezonlar')}</h3>
        <ul className="obs__bars">
          {o.items.map((i) => (
            <li key={i.id} className="obs__bar-row">
              <span className="obs__bar-txt">{i.text}</span>
              <span className="obs__bar" aria-hidden="true"><i className={`obs__bar-fill obs__score--${scoreTone(i.score)}`} style={{ width: `${(i.score / 5) * 100}%` }} /></span>
              <b className="obs__bar-n">{i.score}</b>
            </li>
          ))}
        </ul>
      </section>

      {(o.strengths || o.recommendations) && (
        <div className="obs__notes">
          {o.strengths && (
            <section className="panel obs__note obs__note--ok">
              <h3 className="panel__title">{IC.star} {t('Yutuqlar')}</h3>
              <p className="prose obs__pre">{o.strengths}</p>
            </section>
          )}
          {o.recommendations && (
            <section className="panel obs__note obs__note--tip">
              <h3 className="panel__title">{IC.target} {t('Tavsiyalar')}</h3>
              <p className="prose obs__pre">{o.recommendations}</p>
            </section>
          )}
        </div>
      )}

      <section className="panel">
        <h3 className="panel__title">{t("O'qituvchi javobi")}</h3>
        {o.can_reply ? (
          <>
            <textarea className="input" rows={3} maxLength={3000} value={draft} placeholder={t("Kuzatuv bo'yicha fikringiz")}
              onChange={(e) => setText(e.target.value)} />
            <div className="obs__acts">
              {o.replied_at && <span className="obs__meta">{fmtDateTime(o.replied_at)}</span>}
              <button type="button" className="btn btn--primary" disabled={!draft.trim() || draft === o.reply || reply.isPending} onClick={onReply}>
                {o.reply ? t('Yangilash') : t('Javob yuborish')}
              </button>
            </div>
          </>
        ) : o.reply ? (
          <>
            <p className="prose obs__pre">{o.reply}</p>
            <span className="obs__meta">{fmtDateTime(o.replied_at)}</span>
          </>
        ) : (
          <p className="prose prose--note">{o.seen_at ? t("O'qituvchi ko'rdi, javob yozmagan.") : t("O'qituvchi hali ko'rmagan.")}</p>
        )}
      </section>
    </div>
  )
}
