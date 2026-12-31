import { CircleCheck, CircleHelp, CircleX } from 'lucide-react'
import type { ReactNode } from 'react'
import type { Schemas } from '../api/operations'
import { SEGMENTS } from '../dashboard/Account'
import { count, inr, percent, timeText } from '../dashboard/format'
import { button, Cell, Facts, Modal, RowHeader, Table } from '../dashboard/parts'
import { StateMark } from '../shell/StatePanel'

export type Command = Schemas['PreviewCommand']
type Preview = Schemas['Preview']
type Check = Preview['checks'][number]

/** A preview that the server allows to be confirmed. */
export type Executable = Preview & { status: 'compliant'; preview_id: string; quote: Schemas['Quote'] }
export const isExecutable = (preview: Preview): preview is Executable =>
  preview.status === 'compliant' && preview.preview_id !== null && preview.quote !== null

const RULES: Record<Check['rule'], string> = {
  stop_below_entry: 'Stop below the price',
  planned_risk: 'Planned risk',
  projected_daily_loss: 'Projected loss for the day',
  daily_entries: 'Entries for the day',
  exposure_pct: 'Exposure',
  cash_required: 'Cash needed',
  fill_price: 'Fill price',
  quantity: 'Quantity',
  ownership: 'You hold this position',
  session: 'Market session is open',
  existing_position: 'Position already open',
  unresolved_position: 'Unresolved position',
}
const RESULTS = {
  pass: { name: 'Pass', Icon: CircleCheck },
  violation: { name: 'Violation', Icon: CircleX },
  unknown: { name: 'Unknown', Icon: CircleHelp },
}
const TITLES = {
  compliant: { text: 'Every check passed', Icon: CircleCheck },
  violation: { text: 'This order breaks a rule', Icon: CircleX },
  incomplete: { text: 'This order cannot be checked in full', Icon: CircleHelp },
}

function value(rule: Check['rule'], given: string | number | boolean | null): ReactNode {
  if (given === null) return <StateMark kind="unavailable" />
  if (typeof given === 'boolean') return given ? 'Yes' : 'No'
  if (typeof given === 'number') return count(given)
  return rule === 'exposure_pct' ? percent(given) : inr(given)
}

export const orderName = ({ side, quantity }: Command, symbol: string) => `${side === 'buy' ? 'Buy' : 'Sell'} ${count(quantity)} ${symbol}`

/** Everything the server returned about an order, as it returned it. */
export function PreviewDetails({ preview, command, symbol }: { preview: Preview; command: Command; symbol: string }) {
  const { text, Icon } = TITLES[preview.status]
  return (
    <div className="space-y-4">
      <div role="status">
        <p className="flex items-center gap-2 text-lg font-semibold">
          <Icon aria-hidden="true" className="size-5 shrink-0" />
          {text}
        </p>
        <p className="text-muted">{orderName(command, symbol)}, {SEGMENTS[command.segment].toLowerCase()}</p>
      </div>
      <Facts items={quoteFacts(preview, command)} />
      {preview.checks.length > 0 ? (
        <Table
          caption="Checks made by the server"
          // The result comes second, so that a narrow screen shows it without scrolling.
          columns={[{ name: 'Check' }, { name: 'Result' }, { name: 'This order', numeric: true }, { name: 'Limit', numeric: true }]}
        >
          {preview.checks.map(({ rule, actual, threshold, state }) => {
            const { name, Icon: ResultIcon } = RESULTS[state]
            return (
              <tr key={rule}>
                <RowHeader>{RULES[rule]}</RowHeader>
                <Cell>
                  <span className={`inline-flex items-center gap-1.5 ${state === 'pass' ? '' : 'font-bold'}`}>
                    <ResultIcon aria-hidden="true" className="size-4 shrink-0" />
                    {name}
                  </span>
                </Cell>
                <Cell numeric>{value(rule, actual)}</Cell>
                <Cell numeric>{value(rule, threshold)}</Cell>
              </tr>
            )
          })}
        </Table>
      ) : (
        <p>The server returned no checks for this order.</p>
      )}
      {preview.evidence.length > 0 && <p className="text-sm break-words text-muted">Based on {preview.evidence.join(', ')}</p>}
    </div>
  )
}

function quoteFacts({ quote, replay_at, rule_version }: Preview, command: Command): [string, ReactNode][] {
  const missing = <StateMark kind="unavailable" />
  return [
    ['Price', quote ? inr(quote.price) : missing],
    ['Price time', quote ? timeText(quote.at) : missing],
    ['Price source', quote ? quote.source : missing],
    ['Replay clock', timeText(replay_at)],
    ...(command.side === 'buy' ? [['Planned stop', inr(command.stop)] as [string, ReactNode]] : []),
    ['Rule version', rule_version ?? missing],
  ]
}

export function ConfirmDialog({
  preview, command, symbol, timeLeft, blocked, onBack, onPlace,
}: {
  preview: Executable
  command: Command
  symbol: string
  timeLeft: string
  blocked: string | null
  onBack: () => void
  onPlace: () => void
}) {
  const cash = preview.checks.find(({ rule }) => rule === 'cash_required')
  return (
    <Modal
      label="Confirm this simulated order"
      onClose={onBack}
      className="m-auto max-h-[90dvh] w-[calc(100%-2rem)] max-w-lg border border-muted bg-white p-0"
    >
      <div className="space-y-4 p-5">
        <p className="inline-block bg-simulated px-2 py-1 font-bold">Simulated</p>
        <h2 className="text-xl font-semibold">Confirm this simulated order</h2>
        <p className="text-lg font-semibold">{orderName(command, symbol)}</p>
        <Facts
          items={[
            ['Segment', SEGMENTS[command.segment]],
            ...quoteFacts(preview, command),
            ...(cash ? [['Cash needed', value(cash.rule, cash.actual)] as [string, ReactNode]] : []),
            ['Preview', preview.preview_id],
          ]}
        />
        <p className="text-muted">
          The whole order fills at this replay price or not at all. No real order is sent.
          {command.side === 'buy' && ' The stop is a planning reference and never sells by itself.'}
        </p>
        <p className="font-semibold">{blocked ?? timeLeft}</p>
        <div className="flex flex-wrap gap-3">
          <button type="button" className={button} onClick={onBack}>Go back</button>
          <button type="button" className={primary} disabled={blocked !== null} onClick={onPlace}>Place simulated order</button>
        </div>
      </div>
    </Modal>
  )
}

export const primary =
  'min-h-11 border border-accent bg-accent px-4 font-semibold text-white hover:border-ink hover:bg-ink disabled:cursor-not-allowed disabled:border-rule disabled:bg-page disabled:text-muted'
