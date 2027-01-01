import { useEffect, useRef } from 'react'
import { count, inr, timeText } from '../dashboard/format'
import { button, Facts, FailureNotice } from '../dashboard/parts'
import { StatePanel } from '../shell/StatePanel'
import { primary } from './Preview'
import type { PaperOutcome } from './commands'

type Props = { outcome: PaperOutcome; onRepeat: () => void; onRelease: () => void; onRefresh: () => void }

/** What happened to a confirmation. It takes the focus, because the button that sent it is gone. */
export function Outcome(props: Props) {
  const { outcome } = props
  const box = useRef<HTMLDivElement>(null)
  useEffect(() => box.current?.focus(), [outcome.phase])
  return (
    <div ref={box} tabIndex={-1}>
      <Content {...props} />
    </div>
  )
}

const CONFLICT = 'The server already knows the key of this confirmation with other contents, so the earlier command may have gone through.'

/** The commands that the reader let go of: one line each, or the receipt when it still arrived. */
export function Released({ outcomes, onRefresh }: { outcomes: readonly PaperOutcome[]; onRefresh: () => void }) {
  const open = outcomes.filter(({ phase }) => phase === 'unknown')
  return (
    <>
      {outcomes.map((outcome) => outcome.phase === 'done' && <Receipt key={outcome.confirmation.key} outcome={outcome} />)}
      {open.length > 0 && (
        <div className="space-y-3">
          <StatePanel kind="partial" title={open.length === 1 ? 'An earlier command may have gone through' : `${open.length} earlier commands may have gone through`}>
            <ul aria-label="Earlier commands" className="list-disc pl-5">
              {open.map(({ confirmation: { key, command } }) => <li key={key}>{command.summary}</li>)}
            </ul>
            <p className="mt-1">
              Look at the account and the trades before you go on. This reminder is shown until your next receipt. That receipt is
              about the new command only and does not tell you what happened to {open.length === 1 ? 'this one' : 'these'}.
            </p>
          </StatePanel>
          <button type="button" className={button} onClick={onRefresh}>Refresh the account</button>
        </div>
      )}
    </>
  )
}

function Content({ outcome, onRepeat, onRelease, onRefresh }: Props) {
  const { phase, confirmation } = outcome
  const { summary, kind } = confirmation.command
  const refresh = <button type="button" className={button} onClick={onRefresh}>Refresh the account</button>

  if (phase === 'sending') {
    return (
      <StatePanel kind="loading" title={kind === 'order' ? 'Placing the simulated order' : 'Moving the replay clock'}>
        <p>{summary}.</p>
        <p className="mt-1">If you open another section, the answer is shown when you come back. Do not close or reload the page before it arrives.</p>
      </StatePanel>
    )
  }

  if (phase === 'done') return <Receipt outcome={outcome} />

  if (phase === 'unknown') {
    return (
      <div className="space-y-3">
        <StatePanel kind="partial" title="The outcome is unknown">
          {confirmation.conflict ? (
            <p>{summary}. {CONFLICT} Sending it again cannot settle this. Look at the account and the trades, then continue.</p>
          ) : (
            <p>
              {summary} may or may not have been {kind === 'order' ? 'placed' : 'done'}. Sending the same confirmation again is safe: it
              returns the first {kind === 'order' ? 'receipt and never orders twice' : 'result and never moves the clock twice'}.
            </p>
          )}
          <p className="mt-1">
            New orders and clock moves wait until {confirmation.conflict ? 'you continue' : 'this is settled'}. If you close or reload this
            page, look at the account before you order again.
          </p>
        </StatePanel>
        {outcome.failure && <FailureNotice failure={outcome.failure} title="The last attempt got no certain answer" />}
        <div className="flex flex-wrap gap-3">
          {confirmation.conflict ? (
            <button type="button" className={primary} onClick={onRelease}>I have checked the account, continue</button>
          ) : (
            <button type="button" className={primary} onClick={onRepeat}>Send the same confirmation again</button>
          )}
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
  if (kind === 'advance') {
    const stale = failure.kind === 'api' && failure.status === 409
    return (
      <div className="space-y-3">
        <FailureNotice failure={failure} title="The clock did not move">
          {stale && <p>The account changed in the meantime. Refresh it, then review the move again.</p>}
        </FailureNotice>
        {stale && refresh}
      </div>
    )
  }
  return <FailureNotice failure={failure} title="The order was not placed"><p>Check the order again to get a new preview.</p></FailureNotice>
}

function Receipt({ outcome: { confirmation, receipt } }: { outcome: PaperOutcome & { phase: 'done' } }) {
  const heading = <h3 className="text-lg font-semibold">{confirmation.command.summary}</h3>
  const box = 'space-y-4 border border-rule bg-white p-4'
  if ('order_id' in receipt) {
    return (
      <section aria-label="Receipt" className={box}>
        <p className="inline-block bg-simulated px-2 py-1 font-bold">Simulated, filled</p>
        {heading}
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
  const { replay_at, account_revision, auto_closed_trade_ids: closed, unresolved_trade_ids: unresolved } = receipt
  return (
    <section aria-label="Clock result" className={box}>
      <p className="inline-block bg-simulated px-2 py-1 font-bold">Simulated, clock moved</p>
      {heading}
      <Facts items={[['Replay clock', timeText(replay_at)], ['Account revision', count(account_revision)]]} />
      <TradeIds title="Closed automatically" ids={closed} />
      <TradeIds title="Left unresolved" ids={unresolved} />
      {unresolved.length > 0 && (
        <p>There was no usable price to close {unresolved.length === 1 ? 'this trade' : 'these trades'}. It may block new orders until it is resolved.</p>
      )}
    </section>
  )
}

function TradeIds({ title, ids }: { title: string; ids: string[] }) {
  return (
    <div>
      <h4 className="text-sm text-muted">{title}</h4>
      {ids.length === 0 ? <p className="font-semibold">None</p> : (
        <ul aria-label={title} className="flex flex-wrap gap-x-4 font-semibold break-all">{ids.map((id) => <li key={id}>{id}</li>)}</ul>
      )}
    </div>
  )
}
