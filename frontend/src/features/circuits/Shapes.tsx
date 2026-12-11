import { useTranslation } from 'react-i18next'

import { bounds, fmt, fmtUF, LED_COLORS, pinPos, polyline, wirePoints, type Drawing, type Part, type Pt } from './model'
import { flowSeconds, type Pal } from './pal'
import type { PartState } from './solve'

/* The drawing of each part: its schematic symbol (as in the textbook),
   lying along x with its pins at ±40, turned by the part's rot. Colours
   come as attributes from the palette, never from CSS, so the picture made
   for the lenta matches the screen. */

const SW = 2.5

function Leads({ from, pal }: { from: number; pal: Pal }) {
  return (
    <>
      <line x1={-40} y1={0} x2={-from} y2={0} stroke={pal.ink} strokeWidth={SW} />
      <line x1={from} y1={0} x2={40} y2={0} stroke={pal.ink} strokeWidth={SW} />
    </>
  )
}

function Symbol({ p, pal, st, running }: { p: Part; pal: Pal; st?: PartState; running: boolean }) {
  const burnt = !!st?.over
  switch (p.type) {
    case 'battery':
      return (
        <>
          <Leads from={6} pal={pal} />
          <line x1={-6} y1={-17} x2={-6} y2={17} stroke={st?.short ? pal.warn : pal.ink} strokeWidth={3} />
          <line x1={6} y1={-9} x2={6} y2={9} stroke={st?.short ? pal.warn : pal.ink} strokeWidth={6} />
        </>
      )
    case 'switch': {
      const on = !!p.props.on
      return (
        <>
          <Leads from={18} pal={pal} />
          <circle cx={-18} cy={0} r={3.5} fill={pal.ink} />
          <circle cx={18} cy={0} r={3.5} fill={pal.bg} stroke={pal.ink} strokeWidth={2} />
          <line x1={-18} y1={0} x2={on ? 17 : 13} y2={on ? 0 : -17} stroke={running && on ? pal.flow : pal.ink} strokeWidth={SW + 0.5} strokeLinecap="round" />
        </>
      )
    }
    case 'button': {
      // a push button: the bar comes down onto both contacts while it is held
      const on = !!p.props.on
      const y = on ? -4 : -13
      return (
        <>
          <Leads from={16} pal={pal} />
          <circle cx={-16} cy={0} r={3.5} fill={pal.ink} />
          <circle cx={16} cy={0} r={3.5} fill={pal.ink} />
          <line x1={-21} y1={y} x2={21} y2={y} stroke={running && on ? pal.flow : pal.ink} strokeWidth={SW + 0.5} strokeLinecap="round" />
          <line x1={0} y1={y} x2={0} y2={y - 11} stroke={pal.ink} strokeWidth={2} />
          <line x1={-7} y1={y - 11} x2={7} y2={y - 11} stroke={pal.ink} strokeWidth={3} strokeLinecap="round" />
        </>
      )
    }
    case 'capacitor': {
      // an electrolytic one: straight «+» plate, curved «−» plate; the gap fills as it charges
      const g = st?.glow ?? 0
      return (
        <>
          <Leads from={6} pal={pal} />
          {g > 0.01 && <rect x={-5} y={-15} width={10} height={30} fill={pal.flow} opacity={0.12 + 0.6 * g} />}
          <line x1={-6} y1={-17} x2={-6} y2={17} stroke={st?.reverse ? pal.warn : pal.ink} strokeWidth={3} />
          <path d="M10 -17 Q3 0 10 17" fill="none" stroke={st?.reverse ? pal.warn : pal.ink} strokeWidth={3} />
        </>
      )
    }
    case 'motor': {
      const g = st?.glow ?? 0
      const spin = running && g > 0 && !burnt
      return (
        <>
          <Leads from={18} pal={pal} />
          {spin && (
            <circle r={24} fill="none" stroke={pal.flow} strokeWidth={3} strokeDasharray="8 7" className="cx-spin"
              style={{ animationDuration: `${(0.8 / (Math.round(g * 10) / 10 || 0.1)).toFixed(2)}s`, animationDirection: st!.i < 0 ? 'reverse' : 'normal' }} />
          )}
          <circle r={18} fill={pal.body} stroke={burnt ? pal.warn : pal.ink} strokeWidth={SW} strokeDasharray={burnt ? '4 3' : undefined} />
        </>
      )
    }
    case 'buzzer': {
      const g = st?.glow ?? 0
      return (
        <>
          <Leads from={14} pal={pal} />
          <path d="M-14 7 V-1 A14 14 0 0 1 14 -1 V7 Z" fill={pal.body} stroke={pal.ink} strokeWidth={SW} strokeLinejoin="round" />
          {running && g > 0 && (
            <g className="cx-buzz" stroke={pal.flow} strokeWidth={2.2} fill="none" strokeLinecap="round">
              <path d="M-9 -21 Q0 -27 9 -21" />
              <path d="M-15 -28 Q0 -37 15 -28" />
            </g>
          )}
        </>
      )
    }
    case 'resistor':
      return (
        <>
          <Leads from={22} pal={pal} />
          <rect x={-22} y={-9} width={44} height={18} rx={2} fill={pal.body} stroke={pal.ink} strokeWidth={SW} />
        </>
      )
    case 'lamp': {
      const g = st?.glow ?? 0
      return (
        <>
          <Leads from={16} pal={pal} />
          {g > 0.02 && <circle r={30} fill="#ffd54a" opacity={0.18 + g * 0.42} />}
          <circle r={16} fill={g > 0.02 ? '#fff3b0' : pal.body} stroke={burnt ? pal.warn : pal.ink} strokeWidth={SW}
            strokeDasharray={burnt ? '4 3' : undefined} />
          <line x1={-11} y1={-11} x2={11} y2={11} stroke={pal.ink} strokeWidth={2} />
          <line x1={-11} y1={11} x2={11} y2={-11} stroke={pal.ink} strokeWidth={2} />
        </>
      )
    }
    case 'led': {
      const c = LED_COLORS[p.props.color ?? 'red']
      const g = st?.glow ?? 0
      return (
        <>
          <Leads from={12} pal={pal} />
          {g > 0.02 && <circle r={26} fill={c.glow} opacity={0.15 + g * 0.5} />}
          <polygon points="-12,-12 -12,12 12,0" fill={burnt ? pal.ink2 : c.body} stroke={pal.ink} strokeWidth={2} strokeLinejoin="round" />
          <line x1={12} y1={-12} x2={12} y2={12} stroke={pal.ink} strokeWidth={SW} />
          <path d="M2 -14 l7 -8 M9 -22 h-5 M9 -22 v5 M10 -10 l7 -8 M17 -18 h-5 M17 -18 v5" stroke={g > 0.02 ? c.glow : pal.ink2}
            strokeWidth={1.6} fill="none" />
        </>
      )
    }
    case 'ammeter':
    case 'voltmeter':
      return (
        <>
          <Leads from={18} pal={pal} />
          <circle r={18} fill={pal.body} stroke={pal.ink} strokeWidth={SW} />
        </>
      )
  }
}

/** The value written next to a part (battery volts, ohms; a meter's reading
 *  while it runs), kept upright whichever way the part is turned. */
function partLabel(p: Part, st: PartState | undefined, running: boolean): { text: string; strong?: boolean } | null {
  if (p.type === 'battery') return { text: fmt(p.props.v ?? 4.5, 'V') }
  if (p.type === 'resistor') return { text: fmt(p.props.r ?? 220, 'Ω') }
  if (p.type === 'capacitor') return running && st ? { text: fmt(st.u, 'V'), strong: true } : { text: fmtUF(p.props.c ?? 1000) }
  if (running && st && p.type === 'ammeter') return { text: fmt(st.i, 'A'), strong: true }
  if (running && st && p.type === 'voltmeter') return { text: fmt(st.u, 'V'), strong: true }
  return null
}

/** Polarity signs and a meter's letter, placed by the part's turn but
 *  always written upright. */
function Marks({ p, pal }: { p: Part; pal: Pal }) {
  const a = pinPos(p, 0)
  const b = pinPos(p, 1)
  const u = { x: (b.x - a.x) / 80, y: (b.y - a.y) / 80 } // along the part, pin 0 → pin 1
  const n = { x: u.y, y: -u.x } // to its side (up when it lies flat)
  const at = (base: Pt, along: number, side: number) => ({ x: base.x + u.x * along + n.x * side, y: base.y + u.y * along + n.y * side + 4.5 })
  const sign = (q: Pt, text: string) => <text x={q.x} y={q.y} fontSize={13} fontWeight={700} fill={pal.ink2} textAnchor="middle">{text}</text>
  if (p.type === 'battery') return <>{sign(at(a, 22, 13), '+')}{sign(at(b, -22, 13), '−')}</>
  if (p.type === 'capacitor') return sign(at(a, 26, 14), '+')
  if (p.type === 'buzzer') return sign(at(a, 14, 12), '+')
  if (p.type === 'motor') return <text x={p.x} y={p.y + 6} fontSize={17} fontWeight={700} fill={pal.ink} textAnchor="middle">M</text>
  if (p.type === 'ammeter' || p.type === 'voltmeter') {
    return (
      <>
        <text x={p.x} y={p.y + 6} fontSize={17} fontWeight={700} fill={pal.ink} textAnchor="middle">{p.type === 'ammeter' ? 'A' : 'V'}</text>
        {sign(at(a, 12, 13), '+')}
      </>
    )
  }
  return null
}

export function PartShape({ p, pal, st, running, selected, burnt, bare }: {
  p: Part; pal: Pal; st?: PartState; running: boolean; selected?: boolean; burnt?: boolean
  /** the palette's icon: no value written next to it */
  bare?: boolean
}) {
  const { t } = useTranslation()
  const vertical = p.rot === 90 || p.rot === 270
  const label = bare ? null : partLabel(p, st, running)
  const lx = vertical ? p.x + 28 : p.x
  const ly = vertical ? p.y + 5 : p.y - 26
  const anchor = vertical ? 'start' : 'middle'
  const shown: PartState | undefined = burnt ? { i: 0, u: 0, p: 0, glow: 0, over: true } : st
  return (
    <g>
      {selected && (
        <rect x={p.x - (vertical ? 26 : 46)} y={p.y - (vertical ? 46 : 26)} width={vertical ? 52 : 92} height={vertical ? 92 : 52}
          rx={10} fill={pal.sel} opacity={0.1} stroke={pal.sel} strokeWidth={1.5} strokeDasharray="5 4" />
      )}
      <g transform={`translate(${p.x} ${p.y}) rotate(${p.rot})`}>
        <Symbol p={p} pal={pal} st={shown} running={running} />
      </g>
      <Marks p={p} pal={pal} />
      {label && (label.strong ? (
        <g>
          <rect x={vertical ? lx - 4 : lx - 34} y={ly - 15} width={68} height={21} rx={6} fill={pal.tag} />
          <text x={vertical ? lx + 30 : lx} y={ly} fontSize={13} fontWeight={700} fill={pal.tagInk} textAnchor="middle">{label.text}</text>
        </g>
      ) : (
        <text x={lx} y={ly} fontSize={13} fontWeight={600} fill={pal.ink2} textAnchor={anchor}>{label.text}</text>
      ))}
      {burnt && (
        <text x={lx} y={vertical ? ly + (label ? 18 : 0) : p.y + 40} fontSize={12} fontWeight={700} fill={pal.warn} textAnchor={anchor}>
          {t('kuydi')}
        </text>
      )}
    </g>
  )
}

/** A wire; while the circuit runs, the current's dashes move along it. */
export function WireShape({ pts, pal, amps, running, selected }: { pts: Pt[]; pal: Pal; amps?: number; running: boolean; selected?: boolean }) {
  const flowing = running && amps !== undefined && Math.abs(amps) > 1e-4
  const along = flowing && amps! < 0 ? [...pts].reverse() : pts
  return (
    <>
      <polyline points={polyline(pts)} fill="none" stroke={selected ? pal.sel : pal.wire} strokeWidth={selected ? 4 : SW}
        strokeLinejoin="round" strokeLinecap="round" />
      {flowing && (
        <polyline className="cx-flow" points={polyline(along)} fill="none" stroke={pal.flow} strokeWidth={SW}
          strokeDasharray="5 11" strokeLinecap="round" style={{ animationDuration: `${flowSeconds(amps!)}s` }} />
      )}
    </>
  )
}

/** A circuit as a still picture: list cards, and the lenta's image. */
export function StaticCircuit({ d, pal, bg = false, svgRef, width, height }: {
  d: Drawing; pal: Pal; bg?: boolean; svgRef?: React.Ref<SVGSVGElement>; width?: number; height?: number
}) {
  const b = bounds(d)
  const m = 36
  const parts = new Map(d.parts.map((p) => [p.id, p]))
  const vb = `${b.x - m} ${b.y - m} ${b.w + 2 * m} ${b.h + 2 * m}`
  return (
    <svg ref={svgRef} viewBox={vb} width={width} height={height} xmlns="http://www.w3.org/2000/svg" role="img"
      fontFamily="Inter, Segoe UI, Arial, sans-serif">
      {bg && <rect x={b.x - m} y={b.y - m} width={b.w + 2 * m} height={b.h + 2 * m} fill={pal.bg} />}
      {d.wires.map((w) => {
        const pts = wirePoints(parts, w)
        return pts ? <WireShape key={w.id} pts={pts} pal={pal} running={false} /> : null
      })}
      <Junctions d={d} pal={pal} />
      {d.parts.map((p) => <PartShape key={p.id} p={p} pal={pal} running={false} />)}
    </svg>
  )
}

/** A dot on a pin that two or more wires leave from. */
export function Junctions({ d, pal }: { d: Drawing; pal: Pal }) {
  const n = new Map<string, number>()
  for (const w of d.wires) for (const e of [w.a, w.b]) n.set(`${e[0]}:${e[1]}`, (n.get(`${e[0]}:${e[1]}`) ?? 0) + 1)
  const parts = new Map(d.parts.map((p) => [p.id, p]))
  return (
    <>
      {[...n].filter(([, c]) => c >= 2).map(([k]) => {
        const [id, pin] = k.split(':')
        const p = parts.get(id)
        if (!p) return null
        const q = pinPos(p, Number(pin) as 0 | 1)
        return <circle key={k} cx={q.x} cy={q.y} r={4.5} fill={pal.wire} />
      })}
    </>
  )
}
