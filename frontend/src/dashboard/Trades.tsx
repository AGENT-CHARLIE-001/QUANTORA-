import { useMemo, useState } from 'react'
import type { Client } from '../api/client'
import type { RequestOptions, Schemas } from '../api/operations'
import { StateMark, StatePanel } from '../shell/StatePanel'
import { SEGMENTS, TRADE_STATES } from './Account'
import { timeText } from './format'
import { Amount, button, Cell, FailureNotice, input, linkButton, RowHeader, Table } from './parts'
import { useRequest } from './useRequest'

type Filters = Omit<NonNullable<RequestOptions<'listTrades'>['query']>, 'cursor' | 'limit'>

export function Trades({
  client, version, selected, onSelect,
}: {
  client: Client
  version: number
  selected: string | null
  onSelect: (trade: Schemas['Trade']) => void
}) {
  const [filters, setFilters] = useState<Filters>({})
  const [page, setPage] = useState<{ cursor: string; version: number } | null>(null)
  const [problem, setProblem] = useState('')
  // A cursor belongs to one state of the account, so a refresh starts again at the first page.
  const cursor = page?.version === version ? page.cursor : undefined
  const trades = useRequest(
    useMemo(
      () => (signal: AbortSignal) => client.request('listTrades', { signal, query: { ...filters, cursor } }),
      [client, filters, cursor, version],
    ),
  )
  const firstPage = (
    <button type="button" className={button} onClick={() => setPage(null)}>Go to the first page</button>
  )

  return (
    <section aria-label="Trade history" className="space-y-3">
      <h2 className="text-xl font-semibold">Trade history</h2>
      <form
        className="grid items-end gap-3 @md:grid-cols-2 @3xl:grid-cols-5"
        onSubmit={(event) => {
          event.preventDefault()
          const entries = [...new FormData(event.currentTarget)].map(([name, value]) => [name, String(value).trim()])
          const next: Filters = Object.fromEntries(entries.filter(([, value]) => value))
          const reversed = next.from_date && next.to_date && next.from_date > next.to_date
          setProblem(reversed ? 'The first date is after the last date.' : /\s/.test(next.symbol ?? '') ? 'A symbol has no spaces.' : '')
          if (reversed || /\s/.test(next.symbol ?? '')) return
          setPage(null)
          setFilters(next)
        }}
      >
        <label className="text-sm">
          Symbol
          <input name="symbol" autoComplete="off" spellCheck={false} className={input} />
        </label>
        <label className="text-sm">
          Segment
          <select name="segment" className={input}>
            <option value="">All</option>
            {Object.entries(SEGMENTS).map(([value, name]) => <option key={value} value={value}>{name}</option>)}
          </select>
        </label>
        <label className="text-sm">
          Entered from
          <input name="from_date" type="date" max="9999-12-31" className={input} />
        </label>
        <label className="text-sm">
          Entered to
          <input name="to_date" type="date" max="9999-12-31" className={input} />
        </label>
        <button type="submit" className={button}>Apply filters</button>
      </form>
      {problem && <p role="alert" className="font-semibold">{problem}</p>}
      {trades.state === 'loading' && <StatePanel kind="loading" title="Loading trades" />}
      {trades.state === 'failed' && (
        <>
          <FailureNotice failure={trades.failure} title="Trades cannot be shown">
            {trades.failure.kind === 'api' && trades.failure.code === 'CURSOR_STALE' && (
              <p>The account changed since the first page was read.</p>
            )}
          </FailureNotice>
          {cursor && firstPage}
        </>
      )}
      {trades.state === 'ready' && trades.data.items.length === 0 && (
        <StatePanel kind="empty" title={Object.keys(filters).length ? 'No trades match these filters' : 'No trades yet'} />
      )}
      {trades.state === 'ready' && trades.data.items.length > 0 && (
        <Table
          caption="Newest entry first. Select a trade to see it on the chart."
          columns={[
            { name: 'Trade' }, { name: 'Symbol' }, { name: 'Segment' }, { name: 'State' }, { name: 'Entered' },
            { name: 'Closed' }, { name: 'Gross P&L', numeric: true },
          ]}
        >
          {trades.data.items.map((trade) => (
            <tr key={trade.trade_id} className={trade.trade_id === selected ? 'bg-accent-wash' : ''}>
              <RowHeader>
                <button type="button" aria-pressed={trade.trade_id === selected} className={linkButton} onClick={() => onSelect(trade)}>
                  {trade.trade_id}
                </button>
              </RowHeader>
              <Cell>{trade.symbol}</Cell>
              <Cell>{SEGMENTS[trade.segment]}</Cell>
              <Cell>{TRADE_STATES[trade.state]}</Cell>
              <Cell>{timeText(trade.opened_at)}</Cell>
              <Cell>{trade.closed_at === null ? 'Not closed' : timeText(trade.closed_at)}</Cell>
              <Cell numeric>{trade.gross_pnl === null ? <StateMark kind="unavailable" /> : <Amount value={trade.gross_pnl} signed />}</Cell>
            </tr>
          ))}
        </Table>
      )}
      {trades.state === 'ready' && (cursor || trades.data.next_cursor) && (
        <div className="flex flex-wrap gap-3">
          {cursor && firstPage}
          {trades.data.next_cursor && (
            <button type="button" className={button} onClick={() => setPage({ cursor: trades.data.next_cursor!, version })}>
              Next page
            </button>
          )}
        </div>
      )}
    </section>
  )
}
