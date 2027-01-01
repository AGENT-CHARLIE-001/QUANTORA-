import { useEffect, useMemo, useRef, useState } from 'react'
import type { Client } from '../api/client'
import type { Schemas } from '../api/operations'
import { AccountFigures, SEGMENTS } from '../dashboard/Account'
import { count, micros, sameInstant, timeText } from '../dashboard/format'
import { InstrumentPicker } from '../dashboard/InstrumentPicker'
import type { Chosen } from '../dashboard/InstrumentPicker'
import { AccountStatus, Amount, Facts, FailureNotice, input } from '../dashboard/parts'
import { toFailure, useRequest } from '../dashboard/useRequest'
import type { Load } from '../dashboard/useRequest'
import { StatePanel } from '../shell/StatePanel'
import { paper } from './commands'
import { ErrorText, TextField } from './Field'
import { Outcome, Released } from './Outcome'
import { ConfirmDialog, isExecutable, orderName, PreviewDetails, primary } from './Preview'
import type { Command } from './Preview'
import { ReplayClock, Waiting } from './ReplayClock'

type Portfolio = Schemas['Portfolio']
type Segment = Schemas['Entry']['segment']

/** The lifetime of a preview, from API contracts section 4. The server always decides. */
const LIFETIME_MS = 60_000

/** A checked order with everything it was checked against. */
type Checked = {
  command: Command
  symbol: string
  /** performance.now() when the request was sent. The PC clock can be wrong, so it is not used. */
  sentAt: number
  account: Portfolio
  changed: boolean
  answer: Load<Schemas['Preview']>
}

/** Keep one client for the whole sign-in: an unsettled confirmation is remembered with it. */
export function PaperTrading({ client }: { client: Client }) {
  const [version, setVersion] = useState(0)
  const refresh = () => setVersion((before) => before + 1)
  const account = useRequest(
    useMemo(() => (signal: AbortSignal) => client.request('getPortfolio', { signal }), [client, version]),
  )
  const portfolio = account.state === 'ready' ? account.data : null

  const [side, setSide] = useState<Command['side']>('buy')
  const [instrument, setInstrument] = useState<Chosen | null>(null)
  const [segment, setSegment] = useState<Segment>('intraday')
  const [quantity, setQuantity] = useState('')
  const [stop, setStop] = useState('')
  const [tradeId, setTradeId] = useState('')
  const [errors, setErrors] = useState<Partial<Record<Field, string>>>({})
  const [checked, setChecked] = useState<Checked | null>(null)
  const [confirming, setConfirming] = useState(false)
  const pending = useRef<AbortController>(null)
  useEffect(() => () => pending.current?.abort(), [])

  const { outcome, released, confirm, repeat, release, clear } = paper.useConfirmation(client, (receipt) => {
    if ('order_id' in receipt) {
      setChecked(null)
      setQuantity('')
      setStop('')
      setTradeId('')
    }
    refresh()
  })
  // A late receipt of a command that the reader let go of changed the account, but not this ticket.
  useEffect(() => {
    if (released.some(({ phase }) => phase === 'done')) refresh()
  }, [released])
  const command = outcome?.confirmation.command ?? null
  const waiting = outcome?.phase === 'sending' || outcome?.phase === 'unknown' ? command : null
  const order = command?.kind === 'order' ? outcome : null
  const position = portfolio?.positions.find(({ trade_id }) => trade_id === tradeId) ?? null

  /** Every input goes through here, so that no change can leave a usable preview behind. */
  function change<T>(set: (value: T) => void) {
    return (value: T) => {
      pending.current?.abort()
      setChecked((before) => (before?.answer.state === 'ready' ? { ...before, changed: true } : null))
      setErrors({})
      set(value)
    }
  }

  async function check(form: HTMLFormElement) {
    if (!portfolio || waiting) return
    const found: typeof errors = {}
    const shares = Number(quantity)
    if (side === 'buy') {
      if (!instrument) found.instrument = 'Select an instrument.'
      if (!/^[1-9]\d*$/.test(quantity) || !Number.isSafeInteger(shares)) found.quantity = 'Enter a whole number of shares, 1 or more, without commas.'
      if (!/^(?=.*[1-9])\d{1,14}(\.\d{1,6})?$/.test(stop)) found.stop = 'Enter a positive amount with at most six decimals, without commas.'
    } else if (!position) found.position = 'Select the position to exit.'
    setErrors(found)
    const first = Object.keys(found).find((name) => form.elements.namedItem(name))
    if (first) (form.elements.namedItem(first) as HTMLElement).focus()
    if (Object.keys(found).length) return

    const command: Command =
      side === 'buy'
        ? { side, instrument_id: instrument!.instrument_id, segment, quantity: shares, stop }
        : {
            side,
            instrument_id: position!.instrument_id,
            segment: position!.segment,
            quantity: position!.open_qty,
            trade_id: position!.trade_id,
          }
    pending.current?.abort()
    const controller = new AbortController()
    pending.current = controller
    clear()
    const sent = { command, symbol: (side === 'buy' ? instrument! : position!).symbol, sentAt: performance.now(), account: portfolio, changed: false }
    const settle = (answer: Checked['answer']) => !controller.signal.aborted && setChecked({ ...sent, answer })
    settle({ state: 'loading' })
    try {
      const { data } = await client.request('createPaperPreview', { signal: controller.signal, body: command })
      settle({ state: 'ready', data })
    } catch (error) {
      settle({ state: 'failed', failure: toFailure(error) })
    }
  }

  const preview = checked?.answer.state === 'ready' ? checked.answer.data : null
  const executable = preview && isExecutable(preview) ? preview : null
  useTick(executable !== null)

  /** Why this preview can no longer be confirmed, or null. Read it again at the click. */
  function blocker(): string | null {
    if (!checked || !executable) return 'There is no preview to confirm.'
    if (waiting) return `Waiting for: ${waiting.summary}.`
    const again = 'Check the order again.'
    if (checked.changed) return `The order was changed after this preview. ${again}`
    if (performance.now() - checked.sentAt >= LIFETIME_MS) return `This preview has expired. ${again}`
    if (!portfolio) return 'The account is not loaded, so this preview cannot be confirmed.'
    if (!sameInstant(portfolio.replay_at, executable.replay_at)) {
      const direction = micros(portfolio.replay_at) < micros(executable.replay_at) ? 'Refresh the account, then check the order again.' : again
      return `The replay clock moved. The account shows ${timeText(portfolio.replay_at)} and this preview ${timeText(executable.replay_at)}. ${direction}`
    }
    if (portfolio.account_id !== checked.account.account_id || portfolio.account_revision !== checked.account.account_revision) {
      return `The account changed after this preview. ${again}`
    }
    return null
  }
  const blocked = blocker()
  const seconds = checked ? Math.max(0, Math.ceil((checked.sentAt + LIFETIME_MS - performance.now()) / 1000)) : 0
  const timeLeft = `${seconds} ${seconds === 1 ? 'second' : 'seconds'} left to confirm.`

  return (
    <div className="@container space-y-8">
      <AccountStatus account={account} onRefresh={refresh} />
      <AccountFigures account={account} />
      <Released outcomes={released} onRefresh={refresh} />
      <div className="grid items-start gap-8 @4xl:grid-cols-[minmax(0,5fr)_minmax(0,6fr)]">
        <section aria-label="Order ticket" className="@container space-y-3">
          <h2 className="text-xl font-semibold">Order ticket</h2>
          {waiting?.kind === 'advance' && <Waiting command={waiting} blocked="Orders wait" />}
          <fieldset disabled={waiting !== null} className="min-w-0 space-y-4 border border-rule bg-white p-4">
            <legend className="sr-only">Simulated order</legend>
            <div role="radiogroup" aria-label="Side" className="flex border border-muted">
              {([['buy', 'Buy'], ['sell', 'Sell, full exit']] as const).map(([value, name]) => (
                <label key={value} className="flex min-h-10.5 flex-1 cursor-pointer items-center gap-2 px-3 has-checked:bg-accent-wash has-checked:font-semibold has-checked:text-accent">
                  <input type="radio" name="side" value={value} checked={side === value} onChange={() => change(setSide)(value)} className="accent-accent" />
                  {name}
                </label>
              ))}
            </div>
            {side === 'buy' && <InstrumentPicker client={client} version={version} chosen={instrument} onChoose={change(setInstrument)} />}
            <form
              noValidate
              className="space-y-4"
              onSubmit={(event) => {
                event.preventDefault()
                void check(event.currentTarget)
              }}
            >
              {side === 'buy' ? (
                <div className="grid gap-3 @md:grid-cols-3">
                  <label className="text-sm">
                    Segment
                    <select className={input} value={segment} onChange={({ target }) => change(setSegment)(target.value as Segment)}>
                      {Object.entries(SEGMENTS).map(([value, name]) => <option key={value} value={value}>{name}</option>)}
                    </select>
                  </label>
                  <TextField name="quantity" label="Quantity" inputMode="numeric" value={quantity} error={errors.quantity} onChange={change(setQuantity)} />
                  <TextField name="stop" label="Planned stop (₹)" inputMode="decimal" value={stop} error={errors.stop} onChange={change(setStop)} />
                </div>
              ) : (
                <ExitFields portfolio={portfolio} position={position} error={errors.position} onSelect={change(setTradeId)} />
              )}
              {errors.instrument && <p role="alert" className="font-semibold">{errors.instrument}</p>}
              <button type="submit" className={primary} disabled={!portfolio || checked?.answer.state === 'loading'}>Check this order</button>
              <p className="text-sm text-muted">Checking places nothing. You confirm the result in a second step.</p>
            </form>
          </fieldset>
        </section>

        <section aria-label="Preview" className="min-w-0 space-y-3">
          <h2 className="text-xl font-semibold">Preview and confirmation</h2>
          {order && <Outcome outcome={order} onRepeat={repeat} onRelease={release} onRefresh={refresh} />}
          {!order && !checked && (
            <StatePanel kind="empty" title="No order has been checked">The checks and the replay price appear here.</StatePanel>
          )}
          {!order && checked?.answer.state === 'loading' && <StatePanel kind="loading" title="Checking the order" />}
          {!order && checked?.answer.state === 'failed' && (
            <FailureNotice failure={checked.answer.failure} title="The order could not be checked"><p>Nothing was placed.</p></FailureNotice>
          )}
          {!order && checked && preview && (
            <div className="space-y-4 border border-rule bg-white p-4">
              <PreviewDetails preview={preview} command={checked.command} symbol={checked.symbol} />
              {executable ? (
                <>
                  {blocked ? <p role="status" className="font-semibold">{blocked}</p> : <p>{timeLeft}</p>}
                  <button type="button" aria-haspopup="dialog" className={primary} disabled={blocked !== null} onClick={() => setConfirming(true)}>
                    Review and confirm
                  </button>
                </>
              ) : (
                <p>This order cannot be confirmed. {checked.changed && 'It was also changed after this check.'}</p>
              )}
            </div>
          )}
        </section>
      </div>
      <ReplayClock
        portfolio={portfolio}
        outcome={command?.kind === 'advance' ? outcome : null}
        waiting={waiting}
        onConfirm={confirm}
        onRepeat={repeat}
        onRelease={release}
        onRefresh={refresh}
      />
      {confirming && checked && executable && (
        <ConfirmDialog
          preview={executable}
          command={checked.command}
          symbol={checked.symbol}
          timeLeft={timeLeft}
          blocked={blocked}
          onBack={() => setConfirming(false)}
          onPlace={() => {
            setConfirming(false)
            if (blocker() === null) confirm({ kind: 'order', previewId: executable.preview_id, summary: orderName(checked.command, checked.symbol) })
          }}
        />
      )}
    </div>
  )
}

type Field = 'instrument' | 'quantity' | 'stop' | 'position'

/** Draws again every second while a countdown is on screen. */
function useTick(active: boolean) {
  const [, setTick] = useState(0)
  useEffect(() => {
    if (!active) return
    const timer = setInterval(() => setTick((before) => before + 1), 1000)
    return () => clearInterval(timer)
  }, [active])
}

function ExitFields({
  portfolio, position, error, onSelect,
}: {
  portfolio: Portfolio | null
  position: Schemas['Position'] | null
  error: string | undefined
  onSelect: (tradeId: string) => void
}) {
  if (!portfolio) return <StatePanel kind="unavailable" title="Positions are not loaded" />
  if (portfolio.positions.length === 0) return <StatePanel kind="empty" title="No open position to exit" />
  return (
    <div className="space-y-3">
      <div className="text-sm">
        <label htmlFor="ticket-position">Position</label>
        <select
          id="ticket-position"
          name="position"
          className={input}
          value={position?.trade_id ?? ''}
          aria-invalid={error ? true : undefined}
          aria-describedby={error && 'ticket-position-error'}
          onChange={({ target }) => onSelect(target.value)}
        >
          <option value="" disabled>Select a position</option>
          {portfolio.positions.map(({ trade_id, symbol, segment, state, open_qty }) => (
            <option key={trade_id} value={trade_id}>{`${symbol} · ${SEGMENTS[segment]} · ${count(open_qty)} shares · ${trade_id}${state === 'unresolved' ? ' · unresolved' : ''}`}</option>
          ))}
        </select>
        {error && <ErrorText id="ticket-position-error">{error}</ErrorText>}
      </div>
      {position && (
        <Facts
          items={[
            ['Quantity to sell', `${count(position.open_qty)}, the whole position`],
            ['Average entry', <Amount value={position.average_entry} />],
            ['Last known price', <Amount value={position.mark} />],
            ['Price time', position.mark_at ? timeText(position.mark_at) : 'Unavailable'],
          ]}
        />
      )}
    </div>
  )
}
