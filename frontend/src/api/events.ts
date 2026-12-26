import type { InvalidReason } from './errors'

export type Frame = { id?: string; event?: string; data: string }

/** Raised by the readers below. The transport adds the request details. */
export class UnreadableBody extends Error {
  readonly reason: InvalidReason

  constructor(reason: InvalidReason) {
    super(reason)
    this.reason = reason
  }
}

/** Decodes a body in pieces. Leaving the loop early closes the connection. */
export async function* readText(body: ReadableStream<Uint8Array>, maxBytes = Infinity) {
  const reader = body.getReader()
  const decoder = new TextDecoder('utf-8', { fatal: true })
  const decode = (bytes?: Uint8Array) => {
    try {
      return decoder.decode(bytes, { stream: bytes !== undefined })
    } catch {
      throw new UnreadableBody('encoding')
    }
  }
  let size = 0
  try {
    for (;;) {
      const { done, value } = await reader.read()
      if (done) break
      size += value.byteLength
      if (size > maxBytes) throw new UnreadableBody('too_large')
      yield decode(value)
    }
    yield decode()
  } finally {
    // Not awaited, because a stalled connection may never confirm.
    reader.cancel().catch(() => {})
  }
}

/** Splits text/event-stream into frames. A frame cut off by the end of the stream is dropped. */
export async function* readFrames(text: AsyncIterable<string>, maxLength: number): AsyncGenerator<Frame> {
  let rest = ''
  let endedWithCr = false
  let frame: Frame = { data: '' }
  const limit = (line: string) => {
    if (frame.data.length + line.length > maxLength) throw new UnreadableBody('too_large')
  }

  for await (let chunk of text) {
    if (chunk === '') continue
    // A CRLF pair can be split between two chunks.
    if (endedWithCr && chunk.startsWith('\n')) chunk = chunk.slice(1)
    endedWithCr = chunk.endsWith('\r')
    const lines = chunk.split(/\r\n|\r|\n/)
    lines[0] = rest + lines[0]
    rest = lines.pop()!

    for (const line of lines) {
      limit(line)
      if (line === '') {
        if (frame.data !== '') yield { ...frame, data: frame.data.slice(0, -1) }
        frame = { data: '' }
        continue
      }
      const colon = line.indexOf(':')
      const field = colon < 0 ? line : line.slice(0, colon)
      const value = colon < 0 ? '' : line.slice(colon + 1).replace(/^ /, '')
      if (field === 'data') frame.data += `${value}\n`
      else if (field === 'id' || field === 'event') frame[field] = value
      // Comments, which carry heartbeats, have an empty field name and are skipped.
    }
    limit(rest)
  }
}
