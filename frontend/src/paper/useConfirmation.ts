import { useLayoutEffect, useRef, useState } from 'react'
import type { Client } from '../api/client'
import type { Failure } from '../api/errors'
import type { Schemas } from '../api/operations'
import { toFailure } from '../dashboard/useRequest'

/** One explicit confirmation of one preview. The key never changes, so repeating it cannot order twice. */
type Confirmation = {
  previewId: string
  key: string
  summary: string
  /** Set by the reader's first repeat and never unset. From then on one refusal settles nothing. */
  repeated: boolean
}

export type Outcome = { confirmation: Confirmation } & (
  | { phase: 'sending' }
  | { phase: 'done'; receipt: Schemas['Receipt'] }
  /** The server answered, and this confirmation placed nothing. */
  | { phase: 'refused'; failure: Failure }
  /** It may have been placed. The failure is missing when the page was left before an answer came. */
  | { phase: 'unknown'; failure?: Failure }
)

/**
 * What a client still has to be told: a confirmation without a certain answer, as unknown, or the
 * answer that settled it, until a screen has shown that. It outlives the screen, so that leaving the
 * page loses neither the key nor the answer. In memory only, and gone with the client.
 */
const kept = new WeakMap<Client, Outcome>()

/** The mounted screens. The answer to a confirmation can arrive after the screen that sent it is gone. */
const screens = new Set<(from: Client, settled: Outcome) => void>()

export function useConfirmation(client: Client, onReceipt: () => void) {
  // Only read here: React may draw a screen twice, or throw the drawing away.
  const [outcome, setOutcome] = useState<Outcome | null>(() => kept.get(client) ?? null)
  // The same value without waiting for a render, which is too late for the second click of a double click.
  const current = useRef(outcome)
  const show = (next: Outcome | null) => {
    current.current = next
    setOutcome(next)
  }

  // Layout effects run only for a screen that is really shown.
  useLayoutEffect(() => {
    if (outcome && outcome.phase !== 'unknown' && kept.get(client) === outcome) kept.delete(client)
  }, [client, outcome])

  useLayoutEffect(() => {
    const listen = (from: Client, settled: Outcome) => {
      const shown = current.current
      if (from !== client || shown?.confirmation !== settled.confirmation || shown.phase === 'done') return
      show(settled)
      if (settled.phase === 'done') onReceipt()
    }
    screens.add(listen)
    // An answer can arrive between drawing this screen and listening.
    const missed = kept.get(client)
    if (missed && missed.phase !== 'unknown') listen(client, missed)
    return () => void screens.delete(listen)
  })

  async function send(confirmation: Confirmation) {
    kept.set(client, { phase: 'unknown', confirmation })
    show({ phase: 'sending', confirmation })
    const publish = (settled: Outcome) => {
      // A late answer to an older confirmation must not settle a newer one.
      if (kept.get(client)?.confirmation === confirmation) kept.set(client, settled)
      screens.forEach((listen) => listen(client, settled))
    }
    try {
      const { data: receipt } = await client.request('createPaperOrder', {
        header: { 'Idempotency-Key': confirmation.key },
        body: { preview_id: confirmation.previewId, confirmed: true },
      })
      publish({ phase: 'done', confirmation, receipt })
    } catch (error) {
      // Another attempt with the same key already settled it.
      const open = kept.get(client)
      if (open?.confirmation !== confirmation || open.phase !== 'unknown') return
      const failure = toFailure(error)
      // The server looks up a stored receipt before it answers 409. Any other refusal, such as a
      // 401, is only about its own attempt, so it settles nothing once there was more than one.
      const conflict = failure.kind === 'api' && failure.status === 409
      if (conflict || (!failure.outcomeUnknown && !confirmation.repeated)) publish({ phase: 'refused', confirmation, failure })
      else show({ phase: 'unknown', confirmation, failure })
    }
  }

  return {
    outcome,
    /** Call it from an explicit click only. */
    confirm: (previewId: string, summary: string) => {
      const phase = current.current?.phase
      if (phase === 'sending' || phase === 'unknown') return
      // Another open screen may have sent an order that is not settled yet.
      const open = kept.get(client)
      if (open?.phase === 'unknown') return show(open)
      void send({ previewId, summary, key: crypto.randomUUID(), repeated: false })
    },
    repeat: () => {
      if (current.current?.phase !== 'unknown') return
      const { confirmation } = current.current
      confirmation.repeated = true
      void send(confirmation)
    },
    /** Never forgets an order that may have been placed. */
    clear: () => {
      const phase = current.current?.phase
      if (phase !== 'sending' && phase !== 'unknown') show(null)
    },
  }
}
