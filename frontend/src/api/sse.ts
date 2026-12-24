/** One Server-Sent Event, before its JSON is parsed. */
export interface ServerSentEvent {
  event: string
  data: string
}

/** The connection was lost, or stayed silent for too long. */
export class StreamInterruptedError extends Error {
  constructor() {
    super('The connection was interrupted.')
    this.name = 'StreamInterruptedError'
  }
}

/**
 * Read Server-Sent Events from a fetch response, one at a time.
 *
 * The browser's own EventSource cannot be used: it can neither POST nor send
 * the Authorization header. The format is simple: "event:" and "data:" lines,
 * a blank line after each event, and lines starting with ":" as keep-alives.
 *
 * A network chunk may end anywhere, even inside a character, so text is kept
 * in a buffer until the blank line arrives.
 */
export async function* readSse(
  body: ReadableStream<Uint8Array>,
  idleTimeoutMs: number,
): AsyncGenerator<ServerSentEvent> {
  const reader = body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  try {
    while (true) {
      const { done, value } = await readWithTimeout(reader, idleTimeoutMs)
      if (done) return
      buffer = (buffer + decoder.decode(value, { stream: true })).replaceAll('\r\n', '\n')
      const blocks = buffer.split('\n\n')
      buffer = blocks.pop() ?? '' // the last piece is not complete yet
      for (const block of blocks) {
        const event = parseBlock(block)
        if (event) yield event
      }
    }
  } finally {
    reader.cancel().catch(() => undefined) // closes the connection if it is still open
  }
}

function parseBlock(block: string): ServerSentEvent | null {
  let event = 'message'
  const data: string[] = []
  for (const line of block.split('\n')) {
    if (line.startsWith('event:')) event = line.slice('event:'.length).trim()
    if (line.startsWith('data:')) data.push(line.slice('data:'.length).replace(/^ /, ''))
  }
  return data.length > 0 ? { event, data: data.join('\n') } : null
}

async function readWithTimeout(reader: ReadableStreamDefaultReader<Uint8Array>, ms: number) {
  let timer: ReturnType<typeof setTimeout> | undefined
  const silence = new Promise<never>((_resolve, reject) => {
    timer = setTimeout(() => reject(new StreamInterruptedError()), ms)
  })
  try {
    return await Promise.race([reader.read(), silence])
  } catch {
    throw new StreamInterruptedError()
  } finally {
    clearTimeout(timer)
  }
}
