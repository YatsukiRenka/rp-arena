// SPDX-License-Identifier: AGPL-3.0-only

export type ChannelType = 'openai' | 'anthropic' | 'gemini'
export type ThinkingMode = 'off' | 'low' | 'medium' | 'high' | 'custom'
export type SettingsTab = 'ge' | 'ch' | 'pr' | 'us' | 'ab'

export interface Usage {
  in: number
  out: number
  think?: number
  cache_creation?: number
  cache_read?: number
}

export interface MessageMeta {
  ms?: number
  first_ms?: number
  usage?: Usage
  usage_event_id?: string
  usage_ts?: string
}

export interface Message {
  role: 'user' | 'assistant' | string
  content: string
  meta?: MessageMeta
}

export interface SessionParams {
  temperature?: number
  max_tokens?: number
  stream?: boolean
  thinking_mode?: ThinkingMode
  thinking_budget?: number
}

export interface SessionConfig {
  id: string
  channel: string
  model: string
  prompt: string
  params: SessionParams
}

export interface Session extends SessionConfig {
  messages: Message[]
  err?: string | null
}

export interface Channel {
  id: string
  name?: string
  type: ChannelType
  base_url: string
  api_key: string
  models: string[]
  cc_disguise?: boolean
  ctx1m?: Record<string, boolean>
}

export interface PromptProfile {
  id: string
  name?: string
  base_prompt_file: string
  worldbook_file: string
  persona?: string
  scan_depth?: number
  replacements?: [string, string][]
  [key: string]: unknown
}

export interface ArenaConfig {
  port?: number
  profile?: string
  log_level?: 'DEBUG' | 'INFO' | 'WARNING' | 'ERROR' | string
  ui?: {columns?: number; card_height?: number}
  channels: Channel[]
  prompts: PromptProfile[]
  sessions: SessionConfig[]
}

export interface Profiles {
  current: string
  list: string[]
}

export interface ApiResult {
  ok?: boolean
  error?: string
  [key: string]: unknown
}

export interface SendDeltaEvent {t: 'd'; text: string}
export interface SendRetryEvent {t: 'retry'; n: number; error: string}
export interface SendErrorEvent {t: 'e'; error: string}
export interface SendDoneEvent {t: 'done'; message?: Message}
export type SendEvent = SendDeltaEvent | SendRetryEvent | SendErrorEvent | SendDoneEvent

export interface StreamView {
  text: string
  stopped: boolean
}

export interface UsageEvent {
  timestamp?: string
  approx_date?: boolean
  profile?: string
  session?: string
  channel?: string
  model?: string
  prompt?: string
  input_tokens?: number | null
  output_tokens?: number | null
  thinking_tokens?: number | null
  cache_creation_tokens?: number | null
  cache_read_tokens?: number | null
  estimated?: boolean
  estimated_output_tokens?: number | null
  elapsed_ms?: number | null
}

export interface UsageResponse extends ApiResult {
  profile: string
  profiles: string[]
  start_date?: string
  end_date?: string
  events_truncated?: number
  summary?: {
    requests?: number
    replies?: number
    input_tokens?: number
    output_tokens?: number
    cache_creation_tokens?: number
    cache_read_tokens?: number
    cache_hit_rate?: number
  }
  events?: UsageEvent[]
}

export interface AboutResponse {
  version?: string
  profile?: string
  python?: string
  log_level?: string
  license?: string
  license_url?: string
  copyright?: string
  local_only?: boolean
  telemetry?: boolean
}

export interface UpdateResponse extends ApiResult {
  available?: boolean
  ahead?: boolean
  can_apply?: boolean
  latest_version?: string
  current_version?: string
  channel?: 'stable' | 'beta'
  prerelease?: boolean
  asset_size?: number
  notes?: string
  release_url?: string
}
