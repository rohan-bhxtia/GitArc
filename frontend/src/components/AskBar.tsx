// The question form. Pick where the repo is (a GitHub link, or a local folder),
// then the file and lines. A GitHub link fills Owner and Repo on its own.
import { useEffect, useRef, useState } from 'react'
import { CornerDownLeft, Square, History, Sparkles, Eraser, Link2, FolderGit2, Check } from 'lucide-react'
import {
  EMPTY, EXAMPLE_GITHUB, EXAMPLE_LOCAL, label, loadRecent, parseGithubLink, repoLabel, validate,
  type AskErrors, type AskValues, type Source,
} from '../lib/ask'

interface Props {
  values: AskValues
  onChange: (v: AskValues) => void
  onSubmit: () => void
  onCancel: () => void
  running: boolean
  compact: boolean
}

type Key = 'link' | 'path' | 'file' | 'line' | 'end'
const ORDER: Key[] = ['link', 'path', 'file', 'line', 'end']

export function AskBar({ values, onChange, onSubmit, onCancel, running, compact }: Props) {
  const refs = useRef<Partial<Record<Key, HTMLInputElement | null>>>({})
  const [showErrors, setShowErrors] = useState(false)
  const errors: AskErrors = showErrors ? validate(values) : {}
  const github = values.source === 'github'
  // Only shown on the idle screen; cheap enough to read on each render.
  const recent = compact ? [] : loadRecent()

  // "/" focuses the first field from anywhere.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === '/' && document.activeElement?.tagName !== 'INPUT') {
        e.preventDefault(); refs.current[values.source === 'github' ? 'link' : 'path']?.focus()
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [values.source])

  // Typing a link fills owner and repo, and file + lines too if the link has them.
  const setLink = (link: string) => {
    const p = parseGithubLink(link)
    onChange({
      ...values, link,
      owner: p?.owner ?? '', repo: p?.repo ?? '',
      file: p?.file ?? values.file, line: p?.line ?? values.line, end: p?.line ? p.end ?? '' : values.end,
    })
  }
  const set = (k: Key) => (e: React.ChangeEvent<HTMLInputElement>) =>
    k === 'link' ? setLink(e.target.value) : onChange({ ...values, [k]: e.target.value })
  const setSource = (source: Source) => { onChange({ ...values, source }); setShowErrors(false) }

  const submit = (e: React.FormEvent) => {
    e.preventDefault()
    if (running) { onCancel(); return }
    const errs = validate(values)
    const first = ORDER.find(k => errs[k])
    if (first) { setShowErrors(true); refs.current[first]?.focus(); return }
    setShowErrors(false)
    onSubmit()
  }

  const input = (k: Key, placeholder: string) => (
    <input
      ref={el => { refs.current[k] = el }}
      id={`ask-${k}`} value={values[k]} onChange={set(k)} disabled={running}
      placeholder={placeholder} spellCheck={false} autoComplete="off"
      inputMode={k === 'line' || k === 'end' ? 'numeric' : undefined}
      aria-invalid={!!errors[k]}
      className={`w-full rounded-lg border bg-ink-950/70 px-3 py-2.5 font-mono text-[14px] text-white outline-none transition
        placeholder:text-ink-500 disabled:opacity-60
        ${errors[k] ? 'border-bad/60 focus:ring-2 focus:ring-bad/20' : 'border-white/10 hover:border-white/20 focus:border-arc/60 focus:ring-2 focus:ring-arc/15'}`}
    />
  )

  const button = (
    <button type="submit"
      className={`flex h-[42px] w-full shrink-0 items-center justify-center gap-2 rounded-lg px-5 text-sm font-semibold transition-all sm:w-auto
        ${running
          ? 'border border-white/10 bg-white/5 text-ink-200 hover:border-bad/40 hover:text-bad'
          : 'bg-arc text-ink-950 shadow-[0_0_24px_-4px_rgba(52,245,165,0.7)] hover:shadow-[0_0_36px_-2px_rgba(52,245,165,0.9)] hover:brightness-110 active:scale-[0.97]'}`}>
      {running ? <><Square size={13} fill="currentColor" /> Stop</> : <>Explain <CornerDownLeft size={15} /></>}
    </button>
  )

  // While a run is shown: the same fields in one row, small labels.
  if (compact) {
    return (
      <form onSubmit={submit} className="glow-border rounded-2xl px-4 py-3 shadow-[0_0_60px_-24px_rgba(52,245,165,0.35)]">
        <div className="grid grid-cols-2 items-end gap-2.5 md:grid-cols-[1.6fr_2fr_0.6fr_0.6fr_auto]">
          {github ? (
            <Field compact k="link" label={values.owner ? `GitHub · ${values.owner}/${values.repo}` : 'GitHub link'} error={errors.link} className="col-span-2 md:col-span-1">
              {input('link', 'https://github.com/owner/repo')}
            </Field>
          ) : (
            <Field compact k="path" label="Repo folder" error={errors.path} className="col-span-2 md:col-span-1">{input('path', '~/repos/httpx')}</Field>
          )}
          <Field compact k="file" label="File" error={errors.file} className="col-span-2 md:col-span-1">{input('file', 'src/click/core.py')}</Field>
          <Field compact k="line" label="From line" error={errors.line}>{input('line', '401')}</Field>
          <Field compact k="end" label="To line" optional error={errors.end}>{input('end', '—')}</Field>
          <div className="col-span-2 md:col-span-1">{button}</div>
        </div>
      </form>
    )
  }

  return (
    <div className="w-full">
      <form onSubmit={submit} className="glow-border relative rounded-2xl text-left shadow-[0_0_60px_-20px_rgba(52,245,165,0.35)]">
        <div className="flex items-center gap-1.5 border-b border-white/5 px-5 py-2.5">
          <span className="h-2.5 w-2.5 rounded-full bg-[#ff5f57]/80" />
          <span className="h-2.5 w-2.5 rounded-full bg-[#febc2e]/80" />
          <span className="h-2.5 w-2.5 rounded-full bg-[#28c840]/80" />
          <span className="ml-3 text-[12px] font-medium text-ink-300">Ask about a line of code</span>
          <div className="ml-auto flex items-center gap-1">
            <button type="button" onClick={() => { onChange(github ? EXAMPLE_GITHUB : EXAMPLE_LOCAL); setShowErrors(false) }}
              className="flex items-center gap-1.5 rounded-md px-2 py-1 text-[11px] text-ink-300 transition hover:bg-white/5 hover:text-arc">
              <Sparkles size={12} /> Try an example
            </button>
            <button type="button" onClick={() => { onChange({ ...EMPTY, source: values.source }); setShowErrors(false) }}
              className="flex items-center gap-1.5 rounded-md px-2 py-1 text-[11px] text-ink-400 transition hover:bg-white/5 hover:text-white">
              <Eraser size={12} /> Clear
            </button>
          </div>
        </div>

        <div className="space-y-5 px-5 pb-5 pt-5">
          {/* where the repo is */}
          <div role="tablist" aria-label="Where is the repo?" className="grid grid-cols-2 gap-1 rounded-xl border border-white/[0.07] bg-ink-950/60 p-1">
            {([['github', 'GitHub link', Link2], ['local', 'Local folder', FolderGit2]] as const).map(([id, text, Icon]) => (
              <button key={id} type="button" role="tab" aria-selected={values.source === id} onClick={() => setSource(id)} disabled={running}
                className={`flex items-center justify-center gap-2 rounded-lg py-2 text-[13px] font-medium transition
                  ${values.source === id ? 'bg-white/[0.07] text-white shadow-[inset_0_0_0_1px_rgba(255,255,255,0.08)]' : 'text-ink-400 hover:text-ink-200'}`}>
                <Icon size={14} className={values.source === id ? (id === 'github' ? 'text-pr' : 'text-arc') : ''} /> {text}
              </button>
            ))}
          </div>

          {github ? (
            <div className="space-y-3">
              <Field n={1} k="link" label="GitHub repo link" hint="A public repo. A link to a file or a line works too." example="https://github.com/pallets/click" error={errors.link}>
                {input('link', 'https://github.com/owner/repo')}
              </Field>
              <div className="grid grid-cols-2 gap-3">
                <Filled label="Owner" value={values.owner} />
                <Filled label="Repository" value={values.repo} />
              </div>
            </div>
          ) : (
            <Field n={1} k="path" label="Repo folder" hint="A git repo already cloned on this machine" example="~/repos/httpx" error={errors.path}>
              {input('path', 'e.g. ~/repos/httpx')}
            </Field>
          )}

          <Field n={2} k="file" label="File path" hint="Path from the repo root" example={github ? 'src/click/core.py' : 'httpx/_client.py'} error={errors.file}>
            {input('file', github ? 'e.g. src/click/core.py' : 'e.g. httpx/_client.py')}
          </Field>
          <div className="grid grid-cols-2 gap-4 sm:grid-cols-[1fr_1fr_auto] sm:items-start">
            <Field n={3} k="line" label="From line" hint="The line you're curious about" example={github ? '2400' : '401'} error={errors.line}>
              {input('line', 'e.g. 401')}
            </Field>
            <Field k="end" label="To line" optional hint="For a range, up to 100 lines" error={errors.end}>
              {input('end', 'leave empty for one line')}
            </Field>
            <div className="col-span-2 sm:col-span-1 sm:pt-[26px]">{button}</div>
          </div>
        </div>

        <Preview values={values} />
      </form>

      {recent.length > 0 && (
        <div className="mt-4 flex flex-wrap items-center justify-center gap-2 font-mono text-[11px]">
          <span className="flex items-center gap-1 text-ink-500"><History size={12} /> recent</span>
          {recent.map(r => (
            <button key={label(r)} onClick={() => { onChange(r); setShowErrors(false) }}
              className="rounded-full border border-white/10 bg-white/[0.02] px-2.5 py-1 text-ink-300 transition hover:border-arc/40 hover:text-white">
              {label(r)}
            </button>
          ))}
        </div>
      )}
    </div>
  )
}

// A read-only box that the GitHub link fills in.
function Filled({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <div className="mb-1.5 text-[12.5px] font-medium text-ink-300">{label}</div>
      <div className={`flex h-[42px] items-center gap-2 rounded-lg border px-3 font-mono text-[14px] transition-colors ${
        value ? 'border-arc/30 bg-arc/[0.05] text-white' : 'border-dashed border-white/10 text-ink-500'}`}>
        {value ? <><Check size={14} className="shrink-0 text-arc" /><span className="truncate">{value}</span></>
          : <span className="truncate text-[12.5px]">filled from the link</span>}
      </div>
    </div>
  )
}

function Field({ n, k, label, hint, example, optional, error, compact, className = '', children }: {
  n?: number; k: Key; label: string; hint?: string; example?: string; optional?: boolean
  error?: string; compact?: boolean; className?: string; children: React.ReactNode
}) {
  return (
    <div className={className}>
      <label htmlFor={`ask-${k}`} className={`flex items-center gap-2 font-medium ${compact ? 'mb-1 truncate text-[10.5px] uppercase tracking-wider text-ink-400' : 'mb-1.5 text-[12.5px] text-ink-100'}`}>
        {n !== undefined && !compact && (
          <span className="grid h-[18px] w-[18px] place-items-center rounded-full bg-arc/15 font-mono text-[10px] text-arc">{n}</span>
        )}
        {label}
        {optional && <span className="font-normal normal-case tracking-normal text-ink-500">optional</span>}
      </label>
      {children}
      {error ? <p className="mt-1.5 text-[11.5px] text-bad">{error}</p>
        : !compact && hint && (
          <p className="mt-1.5 text-[11.5px] text-ink-500">{hint}{example && <> · e.g. <span className="font-mono text-ink-300">{example}</span></>}</p>
        )}
    </div>
  )
}

// The same question as a one-line command, so it reads as one thing.
function Preview({ values: v }: { values: AskValues }) {
  const part = (text: string, ph: string, cls: string) =>
    <span className={text ? cls : 'text-ink-600'}>{text || ph}</span>
  const where = v.source === 'github' ? (v.owner ? repoLabel(v) : '') : v.path
  return (
    <div className="flex flex-wrap items-center gap-x-1.5 border-t border-white/5 bg-ink-950/40 px-5 py-3 font-mono text-[12.5px]">
      <span className="text-arc">❯</span>
      <span className="font-semibold text-white">gitarc</span>
      <span className="text-pr">why</span>
      {part(where, v.source === 'github' ? 'owner/repo' : 'repo', 'text-ink-200')}
      <span>{part(v.file, 'file', 'text-issue')}<span className="text-ink-500">:</span>{part(v.line, 'line', 'text-arc')}{v.end && <><span className="text-ink-500">–</span><span className="text-arc">{v.end}</span></>}</span>
      <span className="h-4 w-1.5 animate-blink bg-arc/70" />
    </div>
  )
}
