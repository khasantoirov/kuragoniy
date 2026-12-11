import { useTranslation } from 'react-i18next'

import { TAG_MAX_LEN, TAGS_MAX, tagKey, withTag } from './types'

/** Mavzular in the material editor: the chosen topics as chips (× takes
 * one off), a box to type a new one (Enter or a comma adds it, leaving the
 * box adds what's typed — and Saqlash takes it too, via `text` held by the
 * editor), and ready topics to add with one click. */
export function TagField({ value, onChange, text, onText, suggest }: {
  value: string[]
  onChange: (tags: string[]) => void
  text: string
  onText: (text: string) => void
  suggest: string[]
}) {
  const { t } = useTranslation()
  const full = value.length >= TAGS_MAX
  const have = new Set(value.map(tagKey))
  const offer = suggest.filter((s) => !have.has(tagKey(s)))

  const add = (raw: string) => {
    onText('')
    const next = withTag(value, raw)
    if (next !== value) onChange(next)
  }
  const remove = (tag: string) => onChange(value.filter((x) => x !== tag))

  return (
    <div className="field">
      <span className="field__label">{t('Mavzular')} <span className="field__opt">({t('ixtiyoriy')})</span></span>
      <div className={`tagf ${full ? 'is-full' : ''}`}>
        {value.map((tag) => (
          <span key={tag} className="tagf__tag">
            {tag}
            <button type="button" className="tagf__x" onClick={() => remove(tag)} aria-label={`${t('Mavzuni olib tashlash')}: ${tag}`}>×</button>
          </span>
        ))}
        {!full && (
          <input
            className="tagf__in"
            value={text}
            maxLength={TAG_MAX_LEN + 1}
            onChange={(e) => (e.target.value.endsWith(',') ? add(e.target.value) : onText(e.target.value))}
            onKeyDown={(e) => {
              if (e.key === 'Enter') { e.preventDefault(); add(text) }
              else if (e.key === 'Backspace' && !text && value.length) remove(value[value.length - 1])
            }}
            onBlur={() => text && add(text)}
            placeholder={value.length ? '' : t('Mavzu yozing va Enter bosing')}
            aria-label={t('Mavzular')}
          />
        )}
      </div>
      {!full && offer.length > 0 && (
        <div className="tagf__offer">
          <span className="tagf__hint">{t('Tayyor mavzular')}:</span>
          {offer.map((s) => (
            <button key={s} type="button" className="chip chip--add" onClick={() => add(s)}>+ {s}</button>
          ))}
        </div>
      )}
    </div>
  )
}
