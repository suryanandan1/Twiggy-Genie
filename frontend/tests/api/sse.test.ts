import { describe, expect, it, vi } from 'vitest'

import { readSse, type ServerSentEvent, StreamInterruptedError } from '../../src/api/sse'

const bytes = (text: string) => new TextEncoder().encode(text)

function streamOf(...chunks: Uint8Array[]): ReadableStream<Uint8Array> {
  return new ReadableStream({
    start(controller) {
      for (const chunk of chunks) controller.enqueue(chunk)
      controller.close()
    },
  })
}

async function collect(stream: ReadableStream<Uint8Array>): Promise<ServerSentEvent[]> {
  const events: ServerSentEvent[] = []
  for await (const event of readSse(stream, 1000)) events.push(event)
  return events
}

describe('readSse', () => {
  it('puts events together when the network cuts them anywhere, even inside a letter', async () => {
    const text = 'event: text\ndata: {"delta":"दो डोसा ₹200"}\n\nevent: done\ndata: {}\n\n'
    const single = [...bytes(text)].map((byte) => new Uint8Array([byte]))

    expect(await collect(streamOf(...single))).toEqual([
      { event: 'text', data: '{"delta":"दो डोसा ₹200"}' },
      { event: 'done', data: '{}' },
    ])
  })

  it('skips keep-alive comments and accepts Windows line ends', async () => {
    const stream = streamOf(bytes(': keep-alive\n\nevent: text\r\ndata: a\r\ndata: b\r\n\r\n'))
    expect(await collect(stream)).toEqual([{ event: 'text', data: 'a\nb' }])
  })

  it('drops an event that was cut off in the middle', async () => {
    expect(await collect(streamOf(bytes('event: done\ndata: {"sta')))).toEqual([])
  })

  it('reports a lost connection', async () => {
    const broken = new ReadableStream<Uint8Array>({
      start: (controller) => controller.error(new TypeError('network error')),
    })
    await expect(collect(broken)).rejects.toBeInstanceOf(StreamInterruptedError)
  })

  it('gives up when the server stays silent for too long', async () => {
    vi.useFakeTimers()
    const reading = collect(new ReadableStream())
    const outcome = expect(reading).rejects.toBeInstanceOf(StreamInterruptedError)
    await vi.advanceTimersByTimeAsync(1000)
    await outcome
  })
})
