// gitarc UI: ask -> watch the agent work live -> read the cited story.
import { useCallback, useRef, useState } from 'react'
import { AnimatePresence, motion } from 'motion/react'
import { TerminalSquare, RotateCcw } from 'lucide-react'
import { Background, TopBar } from './components/Chrome'
import { AskBar } from './components/AskBar'
import { EXAMPLE_GITHUB, saveRecent, toRequest, type AskValues } from './lib/ask'
import { RunPanel } from './components/RunPanel'
import { Answer } from './components/Answer'
import { EvidenceDrawer } from './components/EvidenceDrawer'
import { streamWhy, type ProgressEvent, type WhyRequest, type WhyResult } from './lib/api'

type Status = 'idle' | 'running' | 'done' | 'error'

export default function App() {
  const [values, setValues] = useState<AskValues>(EXAMPLE_GITHUB)
  const [status, setStatus] = useState<Status>('idle')
  const [events, setEvents] = useState<ProgressEvent[]>([])
  const [result, setResult] = useState<WhyResult | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [request, setRequest] = useState<WhyRequest | null>(null)
  const [times, setTimes] = useState<{ start: number; end: number | null }>({ start: 0, end: null })
  const [drawer, setDrawer] = useState<string | null>(null)
  const abort = useRef<AbortController | null>(null)

  const run = useCallback(async () => {
    const req = toRequest(values)
    saveRecent(values)
    abort.current?.abort()
    const ctrl = new AbortController()
    abort.current = ctrl
    setRequest(req); setEvents([]); setResult(null); setError(null); setDrawer(null)
    setStatus('running')
    const start = performance.now()
    setTimes({ start, end: null })
    await streamWhy(req, {
      onProgress: e => setEvents(prev => [...prev, e]),
      onStory: r => { setResult(r); setStatus('done'); setTimes(t => ({ ...t, end: performance.now() })) },
      onError: d => {
        // An API without GitHub support ignores `owner` and treats the repo name as a folder.
        if (req.owner && /not a directory|outside the allowed root/.test(d))
          d = `The API doesn't support GitHub links yet, so it looked for a local folder named "${req.repo}". Apply the backend patch (BACKEND_GUIDE.md), restart uvicorn, and try again.`
        setError(d); setStatus('error'); setTimes(t => ({ ...t, end: performance.now() })) },
    }, ctrl.signal)
  }, [values])

  const cancel = () => {
    abort.current?.abort()
    setStatus('error'); setError('Stopped.'); setTimes(t => ({ ...t, end: performance.now() }))
  }
  const reset = () => { cancel(); setStatus('idle'); setEvents([]); setResult(null); setError(null) }
  const closeDrawer = useCallback(() => setDrawer(null), [])

  const idle = status === 'idle'
  const showRun = !idle && (events.length > 0 || status === 'running')

  return (
    <div className="relative min-h-screen">
      <Background />
      <TopBar onHome={reset} />

      <main className="mx-auto max-w-6xl px-5 pb-24">
        <motion.div layout transition={{ duration: 0.6, ease: [0.22, 1, 0.36, 1] }}
          className={idle ? 'flex min-h-[calc(100vh-56px)] flex-col items-center justify-center py-16' : 'pt-8'}>
          <AnimatePresence>
            {idle && (
              <motion.div key="hero" initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -12, transition: { duration: 0.2 } }}
                className="mb-10 text-center">
                <div className="mx-auto mb-6 inline-flex items-center gap-2 rounded-full border border-white/10 bg-white/[0.03] px-3 py-1 font-mono text-[11px] text-ink-300">
                  <TerminalSquare size={12} className="text-arc" /> git archaeology agent · every claim cited
                </div>
                <h1 className="text-balance text-5xl font-semibold tracking-tight sm:text-7xl">
                  <span className="text-arc-gradient">Why does this line exist?</span>
                </h1>
                <p className="mx-auto mt-5 max-w-xl text-balance text-[17px] leading-relaxed text-ink-300">
                  Point gitarc at a line. It traces the history, reads the commits, pulls the PRs and issues,
                  and writes the story. Nothing it can't cite.
                </p>
              </motion.div>
            )}
          </AnimatePresence>

          <motion.div layout className={idle ? 'w-full max-w-3xl' : 'w-full'}>
            <AskBar values={values} onChange={setValues} onSubmit={run} onCancel={cancel}
              running={status === 'running'} compact={!idle} />
          </motion.div>

          {idle && (
            <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ delay: 0.4 }}
              className="mt-14 grid w-full max-w-3xl grid-cols-1 gap-3 sm:grid-cols-3">
              {[
                ['01', 'Trace', 'git log -L follows the exact lines through every rewrite.'],
                ['02', 'Investigate', 'An agent pulls the commits, PRs and issues that matter.'],
                ['03', 'Verify', 'Claims that cite anything unfetched get rewritten.'],
              ].map(([n, t, d]) => (
                <div key={n} className="rounded-xl border border-white/[0.06] bg-ink-850/40 p-4 backdrop-blur">
                  <div className="font-mono text-[11px] text-arc">{n}</div>
                  <div className="mt-1 text-sm font-medium">{t}</div>
                  <div className="mt-1 text-[13px] leading-relaxed text-ink-400">{d}</div>
                </div>
              ))}
            </motion.div>
          )}
        </motion.div>

        {!idle && (
          <div className="mt-6 space-y-6">
            {showRun && (
              <RunPanel events={events} status={status === 'running' ? 'running' : status === 'done' ? 'done' : 'error'}
                startedAt={times.start} endedAt={times.end} github={!!request?.owner} />
            )}
            {status === 'error' && error && (
              <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }}
                className="flex items-start gap-3 rounded-xl border border-bad/30 bg-bad/[0.06] p-4 font-mono text-sm">
                <span className="text-bad">✗</span>
                <span className="flex-1 text-ink-100">{error}</span>
                <button onClick={run} className="flex items-center gap-1.5 text-xs text-ink-300 hover:text-white"><RotateCcw size={12} /> retry</button>
              </motion.div>
            )}
            {status === 'done' && result && request && (
              <Answer result={result} request={request} durationMs={(times.end ?? 0) - times.start} onOpen={setDrawer} />
            )}
          </div>
        )}
      </main>

      <EvidenceDrawer id={drawer} evidence={result?.evidence} github={result?.github} onClose={closeDrawer} onOpen={setDrawer} />
    </div>
  )
}
