import { useQueryClient } from '@tanstack/react-query'
import { useCallback, useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { useConfirm } from '@/components/ConfirmProvider'
import { useToast } from '@/components/Toast'
import { IC } from '@/icons'
import { useAuth } from '@/lib/auth/AuthContext'

import { dropQueued, flushQueue, useQueued } from './offlineQueue'
import './offline.css'

const RETRY_MS = 20_000

/** Internetsiz jurnal: sends the day saves that waited for a connection
 *  (offlineQueue.ts) as soon as there is one — on «online», every 20 s
 *  while something waits, and on «Yuborish» — and shows what still waits. */
export function JournalSync() {
  const { t } = useTranslation()
  const { user } = useAuth()
  const qc = useQueryClient()
  const toast = useToast()
  const confirm = useConfirm()
  const mine = useQueued(user?.id)
  const [online, setOnline] = useState(() => typeof navigator === 'undefined' || navigator.onLine !== false)
  const [busy, setBusy] = useState(false)
  const waiting = mine.filter((x) => !x.error)
  const failed = mine.filter((x) => x.error)

  const send = useCallback(async () => {
    if (!user || navigator.onLine === false) return
    setBusy(true)
    const n = await flushQueue(user.id, (classId, grid) => qc.setQueryData(['journal', 'grid', classId], grid))
    setBusy(false)
    if (n) toast(`${n} ${t('ta jurnal kuni yuborildi')}`)
  }, [user, qc, toast, t])

  useEffect(() => {
    const on = () => { setOnline(true); void send() }
    const off = () => setOnline(false)
    window.addEventListener('online', on)
    window.addEventListener('offline', off)
    return () => {
      window.removeEventListener('online', on)
      window.removeEventListener('offline', off)
    }
  }, [send])

  const count = waiting.length
  useEffect(() => {
    if (!count || !online) return
    void send()
    const timer = window.setInterval(() => void send(), RETRY_MS)
    return () => window.clearInterval(timer)
  }, [count, online, send])

  if (!mine.length) return null
  return (
    <div className={`jsync ${online ? '' : 'is-offline'}`} role="status" aria-live="polite">
      {count > 0 && (
        <div className="jsync__row">
          <span className="jsync__ic">{online ? IC.upload : IC.clock}</span>
          <span className="jsync__txt">
            <b>{count} {t('ta jurnal kuni yuborilmagan')}</b>
            <small>{busy ? t('Yuborilmoqda…') : online ? t('Internet bor — hozir yuboriladi') : t("Internet yo'q — qaytishi bilan o'zi yuboriladi")}</small>
          </span>
          {online && !busy && <button type="button" className="btn btn--sm" onClick={() => void send()}>{t('Yuborish')}</button>}
        </div>
      )}
      {failed.map((x) => (
        <div key={x.key} className="jsync__row jsync__row--bad">
          <span className="jsync__ic">{IC.info}</span>
          <span className="jsync__txt">
            <b>{x.label}</b>
            <small>{t('Yuborilmadi')}: {t(x.error!)}</small>
          </span>
          <button type="button" className="btn btn--sm btn--ghost" onClick={async () => {
            if (await confirm({ title: t("O'chirish"), text: t("Bu kun uchun kiritilganlar serverga yuborilmaydi."), danger: true })) dropQueued(x.key)
          }}>{t("O'chirish")}</button>
        </div>
      ))}
    </div>
  )
}
