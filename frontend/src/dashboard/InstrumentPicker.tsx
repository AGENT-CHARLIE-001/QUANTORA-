import { useMemo, useState } from 'react'
import type { Client } from '../api/client'
import type { Schemas } from '../api/operations'
import { StatePanel } from '../shell/StatePanel'
import { button, FailureNotice, input } from './parts'
import { useRequest } from './useRequest'

export type Chosen = Pick<Schemas['Instrument'], 'instrument_id' | 'symbol'>

/** Search by the start of the symbol, then choose. Mount it outside any other form. */
export function InstrumentPicker({
  client, version, chosen, onChoose,
}: {
  client: Client
  /** Changing it reads the list again. */
  version: number
  chosen: Chosen | null
  onChoose: (instrument: Chosen, replayAt: string) => void
}) {
  const [prefix, setPrefix] = useState('')
  const [problem, setProblem] = useState('')
  const list = useRequest(
    useMemo(
      () => (signal: AbortSignal) =>
        // An empty prefix is a 422, so it is left out.
        client.request('listInstruments', { signal, query: prefix ? { symbol_prefix: prefix } : {} }),
      [client, prefix, version],
    ),
  )
  const items = list.state === 'ready' ? list.data.items : []
  const unlisted = chosen && !items.some(({ instrument_id }) => instrument_id === chosen.instrument_id) ? chosen : null

  return (
    <div className="space-y-3">
      <div className="grid items-end gap-3 @lg:grid-cols-2">
        <form
          role="search"
          className="flex items-end gap-2"
          onSubmit={(event) => {
            event.preventDefault()
            const text = String(new FormData(event.currentTarget).get('prefix')).trim()
            setProblem(/\s/.test(text) ? 'A symbol has no spaces.' : '')
            if (!/\s/.test(text)) setPrefix(text)
          }}
        >
          <label className="min-w-0 flex-1 text-sm">
            Symbol starts with
            <input name="prefix" type="search" maxLength={32} autoComplete="off" spellCheck={false} className={input} />
          </label>
          <button type="submit" className={button}>Search</button>
        </form>
        <label className="text-sm">
          Instrument
          <select
            className={input}
            disabled={list.state !== 'ready'}
            value={chosen?.instrument_id ?? ''}
            onChange={({ target }) => {
              const next = items.find(({ instrument_id }) => instrument_id === target.value)
              if (next && list.state === 'ready') onChoose(next, list.data.replay_at)
            }}
          >
            <option value="" disabled>{list.state === 'loading' ? 'Loading instruments' : 'Select an instrument'}</option>
            {unlisted && <option value={unlisted.instrument_id}>{`${unlisted.symbol} · ${unlisted.instrument_id}`}</option>}
            {items.map(({ instrument_id, exchange, symbol }) => (
              <option key={instrument_id} value={instrument_id}>{`${symbol} · ${exchange} · ${instrument_id}`}</option>
            ))}
          </select>
        </label>
      </div>
      <p className="text-sm text-muted">Upper and lower case matter in the search.</p>
      {problem && <p role="alert" className="font-semibold">{problem}</p>}
      {list.state === 'failed' && (
        <FailureNotice failure={list.failure} title="Instruments cannot be listed">
          {list.failure.kind === 'api' && list.failure.fields.some(({ code }) => code === 'out_of_range') && (
            <p>Too many instruments match. Type more characters of the symbol.</p>
          )}
        </FailureNotice>
      )}
      {list.state === 'ready' && items.length === 0 && (
        <StatePanel kind="empty" title="No instrument matches">
          {prefix ? 'Try a shorter start of the symbol.' : 'This dataset has no instrument at the replay time.'}
        </StatePanel>
      )}
    </div>
  )
}
