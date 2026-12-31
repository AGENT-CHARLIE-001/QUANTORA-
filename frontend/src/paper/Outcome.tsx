import { useEffect, useRef } from 'react'
import { count, inr } from '../dashboard/format'
import { button, Facts, FailureNotice } from '../dashboard/parts'
import { StatePanel } from '../shell/StatePanel'
import { primary } from './Preview'
import type { Outcome as Result } from './useConfirmation'

/** What happened to a confirmation. It takes the focus, because the button that sent it is gone. */
export function Outcome({ outcome, onRepeat, onRefresh }: { outcome: Result; onRepeat: () => void; onRefresh: () => void }) {
  const box = useRef<HTMLDivElement>(null)
  useEffect(() => box.current?.focus(), [outcome.phase])
  return (
    <div ref={box} tabIndex={-1}>
      <Content outcome={outcome} onRepeat={onRepeat} onRefresh={onRefresh} />
    </div>
  )
}

function Content({ outcome, onRepeat, onRefresh }: Parameters<typeof Outcome>[0]) {
  const { phase, confirmation } = outcome
  const refresh = <button type="button" className={button} onClick={onRefresh}>Refresh the account</button>

  if (phase === 'sending') {
    return (
      <StatePanel kind="loading" title="Placing the simulated order">
        <p>{confirmation.summary}.</p>
        <p className="mt-1">If you open another section, the answer is shown when you come back. Do not close or reload the page before it arrives.</p>
      </StatePanel>
    )
  }

  if (phase === 'done') {
    const { receipt } = outcome
    return (
      <section aria-label="Receipt" className="space-y-4 border border-rule bg-white p-4">
        <p className="inline-block bg-simulated px-2 py-1 font-bold">Simulated, filled</p>
        <h3 className="text-lg font-semibold">{confirmation.summary}</h3>
        <Facts
          items={[
            ['Quantity', count(receipt.quantity)],
            ['Price', inr(receipt.price)],
            ['Cash after', inr(receipt.cash_after)],
            ['Account revision', count(receipt.account_revision)],
            ['Order', receipt.order_id],
            ['Trade', receipt.trade_id],
            ['Fill', receipt.fill_id],
          ]}
        />
      </section>
    )
  }

  if (phase === 'unknown') {
    return (
      <div className="space-y-3">
        <StatePanel kind="partial" title="The outcome is unknown">
          <p>
            {confirmation.summary} may or may not have been placed. Sending the same confirmation again is safe: it
            returns the first receipt and never orders twice.
          </p>
          <p className="mt-1">New orders wait until this is settled. If you close or reload this page, look at the account before you order again.</p>
        </StatePanel>
        {outcome.failure && <FailureNotice failure={outcome.failure} title="The last attempt got no certain answer" />}
        <div className="flex flex-wrap gap-3">
          <button type="button" className={primary} onClick={onRepeat}>Send the same confirmation again</button>
          {refresh}
        </div>
      </div>
    )
  }

  const { failure } = outcome
  const code = failure.kind === 'api' && failure.status === 409 ? failure.code : ''
  if (failure.kind === 'api' && (code === 'PREVIEW_STALE' || code === 'PREVIEW_CONSUMED')) {
    const stale = code === 'PREVIEW_STALE'
    return (
      <div className="space-y-3">
        <StatePanel kind="stale" title={stale ? 'The preview is out of date' : 'This preview was already used'}>
          <p>{failure.message}</p>
          <p>
            {stale
              ? 'Nothing was placed. Check the order again to get a new preview.'
              : 'This confirmation placed nothing, but an earlier one may have. Refresh the account before you order again.'}
          </p>
          <p className="mt-1 text-sm">Trace ID {failure.traceId}</p>
        </StatePanel>
        {refresh}
      </div>
    )
  }
  return <FailureNotice failure={failure} title="The order was not placed"><p>Check the order again to get a new preview.</p></FailureNotice>
}
