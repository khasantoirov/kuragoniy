/* The circuit's direct current, by modified nodal analysis: every pin is a
   node, a wire is a 1 mΩ resistor (so each wire's own current is known and
   can be animated), a battery is an ideal source behind its internal
   resistance, a lit LED is its forward voltage plus a small resistance.
   LEDs are switched on/off until the result agrees with itself. Every node
   leaks 1 nS to ground, so a part left hanging never makes it unsolvable. */

import { LED_COLORS, pinKey, type Drawing, type Part } from './model'

export const R_WIRE = 1e-3
export const R_BATTERY = 0.3
export const R_LAMP = 12 // a 3.5 V / 0.3 A bulb, hot
export const P_LAMP = 1 // W at full brightness
export const P_LAMP_BURN = 3.5 // W: it burns out
export const R_LED_ON = 15
export const I_LED_FULL = 0.02 // A: full brightness
export const I_LED_BURN = 0.05 // A: it burns out
export const R_AMMETER = 0.01
export const R_VOLTMETER = 1e7
export const I_SHORT = 2 // A out of a battery: a short circuit
const G_MIN = 1e-9

export type PartState = {
  /** current through the part from pin 0 to pin 1 (A); a battery's is what it gives out */
  i: number
  /** voltage pin 0 − pin 1 (V) */
  u: number
  /** power taken (W; a battery's is what it gives) */
  p: number
  /** 0..1 for a lamp or an LED */
  glow: number
  /** an LED or lamp that just got too much: it burns out */
  over?: boolean
  /** an LED turned the wrong way while voltage pushes against it */
  reverse?: boolean
  /** a battery giving a short-circuit current */
  short?: boolean
}

export type Solution = {
  parts: Map<string, PartState>
  /** wire current from its end a to end b (A) */
  wires: Map<string, number>
  shorts: string[]
}

type El = { kind: 'R'; a: number; b: number; r: number } | { kind: 'V'; p: number; n: number; v: number; k: number }

/** Solves A·x = b in place (Gaussian elimination, partial pivoting). */
function gauss(A: Float64Array[], b: Float64Array): Float64Array | null {
  const n = b.length
  for (let c = 0; c < n; c++) {
    let piv = c
    for (let r = c + 1; r < n; r++) if (Math.abs(A[r][c]) > Math.abs(A[piv][c])) piv = r
    if (Math.abs(A[piv][c]) < 1e-18) return null
    if (piv !== c) {
      ;[A[c], A[piv]] = [A[piv], A[c]]
      ;[b[c], b[piv]] = [b[piv], b[c]]
    }
    const row = A[c]
    for (let r = c + 1; r < n; r++) {
      const f = A[r][c] / row[c]
      if (f === 0) continue
      const rr = A[r]
      for (let k = c; k < n; k++) rr[k] -= f * row[k]
      b[r] -= f * b[c]
    }
  }
  const x = new Float64Array(n)
  for (let r = n - 1; r >= 0; r--) {
    let s = b[r]
    const row = A[r]
    for (let k = r + 1; k < n; k++) s -= row[k] * x[k]
    x[r] = s / row[r]
  }
  return x
}

/** One linear solve: node voltages (index 0 = ground) and source currents. */
function linear(nNodes: number, els: El[]): { v: Float64Array; iv: Float64Array } | null {
  const nV = els.filter((e) => e.kind === 'V').length
  const n = nNodes - 1 + nV
  const A = Array.from({ length: n }, () => new Float64Array(n))
  const b = new Float64Array(n)
  const ix = (node: number) => node - 1 // ground is not an unknown
  for (let i = 1; i < nNodes; i++) A[ix(i)][ix(i)] += G_MIN
  for (const e of els) {
    if (e.kind === 'R') {
      const g = 1 / e.r
      if (e.a) A[ix(e.a)][ix(e.a)] += g
      if (e.b) A[ix(e.b)][ix(e.b)] += g
      if (e.a && e.b) {
        A[ix(e.a)][ix(e.b)] -= g
        A[ix(e.b)][ix(e.a)] -= g
      }
    } else {
      const row = nNodes - 1 + e.k
      if (e.p) { A[ix(e.p)][row] += 1; A[row][ix(e.p)] += 1 }
      if (e.n) { A[ix(e.n)][row] -= 1; A[row][ix(e.n)] -= 1 }
      b[row] = e.v
    }
  }
  const x = gauss(A, b)
  if (!x) return null
  const v = new Float64Array(nNodes)
  for (let i = 1; i < nNodes; i++) v[i] = x[ix(i)]
  return { v, iv: x.slice(nNodes - 1) }
}

/** The circuit's currents and voltages. `burnt`: parts already burnt out
 *  (they no longer conduct). */
export function solve(d: Drawing, burnt: Set<string> = new Set()): Solution {
  const node = new Map<string, number>()
  let nNodes = 1
  const pin = (id: string, p: 0 | 1) => {
    const k = pinKey([id, p])
    let n = node.get(k)
    if (n === undefined) { n = nNodes++; node.set(k, n) }
    return n
  }
  const extra = () => nNodes++

  const leds = d.parts.filter((p) => p.type === 'led' && !burnt.has(p.id))
  const ledOn = new Map(leds.map((p) => [p.id, false]))
  const inner = new Map<string, number>() // battery / LED inside node

  let result: { v: Float64Array; iv: Float64Array } | null = null
  let els: El[] = []
  const vIndex = new Map<string, number>()
  for (let round = 0; round < 40; round++) {
    els = []
    vIndex.clear()
    const addV = (id: string, p: number, n: number, v: number) => {
      vIndex.set(id, vIndex.size)
      els.push({ kind: 'V', p, n, v, k: vIndex.size - 1 })
    }
    for (const w of d.wires) els.push({ kind: 'R', a: pin(...w.a), b: pin(...w.b), r: R_WIRE })
    for (const p of d.parts) {
      const a = pin(p.id, 0)
      const b = pin(p.id, 1)
      const R = (r: number) => els.push({ kind: 'R', a, b, r })
      switch (p.type) {
        case 'battery': {
          let k = inner.get(p.id)
          if (k === undefined) { k = extra(); inner.set(p.id, k) }
          addV(p.id, k, b, p.props.v ?? 4.5) // inside + is v above −
          els.push({ kind: 'R', a: k, b: a, r: R_BATTERY })
          break
        }
        case 'switch': if (p.props.on) R(R_WIRE); break
        case 'resistor': R(p.props.r ?? 220); break
        case 'lamp': if (!burnt.has(p.id)) R(R_LAMP); break
        case 'ammeter': R(R_AMMETER); break
        case 'voltmeter': R(R_VOLTMETER); break
        case 'led': {
          if (burnt.has(p.id) || !ledOn.get(p.id)) break
          let k = inner.get(p.id)
          if (k === undefined) { k = extra(); inner.set(p.id, k) }
          addV(p.id, a, k, LED_COLORS[p.props.color ?? 'red'].vf)
          els.push({ kind: 'R', a: k, b, r: R_LED_ON })
          break
        }
      }
    }
    result = linear(nNodes, els)
    if (!result) break
    const v = result.v
    let changed = false
    for (const p of leds) {
      const on = ledOn.get(p.id)!
      const vf = LED_COLORS[p.props.color ?? 'red'].vf
      if (!on && v[pin(p.id, 0)] - v[pin(p.id, 1)] > vf + 1e-6) { ledOn.set(p.id, true); changed = true }
      // a lit LED's source current is its forward current: reversed, it goes dark
      else if (on && result.iv[vIndex.get(p.id)!] < -1e-9) { ledOn.set(p.id, false); changed = true }
    }
    if (!changed) break
  }

  const parts = new Map<string, PartState>()
  const wires = new Map<string, number>()
  const shorts: string[] = []
  const v = result?.v
  const V = (id: string, p: 0 | 1) => (v ? v[node.get(pinKey([id, p])) ?? 0] : 0)
  for (const w of d.wires) wires.set(w.id, v ? (V(...w.a) - V(...w.b)) / R_WIRE : 0)
  for (const p of d.parts) {
    const u = V(p.id, 0) - V(p.id, 1)
    const st: PartState = { i: 0, u, p: 0, glow: 0 }
    const thru = (r: number) => { st.i = u / r; st.p = st.i * u }
    switch (p.type) {
      case 'battery': {
        // the source's own current runs from + to − through the outside circuit
        const iv = result ? result.iv[vIndex.get(p.id)!] : 0
        st.i = -iv
        st.p = st.i * (p.props.v ?? 4.5)
        if (st.i > I_SHORT) { st.short = true; shorts.push(p.id) }
        break
      }
      case 'switch': if (p.props.on) thru(R_WIRE); break
      case 'resistor': thru(p.props.r ?? 220); break
      case 'ammeter': thru(R_AMMETER); break
      case 'voltmeter': thru(R_VOLTMETER); break
      case 'lamp':
        if (!burnt.has(p.id)) {
          thru(R_LAMP)
          st.glow = Math.min(1, Math.sqrt(Math.max(0, st.p) / P_LAMP))
          if (st.p > P_LAMP_BURN) st.over = true
        }
        break
      case 'led': {
        if (burnt.has(p.id)) break
        if (ledOn.get(p.id) && result) {
          st.i = result.iv[vIndex.get(p.id)!]
          st.p = st.i * u
          st.glow = Math.min(1, 0.25 + 0.75 * Math.sqrt(st.i / I_LED_FULL))
          if (st.i > I_LED_BURN) st.over = true
        } else if (u < -LED_COLORS[p.props.color ?? 'red'].vf) {
          st.reverse = true
        }
        break
      }
    }
    parts.set(p.id, st)
  }
  return { parts, wires, shorts }
}

/** Parts that the solution says burn out now (added to `burnt`, solve again). */
export function burning(sol: Solution, d: Drawing): Part[] {
  return d.parts.filter((p) => sol.parts.get(p.id)?.over)
}
