import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { useConfirm } from '@/components/ConfirmProvider'
import { useToast } from '@/components/Toast'
import { useTeacherClasses } from '@/features/learning/api'
import { errText, PageHead } from '@/features/portal/ui'
import { IC } from '@/icons'
import { api } from '@/lib/api/client'

import './parents.css'

/* Jurnal › Ota-onalar (backend parents/): each pupil's code for the
   parents' Telegram — printed slips the teacher hands out. */

interface Pupil {
  id: number
  name: string
  code: string
  parents: number
}

interface ClassCodes {
  class: { id: number; name: string; school: string; subject: string; line: string }
  bot: string
  pupils: Pupil[]
}

const fmtCode = (c: string) => `${c.slice(0, 4)}-${c.slice(4)}`

export function ParentsPage() {
  const { t } = useTranslation()
  const toast = useToast()
  const confirm = useConfirm()
  const qc = useQueryClient()
  const { data: classes } = useTeacherClasses()
  const [classId, setClassId] = useState<number | null>(null)

  useEffect(() => {
    if (classId == null && classes?.length) setClassId(classes[0].id)
  }, [classes, classId])

  const key = ['parents', 'class', classId]
  const q = useQuery({
    queryKey: key,
    enabled: !!classId,
    queryFn: async () => (await api.get<ClassCodes>(`/parents/classes/${classId}/`)).data,
  })
  const replace = (row: Pupil) => qc.setQueryData<ClassCodes>(key, (d) => (d ? { ...d, pupils: d.pupils.map((p) => (p.id === row.id ? row : p)) } : d))
  const renew = useMutation({
    mutationFn: async (id: number) => (await api.post<Pupil>(`/parents/pupils/${id}/code/`)).data,
    onSuccess: replace,
  })
  const unlink = useMutation({
    mutationFn: async (id: number) => (await api.delete<Pupil>(`/parents/pupils/${id}/links/`)).data,
    onSuccess: replace,
  })

  useEffect(() => {
    const done = () => document.body.classList.remove('pslips-print')
    window.addEventListener('afterprint', done)
    return () => window.removeEventListener('afterprint', done)
  }, [])

  const data = q.data
  const linked = data?.pupils.filter((p) => p.parents > 0).length ?? 0

  const onRenew = async (p: Pupil) => {
    if (!(await confirm({ title: t('Yangi kod'), text: `${p.name} — ${t("eski kod ishlamay qoladi; ulangan ota-onalar qoladi.")}` }))) return
    try {
      await renew.mutateAsync(p.id)
      toast(t('Yangi kod berildi'))
    } catch (err) {
      toast(t(errText(err)), 'error')
    }
  }
  const onUnlink = async (p: Pupil) => {
    if (!(await confirm({ title: t('Ota-onalarni uzish'), text: `${p.name} — ${t("hech kimga xabar bormaydi, kod ham yangilanadi.")}`, danger: true }))) return
    try {
      await unlink.mutateAsync(p.id)
      toast(t('Uzildi'))
    } catch (err) {
      toast(t(errText(err)), 'error')
    }
  }
  const onPrint = () => {
    document.body.classList.add('pslips-print')
    window.print()
  }

  return (
    <div className="pcodes">
      <PageHead
        title={t('Ota-onalar')}
        sub={t("Ota-ona farzandining baho va davomatini Telegram'da oladi")}
        actions={(
          <>
            {(classes?.length ?? 0) > 1 && (
              <select className="input pcodes__class" value={classId ?? ''} onChange={(e) => setClassId(Number(e.target.value))}
                aria-label={t('Sinf')}>
                {classes!.map((c) => <option key={c.id} value={c.id}>{c.name}{c.school ? ` · ${c.school}` : ''}</option>)}
              </select>
            )}
            <button type="button" className="btn btn--primary" onClick={onPrint} disabled={!data?.pupils.length}>
              {IC.print} {t('Varaqlarni chop etish')}
            </button>
          </>
        )}
      />

      <ol className="pcodes__steps">
        <li><b>1</b><span>{t("Varaqlarni chop eting va o'quvchilar orqali ota-onalarga bering")}</span></li>
        <li><b>2</b><span>{t('Ota-ona Telegram\'da')} @{data?.bot ?? 'kuragoniybot'} {t('ga kodni yuboradi')}</span></li>
        <li><b>3</b><span>{t('Har shanba haftalik hisobot, darsga kelmagan kuni esa o\'sha kuni xabar keladi')}</span></li>
      </ol>

      {!classes?.length ? (
        <div className="panel"><p className="prose">{t("Avval jurnalda sinf yarating")}</p></div>
      ) : q.isLoading || !data ? (
        <div className="panel"><p className="prose prose--note">{t('Yuklanmoqda…')}</p></div>
      ) : (
        <section className="panel">
          <div className="pcodes__head">
            <h3 className="panel__title">{data.class.line}</h3>
            <span className="pcodes__count">{linked}/{data.pupils.length} {t("ta o'quvchining ota-onasi ulangan")}</span>
          </div>
          {data.pupils.length === 0 ? (
            <p className="prose prose--note">{t("Sinfda o'quvchi yo'q.")}</p>
          ) : (
            <ul className="pcodes__list">
              {data.pupils.map((p, i) => (
                <li key={p.id} className="pcodes__row">
                  <span className="pcodes__n">{i + 1}</span>
                  <span className="pcodes__name">{p.name}</span>
                  <code className="pcodes__code">{fmtCode(p.code)}</code>
                  <span className={`pcodes__linked ${p.parents ? 'is-on' : ''}`}>
                    {p.parents ? <>{IC.check} {p.parents} {t('ta')}</> : '—'}
                  </span>
                  <span className="pcodes__acts">
                    <button type="button" className="btn btn--sm btn--ghost" onClick={() => onRenew(p)}>{t('Yangi kod')}</button>
                    {p.parents > 0 && (
                      <button type="button" className="icon-btn" onClick={() => onUnlink(p)} title={t('Ota-onalarni uzish')}
                        aria-label={t('Ota-onalarni uzish')}>{IC.close}</button>
                    )}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </section>
      )}

      {/* printed only (Varaqlarni chop etish): one slip per pupil */}
      {data && (
        <div className="pslips" aria-hidden="true">
          {data.pupils.map((p) => (
            <div key={p.id} className="pslip">
              <div className="pslip__brand">KO'RAGONIY EDU · {t('Ota-onalar uchun')}</div>
              <div className="pslip__name">{p.name}</div>
              <div className="pslip__line">{data.class.line}</div>
              <ol className="pslip__steps">
                <li>{t("Telegram'da")} <b>@{data.bot}</b> {t('botini oching')}</li>
                <li>{t('Ushbu kodni yuboring')}:</li>
              </ol>
              <div className="pslip__code">{fmtCode(p.code)}</div>
              <div className="pslip__note">{t("Har shanba kechqurun haftalik baho va davomat, farzandingiz darsga kelmagan kuni esa o'sha kuni xabar keladi.")}</div>
              <div className="pslip__link">t.me/{data.bot}?start=p_{p.code}</div>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
