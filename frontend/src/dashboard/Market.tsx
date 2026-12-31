import { useMemo } from 'react'
import type { ReactNode, Ref } from 'react'
import type { Client } from '../api/client'
import type { Schemas } from '../api/operations'
import { StateMark, StatePanel } from '../shell/StatePanel'
import { SEGMENTS, TRADE_STATES } from './Account'
import { CandleChart } from './CandleChart'
import { chartOption, placeFills } from './chart'
import { fillEvidence, isReport, planFor, unfinished } from './evidence'
import { count, dateText, inr, istDate, istMinute, sameInstant, timeText } from './format'
import { InstrumentPicker } from './InstrumentPicker'
import type { Chosen } from './InstrumentPicker'
import { Amount, button, Cell, Facts, FailureNotice, input, linkButton, RowHeader, Table } from './parts'
import { rangeProblem, withInterval } from './range'
import type { Range } from './range'
import { useRequest } from './useRequest'
import type { Load } from './useRequest'

/** What the chart shows. `own` is true when the instrument comes from the reader's trade or holding. */
export type View = { instrument: Chosen; range: Range; own: boolean; trade: Schemas['Trade'] | null }

type Placed = ReturnType<typeof placeFills>

export function Market({
  client, version, view, accountClock, investigation, heading, onChoose, onRange, onEvidence,
}: {
  client: Client
  version: number
  view: View | null
  /** Replay time of the account figures on the same page. */
  accountClock: string | undefined
  investigation: Load<Schemas['Investigation']>
  heading: Ref<HTMLHeadingElement>
  onChoose: (instrument: Chosen, replayAt: string) => void
  onRange: (range: Range) => void
  onEvidence: (sourceId: string | null) => void
}) {
  const instrumentId = view?.instrument.instrument_id
  const { interval, from, to } = view?.range ?? {}
  const problem = view && rangeProblem(view.range)
  const candles = useRequest(
    useMemo(
      () =>
        instrumentId && interval && from && to && !problem
          ? (signal: AbortSignal) =>
              client.request('listCandles', { signal, query: { instrument_id: instrumentId, interval, from_date: from, to_date: to } })
          : null,
      [client, version, instrumentId, interval, from, to, problem],
    ),
  )

  const trade = view?.trade ?? null
  const report = investigation.state === 'ready' && isReport(investigation.data) ? investigation.data : null
  const plan = report && trade ? planFor(report, trade.trade_id) : null
  const data = candles.state === 'ready' ? candles.data : null
  const stop = plan?.plan.stop ?? null
  const placed = useMemo(
    () =>
      data && trade
        ? placeFills(data, trade.fills).map((item) => ({ ...item, evidence: report && fillEvidence(report, item.fill) }))
        : [],
    [data, trade, report],
  )
  const option = useMemo(() => (data?.bars.length ? chartOption(data, placed, stop) : null), [data, placed, stop])

  return (
    <section aria-label="Price chart" className="space-y-4">
      <h2 ref={heading} tabIndex={-1} className="text-xl font-semibold">
        Price chart{view && <span className="font-normal text-muted">{` · ${view.instrument.symbol}`}</span>}
      </h2>
      <div className="space-y-4 border border-rule bg-white p-4">
        <InstrumentPicker client={client} version={version} chosen={view?.instrument ?? null} onChoose={onChoose} />
        {view && <RangeControls range={view.range} onRange={onRange} />}
      </div>

      {!view && (
        <StatePanel kind="empty" title="Select an instrument or a trade">
          The chart shows closed bars up to the replay clock.
        </StatePanel>
      )}
      {problem && <StatePanel kind="error" title="This range cannot be shown">{problem}</StatePanel>}
      {candles.state === 'loading' && <StatePanel kind="loading" title="Loading bars" />}
      {candles.state === 'failed' && <CandleFailure failure={candles.failure} view={view!} />}
      {data && view && (
        <>
          {accountClock && !sameInstant(accountClock, data.replay_at) && (
            <StatePanel kind="partial" title="The replay clock has moved">
              The account was read at {timeText(accountClock)} and these bars at {timeText(data.replay_at)}. Refresh to read both again.
            </StatePanel>
          )}
          <Bars data={data} option={option} />
        </>
      )}
      {trade && (
        <TradePanel trade={trade} data={data} placed={placed} investigation={investigation} plan={plan} onEvidence={onEvidence} />
      )}
    </section>
  )
}

function RangeControls({ range, onRange }: { range: Range; onRange: (range: Range) => void }) {
  return (
    <div className="flex flex-wrap items-end gap-x-6 gap-y-3">
      <fieldset>
        <legend className="text-sm">Timeframe</legend>
        <div className="mt-1 flex border border-muted">
          {([['1d', '1 day'], ['1m', '1 minute']] as const).map(([value, name]) => (
            <label
              key={value}
              className="flex min-h-10.5 cursor-pointer items-center gap-2 px-3 has-checked:bg-accent-wash has-checked:font-semibold has-checked:text-accent"
            >
              <input
                type="radio"
                name="interval"
                value={value}
                checked={range.interval === value}
                onChange={() => onRange(withInterval(range, value))}
                className="accent-accent"
              />
              {name}
            </label>
          ))}
        </div>
      </fieldset>
      <label className="text-sm">
        From
        <input type="date" max="9999-12-31" value={range.from} className={input} onChange={({ target }) => onRange({ ...range, from: target.value })} />
      </label>
      <label className="text-sm">
        To
        <input type="date" max="9999-12-31" value={range.to} className={input} onChange={({ target }) => onRange({ ...range, to: target.value })} />
      </label>
    </div>
  )
}

function CandleFailure({ failure, view }: { failure: Parameters<typeof FailureNotice>[0]['failure']; view: View }) {
  if (failure.kind !== 'api' || failure.status !== 404) return <FailureNotice failure={failure} title="The bars cannot be shown" />
  return (
    <StatePanel kind="unavailable" title={!view.own ? 'Instrument not found' : view.trade ? 'No market data for this trade' : 'No market data for this holding'}>
      {view.own && 'Your own records are still shown.'}
      <p className="mt-1 text-sm">Trace ID {failure.traceId}</p>
    </StatePanel>
  )
}

const PROVENANCE = { synthetic: 'Simulated prices, synthetic', permitted: 'Recorded prices, approved for use' }

function Bars({ data, option }: { data: Schemas['Candles']; option: ReturnType<typeof chartOption> | null }) {
  const { series, bars, instrument } = data
  // Null is checked first: without a series the empty list means nothing.
  if (series === null) {
    return (
      <StatePanel kind="unavailable" title="No bars of this timeframe are available">
        None can be seen on any date at {timeText(data.as_of)}. Another timeframe may have some.
      </StatePanel>
    )
  }
  const last = bars.at(-1)
  const facts = (
    <Facts
      className="text-sm"
      items={[
        ['Last bar closed', last ? timeText(last.at) : 'None in this range'],
        ['Replay clock', timeText(data.replay_at)],
        ['Prices', PROVENANCE[series.provenance]],
        ['Mode', 'Offline replay'],
        ['Source', `${series.provider}, ${data.dataset_id}`],
        ['Adjustment', series.adjustment_basis],
      ]}
    />
  )
  if (!last || !option) {
    return (
      <>
        <StatePanel kind="empty" title="No bar closed in this range">
          This series has bars on other dates. The answer does not say why there are none here.
        </StatePanel>
        {facts}
      </>
    )
  }
  const name = `${instrument.symbol}, ${data.interval === '1m' ? '1-minute' : 'daily'} bars, ${dateText(data.from_date)} to ${dateText(data.to_date)}`
  return (
    <>
      <figure className="space-y-2">
        <CandleChart option={option} label={`Candles and volume for ${name}. The table below holds the same values.`} />
        <figcaption className="text-sm text-muted">
          Hollow candles closed above their open, filled candles below. Prices in ₹, volume in shares. An empty place on
          the time axis means that no bar was returned for it. The data does not say why.
        </figcaption>
      </figure>
      {facts}
      <Table
        tall
        caption={`Bars in this chart: ${count(bars.length)}. ${name}.`}
        columns={[{ name: 'Bar closes' }, ...['Open', 'High', 'Low', 'Close', 'Volume'].map((column) => ({ name: column, numeric: true }))]}
      >
        {bars.map((bar) => (
          <tr key={bar.id}>
            <RowHeader>{timeText(bar.at)}</RowHeader>
            <Cell numeric>{inr(bar.open)}</Cell>
            <Cell numeric>{inr(bar.high)}</Cell>
            <Cell numeric>{inr(bar.low)}</Cell>
            <Cell numeric>{inr(bar.close)}</Cell>
            <Cell numeric>{count(bar.volume)}</Cell>
          </tr>
        ))}
      </Table>
    </>
  )
}

function TradePanel({
  trade, data, placed, investigation, plan, onEvidence,
}: {
  trade: Schemas['Trade']
  /** Null while no bars are shown. */
  data: Schemas['Candles'] | null
  placed: Placed
  investigation: Load<Schemas['Investigation']>
  plan: ReturnType<typeof planFor>
  onEvidence: (sourceId: string | null) => void
}) {
  const report = investigation.state === 'ready' && isReport(investigation.data) ? investigation.data : null
  const missing = placed.filter(({ index }) => index === null).length
  const total = trade.fills.length
  const loading = investigation.state === 'loading'
  const unknown = <StateMark kind={loading ? 'loading' : 'unavailable'} />

  let reason: ReactNode = null
  if (investigation.state === 'idle') reason = 'No investigation is loaded for this trade, so its plan is unknown.'
  else if (investigation.state === 'ready' && !isReport(investigation.data)) reason = unfinished(investigation.data)
  else if (report && !plan) reason = 'The loaded investigation holds no certain plan for this trade.'

  return (
    <section aria-label={`Trade ${trade.trade_id}`} className="space-y-3 border border-rule bg-white p-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h3 className="min-w-0 text-lg font-semibold">Trade {trade.trade_id}</h3>
        <button type="button" aria-haspopup="dialog" className={button} onClick={() => onEvidence(null)}>Show evidence</button>
      </div>
      <Facts
        items={[
          ['Symbol', trade.symbol],
          ['Segment', SEGMENTS[trade.segment]],
          ['State', TRADE_STATES[trade.state]],
          ['Gross P&L', <Amount value={trade.gross_pnl} signed />],
          ['Planned stop', plan ? (plan.plan.stop === null ? 'None recorded' : inr(plan.plan.stop)) : unknown],
          ['Risk limit at entry', plan ? inr(plan.plan.max_risk) : unknown],
        ]}
      />
      {reason && <p className="text-muted">{reason}</p>}
      {investigation.state === 'failed' && <FailureNotice failure={investigation.failure} title="The investigation cannot be shown" />}
      {plan && (
        <p>
          <EvidenceLink id={plan.id} onEvidence={onEvidence} /> records this plan. A stop is a planning reference. It never sells by itself.
        </p>
      )}
      {data && (
        <p>
          {missing === 0
            ? `${total} of ${total} fills are drawn on the chart.`
            : `${missing} of ${total} fills are not drawn, because no bar shown here covers them. They stay in this table.`}
        </p>
      )}
      <Table
        caption={`Fills of trade ${trade.trade_id}`}
        columns={[
          { name: 'Side' }, { name: 'Quantity', numeric: true }, { name: 'Price', numeric: true }, { name: 'Executed' },
          { name: 'On the chart' }, { name: 'Evidence' },
        ]}
      >
        {trade.fills.map((fill, i) => {
          const bar = data?.bars[placed[i]?.index ?? -1]
          const source = report && fillEvidence(report, fill)
          return (
            <tr key={fill.fill_id}>
              <RowHeader>{fill.side === 'buy' ? 'Buy' : 'Sell'}</RowHeader>
              <Cell numeric>{count(fill.quantity)}</Cell>
              <Cell numeric>{inr(fill.price)}</Cell>
              <Cell>{timeText(fill.executed_at)}</Cell>
              <Cell>{bar ? (data?.interval === '1m' ? `Bar closing ${istMinute(bar.at)}` : `Bar of ${dateText(istDate(bar.at))}`) : 'Not drawn'}</Cell>
              <Cell>{source ? <EvidenceLink id={source} onEvidence={onEvidence} /> : loading ? unknown : 'None loaded'}</Cell>
            </tr>
          )
        })}
      </Table>
    </section>
  )
}

function EvidenceLink({ id, onEvidence }: { id: string; onEvidence: (sourceId: string) => void }) {
  return (
    <button type="button" aria-haspopup="dialog" aria-label={`Evidence ${id}`} className={linkButton} onClick={() => onEvidence(id)}>
      {id}
    </button>
  )
}
