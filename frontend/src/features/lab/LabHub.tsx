import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'

import { useKits } from '@/features/kits/api'
import { useLibraryItems } from '@/features/library/api'
import { IC } from '@/icons'
import { useModules } from '@/lib/modules'

import './hub.css'

/* Laboratoriya in the STEAM window — kits, videos and materials (owner's
   mock-ups, 2026-11-26). Videos and materials come from the library, in the
   window's own fan. The Fizika window opens straight into its virtual lab
   (the hub was removed there, owner 2026-12-08 — see LabEntry). */

export function LabHub() {
  const { t } = useTranslation()
  const { on } = useModules()
  const { data: items } = useLibraryItems()
  const kitsOn = on('kits')
  const { data: kits } = useKits(kitsOn)
  const videos = (items ?? []).filter((x) => x.kind === 'video')
  const materials = (items ?? []).filter((x) => x.kind === 'qollanma' || x.kind === 'kitob')

  const cards: { ic: keyof typeof IC; title: string; sub: string; count: string; to: string; cta: string; show: boolean }[] = [
    { ic: 'cards', title: 'Kerakli jihozlar', sub: "Robototexnika va STEAM darslari uchun jihozlar to'plamlari: tarkibi, yo'riqnomasi va qaysi darsga kerakligi.",
      count: `${(kits ?? []).filter((k) => k.is_active).length} ${t("ta to'plam")}`, to: '/lessons?bolim=chamadonlar', cta: "To'plamlarni ko'rish", show: kitsOn },
    { ic: 'play', title: "Video yo'riqnomalar", sub: "Har bir amaliy ish va tajriba bo'yicha bosqichma-bosqich videodarslar.",
      count: `${videos.length} ${t('ta video')}`, to: '/library', cta: "Videolarni ko'rish", show: on('library') },
    { ic: 'download', title: 'Yuklab olish uchun materiallar', sub: "Qo'llanmalar, dars ishlanmalari va kitoblar — PDF ko'rinishida.",
      count: `${materials.length} ${t('ta material')}`, to: '/library', cta: 'Kutubxonaga o\'tish', show: on('library') },
    { ic: 'plug', title: "Sxema yig'ish", sub: "Elektr zanjirini o'zingiz yig'ing: batareya, LED, lampochka, rezistor, ampermetr va voltmetr — va ishga tushirib ko'ring.",
      count: t('Yangi'), to: '/lab/sxema', cta: 'Maydonni ochish', show: true },
  ]

  return (
    <section className="labhub" aria-label={t('Laboratoriya')}>
      <header className="labhub__head">
        <h1>{t('Laboratoriya')}</h1>
        <p>{t("STEAM va robototexnika: kerakli jihozlar, video yo'riqnomalar va materiallar.")}</p>
      </header>
      <div className="labhub__grid">
        {cards.filter((c) => c.show).map((c) => (
          <Link key={c.title} className="labhub__card" to={c.to}>
            <span className="labhub__ic" aria-hidden="true">{IC[c.ic]}</span>
            <b className="labhub__t">{t(c.title)}</b>
            <span className="labhub__s">{t(c.sub)}</span>
            <span className="labhub__foot">
              <span className="labhub__n">{c.count}</span>
              <span className="labhub__go">{t(c.cta)} ›</span>
            </span>
          </Link>
        ))}
      </div>
    </section>
  )
}
