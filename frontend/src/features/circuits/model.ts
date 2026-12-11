/* Sxema yig'ish — the drawing: parts on a grid and wires between their
   pins. Saved as is (backend circuits/serializers.clean_data checks the same
   shape); the simulation is solve.ts. Every part has two pins, 80 units
   apart: pin 0 on the left, pin 1 on the right, turned with the part.
   2026-12-11, 3rd step: tugma, kondensator, motor, zummer. */

export type PartType =
  | 'battery' | 'switch' | 'button' | 'resistor' | 'capacitor' | 'lamp' | 'led' | 'motor' | 'buzzer' | 'ammeter' | 'voltmeter'
export type Rot = 0 | 90 | 180 | 270
export type LedColor = 'red' | 'yellow' | 'green' | 'blue' | 'white'
/** v: a battery's volts; r: ohms; c: a capacitor's µF; on: a switch (a
 *  button's only while it is held — never saved); color: an LED's */
export type Props = { v?: number; r?: number; c?: number; on?: boolean; color?: LedColor }
export type Part = { id: string; type: PartType; x: number; y: number; rot: Rot; props: Props }
export type PinRef = [string, 0 | 1]
export type Wire = { id: string; a: PinRef; b: PinRef }
export type Drawing = { v: 1; parts: Part[]; wires: Wire[] }
export type Pt = { x: number; y: number }

export const GRID = 20
export const HALF = 40 // centre to pin

export const PART_TYPES: PartType[] = [
  'battery', 'switch', 'button', 'resistor', 'capacitor', 'lamp', 'led', 'motor', 'buzzer', 'ammeter', 'voltmeter',
]

/** What the palette and the side panel say about each part. */
export const PART_INFO: Record<PartType, { name: string; hint: string; pins: [string, string] }> = {
  battery: { name: 'Batareya', hint: "Tok manbai. Uzun chiziq — «+» qutb.", pins: ['+', '−'] },
  switch: { name: 'Kalit', hint: 'Zanjirni ulaydi va uzadi. Ishga tushirilganda bosib yoqing.', pins: ['', ''] },
  button: { name: 'Tugma', hint: "Bosib turganingizda zanjirni ulaydi, qo'yib yuborsangiz uziladi. Ishga tushirilganda ustiga bosib turing.", pins: ['', ''] },
  resistor: { name: 'Rezistor', hint: 'Tokni cheklaydi. Qarshiligi omlarda (Ω).', pins: ['', ''] },
  capacitor: { name: 'Kondensator', hint: "Zaryad to'playdi: ulanganda asta-sekin zaryadlanadi, keyin o'zi tok beradi. «+» uchi batareyaning «+» tomoniga ulansin.", pins: ['+', '−'] },
  lamp: { name: 'Lampochka', hint: "3,5 V lik lampochka. Tok qancha katta bo'lsa, shuncha yorug' yonadi.", pins: ['', ''] },
  led: { name: 'Svetodiod (LED)', hint: "Faqat bir tomonga tok o'tkazadi: uchburchak uchi «−» tomonga qarasin. Rezistorsiz kuyadi.", pins: ['+', '−'] },
  motor: { name: 'Motor', hint: "Elektr energiyasini aylanma harakatga aylantiradi. Tok yo'nalishi o'zgarsa, teskari aylanadi. 6 V dan ortig'i uni kuydiradi.", pins: ['', ''] },
  buzzer: { name: 'Zummer', hint: "Tok o'tganda jiringlaydi. Faqat to'g'ri ulanganda ishlaydi: «+» uchi batareyaning «+» tomoniga.", pins: ['+', '−'] },
  ammeter: { name: 'Ampermetr', hint: "Tok kuchini o'lchaydi. Zanjirga ketma-ket ulanadi.", pins: ['+', '−'] },
  voltmeter: { name: 'Voltmetr', hint: "Kuchlanishni o'lchaydi. Qismga parallel ulanadi.", pins: ['+', '−'] },
}

/** Parts whose two ends differ: «Teskari ulash» turns them round in place. */
export const POLAR: PartType[] = ['battery', 'led', 'buzzer', 'capacitor', 'motor', 'ammeter', 'voltmeter']

export const BATTERY_VOLTS = [1.5, 3, 4.5, 6, 9, 12]
export const RESISTOR_OHMS = [10, 47, 100, 220, 470, 1000, 4700, 10000, 100000]
export const CAP_UF = [100, 470, 1000, 2200, 4700]
export const LED_COLORS: Record<LedColor, { name: string; vf: number; glow: string; body: string }> = {
  red: { name: 'Qizil', vf: 1.8, glow: '#ff3b30', body: '#e5484d' },
  yellow: { name: 'Sariq', vf: 2.0, glow: '#ffd60a', body: '#f5b400' },
  green: { name: 'Yashil', vf: 2.1, glow: '#34c759', body: '#2fa84f' },
  blue: { name: "Ko'k", vf: 2.9, glow: '#3d8bff', body: '#2f6fe0' },
  white: { name: 'Oq', vf: 3.0, glow: '#ffffff', body: '#d7dbe3' },
}

export function defaults(type: PartType): Props {
  if (type === 'battery') return { v: 4.5 }
  if (type === 'resistor') return { r: 220 }
  if (type === 'switch') return { on: false }
  if (type === 'led') return { color: 'red' }
  if (type === 'capacitor') return { c: 1000 }
  return {}
}

/** A short new id not used in `taken`. */
export function newId(prefix: string, taken: Iterable<string>): string {
  const used = new Set(taken)
  for (let n = 1; ; n++) {
    const id = `${prefix}${n}`
    if (!used.has(id)) return id
  }
}

export const snap = (v: number) => Math.round(v / GRID) * GRID

/** Where a pin is, in drawing units. */
export function pinPos(p: Part, pin: 0 | 1): Pt {
  const d = pin === 0 ? -HALF : HALF
  switch (p.rot) {
    case 90: return { x: p.x, y: p.y + d }
    case 180: return { x: p.x - d, y: p.y }
    case 270: return { x: p.x, y: p.y - d }
    default: return { x: p.x + d, y: p.y }
  }
}

/** The way a pin points out of its part (a unit vector). */
function outward(p: Part, pin: 0 | 1): Pt {
  const q = pinPos(p, pin)
  return { x: Math.sign(q.x - p.x), y: Math.sign(q.y - p.y) }
}

/** A wire as a right-angled line: of the two one-bend paths, the one that
 *  leaves the first pin and enters the second along their parts' axes. */
export function wirePoints(parts: Map<string, Part>, w: Wire): Pt[] | null {
  const pa = parts.get(w.a[0])
  const pb = parts.get(w.b[0])
  if (!pa || !pb) return null
  const a = pinPos(pa, w.a[1])
  const b = pinPos(pb, w.b[1])
  if (a.x === b.x || a.y === b.y) return [a, b]
  const oa = outward(pa, w.a[1])
  const ob = outward(pb, w.b[1])
  const dir = (p: Pt, q: Pt): Pt => ({ x: Math.sign(q.x - p.x), y: Math.sign(q.y - p.y) })
  const score = (m: Pt) => {
    const d1 = dir(a, m)
    const d2 = dir(m, b)
    return d1.x * oa.x + d1.y * oa.y - (d2.x * ob.x + d2.y * ob.y)
  }
  const m1 = { x: b.x, y: a.y }
  const m2 = { x: a.x, y: b.y }
  return [a, score(m1) >= score(m2) ? m1 : m2, b]
}

export const polyline = (pts: Pt[]) => pts.map((q) => `${q.x},${q.y}`).join(' ')

export const pinKey = (r: PinRef) => `${r[0]}:${r[1]}`
export const sameWire = (w: Wire, a: PinRef, b: PinRef) =>
  (pinKey(w.a) === pinKey(a) && pinKey(w.b) === pinKey(b)) || (pinKey(w.a) === pinKey(b) && pinKey(w.b) === pinKey(a))

/** The drawing's extent (with room for the parts' bodies). */
export function bounds(d: Drawing): { x: number; y: number; w: number; h: number } {
  if (!d.parts.length) return { x: 0, y: 0, w: 400, h: 300 }
  const xs = d.parts.flatMap((p) => [pinPos(p, 0).x, pinPos(p, 1).x, p.x - 30, p.x + 30])
  const ys = d.parts.flatMap((p) => [pinPos(p, 0).y, pinPos(p, 1).y, p.y - 30, p.y + 30])
  const x = Math.min(...xs)
  const y = Math.min(...ys)
  return { x, y, w: Math.max(...xs) - x, h: Math.max(...ys) - y }
}

/** A drawing from the server or a file, made safe to use: unknown parts and
 *  broken wires dropped, numbers in range. */
export function sanitize(raw: unknown): Drawing {
  const src = (raw && typeof raw === 'object' ? raw : {}) as { parts?: unknown; wires?: unknown }
  const parts: Part[] = []
  const ids = new Set<string>()
  for (const p of Array.isArray(src.parts) ? src.parts : []) {
    if (!p || typeof p !== 'object') continue
    const q = p as Record<string, unknown>
    const type = q.type as PartType
    if (!PART_TYPES.includes(type)) continue
    const id = String(q.id ?? '')
    if (!id || ids.has(id)) continue
    ids.add(id)
    const num = (v: unknown, d: number) => (typeof v === 'number' && Number.isFinite(v) ? v : d)
    const pr = (q.props && typeof q.props === 'object' ? q.props : {}) as Props
    const props: Props = { ...defaults(type) }
    if (type === 'battery') props.v = Math.min(24, Math.max(0.5, num(pr.v, 4.5)))
    if (type === 'resistor') props.r = Math.min(1e6, Math.max(1, num(pr.r, 220)))
    if (type === 'switch') props.on = pr.on === true
    if (type === 'led') props.color = pr.color && pr.color in LED_COLORS ? pr.color : 'red'
    if (type === 'capacitor') props.c = Math.min(1e5, Math.max(1, num(pr.c, 1000)))
    const rot = [0, 90, 180, 270].includes(q.rot as number) ? (q.rot as Rot) : 0
    parts.push({ id, type, x: snap(num(q.x, 0)), y: snap(num(q.y, 0)), rot, props })
  }
  const wires: Wire[] = []
  const wids = new Set<string>()
  for (const w of Array.isArray(src.wires) ? src.wires : []) {
    if (!w || typeof w !== 'object') continue
    const q = w as Record<string, unknown>
    const end = (e: unknown): PinRef | null =>
      Array.isArray(e) && ids.has(String(e[0])) && (e[1] === 0 || e[1] === 1) ? [String(e[0]), e[1]] : null
    const a = end(q.a)
    const b = end(q.b)
    if (!a || !b || pinKey(a) === pinKey(b) || wires.some((x) => sameWire(x, a, b))) continue
    let id = String(q.id ?? '')
    if (!id || wids.has(id)) id = newId('w', wids)
    wids.add(id)
    wires.push({ id, a, b })
  }
  return { v: 1, parts, wires }
}

export const EMPTY: Drawing = { v: 1, parts: [], wires: [] }

const P = (id: string, type: PartType, x: number, y: number, rot: Rot, props: Props = {}): Part =>
  ({ id, type, x, y, rot, props: { ...defaults(type), ...props } })
const W = (id: string, a: string, ap: 0 | 1, b: string, bp: 0 | 1): Wire => ({ id, a: [a, ap], b: [b, bp] })

/** Ready circuits to start from (Namunalar). */
export const EXAMPLES: { key: string; title: string; desc: string; data: Drawing }[] = [
  {
    key: 'oddiy', title: 'Oddiy zanjir', desc: 'Batareya, kalit va lampochka. Kalitni bosib, lampochkani yoqing.',
    data: { v: 1, parts: [P('b1', 'battery', 100, 200, 90), P('s1', 'switch', 220, 120, 0), P('l1', 'lamp', 340, 200, 90)],
      wires: [W('w1', 'b1', 0, 's1', 0), W('w2', 's1', 1, 'l1', 0), W('w3', 'l1', 1, 'b1', 1)] },
  },
  {
    key: 'ketma-ket', title: 'Ketma-ket ulash', desc: "Ikki lampochka ketma-ket: tok bitta yo'ldan o'tadi, ampermetr uni o'lchaydi.",
    data: { v: 1, parts: [P('b1', 'battery', 100, 200, 90), P('l1', 'lamp', 220, 120, 0), P('l2', 'lamp', 360, 120, 0),
      P('a1', 'ammeter', 300, 280, 180)],
    wires: [W('w1', 'b1', 0, 'l1', 0), W('w2', 'l1', 1, 'l2', 0), W('w3', 'l2', 1, 'a1', 0), W('w4', 'a1', 1, 'b1', 1)] },
  },
  {
    key: 'parallel', title: 'Parallel ulash', desc: "Ikki lampochka parallel: har biri batareyaga alohida ulanadi va yorug'roq yonadi.",
    data: { v: 1, parts: [P('b1', 'battery', 100, 200, 90), P('s1', 'switch', 200, 120, 0, { on: true }), P('l1', 'lamp', 300, 200, 90),
      P('l2', 'lamp', 420, 200, 90)],
    wires: [W('w1', 'b1', 0, 's1', 0), W('w2', 's1', 1, 'l1', 0), W('w3', 'l1', 0, 'l2', 0), W('w4', 'l1', 1, 'l2', 1),
      W('w5', 'l1', 1, 'b1', 1)] },
  },
  {
    key: 'led', title: 'LED va rezistor', desc: "Svetodiod rezistor orqali ulanadi. Rezistorni olib tashlasangiz, LED kuyadi.",
    data: { v: 1, parts: [P('b1', 'battery', 100, 200, 90), P('r1', 'resistor', 220, 120, 0, { r: 220 }), P('d1', 'led', 340, 200, 90),
      P('a1', 'ammeter', 220, 240, 180)],
    wires: [W('w1', 'b1', 0, 'r1', 0), W('w2', 'r1', 1, 'd1', 0), W('w3', 'd1', 1, 'a1', 0), W('w4', 'a1', 1, 'b1', 1)] },
  },
  {
    key: 'om', title: 'Om qonuni', desc: "Rezistordagi kuchlanish va tok: I = U / R. Batareya yoki qarshilikni o'zgartirib ko'ring.",
    data: { v: 1, parts: [P('b1', 'battery', 100, 200, 90, { v: 6 }), P('r1', 'resistor', 260, 120, 0, { r: 100 }),
      P('a1', 'ammeter', 400, 200, 90), P('v1', 'voltmeter', 260, 40, 0)],
    wires: [W('w1', 'b1', 0, 'r1', 0), W('w2', 'r1', 1, 'a1', 0), W('w3', 'a1', 1, 'b1', 1), W('w4', 'v1', 0, 'r1', 0),
      W('w5', 'v1', 1, 'r1', 1)] },
  },
  {
    key: 'zummer', title: 'Tugma va zummer', desc: "Ishga tushiring va tugmani bosib turing — zummer jiringlaydi. Zummerni «Teskari ulash» bilan aylantirib ko'ring.",
    data: { v: 1, parts: [P('b1', 'battery', 100, 200, 90), P('k1', 'button', 220, 120, 0), P('z1', 'buzzer', 340, 200, 90)],
      wires: [W('w1', 'b1', 0, 'k1', 0), W('w2', 'k1', 1, 'z1', 0), W('w3', 'z1', 1, 'b1', 1)] },
  },
  {
    key: 'motor', title: 'Motor', desc: "Kalitni yoqing — motor aylanadi. Batareyani «Teskari ulash» bilan aylantirsangiz, motor ham teskari aylanadi.",
    data: { v: 1, parts: [P('b1', 'battery', 100, 200, 90, { v: 6 }), P('s1', 'switch', 220, 120, 0), P('m1', 'motor', 340, 200, 90),
      P('a1', 'ammeter', 220, 280, 180)],
    wires: [W('w1', 'b1', 0, 's1', 0), W('w2', 's1', 1, 'm1', 0), W('w3', 'm1', 1, 'a1', 0), W('w4', 'a1', 1, 'b1', 1)] },
  },
  {
    key: 'kondensator', title: 'Kondensator',
    desc: "Chapdagi kalitni yoqing: kondensator asta-sekin zaryadlanadi. Keyin uni o'chirib, o'ngdagisini yoqing — LED kondensator hisobiga yonadi va asta so'nadi.",
    // charging loop on the left, the LED's loop on the right, the capacitor between them
    data: { v: 1, parts: [P('b1', 'battery', 100, 200, 90, { v: 9 }), P('s1', 'switch', 180, 120, 0), P('r1', 'resistor', 280, 120, 0, { r: 470 }),
      P('c1', 'capacitor', 340, 200, 90, { c: 4700 }), P('s2', 'switch', 420, 120, 0), P('r2', 'resistor', 500, 200, 90, { r: 220 }),
      P('d1', 'led', 420, 280, 180)],
    wires: [W('w1', 'b1', 0, 's1', 0), W('w2', 's1', 1, 'r1', 0), W('w3', 'r1', 1, 'c1', 0), W('w4', 'c1', 0, 's2', 0),
      W('w5', 's2', 1, 'r2', 0), W('w6', 'r2', 1, 'd1', 0), W('w7', 'd1', 1, 'c1', 1), W('w8', 'c1', 1, 'b1', 1)] },
  },
]

/** "4,5 V", "220 Ω", "4,7 kΩ" — Uzbek decimal comma. */
export function fmt(n: number, unit: string): string {
  const a = Math.abs(n)
  if (a < (unit === 'A' ? 1e-6 : unit === 'C' ? 1e-7 : 1e-4)) return `0 ${unit}` // leakage, not a reading
  const [k, pre] = a >= 1e6 ? [1e6, 'M'] : a >= 1e3 && unit === 'Ω' ? [1e3, 'k']
    : a > 0 && a < 1e-3 && unit !== 'Ω' ? [1e-6, 'µ'] : a > 0 && a < 1 && unit !== 'Ω' ? [1e-3, 'm'] : [1, '']
  const v = n / k
  const s = Math.abs(v) >= 100 ? v.toFixed(0) : Math.abs(v) >= 10 ? v.toFixed(1) : v.toFixed(2)
  return `${(s.includes('.') ? s.replace(/\.?0+$/, '') : s).replace('.', ',')} ${pre}${unit}`
}

/** A capacitor's value as written on it: "4700 µF". */
export const fmtUF = (c: number) => `${String(Math.round(c * 10) / 10).replace('.', ',')} µF`
