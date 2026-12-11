/* Colours of the circuit drawing. Plain values (no CSS variables), so a
   drawing turned into a picture for the lenta looks the same. */

export type Pal = {
  bg: string; grid: string; ink: string; ink2: string; body: string; wire: string; flow: string
  sel: string; pin: string; warn: string; tag: string; tagInk: string
}

export const LIGHT: Pal = {
  bg: '#ffffff', grid: '#e4e9f0', ink: '#1f2937', ink2: '#64748b', body: '#f8fafc', wire: '#334155', flow: '#f59e0b',
  sel: '#2563eb', pin: '#ffffff', warn: '#dc2626', tag: '#0f172a', tagInk: '#ffffff',
}

export const DARK: Pal = {
  bg: '#0e1522', grid: '#1b2536', ink: '#e2e8f0', ink2: '#94a3b8', body: '#182234', wire: '#cbd5e1', flow: '#fbbf24',
  sel: '#60a5fa', pin: '#0e1522', warn: '#f87171', tag: '#f8fafc', tagInk: '#0f172a',
}

/** Seconds for one dash of the current's flow: faster with more current. */
export function flowSeconds(amps: number): number {
  const mA = Math.abs(amps) * 1000
  // in tenths: a capacitor's current changes every frame, and each new
  // duration restarts the dashes' pace
  return Math.round(Math.max(0.35, 2.4 - Math.log10(1 + mA) * 0.8) * 10) / 10
}
