// SPDX-License-Identifier: AGPL-3.0-only
import type {ApiResult, SendEvent} from '@/types'

export class ApiError extends Error {
  constructor(message: string, readonly status?: number) {
    super(message)
    this.name = 'ApiError'
  }
}

async function parseJson<T>(response: Response): Promise<T> {
  let data: T
  try {
    data = await response.json() as T
  } catch {
    throw new ApiError(`服务端返回了无法解析的响应 (HTTP ${response.status})`, response.status)
  }
  if (!response.ok || ((data as ApiResult)?.ok === false)) {
    throw new ApiError((data as ApiResult)?.error || `HTTP ${response.status}`, response.status)
  }
  return data
}

export async function getJson<T>(url: string, init?: RequestInit): Promise<T> {
  return parseJson<T>(await fetch(url, init))
}

export async function postJson<T = ApiResult>(url: string, body: unknown, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers)
  headers.set('Content-Type', 'application/json')
  return parseJson<T>(await fetch(url, {
    ...init,
    method: 'POST',
    headers,
    body: JSON.stringify(body),
  }))
}

function parseSseBlock(block: string): SendEvent | null {
  const payload = block
    .split(/\r?\n/)
    .filter(line => line.startsWith('data:'))
    .map(line => line.slice(5).trimStart())
    .join('\n')
  if (!payload) return null
  return JSON.parse(payload) as SendEvent
}

export async function streamSession(
  id: string,
  content: string,
  signal: AbortSignal,
  onEvent: (event: SendEvent) => void,
): Promise<number> {
  const response = await fetch('/api/send', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({id, text: content}),
    signal,
  })
  if (!response.body) throw new ApiError('响应正文不可读取', response.status)

  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  while (true) {
    const {done, value} = await reader.read()
    buffer += decoder.decode(value || new Uint8Array(), {stream: !done})
    let match: RegExpExecArray | null
    const separator = /\r?\n\r?\n/g
    while ((match = separator.exec(buffer)) !== null) {
      const block = buffer.slice(0, match.index).trim()
      buffer = buffer.slice(match.index + match[0].length)
      separator.lastIndex = 0
      const event = parseSseBlock(block)
      if (event) onEvent(event)
    }
    if (done) break
  }
  const tail = parseSseBlock(buffer.trim())
  if (tail) onEvent(tail)
  return response.status
}

export function downloadText(content: string, filename: string, type = 'application/json'): void {
  const url = URL.createObjectURL(new Blob([content], {type}))
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  link.click()
  URL.revokeObjectURL(url)
}
