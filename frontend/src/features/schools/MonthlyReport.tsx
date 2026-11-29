import { isAxiosError } from 'axios'
import { useMemo, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { useToast } from '@/components/Toast'
import { IC } from '@/icons'
import { api } from '@/lib/api/client'

const MONTHS = ['Yanvar', 'Fevral', 'Mart', 'Aprel', 'May', 'Iyun', 'Iyul', 'Avgust', 'Sentabr', 'Oktabr', 'Noyabr', 'Dekabr']

/** Statistika › «PDF hisobot»: any of the last 12 months as the Rahbar's
 *  monthly report (backend schools/monthly_report.py) — the same file the
 *  bot sends on the 1st; the open fan window only. */
export function MonthlyReportButton() {
  const { t } = useTranslation()
  const toast = useToast()
  const months = useMemo(() => {
    const now = new Date()
    return Array.from({ length: 12 }, (_, i) => {
      const d = new Date(now.getFullYear(), now.getMonth() - i, 1)
      const value = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`
      return { value, label: `${t(MONTHS[d.getMonth()])} ${d.getFullYear()}` }
    })
  }, [t])
  const [month, setMonth] = useState(months[1].value) // the last whole month
  const [busy, setBusy] = useState(false)

  const download = async () => {
    setBusy(true)
    try {
      const res = await api.get<Blob>('/schools/monthly-report/', { params: { month }, responseType: 'blob' })
      const a = document.createElement('a')
      a.href = URL.createObjectURL(res.data)
      a.download = `oylik-hisobot-${month}.pdf`
      document.body.appendChild(a)
      a.click()
      setTimeout(() => {
        URL.revokeObjectURL(a.href)
        a.remove()
      }, 500)
    } catch (err) {
      const none = isAxiosError(err) && err.response?.status === 404
      toast(t(none ? "Bu oy uchun jurnal ma'lumoti yo'q." : "Hisobotni tayyorlab bo'lmadi"), 'error')
    } finally {
      setBusy(false)
    }
  }

  return (
    <span className="mrep">
      <select className="input input--sm mrep__m" value={month} onChange={(e) => setMonth(e.target.value)} aria-label={t('Oy')}>
        {months.map((m) => <option key={m.value} value={m.value}>{m.label}</option>)}
      </select>
      <button type="button" className="btn btn--sm" onClick={download} disabled={busy} title={t('Oylik hisobot (PDF)')}>
        {IC.download} {busy ? t('Tayyorlanmoqda…') : t('PDF hisobot')}
      </button>
    </span>
  )
}
