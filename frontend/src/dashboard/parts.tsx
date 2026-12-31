import { useId, useLayoutEffect, useRef } from 'react'
import type { ReactNode } from 'react'
import type { Failure } from '../api/errors'
import type { Schemas } from '../api/operations'
import { StateMark, StatePanel } from '../shell/StatePanel'
import { inr, timeText } from './format'
import type { Load } from './useRequest'

export const button =
  'min-h-11 border border-muted bg-white px-4 font-semibold hover:bg-page disabled:cursor-not-allowed disabled:border-rule disabled:text-muted disabled:hover:bg-white'
export const linkButton = 'min-h-6 text-left font-semibold text-accent underline underline-offset-4'
export const input =
  'mt-1 block min-h-11 w-full border border-muted bg-white px-3 disabled:bg-page aria-[invalid=true]:border-2 aria-[invalid=true]:border-ink'
const cell = 'px-3 py-2 align-top whitespace-nowrap first:pl-4 last:pr-4'
export const numeric = 'text-right'

/** An amount, or the word Unavailable. A null amount is never shown as zero. */
export function Amount({ value, signed }: { value: string | null; signed?: boolean }) {
  return value === null ? <StateMark kind="unavailable" /> : inr(value, signed)
}

/** Explains a failed request with the reference that finds it in the server log. */
export function FailureNotice({ failure, title, children }: { failure: Failure; title: string; children?: ReactNode }) {
  const status = failure.kind === 'api' ? failure.status : 0
  const requestId = 'requestId' in failure ? failure.requestId : null
  return (
    <StatePanel kind={status === 401 || status === 403 ? 'denied' : 'error'} title={title}>
      <p>{failure.message}</p>
      {status === 401 && <p>Sign in again to continue.</p>}
      {status === 403 && <p>Your sign-in does not include this permission.</p>}
      {failure.kind === 'api' && failure.fields.length > 0 && (
        <ul className="mt-1 list-disc pl-5">
          {failure.fields.map(({ path, code }, i) => (
            <li key={i}>{`${path}: ${code.replaceAll('_', ' ')}`}</li>
          ))}
        </ul>
      )}
      {children}
      {failure.kind === 'api' ? (
        <p className="mt-1 text-sm">Trace ID {failure.traceId}</p>
      ) : (
        requestId && <p className="mt-1 text-sm">Request ID {requestId}</p>
      )}
    </StatePanel>
  )
}

/** Names and values. Use it for a handful of facts. */
export function Facts({ items, className = '' }: { items: [name: string, value: ReactNode][]; className?: string }) {
  return (
    <dl className={`flex flex-wrap gap-x-8 gap-y-3 ${className}`}>
      {items.map(([name, value]) => (
        <div key={name} className="min-w-0">
          <dt className="text-sm text-muted">{name}</dt>
          <dd className="font-semibold">{value}</dd>
        </div>
      ))}
    </dl>
  )
}

export type Column = { name: string; numeric?: boolean }

/** A table that scrolls inside its own box, which the keyboard can reach. */
export function Table({
  caption, columns, children, tall,
}: {
  caption: string
  columns: Column[]
  children: ReactNode
  tall?: boolean
}) {
  const id = useId()
  return (
    <div role="group" aria-labelledby={id} tabIndex={0} className={`overflow-auto border border-rule bg-white ${tall ? 'max-h-96' : ''}`}>
      <table className="w-full border-collapse text-sm">
        <caption id={id} className="px-4 py-2 text-left text-muted">{caption}</caption>
        <thead className="sticky top-0 bg-page">
          <tr>
            {columns.map((column) => (
              <th key={column.name} scope="col" className={`${cell} font-semibold ${column.numeric ? numeric : 'text-left'}`}>
                {column.name}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-rule">{children}</tbody>
      </table>
    </div>
  )
}

export function Cell({ children, numeric: isNumeric }: { children: ReactNode; numeric?: boolean }) {
  return <td className={`${cell} ${isNumeric ? numeric : ''}`}>{children}</td>
}

export function RowHeader({ children }: { children: ReactNode }) {
  return <th scope="row" className={`${cell} text-left font-normal`}>{children}</th>
}

/** The native dialog moves focus in, keeps it there, closes on Escape and returns focus. */
export function Modal({ label, onClose, className, children }: { label: string; onClose: () => void; className: string; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null)
  // A layout effect, because focus only returns while the dialog is still in the page.
  useLayoutEffect(() => {
    const dialog = ref.current!
    dialog.showModal()
    return () => dialog.close()
  }, [])
  return (
    <dialog
      ref={ref}
      aria-label={label}
      className={`text-ink backdrop:bg-ink/40 ${className}`}
      // Strict mode closes and reopens the dialog, and the late event must not close it again.
      onClose={(event) => !event.currentTarget.open && onClose()}
    >
      {children}
    </dialog>
  )
}

/** What the reader is looking at: simulated, at which replay time, from which dataset. */
export function AccountStatus({ account, onRefresh }: { account: Load<Schemas['Portfolio']>; onRefresh: () => void }) {
  const mark = <StateMark kind={account.state === 'loading' ? 'loading' : 'unavailable'} />
  const data = account.state === 'ready' ? account.data : null
  return (
    <section aria-label="Account status" className="flex flex-wrap items-center gap-x-8 gap-y-3 border border-rule bg-white px-4 py-3">
      <p className="bg-simulated px-2 py-1 font-bold">Simulated</p>
      <Facts
        items={[
          ['Replay clock', data ? timeText(data.replay_at) : mark],
          ['Dataset', data ? data.dataset_id : mark],
          ['Account', data ? `${data.account_id}, revision ${data.account_revision}` : mark],
        ]}
      />
      <button type="button" className={`${button} @3xl:ml-auto`} onClick={onRefresh}>
        Refresh
      </button>
    </section>
  )
}
