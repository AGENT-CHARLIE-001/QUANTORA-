import { act, renderHook } from '@testing-library/react'
import { expect, test } from 'vitest'
import { ApiError } from '../../src/api/errors'
import { createConfirmations } from '../../src/paper/useConfirmation'
import { serve } from '../dashboard/support'

// The screens hide the buttons in these states. The rules hold without them, for a click that comes too early.
const failWith = (status: number, code: string) => () =>
  Promise.reject(
    new ApiError({
      kind: 'api', message: 'Refused.', outcomeUnknown: status >= 500, code, retryable: false, traceId: 'tr_1', fields: [],
      retryAfterSeconds: null, status, requestId: null,
    }),
  )
async function confirmed(send: () => Promise<never>, repeatable?: boolean) {
  let sent = 0
  const { client } = serve()
  const commands = createConfirmations<string, never>(() => {
    sent += 1
    return send()
  }, repeatable)
  const { result } = renderHook(() => commands.useConfirmation(client, () => {}))
  await act(async () => result.current.confirm('first'))
  expect(result.current.outcome?.phase).toBe('unknown')
  expect(commands.unsettled(client)).toBe('first')
  return { result, client, commands, count: () => sent }
}

test('a key conflict is never repeated', async () => {
  const { result, count } = await confirmed(failWith(409, 'IDEMPOTENCY_CONFLICT'))
  await act(async () => result.current.repeat())
  expect(count()).toBe(1)
})

test('a command that can be repeated is not let go of', async () => {
  const { result } = await confirmed(failWith(500, 'INTERNAL'))
  act(() => result.current.release())
  expect(result.current.outcome?.phase).toBe('unknown')
  expect(result.current.released).toBeNull()
})

test('a command without a key is never repeated, and can be let go of with its warning', async () => {
  const { result, client, commands, count } = await confirmed(failWith(500, 'INTERNAL'), false)
  await act(async () => result.current.repeat())
  expect(count()).toBe(1)
  act(() => result.current.release())
  expect(result.current.outcome).toBeNull()
  expect(result.current.released?.confirmation.command).toBe('first')
  expect(commands.unsettled(client)).toBe('first')
  act(() => result.current.clear())
  expect(result.current.released?.confirmation.command).toBe('first')
})
