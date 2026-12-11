import { useEffect, useRef } from 'react'

/* The buzzer's sound: one quiet square-wave tone made by the browser (no
   file to load). `level` 0..1 is how loud the loudest buzzer sounds; 0 is
   silence. The audio starts only after the teacher has clicked something
   (running the circuit, pressing a button), as browsers require. */

type Voice = { ctx: AudioContext; osc: OscillatorNode; gain: GainNode }

export function useBuzzer(level: number) {
  const voice = useRef<Voice | null>(null)

  useEffect(() => {
    if (level <= 0 && !voice.current) return
    if (!voice.current) {
      const AC = window.AudioContext ?? (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext
      if (!AC) return
      try {
        const ctx = new AC()
        const osc = ctx.createOscillator()
        osc.type = 'square'
        osc.frequency.value = 1150
        const gain = ctx.createGain()
        gain.gain.value = 0
        osc.connect(gain).connect(ctx.destination)
        osc.start()
        voice.current = { ctx, osc, gain }
      } catch {
        return
      }
    }
    const { ctx, gain } = voice.current
    if (level > 0 && ctx.state === 'suspended') void ctx.resume().catch(() => {})
    gain.gain.setTargetAtTime(level > 0 ? 0.015 + 0.035 * level : 0, ctx.currentTime, 0.012)
  }, [level])

  useEffect(() => () => {
    const v = voice.current
    voice.current = null
    if (!v) return
    try { v.osc.stop() } catch { /* already stopped */ }
    void v.ctx.close().catch(() => {})
  }, [])
}
