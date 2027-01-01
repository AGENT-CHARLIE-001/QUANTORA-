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
  /** An unsettled confirmation that the reader has let go of. It blocks nothing, and its warning stays. */
  const released = new WeakMap<Client, State>()

  /** The mounted screens. The answer to a confirmation can arrive after the screen that sent it is gone. */
  const screens = new Set<(from: Client, next: State) => void>()
  const watchers = new Set<() => void>()
  const subscribe = (watcher: () => void) => {
    watchers.add(watcher)
    return () => void watchers.delete(watcher)
  }
  const store = (map: WeakMap<Client, State>, client: Client, next: State | null) => {
    if (next) map.set(client, next)
    else map.delete(client)
    watchers.forEach((watcher) => watcher())
  }

  /** What may have taken effect without the reader knowing, or null. */
  const unsettled = (client: Client): Command | null =>
    [kept.get(client), released.get(client)].find((entry) => entry?.phase === 'unknown')?.confirmation.command ?? null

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
      store(kept, client, { phase: 'unknown', confirmation })
      show({ phase: 'sending', confirmation })
      /** Where this confirmation is now, or null when it was settled and forgotten. */
      const place = () => [kept, released].find((map) => map.get(client)?.confirmation === confirmation)
      const publish = (next: State) => {
        // A late answer to an older confirmation must not settle a newer one.
        const map = place()
        if (map) store(map, client, next)
        // A receipt shows the state of the account after it, so an older warning has done its work.
        if (map === kept && next.phase === 'done') store(released, client, null)
        screens.forEach((listen) => listen(client, next))
      }
      try {
        publish({ phase: 'done', confirmation, receipt: await send(client, confirmation.command, confirmation.key) })
      } catch (error) {
        // Another attempt with the same key already settled it.
        if (place()?.get(client)?.phase !== 'unknown') return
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
      released: useSyncExternalStore(subscribe, () => released.get(client) ?? null),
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
        store(released, client, open)
        store(kept, client, null)
        show(null)
      },
      /** The reader moves on. Never forgets a command that may have taken effect. */
      clear: () => {
        const phase = current.current?.phase
        if (phase === 'sending' || phase === 'unknown') return
        if (kept.get(client)?.phase !== 'unknown') store(kept, client, null)
        if (released.get(client)?.phase !== 'unknown') store(released, client, null)
        show(null)
      },
    }
  }

  return { useConfirmation, unsettled, subscribe }
}
