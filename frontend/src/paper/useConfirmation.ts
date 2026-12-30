import { useRef, useState } from 'react'
import type { Client } from '../api/client'
import type { Failure } from '../api/errors'
import type { Schemas } from '../api/operations'
import { toFailure } from '../dashboard/useRequest'

/** One explicit confirmation of one preview. The key never changes, so repeating it cannot order twice. */
type Confirmation = { previewId: string; key: string; summary: string }

export type Outcome = { confirmation: Confirmation } & (
  | { phase: 'sending' }
  | { phase: 'done'; receipt: Schemas['Receipt'] }
  /** The server answered, and this confirmation placed nothing. */
  | { phase: 'refused'; failure: Failure }
  /** It may have been placed. The failure is missing when the page was left before an answer came. */
  | { phase: 'unknown'; failure?: Failure }
)

/**
 * Confirmations without a certain answer. They outlive the screen, so that leaving the page does
 * not lose the only key that can settle them. In memory only, and gone with the client.
 */
const unsettled = new WeakMap<Client, Confirmation>()

export function useConfirmation(client: Client, onReceipt: () => void) {
  const [outcome, setOutcome] = useState<Outcome | null>(() => {
    const confirmation = unsettled.get(client)
    return confirmation ? { phase: 'unknown', confirmation } : null
  })
  // State changes too late to stop the second click of a double click.
  const busy = useRef(false)

  async function send(confirmation: Confirmation) {
    if (busy.current) return
    busy.current = true
    const repeated = unsettled.has(client)
    unsettled.set(client, confirmation)
    setOutcome({ phase: 'sending', confirmation })
    // A late answer to an earlier screen must not settle a newer confirmation.
    const settle = () => unsettled.get(client) === confirmation && unsettled.delete(client)
    try {
      const { data: receipt } = await client.request('createPaperOrder', {
        header: { 'Idempotency-Key': confirmation.key },
        body: { preview_id: confirmation.previewId, confirmed: true },
      })
      settle()
      setOutcome({ phase: 'done', confirmation, receipt })
      onReceipt()
    } catch (error) {
      const failure = toFailure(error)
      // The server looks up a stored receipt before it answers 409. Any other refusal of a repeat,
      // such as a 401, says nothing about the first attempt.
      const settled = !failure.outcomeUnknown && (!repeated || (failure.kind === 'api' && failure.status === 409))
      if (settled) settle()
      setOutcome({ phase: settled ? 'refused' : 'unknown', confirmation, failure })
    } finally {
      busy.current = false
    }
  }

  return {
    outcome,
    /** Call it from an explicit click only. */
    confirm: (previewId: string, summary: string) => send({ previewId, summary, key: crypto.randomUUID() }),
    repeat: () => {
      if (outcome?.phase === 'unknown') void send(outcome.confirmation)
    },
    /** Never forgets an order that may have been placed. */
    clear: () => setOutcome((now) => (now?.phase === 'sending' || now?.phase === 'unknown' ? now : null)),
  }
}
