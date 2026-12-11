import { isAxiosError } from 'axios'
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'

import { useConfirm } from '@/components/ConfirmProvider'
import { EmptyState } from '@/components/EmptyState'
import { Modal } from '@/components/Modal'
import { Skeleton } from '@/components/Skeleton'
import { useToast } from '@/components/Toast'
import { IC } from '@/icons'
import { isObserver, isSchoolAdmin, useAuth } from '@/lib/auth/AuthContext'
import { useModules } from '@/lib/modules'
import { useUIStore } from '@/store/uiStore'

import { postToFeed, useCircuit, useCopyCircuit, useSaveCircuit, type Circuit } from './api'
import { download, svgToPng } from './exportPng'
import {
  BATTERY_VOLTS, bounds, CAP_UF, defaults, EMPTY, EXAMPLES, fmt, fmtUF, GRID, LED_COLORS, newId, PART_INFO, PART_TYPES, pinKey,
  pinPos, POLAR, polyline, RESISTOR_OHMS, sameWire, sanitize, snap, wirePoints,
  type Drawing, type LedColor, type Part, type PartType, type PinRef, type Pt,
} from './model'
import { DARK, LIGHT, type Pal } from './pal'
import { Junctions, PartShape, StaticCircuit, WireShape } from './Shapes'
import { burning, solve, type PartState, type Solution } from './solve'
import { useBuzzer } from './sound'
import './circuits.css'
import './i18n'

const ID_PREFIX: Record<PartType, string> = {
  battery: 'b', switch: 's', button: 'k', resistor: 'r', capacitor: 'c', lamp: 'l', led: 'd', motor: 'm', buzzer: 'z', ammeter: 'a', voltmeter: 'v',
}
type Sel = { kind: 'part' | 'wire'; id: string } | null
type View = { x: number; y: number; k: number }
type Drag =
  | { kind: 'part'; id: string; from: Pt; orig: Pt; before: Drawing; moved: boolean; startClient: Pt }
  | { kind: 'pan'; startClient: Pt; orig: View }
  | { kind: 'wire'; from: PinRef; startClient: Pt; moved: boolean }
  | { kind: 'pinch'; dist: number; mid: Pt; orig: View }
  | { kind: 'press'; id: string } // a button held down while it runs

const usePal = (): Pal => (useUIStore((s) => s.theme) === 'dark' ? DARK : LIGHT)

/** /lab/sxema/:id (or /lab/sxema/yangi?namuna=…): loads the circuit and
 *  keeps the same editor on screen when a new one gets its id on saving. */
export function CircuitEditorPage() {
  const { t } = useTranslation()
  const { id: idParam } = useParams()
  const [sp] = useSearchParams()
  const navigate = useNavigate()
  const [created, setCreated] = useState<number | null>(null)
  const isNew = idParam === 'yangi'
  const id = isNew ? null : Number(idParam)
  const { data, isLoading, isError } = useCircuit(id != null && id !== created && Number.isFinite(id) ? id : null)
  const namuna = sp.get('namuna') ?? ''

  if (!isNew && id !== created) {
    if (!Number.isFinite(id) || isError) {
      return <EmptyState title={t('Sxema topilmadi')} hint={t("U o'chirilgan yoki sizga ochiq emas.")}
        action={<Link className="btn btn--primary" to="/lab/sxema">{t('Sxemalar')}</Link>} />
    }
    if (isLoading || !data) return <Skeleton lines={6} />
    return <Editor key={`id:${data.id}`} initial={data} start={{ title: data.title, data: sanitize(data.data) }} onCreated={() => {}} />
  }
  const ex = EXAMPLES.find((e) => e.key === namuna)
  return (
    <Editor
      key={`new:${namuna}`}
      initial={null}
      start={{ title: ex ? t(ex.title) : t('Yangi sxema'), data: ex ? structuredClone(ex.data) : EMPTY }}
      onCreated={(c) => { setCreated(c.id); navigate(`/lab/sxema/${c.id}`, { replace: true }) }}
    />
  )
}

function Editor({ initial, start, onCreated }: {
  initial: Circuit | null
  start: { title: string; data: Drawing }
  onCreated: (c: Circuit) => void
}) {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const toast = useToast()
  const confirm = useConfirm()
  const { user } = useAuth()
  const { on } = useModules()
  const pal = usePal()
  const save = useSaveCircuit()
  const copy = useCopyCircuit()

  const [circ, setCirc] = useState<Circuit | null>(initial)
  const readOnly = !!circ && !circ.mine
  const [d, setD] = useState<Drawing>(start.data)
  const [title, setTitle] = useState(start.title)
  const [hist, setHist] = useState<{ past: Drawing[]; future: Drawing[] }>({ past: [], future: [] })
  const [sel, setSel] = useState<Sel>(null)
  const [wiring, setWiring] = useState<PinRef | null>(null)
  const [cursor, setCursor] = useState<Pt | null>(null)
  const [running, setRunning] = useState(false)
  const [burnt, setBurnt] = useState<Set<string>>(new Set())
  const [pressed, setPressed] = useState<Set<string>>(() => new Set())
  const [muted, setMuted] = useState(false)
  const [view, setView] = useState<View>({ x: 0, y: 0, k: 1 })
  // what was last saved (or opened): only real changes count as unsaved —
  // a sample opened and left as it is asks nothing on leaving
  const [savedKey, setSavedKey] = useState(() => JSON.stringify([start.title, start.data]))
  const [sharing, setSharing] = useState(false)
  const [full, setFull] = useState(false)

  const wrapRef = useRef<HTMLDivElement>(null)
  const svgRef = useRef<SVGSVGElement>(null)
  const stillRef = useRef<SVGSVGElement>(null)
  const bodyRef = useRef<HTMLDivElement>(null)
  const drag = useRef<Drag | null>(null)
  const pointers = useRef(new Map<number, Pt>())

  const parts = useMemo(() => new Map(d.parts.map((p) => [p.id, p])), [d.parts])
  const dirty = JSON.stringify([title, d]) !== savedKey
  const canFeed = on('feed') && !isObserver(user) && !isSchoolAdmin(user)

  // ── the simulation: solved again only when what conducts changes ──
  // (a held button conducts: it is drawn and solved as closed)
  const simD = useMemo<Drawing>(() => (pressed.size
    ? { ...d, parts: d.parts.map((p) => (p.type === 'button' ? { ...p, props: { ...p.props, on: pressed.has(p.id) } } : p)) }
    : d), [d, pressed])
  const topo = useMemo(() => JSON.stringify([simD.parts.map((p) => [p.id, p.type, p.props]), simD.wires]), [simD])
  // with a capacitor the circuit changes in time: solved frame by frame until it settles
  const timed = useMemo(() => d.parts.some((p) => p.type === 'capacitor'), [d.parts])
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const still = useMemo(() => (running && !timed ? solve(simD, burnt) : null), [running, timed, topo, burnt])
  const [moving, setMoving] = useState<Solution | null>(null)
  const vc = useRef(new Map<string, number>()) // each capacitor's voltage
  const simRef = useRef(simD)
  simRef.current = simD
  useEffect(() => {
    if (!running || !timed) return
    let raf = 0
    let last = performance.now()
    let quiet = 0
    const tick = (now: number) => {
      const dt = Math.min(0.05, Math.max(0.004, (now - last) / 1000))
      last = now
      const cur = simRef.current
      const s = solve(cur, burnt, { dt, vc: vc.current })
      let change = 0
      for (const p of cur.parts) {
        if (p.type !== 'capacitor') continue
        const u = s.parts.get(p.id)?.u ?? 0
        change = Math.max(change, Math.abs(u - (vc.current.get(p.id) ?? 0)))
        vc.current.set(p.id, u)
      }
      setMoving(s)
      quiet = change < 1e-5 ? quiet + 1 : 0
      if (quiet < 12) raf = requestAnimationFrame(tick) // settled: wait for the next change
    }
    raf = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(raf)
  }, [running, timed, topo, burnt])
  const sol = running ? (timed ? moving : still) : null
  useEffect(() => {
    if (!sol) return
    const now = burning(sol, simD).filter((p) => !burnt.has(p.id))
    if (now.length) setBurnt((b) => new Set([...b, ...now.map((p) => p.id)]))
  }, [sol, simD, burnt])

  // ── the buzzer's sound ──
  const hasBuzzer = d.parts.some((p) => p.type === 'buzzer')
  const loud = sol && !muted ? Math.max(0, ...d.parts.filter((p) => p.type === 'buzzer').map((p) => sol.parts.get(p.id)?.glow ?? 0)) : 0
  useBuzzer(Math.round(loud * 10) / 10)
  const press = (id: string, down: boolean) => setPressed((cur) => {
    if (cur.has(id) === down) return cur
    const n = new Set(cur)
    if (down) n.add(id)
    else n.delete(id)
    return n
  })

  // ── history ──
  const commit = useCallback((next: Drawing, before?: Drawing) => {
    setHist((h) => ({ past: [...h.past.slice(-99), before ?? d], future: [] }))
    setD(next)
  }, [d])
  const undo = () => {
    if (!hist.past.length) return
    setHist({ past: hist.past.slice(0, -1), future: [d, ...hist.future] })
    setD(hist.past[hist.past.length - 1])
    setSel(null)
  }
  const redo = () => {
    if (!hist.future.length) return
    setHist({ past: [...hist.past, d], future: hist.future.slice(1) })
    setD(hist.future[0])
    setSel(null)
  }

  // ── on a computer the editor reaches the bottom of the screen (body has
  //    CSS zoom: screen measures are divided by it, as in the Bookcase) ──
  useLayoutEffect(() => {
    const measure = () => {
      const el = bodyRef.current
      if (!el) return
      const zoom = parseFloat(getComputedStyle(document.body).zoom || '1') || 1
      const room = (window.innerHeight - el.getBoundingClientRect().top) / zoom - 20
      el.style.setProperty('--cx-h', `${Math.max(480, Math.floor(room))}px`)
    }
    measure()
    window.addEventListener('resize', measure)
    return () => window.removeEventListener('resize', measure)
  }, [])

  // ── the canvas size and the view ──
  const [size, setSize] = useState({ w: 800, h: 520 })
  useLayoutEffect(() => {
    const el = svgRef.current
    if (!el) return
    const ro = new ResizeObserver(() => setSize({ w: el.clientWidth, h: el.clientHeight }))
    ro.observe(el)
    setSize({ w: el.clientWidth, h: el.clientHeight })
    return () => ro.disconnect()
  }, [])
  const fit = useCallback((dd: Drawing = d) => {
    const el = svgRef.current
    if (!el) return
    const W = el.clientWidth
    const H = el.clientHeight
    if (!dd.parts.length) { setView({ x: W / 2 - 240, y: H / 2 - 160, k: 1 }); return }
    const b = bounds(dd)
    const k = Math.min(1.6, Math.max(0.4, Math.min(W / (b.w + 160), H / (b.h + 160))))
    setView({ x: W / 2 - (b.x + b.w / 2) * k, y: H / 2 - (b.y + b.h / 2) * k, k })
  }, [d])
  const fitted = useRef(false)
  useLayoutEffect(() => {
    if (!fitted.current && size.w > 0) { fitted.current = true; fit(start.data) }
  }, [size, fit, start.data])

  /** Pointer → drawing units. The scale between the screen and the svg's
   *  own pixels comes from its size, so the body's CSS zoom never matters. */
  const toLocal = (c: Pt): Pt => {
    const el = svgRef.current!
    const r = el.getBoundingClientRect()
    const s = r.width / (el.clientWidth || 1) || 1
    return { x: (c.x - r.left) / s, y: (c.y - r.top) / s }
  }
  const toWorld = (c: Pt): Pt => {
    const l = toLocal(c)
    return { x: (l.x - view.x) / view.k, y: (l.y - view.y) / view.k }
  }
  const zoomAt = (local: Pt, factor: number, from: View = view) => {
    const k = Math.min(3, Math.max(0.35, from.k * factor))
    const wx = (local.x - from.x) / from.k
    const wy = (local.y - from.y) / from.k
    setView({ x: local.x - wx * k, y: local.y - wy * k, k })
  }
  const zoomCenter = (factor: number) => zoomAt({ x: size.w / 2, y: size.h / 2 }, factor)

  // wheel zoom needs a non-passive listener to keep the page from scrolling
  const viewRef = useRef(view)
  viewRef.current = view
  useEffect(() => {
    const el = svgRef.current
    if (!el) return
    const onWheel = (e: WheelEvent) => {
      e.preventDefault()
      const r = el.getBoundingClientRect()
      const s = r.width / (el.clientWidth || 1) || 1
      const local = { x: (e.clientX - r.left) / s, y: (e.clientY - r.top) / s }
      const v = viewRef.current
      const k = Math.min(3, Math.max(0.35, v.k * Math.exp(-e.deltaY * 0.0015)))
      setView({ x: local.x - ((local.x - v.x) / v.k) * k, y: local.y - ((local.y - v.y) / v.k) * k, k })
    }
    el.addEventListener('wheel', onWheel, { passive: false })
    return () => el.removeEventListener('wheel', onWheel)
  }, [])

  const nearestPin = (w: Pt, except?: PinRef): PinRef | null => {
    let best: PinRef | null = null
    let bd = (16 / view.k) ** 2
    for (const p of d.parts) {
      for (const pin of [0, 1] as const) {
        if (except && except[0] === p.id && except[1] === pin) continue
        const q = pinPos(p, pin)
        const dd = (q.x - w.x) ** 2 + (q.y - w.y) ** 2
        if (dd < bd) { bd = dd; best = [p.id, pin] }
      }
    }
    return best
  }

  const connect = (a: PinRef, b: PinRef) => {
    if (pinKey(a) === pinKey(b) || d.wires.some((w) => sameWire(w, a, b))) return
    commit({ ...d, wires: [...d.wires, { id: newId('w', d.wires.map((w) => w.id)), a, b }] })
  }

  const toggleSwitch = (id: string) => {
    const p = parts.get(id)
    if (!p || p.type !== 'switch') return
    const next = { ...d, parts: d.parts.map((x) => (x.id === id ? { ...x, props: { ...x.props, on: !x.props.on } } : x)) }
    if (readOnly) setD(next)
    else commit(next)
  }

  // ── pointers ──
  const onDown = (e: React.PointerEvent<SVGSVGElement>) => {
    if (e.button !== 0 && e.pointerType === 'mouse') return
    const client = { x: e.clientX, y: e.clientY }
    pointers.current.set(e.pointerId, client)
    svgRef.current?.setPointerCapture(e.pointerId)
    if (pointers.current.size === 2) {
      if (pressed.size) setPressed(new Set())
      const [a, b] = [...pointers.current.values()]
      drag.current = { kind: 'pinch', dist: Math.hypot(a.x - b.x, a.y - b.y), mid: toLocal({ x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 }), orig: view }
      return
    }
    const el = (e.target as Element).closest('[data-pin],[data-part],[data-wire]')
    const w = toWorld(client)
    const pinAttr = el?.getAttribute('data-pin')
    if (pinAttr && !readOnly) {
      const [id, n] = pinAttr.split(':')
      const ref: PinRef = [id, Number(n) as 0 | 1]
      if (wiring) {
        connect(wiring, ref)
        setWiring(null)
        drag.current = null
        return
      }
      setWiring(ref)
      setCursor(w)
      setSel(null)
      drag.current = { kind: 'wire', from: ref, startClient: client, moved: false }
      return
    }
    const partId = el?.getAttribute('data-part')
    if (partId) {
      const p = parts.get(partId)!
      if (running && p.type === 'button') {
        press(partId, true)
        drag.current = { kind: 'press', id: partId }
        return
      }
      setSel({ kind: 'part', id: partId })
      setWiring(null)
      drag.current = { kind: 'part', id: partId, from: w, orig: { x: p.x, y: p.y }, before: d, moved: false, startClient: client }
      return
    }
    const wireId = el?.getAttribute('data-wire')
    if (wireId && !readOnly) {
      setSel({ kind: 'wire', id: wireId })
      setWiring(null)
      drag.current = null
      return
    }
    // the empty field: pan; a pending wire is dropped
    setWiring(null)
    setSel(null)
    drag.current = { kind: 'pan', startClient: client, orig: view }
  }

  const onMove = (e: React.PointerEvent<SVGSVGElement>) => {
    const client = { x: e.clientX, y: e.clientY }
    if (pointers.current.has(e.pointerId)) pointers.current.set(e.pointerId, client)
    const g = drag.current
    if (wiring) setCursor(toWorld(client))
    if (!g) return
    if (g.kind === 'pinch' && pointers.current.size >= 2) {
      const [a, b] = [...pointers.current.values()]
      const dist = Math.hypot(a.x - b.x, a.y - b.y)
      zoomAt(g.mid, dist / (g.dist || 1), g.orig)
      return
    }
    const s = (() => { const el = svgRef.current!; return el.getBoundingClientRect().width / (el.clientWidth || 1) || 1 })()
    if (g.kind === 'pan') {
      setView({ ...g.orig, x: g.orig.x + (client.x - g.startClient.x) / s, y: g.orig.y + (client.y - g.startClient.y) / s })
      return
    }
    if (g.kind === 'wire') {
      if (Math.hypot(client.x - g.startClient.x, client.y - g.startClient.y) > 6) g.moved = true
      return
    }
    if (g.kind === 'part' && !readOnly) {
      if (!g.moved && Math.hypot(client.x - g.startClient.x, client.y - g.startClient.y) < 5) return
      const w = toWorld(client)
      const x = snap(g.orig.x + w.x - g.from.x)
      const y = snap(g.orig.y + w.y - g.from.y)
      const cur = parts.get(g.id)
      if (cur && (cur.x !== x || cur.y !== y)) {
        g.moved = true
        setD((dd) => ({ ...dd, parts: dd.parts.map((p) => (p.id === g.id ? { ...p, x, y } : p)) }))
      }
    }
  }

  const onUp = (e: React.PointerEvent<SVGSVGElement>) => {
    pointers.current.delete(e.pointerId)
    const g = drag.current
    if (g?.kind === 'pinch') {
      if (pointers.current.size < 2) drag.current = null
      return
    }
    drag.current = null
    if (!g) return
    if (g.kind === 'press') press(g.id, false)
    else if (g.kind === 'part') {
      if (g.moved) setHist((h) => ({ past: [...h.past.slice(-99), g.before], future: [] }))
      else if (running && parts.get(g.id)?.type === 'switch') toggleSwitch(g.id)
    } else if (g.kind === 'wire') {
      const target = nearestPin(toWorld({ x: e.clientX, y: e.clientY }), g.from)
      if (target) { connect(g.from, target); setWiring(null) }
      else if (g.moved) setWiring(null) // dragged to nowhere: dropped; a plain click waits for the 2nd pin
    }
  }

  // ── editing actions ──
  const addPart = (type: PartType) => {
    if (readOnly) return
    const c = { x: snap((size.w / 2 - view.x) / view.k), y: snap((size.h / 2 - view.y) / view.k) }
    let { x, y } = c
    for (let i = 0; i < 40 && d.parts.some((p) => Math.abs(p.x - x) < 60 && Math.abs(p.y - y) < 60); i++) {
      x += 2 * GRID * (i % 2 ? 0 : 1)
      y += 2 * GRID * (i % 2 ? 1 : 0)
    }
    const id = newId(ID_PREFIX[type], d.parts.map((p) => p.id))
    commit({ ...d, parts: [...d.parts, { id, type, x, y, rot: 0, props: defaults(type) }] })
    setSel({ kind: 'part', id })
  }
  const remove = () => {
    if (!sel || readOnly) return
    if (sel.kind === 'part') {
      commit({ ...d, parts: d.parts.filter((p) => p.id !== sel.id), wires: d.wires.filter((w) => w.a[0] !== sel.id && w.b[0] !== sel.id) })
    } else {
      commit({ ...d, wires: d.wires.filter((w) => w.id !== sel.id) })
    }
    setSel(null)
  }
  const rotate = () => {
    if (sel?.kind !== 'part' || readOnly) return
    commit({ ...d, parts: d.parts.map((p) => (p.id === sel.id ? { ...p, rot: ((p.rot + 90) % 360) as Part['rot'] } : p)) })
  }
  /** Turned round where it stands: the wires stay, its two ends swap. */
  const flip = () => {
    if (sel?.kind !== 'part' || readOnly) return
    const id = sel.id
    const sw = (r: PinRef): PinRef => (r[0] === id ? [id, r[1] === 0 ? 1 : 0] : r)
    commit({
      ...d,
      parts: d.parts.map((p) => (p.id === id ? { ...p, rot: ((p.rot + 180) % 360) as Part['rot'] } : p)),
      wires: d.wires.map((w) => ({ ...w, a: sw(w.a), b: sw(w.b) })),
    })
  }
  const setProps = (id: string, props: Part['props']) => {
    commit({ ...d, parts: d.parts.map((p) => (p.id === id ? { ...p, props: { ...p.props, ...props } } : p)) })
  }
  const clearAll = async () => {
    if (!d.parts.length) return
    if (!(await confirm({ title: t('Tozalash'), text: t("Maydondagi barcha qismlar va simlar o'chiriladi."), danger: true }))) return
    commit(EMPTY)
    setSel(null)
  }
  const toggleRun = () => {
    setBurnt(new Set())
    setPressed(new Set())
    setMoving(null)
    vc.current = new Map() // capacitors start empty
    setRunning((r) => !r)
  }

  // ── saving ──
  const doSave = async (): Promise<Circuit | null> => {
    const name = title.trim() || t('Yangi sxema')
    try {
      const c = await save.mutateAsync({ id: circ?.id, title: name, data: d })
      setCirc(c)
      setTitle(c.title)
      setSavedKey(JSON.stringify([c.title, d]))
      if (!circ) onCreated(c)
      return c
    } catch (err) {
      const data = isAxiosError<Record<string, unknown>>(err) ? err.response?.data : undefined
      const msg = data && (typeof data.detail === 'string' ? data.detail : Array.isArray(data.data) ? String(data.data[0]) : Array.isArray(data.title) ? String(data.title[0]) : '')
      toast(msg || t('Saqlashda xatolik'), 'error')
      return null
    }
  }
  const onSave = async () => {
    if (await doSave()) toast(t('Saqlandi'))
  }
  const onCopy = async () => {
    if (!circ) return
    try {
      const c = await copy.mutateAsync(circ.id)
      toast(t("Nusxa olindi — endi u sizniki"))
      navigate(`/lab/sxema/${c.id}`)
    } catch (err) {
      const detail = isAxiosError<{ detail?: string }>(err) ? err.response?.data?.detail : undefined
      toast(detail ?? t('Nusxa olib bo‘lmadi'), 'error')
    }
  }
  const onPicture = async () => {
    if (!stillRef.current || !d.parts.length) return
    try {
      download(await svgToPng(stillRef.current), `${(title.trim() || 'sxema').replace(/[\\/:*?"<>|]+/g, ' ')}.png`)
    } catch {
      toast(t("Rasmni tayyorlab bo'lmadi"), 'error')
    }
  }
  const goBack = async () => {
    if (dirty && d.parts.length && !readOnly) {
      if (!(await confirm({ title: t('Saqlanmagan o‘zgarishlar'), text: t("Sxemadagi o'zgarishlar saqlanmagan. Baribir chiqasizmi?"), danger: true }))) return
    }
    navigate('/lab/sxema')
  }

  useEffect(() => {
    if (!dirty || readOnly || !d.parts.length) return
    const onLeave = (e: BeforeUnloadEvent) => { e.preventDefault() }
    window.addEventListener('beforeunload', onLeave)
    return () => window.removeEventListener('beforeunload', onLeave)
  }, [dirty, readOnly, d.parts.length])

  // ── full screen ──
  useEffect(() => {
    const onChange = () => setFull(document.fullscreenElement === wrapRef.current)
    document.addEventListener('fullscreenchange', onChange)
    return () => document.removeEventListener('fullscreenchange', onChange)
  }, [])
  const toggleFull = () => {
    if (document.fullscreenElement) void document.exitFullscreen()
    else void wrapRef.current?.requestFullscreen?.().catch(() => {})
  }

  // ── keys ──
  const keyRef = useRef<(e: KeyboardEvent) => void>(() => {})
  keyRef.current = (e: KeyboardEvent) => {
    const tag = (e.target as HTMLElement)?.tagName
    if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || document.querySelector('.modal')) return
    const mod = e.ctrlKey || e.metaKey
    if (mod && e.key.toLowerCase() === 's') { e.preventDefault(); if (!readOnly) void onSave(); return }
    if (readOnly) return
    if (mod && e.key.toLowerCase() === 'z' && !e.shiftKey) { e.preventDefault(); undo() }
    else if (mod && (e.key.toLowerCase() === 'y' || (e.key.toLowerCase() === 'z' && e.shiftKey))) { e.preventDefault(); redo() }
    else if (e.key === 'Delete' || e.key === 'Backspace') { if (sel) { e.preventDefault(); remove() } }
    else if (e.key.toLowerCase() === 'r' && !mod) rotate()
    else if (e.key === 'Escape') { setWiring(null); setSel(null) }
  }
  useEffect(() => {
    const h = (e: KeyboardEvent) => keyRef.current(e)
    window.addEventListener('keydown', h)
    return () => window.removeEventListener('keydown', h)
  }, [])

  // ── what the run says ──
  const notes: { tone: 'warn' | 'info' | 'ok'; text: string }[] = []
  if (running && sol) {
    const batteries = d.parts.filter((p) => p.type === 'battery')
    if (!batteries.length) notes.push({ tone: 'info', text: t("Zanjirda batareya yo'q — tok manbaini qo'shing.") })
    if (sol.shorts.length) notes.push({ tone: 'warn', text: t("Qisqa tutashuv! Batareya qutblari deyarli qarshiliksiz ulangan — tok juda katta.") })
    for (const id of burnt) {
      const p = parts.get(id)
      if (p) notes.push({ tone: 'warn', text: `${t(PART_INFO[p.type].name)}: ${t("kuydi — tok juda katta bo'ldi. Rezistor qo'shing, keyin to'xtatib qayta ishga tushiring.")}` })
    }
    const reversed = (type: PartType) => d.parts.some((p) => p.type === type && sol.parts.get(p.id)?.reverse)
    if (reversed('led')) notes.push({ tone: 'info', text: t("LED teskari ulangan — u tok o'tkazmaydi. Uchburchak uchi batareyaning «−» tomoniga qarasin.") })
    if (reversed('buzzer')) notes.push({ tone: 'info', text: t("Zummer teskari ulangan — u jiringlamaydi. Uning «+» uchi batareyaning «+» tomoniga ulansin («Teskari ulash»).") })
    if (reversed('capacitor')) notes.push({ tone: 'warn', text: t("Kondensator teskari ulangan! Uning «+» uchi batareyaning «+» tomoniga ulansin («Teskari ulash»).") })
    // no current anywhere (a voltmeter's own trickle aside), and not for a reason already told
    const flowing = d.parts.some((p) => p.type !== 'voltmeter' && Math.abs(sol.parts.get(p.id)?.i ?? 0) > 1e-6)
    const told = reversed('led') || reversed('buzzer') || reversed('capacitor')
    if (batteries.length && !sol.shorts.length && !flowing && !told) {
      const charged = d.parts.some((p) => p.type === 'capacitor' && Math.abs(sol.parts.get(p.id)?.u ?? 0) > 0.05)
      const buttonUp = !pressed.size && d.parts.some((p) => p.type === 'button')
      notes.push({ tone: 'info', text: charged
        ? t("Kondensator zaryadlandi — endi u orqali o'zgarmas tok o'tmaydi.")
        : buttonUp ? t("Tugmani bosib turing — u faqat bosilgan paytda zanjirni ulaydi.")
        : t("Zanjir uzilgan — tok yo'q. Kalit yoqilganmi, simlar oxirigacha ulanganmi?") })
    }
  }

  const selPart = sel?.kind === 'part' ? parts.get(sel.id) : undefined
  const selState = selPart && sol ? sol.parts.get(selPart.id) : undefined
  const wireFrom = wiring ? parts.get(wiring[0]) : undefined

  return (
    <div className={`cx ${full ? 'is-full' : ''}`} ref={wrapRef}>
      <div className="cx__bar">
        <button type="button" className="iconbtn" onClick={goBack} title={t('Sxemalar')} aria-label={t('Sxemalar')}>{IC.back}</button>
        <input className="cx__title" value={title} onChange={(e) => setTitle(e.target.value)} maxLength={120} readOnly={readOnly}
          aria-label={t('Sxema nomi')} />
        <div className="cx__tools">
          {!readOnly && (
            <>
              <button type="button" className="iconbtn" onClick={undo} disabled={!hist.past.length} title={`${t('Bekor qilish')} (Ctrl+Z)`} aria-label={t('Bekor qilish')}>{IC.undo}</button>
              <button type="button" className="iconbtn cx__redo" onClick={redo} disabled={!hist.future.length} title={`${t('Qaytarish')} (Ctrl+Y)`} aria-label={t('Qaytarish')}>{IC.undo}</button>
            </>
          )}
          <button type="button" className={`btn ${running ? 'cx__stop' : 'cx__run'}`} onClick={toggleRun}>
            {running ? <>{IC.pause} {t("To'xtatish")}</> : <>{IC.play} {t('Ishga tushirish')}</>}
          </button>
          {!readOnly && (
            <button type="button" className="btn btn--primary" onClick={onSave} disabled={save.isPending || (!dirty && !!circ)}>
              {!dirty && circ ? <>{IC.check} {t('Saqlangan')}</> : t('Saqlash')}
            </button>
          )}
          {readOnly && <button type="button" className="btn btn--primary" onClick={onCopy} disabled={copy.isPending}>{IC.copy} {t('Nusxa olish')}</button>}
        </div>
        <div className="cx__more">
          {!readOnly && canFeed && (
            <button type="button" className="iconbtn" onClick={() => setSharing(true)} disabled={!d.parts.length}
              title={t('Lentaga joylash')} aria-label={t('Lentaga joylash')}>{IC.megaphone}</button>
          )}
          <button type="button" className="iconbtn" onClick={onPicture} disabled={!d.parts.length} title={t('Rasm sifatida yuklab olish')}
            aria-label={t('Rasm sifatida yuklab olish')}>{IC.image}</button>
          <button type="button" className="iconbtn cx__fullbtn" onClick={toggleFull} title={full ? t("To'liq ekrandan chiqish") : t("To'liq ekran")}
            aria-label={t("To'liq ekran")}>{IC.monitor}</button>
        </div>
      </div>

      {readOnly && circ && (
        <p className="cx__note cx__note--info">
          {t('Bu sxema muallifi')}: <b>{circ.owner.name}</b>. {t("Uni ishga tushirib ko'rishingiz mumkin; o'zgartirish uchun nusxa oling.")}
        </p>
      )}

      <div className="cx__body" ref={bodyRef}>
        {!readOnly && (
          <aside className="cx__pal" aria-label={t('Detallar')}>
            <h3>{t('Detallar')}</h3>
            <div className="cx__pallist">
              {PART_TYPES.map((type) => (
                <button key={type} type="button" className="cx__palb" onClick={() => addPart(type)} title={t(PART_INFO[type].hint)}>
                  <svg viewBox="-48 -30 96 60" width={56} height={34} aria-hidden="true">
                    <PartShape p={{ id: 'x', type, x: 0, y: 0, rot: 0, props: defaults(type) }} pal={pal} running={false} bare />
                  </svg>
                  <span>{t(PART_INFO[type].name)}</span>
                </button>
              ))}
            </div>
          </aside>
        )}

        <div className="cx__stage">
          <svg
            ref={svgRef}
            className={`cx__svg ${wiring ? 'is-wiring' : ''} ${running ? 'is-running' : ''} ${readOnly ? 'is-readonly' : ''}`}
            style={{ background: pal.bg }}
            onPointerDown={onDown}
            onPointerMove={onMove}
            onPointerUp={onUp}
            onPointerCancel={onUp}
            role="application"
            aria-label={t("Sxema maydoni")}
            fontFamily="Inter, Segoe UI, Arial, sans-serif"
          >
            <defs>
              <pattern id="cx-grid" width={GRID * view.k} height={GRID * view.k} patternUnits="userSpaceOnUse"
                x={view.x % (GRID * view.k)} y={view.y % (GRID * view.k)}>
                <circle cx={1} cy={1} r={1.1} fill={pal.grid} />
              </pattern>
            </defs>
            <rect width="100%" height="100%" fill="url(#cx-grid)" />
            <g transform={`translate(${view.x} ${view.y}) scale(${view.k})`}>
              {d.wires.map((w) => {
                const pts = wirePoints(parts, w)
                if (!pts) return null
                return (
                  <g key={w.id}>
                    <WireShape pts={pts} pal={pal} amps={sol?.wires.get(w.id)} running={running} selected={sel?.kind === 'wire' && sel.id === w.id} />
                    <polyline points={polyline(pts)} fill="none" stroke="transparent" strokeWidth={14 / view.k} data-wire={w.id} className="cx-wirehit" />
                  </g>
                )
              })}
              <Junctions d={d} pal={pal} />
              {simD.parts.map((p) => (
                <g key={p.id}>
                  <PartShape p={p} pal={pal} st={sol?.parts.get(p.id)} running={running} burnt={burnt.has(p.id)}
                    selected={sel?.kind === 'part' && sel.id === p.id} />
                  <rect x={p.x - (p.rot % 180 ? 22 : 32)} y={p.y - (p.rot % 180 ? 32 : 22)} width={p.rot % 180 ? 44 : 64} height={p.rot % 180 ? 64 : 44}
                    fill="transparent" data-part={p.id} className={`cx-parthit ${(p.type === 'switch' || p.type === 'button') && running ? 'is-switch' : ''}`} />
                </g>
              ))}
              {!readOnly && d.parts.map((p) => ([0, 1] as const).map((pin) => {
                const q = pinPos(p, pin)
                const on = wiring && wiring[0] === p.id && wiring[1] === pin
                return (
                  <g key={`${p.id}:${pin}`}>
                    <circle cx={q.x} cy={q.y} r={4.5} fill={on ? pal.sel : pal.pin} stroke={on ? pal.sel : pal.ink2} strokeWidth={1.6} />
                    <circle cx={q.x} cy={q.y} r={12} fill="transparent" data-pin={`${p.id}:${pin}`} className="cx-pinhit" />
                  </g>
                )
              }))}
              {wiring && wireFrom && cursor && (() => {
                const a = pinPos(wireFrom, wiring[1])
                return <line x1={a.x} y1={a.y} x2={cursor.x} y2={cursor.y} stroke={pal.sel} strokeWidth={2} strokeDasharray="6 5" pointerEvents="none" />
              })()}
            </g>
          </svg>

          {!d.parts.length && !readOnly && (
            <p className="cx__empty">{t("«Detallar»dan qism tanlang — u maydon o'rtasiga qo'yiladi. Keyin qismning uchini bosib, boshqasiga sim torting.")}</p>
          )}

          {notes.length > 0 && (
            <div className="cx__notes" role="status">
              {notes.map((n, i) => <p key={i} className={`cx__note cx__note--${n.tone}`}>{n.text}</p>)}
            </div>
          )}

          <div className="cx__zoom">
            {hasBuzzer && (
              <button type="button" className={`iconbtn cx__sound ${muted ? 'is-muted' : ''}`} onClick={() => setMuted((m) => !m)} aria-pressed={!muted}
                title={muted ? t('Ovozni yoqish') : t("Ovozni o'chirish")} aria-label={muted ? t('Ovozni yoqish') : t("Ovozni o'chirish")}>{IC.volume}</button>
            )}
            <button type="button" className="iconbtn" onClick={() => zoomCenter(1.25)} aria-label={t('Kattalashtirish')}>+</button>
            <button type="button" className="iconbtn" onClick={() => zoomCenter(0.8)} aria-label={t('Kichraytirish')}>−</button>
            <button type="button" className="iconbtn cx__fit" onClick={() => fit()} title={t("Butun sxemani ko'rsatish")} aria-label={t("Butun sxemani ko'rsatish")}>⤢</button>
          </div>
          {wiring && <p className="cx__hint">{t('Simni ulash uchun boshqa qismning uchini bosing')}</p>}
        </div>

        <aside className="cx__side" aria-label={t('Xususiyatlar')}>
          {selPart ? (
            <PartPanel p={selPart} st={selState} burnt={burnt.has(selPart.id)} running={running} readOnly={readOnly}
              onProps={(pr) => setProps(selPart.id, pr)} onRotate={rotate} onFlip={flip} onRemove={remove} onToggle={() => toggleSwitch(selPart.id)}
              held={pressed.has(selPart.id)} onPress={(down) => press(selPart.id, down)}
              onRenew={() => setBurnt((b) => { const n = new Set(b); n.delete(selPart.id); return n })} />
          ) : sel?.kind === 'wire' ? (
            <div className="cx__panel">
              <h3>{t('Sim')}</h3>
              <p className="cx__muted">{t("Ikki qism uchini ulaydi. Sim qarshiligi deyarli nolga teng.")}</p>
              {running && sol && <dl className="cx__read"><dt>{t('Tok kuchi')}</dt><dd>{fmt(Math.abs(sol.wires.get(sel.id) ?? 0), 'A')}</dd></dl>}
              <button type="button" className="btn btn--ghost" onClick={remove}>{IC.trash} {t("Simni o'chirish")}</button>
            </div>
          ) : (
            <div className="cx__panel">
              <h3>{t("Qanday ishlaydi")}</h3>
              <ol className="cx__steps">
                <li>{t("«Detallar»dan qismni bosing — u maydonga qo'yiladi. Sichqoncha yoki barmoq bilan suring.")}</li>
                <li>{t("Qismning uchidagi doirachani bosing va boshqa qismning uchiga torting — sim ulanadi.")}</li>
                <li>{t("«Ishga tushirish»ni bosing: lampochka yonadi, asboblar qiymatni ko'rsatadi, simlarda tok yo'nalishi ko'rinadi.")}</li>
                <li>{t("Qismni tanlab, qiymatini o'zgartiring yoki burang (R tugmasi). O'chirish — Delete.")}</li>
                <li>{t("Kalit bosilganda yoqiladi; tugma esa faqat bosib turganingizda ulaydi. «+» va «−» uchli qismni «Teskari ulash» aylantiradi.")}</li>
              </ol>
              <div className="cx__summary">
                <span>{t('Qismlar')}: <b>{d.parts.length}</b></span>
                <span>{t('Simlar')}: <b>{d.wires.length}</b></span>
              </div>
              {!readOnly && d.parts.length > 0 && <button type="button" className="btn btn--ghost" onClick={clearAll}>{IC.trash} {t('Tozalash')}</button>}
            </div>
          )}
        </aside>
      </div>

      {/* the still picture for «Rasm» and the lenta — light, with a white ground */}
      <div className="cx__still" aria-hidden="true">
        <StaticCircuit d={d} pal={LIGHT} bg svgRef={stillRef} />
      </div>

      {sharing && (
        <ShareModal title={title} d={d} onClose={() => setSharing(false)}
          onShare={async (body) => {
            const c = dirty || !circ ? await doSave() : circ
            if (!c || !stillRef.current) return false
            try {
              await postToFeed(c, body, await svgToPng(stillRef.current))
              setCirc({ ...c, shared: true })
              toast(t('Lentaga joylandi'))
              return true
            } catch (err) {
              const detail = isAxiosError<{ detail?: string; body?: string[] }>(err) ? (err.response?.data?.detail ?? err.response?.data?.body?.[0]) : undefined
              toast(detail ?? t("Lentaga joylab bo'lmadi"), 'error')
              return false
            }
          }} />
      )}
    </div>
  )
}

function PartPanel({ p, st, burnt, running, readOnly, onProps, onRotate, onFlip, onRemove, onToggle, onRenew, held, onPress }: {
  p: Part
  st?: PartState
  burnt: boolean
  running: boolean
  readOnly: boolean
  onProps: (pr: Part['props']) => void
  onRotate: () => void
  onFlip: () => void
  onRemove: () => void
  onToggle: () => void
  onRenew: () => void
  held: boolean
  onPress: (down: boolean) => void
}) {
  const { t } = useTranslation()
  const info = PART_INFO[p.type]
  const [custom, setCustom] = useState('')
  return (
    <div className="cx__panel">
      <h3>{t(info.name)}</h3>
      <p className="cx__muted">{t(info.hint)}</p>

      {p.type === 'battery' && (
        <label className="field">
          <span className="field__label">{t('Kuchlanish')}</span>
          <select className="input" value={p.props.v} disabled={readOnly} onChange={(e) => onProps({ v: Number(e.target.value) })}>
            {[...new Set([...BATTERY_VOLTS, p.props.v ?? 4.5])].sort((a, b) => a - b).map((v) => <option key={v} value={v}>{fmt(v, 'V')}</option>)}
          </select>
        </label>
      )}
      {p.type === 'resistor' && (
        <div className="field">
          <span className="field__label">{t('Qarshilik')}</span>
          <select className="input" value={p.props.r} disabled={readOnly} onChange={(e) => onProps({ r: Number(e.target.value) })}>
            {[...new Set([...RESISTOR_OHMS, p.props.r ?? 220])].sort((a, b) => a - b).map((r) => <option key={r} value={r}>{fmt(r, 'Ω')}</option>)}
          </select>
          {!readOnly && (
            <form className="cx__custom" onSubmit={(e) => {
              e.preventDefault()
              const r = Number(custom.replace(',', '.'))
              if (Number.isFinite(r) && r >= 1 && r <= 1e6) { onProps({ r: Math.round(r * 10) / 10 }); setCustom('') }
            }}>
              <input className="input" inputMode="decimal" value={custom} onChange={(e) => setCustom(e.target.value)} placeholder={t('Boshqa qiymat, Ω')} />
              <button type="submit" className="btn" disabled={!custom.trim()}>{t('Qo‘yish')}</button>
            </form>
          )}
        </div>
      )}
      {p.type === 'led' && (
        <div className="field">
          <span className="field__label">{t('Rangi')}</span>
          <div className="cx__colors">
            {(Object.keys(LED_COLORS) as LedColor[]).map((c) => (
              <button key={c} type="button" className={`cx__color ${p.props.color === c ? 'is-on' : ''}`} disabled={readOnly}
                style={{ ['--c' as string]: LED_COLORS[c].body }} onClick={() => onProps({ color: c })} aria-pressed={p.props.color === c}>
                {t(LED_COLORS[c].name)}
              </button>
            ))}
          </div>
        </div>
      )}
      {p.type === 'capacitor' && (
        <label className="field">
          <span className="field__label">{t("Sig'imi")}</span>
          <select className="input" value={p.props.c} disabled={readOnly} onChange={(e) => onProps({ c: Number(e.target.value) })}>
            {[...new Set([...CAP_UF, p.props.c ?? 1000])].sort((a, b) => a - b).map((c) => <option key={c} value={c}>{fmtUF(c)}</option>)}
          </select>
        </label>
      )}
      {p.type === 'button' && running && (
        <button type="button" className={`btn cx__hold ${held ? 'btn--primary' : ''}`}
          onPointerDown={(e) => { e.currentTarget.setPointerCapture(e.pointerId); onPress(true) }}
          onPointerUp={() => onPress(false)} onPointerCancel={() => onPress(false)}
          onKeyDown={(e) => { if ((e.key === ' ' || e.key === 'Enter') && !e.repeat) { e.preventDefault(); onPress(true) } }}
          onKeyUp={(e) => { if (e.key === ' ' || e.key === 'Enter') onPress(false) }}
          onBlur={() => onPress(false)}>
          {held ? t('Bosilgan') : t('Bosib turing')}
        </button>
      )}
      {p.type === 'switch' && (
        <button type="button" className={`btn ${p.props.on ? 'btn--primary' : ''}`} onClick={onToggle}>
          {p.props.on ? t('Yoqilgan — o‘chirish') : t("O'chirilgan — yoqish")}
        </button>
      )}

      {running && st && !burnt && (
        <dl className="cx__read">
          {p.type === 'battery' ? (
            <><dt>{t('Beradigan tok')}</dt><dd>{fmt(st.i, 'A')}</dd><dt>{t('Qutblardagi kuchlanish')}</dt><dd>{fmt(st.u, 'V')}</dd></>
          ) : (
            <><dt>{t('Tok kuchi')}</dt><dd>{fmt(st.i, 'A')}</dd><dt>{t('Kuchlanish')}</dt><dd>{fmt(st.u, 'V')}</dd></>
          )}
          {(['lamp', 'resistor', 'led', 'battery', 'motor', 'buzzer'] as PartType[]).includes(p.type) && (
            <><dt>{t('Quvvat')}</dt><dd>{fmt(st.p, 'W')}</dd></>
          )}
          {(p.type === 'lamp' || p.type === 'led') && <><dt>{t('Yorug‘ligi')}</dt><dd>{Math.round(st.glow * 100)}%</dd></>}
          {p.type === 'motor' && <><dt>{t('Aylanish tezligi')}</dt><dd>{Math.round(st.glow * 100)}%</dd></>}
          {p.type === 'buzzer' && <><dt>{t('Ovozi')}</dt><dd>{Math.round(st.glow * 100)}%</dd></>}
          {p.type === 'capacitor' && (
            <><dt>{t('Zaryadi')}</dt><dd>{fmt((p.props.c ?? 1000) * 1e-6 * st.u, 'C')}</dd><dt>{t("To'lganligi")}</dt><dd>{Math.round(st.glow * 100)}%</dd></>
          )}
        </dl>
      )}
      {burnt && (
        <div className="cx__burnt">
          <p>{t("Bu qism kuydi. Tokni kamaytiring (rezistor qo'shing), so'ng yangisiga almashtiring.")}</p>
          <button type="button" className="btn" onClick={onRenew}>{t('Yangisiga almashtirish')}</button>
        </div>
      )}

      {!readOnly && (
        <div className="cx__acts">
          <button type="button" className="btn" onClick={onRotate}>{IC.rotate} {t('Burish')}</button>
          {POLAR.includes(p.type) && <button type="button" className="btn" onClick={onFlip} title={t("Qismni o'z joyida aylantiradi: «+» va «−» uchlari almashadi, simlar joyida qoladi.")}>⇄ {t('Teskari ulash')}</button>}
          <button type="button" className="btn btn--ghost" onClick={onRemove}>{IC.trash} {t("O'chirish")}</button>
        </div>
      )}
    </div>
  )
}

function ShareModal({ title, d, onClose, onShare }: {
  title: string
  d: Drawing
  onClose: () => void
  onShare: (body: string) => Promise<boolean>
}) {
  const { t } = useTranslation()
  const [body, setBody] = useState(`«${title.trim() || t('Yangi sxema')}» — ${t("sxemani yig'dim. Ochib, «Ishga tushirish» bilan sinab ko'ring!")}`)
  const [busy, setBusy] = useState(false)
  return (
    <Modal title={t('Lentaga joylash')} onClose={onClose}
      footer={
        <>
          <button type="button" className="btn" onClick={onClose}>{t('Bekor qilish')}</button>
          <button type="button" className="btn btn--primary" disabled={busy || !body.trim()}
            onClick={async () => { setBusy(true); const ok = await onShare(body.trim()); setBusy(false); if (ok) onClose() }}>
            {t('Joylash')}
          </button>
        </>
      }>
      <p className="prose prose--note">{t("Sxema rasmi va uni ochadigan havola Ustozlar lentasiga chiqadi. Hamkasblar uni ishga tushirib ko'ra oladi va nusxa olib, o'zgartira oladi.")}</p>
      <div className="cx__sharepic"><StaticCircuit d={d} pal={LIGHT} bg /></div>
      <label className="field">
        <span className="field__label">{t('Post matni')}</span>
        <textarea className="input" rows={3} maxLength={1000} value={body} onChange={(e) => setBody(e.target.value)} />
      </label>
    </Modal>
  )
}
