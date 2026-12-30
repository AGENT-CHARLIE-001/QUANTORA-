import { expect, test } from 'vitest'
import type { Client, Credential } from '../../src/api/client'
import type { Failure } from '../../src/api/errors'
import type { Schemas } from '../../src/api/operations'

// Never called. The type check fails if any of these mistakes starts to compile.
export async function mistakes(client: Client, report: Schemas['Report'], failure: Failure) {
  const path = { id: 'inv_001' }
  const header = { 'Idempotency-Key': 'intent-0123456789abcdef' }
  // @ts-expect-error unknown operation
  await client.request('getBalance')
  // @ts-expect-error missing path
  await client.request('getInvestigation')
  // @ts-expect-error wrong path parameter
  await client.request('getInvestigation', { path: { trade: 'Q-001' } })
  // @ts-expect-error missing body
  await client.request('createInvestigation')
  // @ts-expect-error body of another operation
  await client.request('createPaperOrder', { header, body: { question: 'Why?' } })
  // @ts-expect-error a body where the contract has none
  await client.request('cancelInvestigation', { path, body: {} })
  // @ts-expect-error missing idempotency key
  await client.request('createPaperOrder', { body: { preview_id: 'pv_007', confirmed: true } })
  // @ts-expect-error unconfirmed order
  await client.request('createPaperOrder', { header, body: { preview_id: 'pv_007', confirmed: false } })
  // @ts-expect-error unknown query parameter
  await client.request('listTrades', { query: { owner: 'someone' } })

  const range = { instrument_id: 'sim_abc', from_date: '2026-12-10', to_date: '2026-12-15' }
  const { bars, series } = (await client.request('listCandles', { query: { ...range, interval: '1d' } })).data
  // @ts-expect-error missing query
  await client.request('listCandles')
  // @ts-expect-error missing interval
  await client.request('listCandles', { query: range })
  // @ts-expect-error unknown interval
  await client.request('listCandles', { query: { ...range, interval: '5m' } })
  // @ts-expect-error the server chooses the provider
  await client.request('listCandles', { query: { ...range, interval: '1d', provider: 'fixture-a' } })
  // @ts-expect-error a price is not a number
  const close: number = bars[0]!.close
  // @ts-expect-error a series can be unavailable
  series.provenance

  const entry = { instrument_id: 'sim_abc', segment: 'intraday', side: 'buy', quantity: 100 } as const
  await client.request('createPaperPreview', { body: { ...entry, stop: '190.00' } })
  // @ts-expect-error money as a number
  await client.request('createPaperPreview', { body: { ...entry, stop: 190 } })

  const { data } = await client.request('getPortfolio')
  // @ts-expect-error a total can be null
  data.equity.length
  // @ts-expect-error money is not a number
  const cash: number = data.cash
  // @ts-expect-error only a report has findings
  ;(await client.request('getInvestigation', { path })).data.findings
  // @ts-expect-error a section can be absent
  report.workflow_results.F01.gross_pnl
  // @ts-expect-error only a server error has a code
  failure.code
  // @ts-expect-error one credential, never both
  const both: Credential = { bearer: 'a', apiKey: 'b' }
  return [cash, close, both]
}

test('the mistakes above are checked by npm run typecheck', () => {
  expect(mistakes).toBeTypeOf('function')
})
