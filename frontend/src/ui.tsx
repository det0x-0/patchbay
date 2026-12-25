import { Check, ExternalLink, LoaderCircle, TriangleAlert } from 'lucide-react'
import type { ReactNode } from 'react'
import type { Call } from './api'

export const Spinner = () => <LoaderCircle size={16} className="animate-spin" aria-hidden />

export function Problem({ children }: { children: ReactNode }) {
  return (
    <p role="alert" className="flex items-start gap-2 rounded-md border border-bad/40 bg-bad/5 px-3 py-2.5 text-bad">
      <TriangleAlert size={17} className="mt-0.5 shrink-0" aria-hidden />
      <span className="min-w-0 break-words">{children}</span>
    </p>
  )
}

export function Title({ children, sub }: { children: ReactNode; sub: ReactNode }) {
  return (
    <div>
      <h1 className="text-[26px]">{children}</h1>
      <p className="mt-1 max-w-[68ch] text-soft">{sub}</p>
    </div>
  )
}

export function Out({ href, children }: { href: string; children: ReactNode }) {
  return (
    <a href={href} target="_blank" rel="noreferrer" className="link inline-flex items-center gap-1">
      {children}
      <ExternalLink size={13} aria-hidden />
    </a>
  )
}

/** Proof of one API call: who was asked, how fast it was, the exact address and what came back. */
export function Receipt({ call }: { call: Call }) {
  const running = call.state === 'running'
  return (
    <details className="group border-b border-line last:border-0">
      <summary className="flex flex-wrap items-center gap-x-3 gap-y-0.5 px-4 py-2.5 hover:bg-sunk">
        <span className={running ? 'text-accent' : call.ok ? 'text-good' : 'text-bad'}>
          {running ? <Spinner /> : call.ok ? <Check size={16} aria-label="Worked" /> : <TriangleAlert size={16} aria-label="Failed" />}
        </span>
        <strong className="font-semibold">{call.source}</strong>
        <span className="min-w-0 flex-1 text-soft">{call.ok === false ? call.error : call.why}</span>
        {call.ms !== undefined && <span className="text-[13px] tabular-nums text-soft">{call.ms.toLocaleString('en')} ms</span>}
      </summary>
      <div className="space-y-2 px-4 pt-1 pb-4 text-[13px]">
        <p className="break-all">
          <span className="text-soft">Asked for </span>
          <code className="font-mono text-[11px]">{JSON.stringify(call.inputs)}</code>
        </p>
        {call.url && (
          <p>
            <Out href={call.url}>Open the original API answer</Out>
          </p>
        )}
        {call.data != null && (
          <pre className="max-h-72 overflow-auto rounded-md bg-sunk p-3 font-mono text-[11px] leading-relaxed">{JSON.stringify(call.data, null, 2)}</pre>
        )}
      </div>
    </details>
  )
}
