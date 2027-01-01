import { useLayoutEffect, useRef, useState, useSyncExternalStore } from 'react'
import type { Client } from '../api/client'
import type { Failure } from '../api/errors'
import { toFailure } from '../dashboard/useRequest'

/** One explicit confirmation of one command. Key and command never change, so repeating it cannot act twice. */
export type Confirmation<Command> = {
  command: Command
  key: string
  /** Set by the reader's first repeat and never unset. From then on one refusal settles nothing. */
  repeated: boolean
  /** The server knows this key with other contents. Only a receipt can settle that, and a repeat cannot bring one. */
  conflict: boolean
}

export type Outcome<Command, Receipt> = { confirmation: Confirmation<Command> } & (
  | { phase: 'sending' }
  | { phase: 'done'; receipt: Receipt }
  /** The server answered, and this confirmation changed nothing. */
  | { phase: 'refused'; failure: Failure }
  /** It may have taken effect. The failure is missing when the page was left before an answer came. */
  | { phase: 'unknown'; failure?: Failure }
)

/**
 * Confirmations of one kind of write. Everything is kept in memory only and belongs to a client, so
 * it survives leaving the page and signing in again, and is never shown under another client.
 */
export function createConfirmations<Command, Receipt>(
  send: (client: Client, command: Command, key: string) => Promise<Receipt>,
  /** False when the command has no idempotency key. Then the reader lets go and confirms a new one. */
  repeatable = true,
) {
  type State = Outcome<Command, Receipt>

  /** The unsettled confirmation of a client, as unknown, or its answer until the reader's next command. */
  const kept = new WeakMap<Client, State>()
  /** Unsettled confirmations that the reader has let go of, oldest first. They block nothing, and every warning stays. */
  const released = new WeakMap<Client, readonly State[]>()
  const NONE: readonly State[] = []

  /** The mounted screens. The answer to a confirmation can arrive after the screen that sent it is gone. */
  const screens = new Set<(from: Client, next: State) => void>()
  const watchers = new Set<() => void>()
  const subscribe = (watcher: () => void) => {
    watchers.add(watcher)
    return () => void watchers.delete(watcher)
  }
  const changed = () => watchers.forEach((watcher) => watcher())
  const keep = (client: Client, next: State | null) => {
    if (next) kept.set(client, next)
    else kept.delete(client)
    changed()
  }
  const earlier = (client: Client) => released.get(client) ?? NONE
  const keepEarlier = (client: Client, next: readonly State[]) => {
    released.set(client, next.length ? next : NONE)
    changed()
  }

  /** Everything that may have taken effect without the reader knowing, oldest first. */
  const unsettled = (client: Client): Command[] =>
    [...earlier(client), kept.get(client)].flatMap((entry) => (entry?.phase === 'unknown' ? [entry.confirmation.command] : []))

  function useConfirmation(client: Client, onReceipt: (receipt: Receipt) => void) {
    const [outcome, setOutcome] = useState<State | null>(() => kept.get(client) ?? null)
    // The same value without waiting for a render, which is too late for the second click of a double click.
    const current = useRef(outcome)
    const show = (next: State | null) => {
      current.current = next
      setOutcome(next)
    }

    useLayoutEffect(() => {
      const listen = (from: Client, next: State) => {
        const shown = current.current
        // A receipt is final.
        if (from !== client || shown?.confirmation !== next.confirmation || shown.phase === 'done') return
        // One uncertain attempt says nothing about the attempt that this screen is waiting for.
        if (next.phase === 'unknown' && shown.phase === 'sending') return
        show(next)
        if (next.phase === 'done') onReceipt(next.receipt)
      }
      screens.add(listen)
      // An answer can arrive between drawing this screen and listening.
      const missed = kept.get(client)
      if (missed && missed !== current.current) listen(client, missed)
      return () => void screens.delete(listen)
    })

    async function attempt(confirmation: Confirmation<Command>) {
      keep(client, { phase: 'unknown', confirmation })
      show({ phase: 'sending', confirmation })
      const own = (entry: State | undefined) => entry?.confirmation === confirmation
      const publish = (next: State) => {
        // A late answer to an older confirmation must not settle a newer one.
        if (own(kept.get(client))) {
          keep(client, next)
          // The reminders end here. That does not settle the earlier commands, and no text may say so.
          if (next.phase === 'done') keepEarlier(client, NONE)
        } else if (earlier(client).some(own)) {
          keepEarlier(client, earlier(client).map((entry) => (own(entry) ? next : entry)))
        }
        screens.forEach((listen) => listen(client, next))
      }
      try {
        publish({ phase: 'done', confirmation, receipt: await send(client, confirmation.command, confirmation.key) })
      } catch (error) {
        // Another attempt with the same key already settled it.
        if ([kept.get(client), ...earlier(client)].find(own)?.phase !== 'unknown') return
        const failure = toFailure(error)
        const answered409 = failure.kind === 'api' && failure.status === 409
        if (answered409 && failure.code === 'IDEMPOTENCY_CONFLICT') confirmation.conflict = true
        // The server looks up a stored receipt before it answers any other 409. Any other refusal, such
        // as a 401, is only about its own attempt, so it settles nothing once there was more than one.
        if (!confirmation.conflict && (answered409 || (!failure.outcomeUnknown && !confirmation.repeated))) {
          publish({ phase: 'refused', confirmation, failure })
        } else {
          const unknown: State = { phase: 'unknown', confirmation, failure }
          if (current.current?.confirmation === confirmation) show(unknown)
          publish(unknown)
        }
      }
    }

    return {
      outcome,
      released: useSyncExternalStore(subscribe, () => earlier(client)),
      /** Call it from an explicit click only. */
      confirm: (command: Command) => {
        const phase = current.current?.phase
        if (phase === 'sending' || phase === 'unknown') return
        // Another open screen may have sent a command that is not settled yet.
        const open = kept.get(client)
        if (open?.phase === 'unknown') return show(open)
        void attempt({ command, key: crypto.randomUUID(), repeated: false, conflict: false })
      },
      repeat: () => {
        if (current.current?.phase !== 'unknown') return
        const { confirmation } = current.current
        if (!repeatable || confirmation.conflict) return
        confirmation.repeated = true
        void attempt(confirmation)
      },
      /** Lets go of a confirmation that no repeat can settle. Sends nothing and keeps the warning. */
      release: () => {
        const open = current.current
        if (open?.phase !== 'unknown' || (repeatable && !open.confirmation.conflict)) return
        keepEarlier(client, [...earlier(client), open])
        keep(client, null)
        show(null)
      },
      /** The reader moves on. Never forgets a command that may have taken effect. */
      clear: () => {
        const phase = current.current?.phase
        if (phase === 'sending' || phase === 'unknown') return
        if (kept.get(client)?.phase !== 'unknown') keep(client, null)
        keepEarlier(client, earlier(client).filter((entry) => entry.phase === 'unknown'))
        show(null)
      },
    }
  }

  return { useConfirmation, unsettled, subscribe }
}
