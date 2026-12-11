import { useTranslation } from 'react-i18next'
import { Link, useNavigate } from 'react-router-dom'

import { useConfirm } from '@/components/ConfirmProvider'
import { useToast } from '@/components/Toast'
import { IC } from '@/icons'
import { useUIStore } from '@/store/uiStore'

import { useCircuits, useCopyCircuit, useDeleteCircuit, type Circuit } from './api'
import { EXAMPLES, sanitize } from './model'
import { DARK, LIGHT } from './pal'
import { StaticCircuit } from './Shapes'
import './circuits.css'
import './i18n'

/** /lab/sxema — Sxema yig'ish: ready circuits to start from, one's own,
 *  and the ones colleagues shared. */
export function CircuitsPage() {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const pal = useUIStore((s) => s.theme) === 'dark' ? DARK : LIGHT
  const mine = useCircuits()
  const shared = useCircuits(true)
  const del = useDeleteCircuit()
  const copy = useCopyCircuit()
  const confirm = useConfirm()
  const toast = useToast()

  const onDelete = async (c: Circuit) => {
    if (!(await confirm({ title: t("O'chirish"), text: `«${c.title}» ${t("sxemasi o'chiriladi.")}`, danger: true }))) return
    try {
      await del.mutateAsync(c.id)
      toast(t("O'chirildi"))
    } catch {
      toast(t("O'chirishda xatolik"), 'error')
    }
  }
  const onCopy = async (c: Circuit) => {
    try {
      const n = await copy.mutateAsync(c.id)
      navigate(`/lab/sxema/${n.id}`)
    } catch {
      toast(t('Nusxa olib bo‘lmadi'), 'error')
    }
  }
  const date = (s: string) => new Date(s).toLocaleDateString('ru-RU')

  return (
    <section className="cxl">
      <nav className="cxl__crumbs"><Link to="/lab">{IC.flask} {t('Laboratoriya')}</Link><span aria-hidden="true">›</span><span>{t("Sxema yig'ish")}</span></nav>
      <header className="cxl__head">
        <div>
          <h1>{t("Sxema yig'ish")}</h1>
          <p>{t("Elektr zanjirini o'zingiz yig'ing: batareya, kalit, lampochka, LED, rezistor, ampermetr va voltmetr. «Ishga tushirish»ni bosing — tok hisoblanadi, lampochka yonadi, asboblar qiymatni ko'rsatadi.")}</p>
        </div>
        <Link className="btn btn--primary" to="/lab/sxema/yangi">+ {t('Yangi sxema')}</Link>
      </header>

      <h2 className="cxl__h">{t('Namunalar')}</h2>
      <div className="cxl__grid">
        {EXAMPLES.map((ex) => (
          <Link key={ex.key} className="cxl__card" to={`/lab/sxema/yangi?namuna=${ex.key}`}>
            <span className="cxl__pic" style={{ background: pal.bg }}><StaticCircuit d={ex.data} pal={pal} /></span>
            <b>{t(ex.title)}</b>
            <span className="cxl__d">{t(ex.desc)}</span>
          </Link>
        ))}
      </div>

      <h2 className="cxl__h">{t('Mening sxemalarim')} {mine.data && mine.data.length > 0 && <span className="cxl__n">{mine.data.length}</span>}</h2>
      {mine.isLoading ? <p className="cxl__muted">{t('Yuklanmoqda…')}</p> : !mine.data?.length ? (
        <p className="cxl__muted">{t("Hali saqlangan sxema yo'q — namunadan boshlang yoki yangisini yarating.")}</p>
      ) : (
        <div className="cxl__grid">
          {mine.data.map((c) => (
            <div key={c.id} className="cxl__card cxl__card--own">
              <Link to={`/lab/sxema/${c.id}`} className="cxl__open">
                <span className="cxl__pic" style={{ background: pal.bg }}><StaticCircuit d={sanitize(c.data)} pal={pal} /></span>
                <b>{c.title}</b>
                <span className="cxl__d">{date(c.updated_at)}{c.shared && <> · <span className="cxl__tag">{t('Ulashilgan')}</span></>}</span>
              </Link>
              <span className="cxl__acts">
                <button type="button" className="iconbtn" onClick={() => onCopy(c)} title={t('Nusxa olish')} aria-label={t('Nusxa olish')}>{IC.copy}</button>
                <button type="button" className="iconbtn" onClick={() => onDelete(c)} title={t("O'chirish")} aria-label={t("O'chirish")}>{IC.trash}</button>
              </span>
            </div>
          ))}
        </div>
      )}

      {!!shared.data?.length && (
        <>
          <h2 className="cxl__h">{t('Hamkasblar sxemalari')} <span className="cxl__n">{shared.data.length}</span></h2>
          <div className="cxl__grid">
            {shared.data.map((c) => (
              <Link key={c.id} className="cxl__card" to={`/lab/sxema/${c.id}`}>
                <span className="cxl__pic" style={{ background: pal.bg }}><StaticCircuit d={sanitize(c.data)} pal={pal} /></span>
                <b>{c.title}</b>
                <span className="cxl__d">{c.owner.name} · {date(c.updated_at)}</span>
              </Link>
            ))}
          </div>
        </>
      )}
    </section>
  )
}
