// SPDX-License-Identifier: AGPL-3.0-only
import {computed, reactive} from 'vue'

import {ApiError, getJson, postJson, streamSession} from '@/api/client'
import type {
  ApiResult,
  ArenaConfig,
  Message,
  Profiles,
  Session,
  SessionParams,
  StreamView,
} from '@/types'

interface ArenaState {
  sessions: Session[]
  config: ArenaConfig | null
  profiles: Profiles | null
  loading: boolean
  loadError: string
  deferredRefresh: boolean
  addCardPending: boolean
  activeSends: Map<string, AbortController>
  streams: Record<string, StreamView>
  pendingUsers: Record<string, string>
}

const state = reactive<ArenaState>({
  sessions: [],
  config: null,
  profiles: null,
  loading: true,
  loadError: '',
  deferredRefresh: false,
  addCardPending: false,
  activeSends: new Map(),
  streams: {},
  pendingUsers: {},
})

const STREAM_RENDER_INTERVAL_MS = 40
const pendingStreamDeltas = new Map<string, string[]>()
let streamFlushTimer: number | undefined

function flushQueuedStreamDeltas(): void {
  streamFlushTimer = undefined
  for (const [id, chunks] of pendingStreamDeltas) {
    pendingStreamDeltas.delete(id)
    const stream = state.streams[id]
    if (stream && chunks.length) stream.text += chunks.join('')
  }
}

function queueStreamDelta(id: string, text: string): void {
  if (!text || !state.streams[id]) return
  const chunks = pendingStreamDeltas.get(id)
  if (chunks) chunks.push(text)
  else pendingStreamDeltas.set(id, [text])
  if (streamFlushTimer === undefined) {
    streamFlushTimer = window.setTimeout(
      flushQueuedStreamDeltas,
      STREAM_RENDER_INTERVAL_MS,
    )
  }
}

function flushPendingStream(id: string): void {
  const chunks = pendingStreamDeltas.get(id)
  pendingStreamDeltas.delete(id)
  const stream = state.streams[id]
  if (stream && chunks?.length) stream.text += chunks.join('')
}

function clearPendingStream(id: string): void {
  pendingStreamDeltas.delete(id)
}

function errorText(error: unknown): string {
  return error instanceof Error ? error.message : String(error)
}

function requireConfig(): ArenaConfig {
  if (!state.config) throw new Error('配置尚未加载')
  return state.config
}

async function refresh(): Promise<void> {
  state.loading = !state.config
  state.loadError = ''
  try {
    const [sessions, config, profiles] = await Promise.all([
      getJson<Session[]>('/api/sessions'),
      getJson<ArenaConfig>('/api/config'),
      getJson<Profiles>('/api/profiles'),
    ])
    state.config = config
    state.profiles = profiles
    if (state.activeSends.size && state.sessions.length) {
      state.deferredRefresh = true
      return
    }
    state.sessions = sessions
    for (const id of Object.keys(state.pendingUsers)) {
      if (!state.activeSends.has(id)) {
        delete state.pendingUsers[id]
        delete state.streams[id]
      }
    }
  } catch (error) {
    state.loadError = errorText(error)
    throw error
  } finally {
    state.loading = false
  }
}

async function reloadSettings(): Promise<void> {
  const [config, profiles] = await Promise.all([
    getJson<ArenaConfig>('/api/config'),
    getJson<Profiles>('/api/profiles'),
  ])
  state.config = config
  state.profiles = profiles
}

function flushDeferredRefresh(): void {
  if (state.activeSends.size || !state.deferredRefresh) return
  state.deferredRefresh = false
  window.setTimeout(() => void refresh(), 0)
}

async function postConfig(config: ArenaConfig): Promise<ApiResult> {
  try {
    const result = await postJson('/api/config', config) as ApiResult & {rev?: number}
    if (typeof result.rev === 'number') config.rev = result.rev
    return result
  } catch (error) {
    // 409 = 其他页面改过配置:后台拉取最新版本,错误信息提示用户重试
    if (error instanceof ApiError && error.status === 409) refresh().catch(() => undefined)
    throw error
  }
}

async function saveConfig(): Promise<ApiResult> {
  return postConfig(requireConfig())
}

async function profileAction(action: string, name: string, extra?: Record<string, unknown>): Promise<void> {
  if (!name) throw new Error('先输入或选择方案名')
  await postJson('/api/profiles', {action, name, ...(extra || {})})
  await refresh()
}

function nextSessionId(): string {
  let max = 0
  for (const session of requireConfig().sessions || []) {
    const value = Number.parseInt(session.id, 10)
    if (!Number.isNaN(value)) max = Math.max(max, value)
  }
  return String(max + 1)
}

async function addSession(): Promise<void> {
  if (state.addCardPending) return
  const config = requireConfig()
  const channel = config.channels[0]
  if (!channel) throw new Error('先在设置里添加渠道')
  const session = {
    id: nextSessionId(),
    channel: channel.id,
    model: channel.models?.[0] || '',
    prompt: config.prompts[0]?.id || '',
    params: {temperature: 0.8, max_tokens: 2000, stream: true},
  }
  state.addCardPending = true
  config.sessions.push(session)
  try {
    await postConfig(config)
    state.sessions.push({...session, params: {...session.params}, messages: [], err: null})
  } catch (error) {
    config.sessions = config.sessions.filter(item => item.id !== session.id)
    throw error
  } finally {
    state.addCardPending = false
  }
}

async function deleteSession(id: string): Promise<void> {
  if (state.activeSends.has(id)) throw new Error('请先停止当前生成，再删除会话')
  const config = requireConfig()
  config.sessions = config.sessions.filter(session => session.id !== id)
  await postConfig(config)
  await refresh()
}

function channelModels(channelId: string): string[] {
  return state.config?.channels.find(channel => channel.id === channelId)?.models || []
}

async function setSessionField(index: number, key: 'channel' | 'model' | 'prompt', value: string): Promise<void> {
  const config = requireConfig()
  const live = state.sessions[index]
  // 按 id 关联配置项:延迟刷新期间两份列表可能错位,不能同下标互指
  const configured = live && config.sessions.find(session => session.id === live.id)
  if (!configured || !live) return
  configured[key] = value
  live[key] = value
  if (key === 'channel') {
    const models = channelModels(value)
    if (models.length) configured.model = live.model = models[0]
  }
  await postConfig(config)
}

async function saveSessionParams(id: string, params: SessionParams): Promise<void> {
  const config = requireConfig()
  const configured = config.sessions.find(session => session.id === id)
  const live = state.sessions.find(session => session.id === id)
  if (!configured) return
  configured.params = {...params}
  if (live) live.params = {...params}
  await postConfig(config)
}

function stopSend(id: string): void {
  state.activeSends.get(id)?.abort()
}

async function fetchSession(id: string): Promise<Session> {
  return getJson<Session>(`/api/sessions/${encodeURIComponent(id)}`)
}

async function send(id: string, rawContent: string): Promise<boolean> {
  const content = rawContent.trim()
  if (!content || state.activeSends.has(id)) return false

  const controller = new AbortController()
  state.activeSends.set(id, controller)
  state.pendingUsers[id] = content
  state.streams[id] = {text: '', stopped: false}
  let retries: string[] = []
  let fatal = ''
  let doneMessage: Message | null = null
  let doneOk = false
  let status: number | undefined
  try {
    status = await streamSession(id, content, controller.signal, event => {
      if (event.t === 'd') queueStreamDelta(id, event.text)
      else if (event.t === 'retry') {
        retries.push(`重试${event.n}: ${event.error}`)
        // 覆盖失败尝试的残留输出,避免与重试后的完整回复叠加显示
        clearPendingStream(id)
        state.streams[id].text = `[重试${event.n}: ${event.error}]\n`
      } else if (event.t === 'e') fatal = event.error
      else if (event.t === 'done') {
        clearPendingStream(id)
        doneOk = true
        doneMessage = event.message || null
      }
    })
  } catch (error) {
    if (controller.signal.aborted) {
      flushPendingStream(id)
      state.streams[id].stopped = true
      state.streams[id].text += state.streams[id].text ? '\n\n[已停止生成]' : '[已停止生成]'
      state.deferredRefresh = false
      return true
    }
    fatal = `连接中断: ${errorText(error)}`
  } finally {
    state.activeSends.delete(id)
  }

  if (!doneOk && !fatal) fatal = `服务端无有效响应 (HTTP ${status ?? '?'})，详见 logs/ 下日志`
  const index = state.sessions.findIndex(session => session.id === id)
  if (doneOk && doneMessage && index >= 0) {
    state.sessions[index].messages = [
      ...(state.sessions[index].messages || []),
      {role: 'user', content},
      doneMessage,
    ]
    state.sessions[index].err = null
    delete state.pendingUsers[id]
    delete state.streams[id]
    flushDeferredRefresh()
    return true
  }

  try {
    clearPendingStream(id)
    const session = await fetchSession(id)
    if (index >= 0) {
      state.sessions[index] = session
      const retryDetails = retries.length ? `\n${retries.join('\n')}` : ''
      state.sessions[index].err = `[失败] ${fatal}${retryDetails}`
    }
  } catch (error) {
    if (index >= 0) state.sessions[index].err = `[失败] ${fatal || '无法刷新会话'}; ${errorText(error)}`
  }
  delete state.pendingUsers[id]
  delete state.streams[id]
  flushDeferredRefresh()
  return true
}

async function undo(id: string): Promise<void> {
  await postJson('/api/undo', {id})
  const session = await fetchSession(id)
  const index = state.sessions.findIndex(session => session.id === id)
  if (index >= 0) state.sessions[index] = session
}

async function resetSession(id: string): Promise<void> {
  await postJson('/api/reset', {id})
  const session = state.sessions.find(item => item.id === id)
  if (session) {
    session.messages = []
    session.err = null
  }
}

async function undoAll(): Promise<void> {
  await Promise.all(state.sessions.map(session => postJson('/api/undo', {id: session.id})))
  await refresh()
}

async function resetAll(): Promise<void> {
  await Promise.all(state.sessions.map(session => postJson('/api/reset', {id: session.id})))
  await refresh()
}

function exportSessions(): void {
  const date = new Date()
  const part = (value: number) => String(value).padStart(2, '0')
  const stamp = `${date.getFullYear()}${part(date.getMonth() + 1)}${part(date.getDate())}-${part(date.getHours())}${part(date.getMinutes())}${part(date.getSeconds())}`
  const link = document.createElement('a')
  link.href = `/api/export?ts=${stamp}`
  link.click()
}

const sessionCount = computed(() => state.sessions.length)

export const arena = {
  state,
  sessionCount,
  refresh,
  reloadSettings,
  saveConfig,
  profileAction,
  addSession,
  deleteSession,
  setSessionField,
  saveSessionParams,
  send,
  stopSend,
  undo,
  resetSession,
  undoAll,
  resetAll,
  exportSessions,
  isSending: (id: string) => state.activeSends.has(id),
}
