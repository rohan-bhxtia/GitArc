// Page chrome: animated background, top bar, logo.
import { useEffect, useState } from 'react'
import { health, API_URL } from '../lib/api'

export function Background() {
  return (
    <div aria-hidden className="pointer-events-none fixed inset-0 -z-10 overflow-hidden">
      <div className="absolute inset-0 bg-grid" />
      <div className="absolute -top-40 left-1/2 h-[560px] w-[900px] -translate-x-1/2 rounded-full bg-arc/10 blur-[120px] animate-drift" />
      <div className="absolute top-40 -right-40 h-[420px] w-[520px] rounded-full bg-pr/10 blur-[120px] animate-drift [animation-delay:-8s]" />
      <svg className="absolute left-1/2 top-[-120px] w-[1400px] -translate-x-1/2 opacity-40" viewBox="0 0 1400 600" fill="none">
        <defs>
          <linearGradient id="arcline" x1="0" x2="1">
            <stop offset="0" stopColor="#34f5a5" stopOpacity="0" />
            <stop offset=".5" stopColor="#34f5a5" stopOpacity=".55" />
            <stop offset="1" stopColor="#a78bfa" stopOpacity="0" />
          </linearGradient>
        </defs>
        <path d="M0 560 Q700 -80 1400 560" stroke="url(#arcline)" strokeWidth="1.2" />
        <path d="M120 600 Q700 40 1280 600" stroke="url(#arcline)" strokeWidth=".8" opacity=".5" />
      </svg>
      <div className="absolute inset-x-0 bottom-0 h-64 bg-gradient-to-t from-ink-900 to-transparent" />
    </div>
  )
}

export function Logo({ size = 28 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden>
      <defs>
        <linearGradient id="lg" x1="0" y1="1" x2="1" y2="0">
          <stop offset="0" stopColor="#34f5a5" /><stop offset="1" stopColor="#a78bfa" />
        </linearGradient>
      </defs>
      <path d="M6 24a10 10 0 0 1 20 0" fill="none" stroke="url(#lg)" strokeWidth="3" strokeLinecap="round" />
      <circle cx="6" cy="24" r="2.8" fill="#34f5a5" />
      <circle cx="16" cy="14" r="2.3" fill="#7dd3c0" />
      <circle cx="26" cy="24" r="2.8" fill="#a78bfa" />
    </svg>
  )
}

export function TopBar({ onHome }: { onHome: () => void }) {
  const [h, setH] = useState<{ ok: boolean; model?: string } | null>(null)
  useEffect(() => {
    let alive = true
    const ping = () => health().then(r => alive && setH({ ok: true, model: r.model })).catch(() => alive && setH({ ok: false }))
    ping()
    const t = setInterval(ping, 15000)
    return () => { alive = false; clearInterval(t) }
  }, [])

  return (
    <header className="sticky top-0 z-30 border-b border-white/5 bg-ink-900/60 backdrop-blur-xl">
      <div className="mx-auto flex h-14 max-w-6xl items-center justify-between px-5">
        <button onClick={onHome} className="group flex items-center gap-2.5">
          <Logo />
          <span className="font-mono text-[15px] font-semibold tracking-tight">
            git<span className="text-arc">arc</span>
          </span>
          <span className="ml-1 rounded border border-white/10 px-1.5 py-px font-mono text-[10px] text-ink-300">v0.1</span>
        </button>
        <div className="flex items-center gap-3 font-mono text-[11px]">
          {h === null ? (
            <span className="text-ink-400">connecting…</span>
          ) : h.ok ? (
            <span className="flex items-center gap-2 whitespace-nowrap rounded-full border border-arc/20 bg-arc/5 px-3 py-1 text-ink-200">
              <span className="relative flex h-1.5 w-1.5">
                <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-arc opacity-60" />
                <span className="relative inline-flex h-1.5 w-1.5 rounded-full bg-arc" />
              </span>
              api online <span className="hidden text-ink-400 sm:inline">·</span> <span className="hidden text-arc sm:inline">{h.model}</span>
            </span>
          ) : (
            <span title={API_URL} className="flex items-center gap-2 rounded-full border border-bad/30 bg-bad/5 px-3 py-1 text-bad">
              <span className="h-1.5 w-1.5 rounded-full bg-bad" /> api offline
            </span>
          )}
        </div>
      </div>
    </header>
  )
}
