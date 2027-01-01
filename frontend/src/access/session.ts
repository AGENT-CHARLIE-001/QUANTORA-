import { createClient } from '../api/client'
import type { Client, ClientOptions } from '../api/client'
import { paper } from '../paper/commands'
import { ruleSaves } from '../rules/saving'

export type Unsettled = 'order' | 'advance' | 'rules'
export type SignedIn = { client: Client; id: number }
/** Why the last sign-in ended, and which commands of it had no certain answer then. */
export type Ended = { reason: 'expired' | 'refused' | 'left'; client: Client; unsettled: Unsettled[] }
export type SessionState = { signedIn: SignedIn | null; ended: Ended | null }

/** The longest delay a browser timer takes. A longer one would fire at once. */
const MAX_DELAY_MS = 2 ** 31 - 1

/** The kinds of command that may have taken effect without an answer, each once. */
export function unsettledFor(client: Client): Unsettled[] {
  const kinds = [...paper.unsettled(client).map(({ kind }) => kind), ...ruleSaves.unsettled(client).map(() => 'rules' as const)]
  return [...new Set(kinds)]
}

/**
 * Who is signed in. The token lives in this closure and nowhere else. Each login name keeps its own
 * client until the page is closed, because unsettled commands and their keys belong to a client.
 */
export function createSession({ baseUrl, fetch: send = globalThis.fetch }: Pick<ClientOptions, 'baseUrl' | 'fetch'> = {}) {
  const known = new Map<string, SignedIn>()
  let clients = 0
  let token: { client: Client; bearer: string; until: number; timer: ReturnType<typeof setTimeout> } | null = null
  let state: SessionState = { signedIn: null, ended: null }
  const watchers = new Set<() => void>()
  const change = (next: SessionState) => {
    state = next
    watchers.forEach((watcher) => watcher())
  }

  function end(reason: Ended['reason']) {
    if (!token) return
    const { client, timer } = token
    clearTimeout(timer)
    token = null
    change({ signedIn: null, ended: { reason, client, unsettled: unsettledFor(client) } })
  }

  function newClient(): Client {
    const client: Client = createClient({
      baseUrl,
      credential: () => {
        if (token?.client === client && performance.now() >= token.until) end('expired')
        // The client turns this into "Sign in first". Another client's token is never lent.
        if (token?.client !== client) throw new Error('Not signed in')
        return { bearer: token.bearer }
      },
      fetch: async (input, init) => {
        const response = await send(input, init)
        // Only a refusal of the token in use ends the session. An older request can still be refused later.
        const sent = new Headers(init?.headers).get('Authorization')
        if (response.status === 401 && token && sent === `Bearer ${token.bearer}`) end('refused')
        return response
      },
    })
    return client
  }

  return {
    getState: () => state,
    subscribe: (watcher: () => void) => {
      watchers.add(watcher)
      return () => void watchers.delete(watcher)
    },
    /** Throws an ApiError when it fails. Nothing is sent twice. */
    async signIn(login: string, password: string) {
      // The server compares login names this way too, so one person gets one client.
      const name = login.trim().toLowerCase()
      const signedIn = known.get(name) ?? { client: newClient(), id: clients++ }
      // Counted from before the request, which is the safe side.
      const sentAt = performance.now()
      const { data } = await signedIn.client.request('createToken', { body: { login, password } })
      if (token) clearTimeout(token.timer)
      known.set(name, signedIn)
      const until = sentAt + data.expires_in * 1000
      const timer = setTimeout(() => end('expired'), Math.min(Math.max(until - performance.now(), 0), MAX_DELAY_MS))
      token = { client: signedIn.client, bearer: data.access_token, until, timer }
      change({ signedIn, ended: null })
    },
    /**
     * Use the SignOut button, which asks first. Unsettled commands stay under their login name unless
     * the reader agreed to drop them. Then the name gets a new client next time.
     */
    signOut(drop = false) {
      const client = token?.client
      end('left')
      if (!drop || !client) return
      known.forEach((entry, name) => entry.client === client && known.delete(name))
      change({ signedIn: null, ended: { reason: 'left', client, unsettled: [] } })
    },
  }
}

export type Session = ReturnType<typeof createSession>
