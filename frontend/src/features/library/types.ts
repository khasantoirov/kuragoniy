export type LibraryKind = 'kitob' | 'qollanma' | 'video' | 'havola'

export interface LibraryItem {
  id: number
  title: string
  url: string
  file: string | null
  file_name: string | null
  file_size: number | null
  cover: string | null
  kind: LibraryKind
  grade: number | null
  /** the fan it belongs to; '' = both (backend common/subjects.py) */
  subject?: '' | 'fizika' | 'steam'
  note: string
  /** the material's language */
  lang?: LibraryLang
  /** Qo'llanmalar markazi: the part a guide or a video belongs in ('' = none) */
  section?: '' | GuideSection
  /** opened, read or downloaded — once per person a day */
  opens?: number
  /** Mavzular: short topic tags behind Kutubxona's topic chips */
  tags?: string[]
  updated_at: string
}

export type LibraryLang = 'uz' | 'ru' | 'en'
export const LANG_LABELS: Record<LibraryLang, string> = { uz: "O'zbekcha", ru: 'Ruscha', en: 'Inglizcha' }

export type GuideSection = 'platforma' | 'metodika' | 'xavfsizlik'
export const SECTION_LABELS: Record<GuideSection, string> = {
  platforma: 'Platformadan foydalanish',
  metodika: "Metodik qo'llanmalar",
  xavfsizlik: 'Jihozlar xavfsizligi',
}

export const UPLOADABLE_KINDS: LibraryKind[] = ['kitob', 'qollanma']

export const KIND_LABELS: Record<LibraryKind, string> = {
  kitob: 'Kitob',
  qollanma: "Qo'llanma",
  video: 'Video',
  havola: 'Havola',
}

export const KIND_ICONS: Record<LibraryKind, string> = {
  kitob: '📕',
  qollanma: '📗',
  video: '🎬',
  havola: '🔗',
}

export const KINDS: LibraryKind[] = ['kitob', 'qollanma', 'video', 'havola']

/** Mavzular: at most this many per material (backend TAGS_MAX). */
export const TAGS_MAX = 8
export const TAG_MAX_LEN = 32

/** Ready topics offered in the editor, by fan ('' = a book for both). */
export const TOPIC_SUGGESTIONS: Record<'fizika' | 'steam', string[]> = {
  fizika: ['Mexanika', 'Issiqlik', 'Elektr', 'Magnetizm', 'Optika', "Tebranish va to'lqinlar", 'Atom fizikasi', 'Astronomiya',
    'Laboratoriya ishlari', 'Masalalar'],
  steam: ['Robototexnika', 'Elektronika', 'Arduino', 'Dasturlash', '3D modellash', 'Muhandislik', 'Loyihalar', 'Matematika'],
}

/** Tag names compare without case: "optika" and "Optika" are one topic. */
export const tagKey = (tag: string) => tag.trim().toLocaleLowerCase()

/** `tags` with `raw` added: tidied, and only if it is new and there is
 * room (the backend cleans the same way, LibraryItemSerializer). */
export function withTag(tags: string[], raw: string): string[] {
  const tag = raw.replace(/\s+/g, ' ').replace(/^[\s,#]+|[\s,#]+$/g, '').slice(0, TAG_MAX_LEN).trim()
  if (!tag || tags.length >= TAGS_MAX || tags.some((x) => tagKey(x) === tagKey(tag))) return tags
  return [...tags, tag]
}
