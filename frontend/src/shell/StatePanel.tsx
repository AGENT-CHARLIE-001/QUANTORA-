import type { ReactNode } from 'react'

const states = {
  loading: { label: 'Loading', path: 'M8 2a6 6 0 1 0 6 6' },
  empty: { label: 'Empty', path: 'M2 5V2h3M11 2h3v3M14 11v3h-3M5 14H2v-3' },
  unavailable: { label: 'Unavailable', path: 'M2 2h12v12H2zM2 8l6-6M2 14L14 2M8 14l6-6' },
  partial: { label: 'Partial', path: 'M2 2h12v12H2zM8 2v12M8 5h6M8 8h6M8 11h6' },
  stale: { label: 'Out of date', path: 'M8 2a6 6 0 1 0 0 12A6 6 0 1 0 8 2M8 5v3l2 2' },
  denied: { label: 'Access denied', path: 'M8 2a6 6 0 1 0 0 12A6 6 0 1 0 8 2M4 4l8 8' },
  error: { label: 'Error', path: 'M8 2l6.5 12h-13zM8 6v4M8 11.5v1' },
}

export type StateKind = keyof typeof states

/** Icon and word for a state. Use it wherever a value would otherwise go. */
export function StateMark({ kind }: { kind: StateKind }) {
  const { label, path } = states[kind]
  return (
    <span className="inline-flex items-center gap-1.5 text-sm font-semibold text-muted">
      <svg
        aria-hidden="true"
        viewBox="0 0 16 16"
        className={`size-4 shrink-0 fill-none stroke-current stroke-[1.5] ${kind === 'loading' ? 'motion-safe:animate-spin' : ''}`}
      >
        <path d={path} />
      </svg>
      {label}
    </span>
  )
}

/**
 * Explains why content is missing or limited. Keep one instance mounted and change
 * `kind` so that assistive technology announces the transition.
 */
export function StatePanel({
  kind,
  title,
  children,
}: {
  kind: StateKind
  title: string
  children?: ReactNode
}) {
  return (
    <div
      role={kind === 'error' ? 'alert' : 'status'}
      className={`flex border border-muted bg-white ${kind === 'empty' ? 'border-dashed' : ''}`}
    >
      {kind === 'unavailable' && <div className="hatched w-3 shrink-0 border-r border-muted" />}
      <div className="min-w-0 p-4 sm:p-5">
        <StateMark kind={kind} />
        <p className="mt-2 text-lg font-semibold">{title}</p>
        {children && <div className="mt-1 max-w-[65ch] text-muted">{children}</div>}
      </div>
    </div>
  )
}
