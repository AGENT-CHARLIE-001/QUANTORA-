import type { Schemas } from '../api/operations'
import { createConfirmations } from './useConfirmation'
import type { Outcome } from './useConfirmation'

export type PaperCommand = { summary: string } & ({ kind: 'order'; previewId: string } | { kind: 'advance'; body: Schemas['Advance'] })
export type PaperReceipt = Schemas['Receipt'] | Schemas['Advanced']
export type PaperOutcome = Outcome<PaperCommand, PaperReceipt>

/** Orders and clock moves share one place per client, so that two uncertain ones never overlap. */
export const paper = createConfirmations<PaperCommand, PaperReceipt>(async (client, command, key) => {
  const header = { 'Idempotency-Key': key }
  const { data } =
    command.kind === 'order'
      ? await client.request('createPaperOrder', { header, body: { preview_id: command.previewId, confirmed: true } })
      : await client.request('advancePaperClock', { header, body: command.body })
  return data
})
