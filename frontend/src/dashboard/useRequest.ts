import { useEffect, useState } from 'react'
import { ApiError } from '../api/errors'
import type { Failure } from '../api/errors'

export type Load<T> =
  | { state: 'idle' }
  | { state: 'loading' }
  | { state: 'failed'; failure: Failure }
  | { state: 'ready'; data: T }

export type Read<T> = (signal: AbortSignal) => Promise<{ data: T }>

export function toFailure(error: unknown): Failure {
  if (error instanceof ApiError) return error.failure
  // Never the original text, which could quote private input.
  return { kind: 'network', message: 'Something went wrong in this page.', outcomeUnknown: true }
}

/**
 * Runs a read whenever `read` changes, so memoise it. The older request is aborted, and an answer
 * is only returned while the read that asked for it is still the current one. Nothing is retried.
 */
export function useRequest<T>(read: Read<T> | null): Load<T> {
  const [settled, setSettled] = useState<{ read: Read<T>; load: Load<T> }>()
  useEffect(() => {
    if (!read) return
    const controller = new AbortController()
    const settle = (load: Load<T>) => {
      if (!controller.signal.aborted) setSettled({ read, load })
    }
    read(controller.signal).then(
      ({ data }) => settle({ state: 'ready', data }),
      (error: unknown) => settle({ state: 'failed', failure: toFailure(error) }),
    )
    return () => controller.abort()
  }, [read])
  if (!read) return { state: 'idle' }
  return settled?.read === read ? settled.load : { state: 'loading' }
}
