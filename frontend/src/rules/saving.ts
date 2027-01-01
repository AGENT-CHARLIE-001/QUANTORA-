import type { Client } from '../api/client'
import type { Schemas } from '../api/operations'
import { toFailure } from '../dashboard/useRequest'
import { createConfirmations } from '../paper/useConfirmation'

/** The version in the last 201, per client and in memory only. Forgotten as soon as it may be out of date. */
export const savedVersion = new WeakMap<Client, number>()

/** POST /rules has no idempotency key, so nothing is ever repeated. The reader confirms a new command. */
export const ruleSaves = createConfirmations<Schemas['RuleCommand'], Schemas['RuleVersion']>(async (client, body) => {
  try {
    const { data } = await client.request('createRuleVersion', { body })
    savedVersion.set(client, data.version)
    return data
  } catch (error) {
    const failure = toFailure(error)
    if (failure.outcomeUnknown || (failure.kind === 'api' && failure.status === 409)) savedVersion.delete(client)
    throw error
  }
}, false)
