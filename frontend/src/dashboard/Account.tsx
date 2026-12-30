import type { Schemas } from '../api/operations'
import { StateMark, StatePanel } from '../shell/StatePanel'
import type { Chosen } from './InstrumentPicker'
import { count, timeText } from './format'
import { Amount, Cell, FailureNotice, linkButton, RowHeader, Table } from './parts'
import type { Load } from './useRequest'

type Account = Load<Schemas['Portfolio']>

export function AccountFigures({ account }: { account: Account }) {
  const data = account.state === 'ready' ? account.data : null
  const figures: [string, string | null | undefined, boolean?][] = [
    ['Cash', data?.cash],
    ['Realised gross P&L', data?.realised_gross_pnl, true],
    ['Unrealised gross P&L', data?.unrealised_gross_pnl, true],
    ['Equity', data?.equity],
  ]
  return (
    <section aria-label="Account" className="space-y-3">
      <h2 className="text-xl font-semibold">Account</h2>
      <dl className="grid gap-px border border-rule bg-rule @md:grid-cols-2 @4xl:grid-cols-4">
        {figures.map(([name, value, signed]) => (
          <div key={name} className="flex flex-wrap items-baseline justify-between gap-x-4 bg-white px-4 py-3 @md:block">
            <dt className="text-sm text-muted">{name}</dt>
            <dd className="text-xl font-semibold @md:mt-1">
              {account.state === 'loading' ? <StateMark kind="loading" /> : <Amount value={value ?? null} signed={signed} />}
            </dd>
          </div>
        ))}
      </dl>
      {account.state === 'failed' && <FailureNotice failure={account.failure} title="The account cannot be shown" />}
      {data && data.missing_marks.length > 0 && (
        <StatePanel kind="partial" title="Some totals are unavailable">
          No price for {data.missing_marks.join(', ')}. The totals that need it are unknown, not zero.
        </StatePanel>
      )}
      <p className="text-sm text-muted">Amounts are before fees.</p>
    </section>
  )
}

export function Holdings({ account, onChoose }: { account: Account; onChoose: (instrument: Chosen, replayAt: string) => void }) {
  return (
    <section aria-label="Holdings" className="space-y-3">
      <h2 className="text-xl font-semibold">Holdings</h2>
      {account.state === 'loading' && <StatePanel kind="loading" title="Loading holdings" />}
      {account.state === 'failed' && (
        <StatePanel kind="unavailable" title="Holdings cannot be shown">You may still have open positions.</StatePanel>
      )}
      {account.state === 'ready' &&
        (account.data.positions.length === 0 ? (
          <StatePanel kind="empty" title="No open holdings">Closed positions are in the trade history.</StatePanel>
        ) : (
          <Table
            caption={`Holdings at ${timeText(account.data.as_of)}. Each price shows its own time.`}
            columns={[
              { name: 'Symbol' }, { name: 'Segment' }, { name: 'State' }, { name: 'Quantity', numeric: true },
              { name: 'Average entry', numeric: true }, { name: 'Price', numeric: true }, { name: 'Price time' },
              { name: 'Source' }, { name: 'Unrealised gross P&L', numeric: true },
            ]}
          >
            {account.data.positions.map((position) => (
              <tr key={position.trade_id}>
                <RowHeader>
                  <button type="button" className={linkButton} onClick={() => onChoose(position, account.data.replay_at)}>
                    {position.symbol}
                  </button>
                </RowHeader>
                <Cell>{SEGMENTS[position.segment]}</Cell>
                <Cell>{TRADE_STATES[position.state]}</Cell>
                <Cell numeric>{count(position.open_qty)}</Cell>
                <Cell numeric><Amount value={position.average_entry} /></Cell>
                <Cell numeric><Amount value={position.mark} /></Cell>
                <Cell>{position.mark_at === null ? <StateMark kind="unavailable" /> : timeText(position.mark_at)}</Cell>
                <Cell>{position.source ?? <StateMark kind="unavailable" />}</Cell>
                <Cell numeric><Amount value={position.unrealised_gross_pnl} signed /></Cell>
              </tr>
            ))}
          </Table>
        ))}
    </section>
  )
}

export const SEGMENTS = { intraday: 'Intraday', delivery: 'Delivery' }
export const TRADE_STATES = { open: 'Open', unresolved: 'Unresolved', closed: 'Closed' }
