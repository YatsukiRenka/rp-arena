// SPDX-License-Identifier: AGPL-3.0-only

export type ChannelType =
  | 'openai'
  | 'anthropic'
  | 'gemini'
  | 'deepseek'
  | 'glm'
  | 'openai-compatible'
export type ThinkingMode = 'off' | 'low' | 'medium' | 'high' | 'custom'
export type OpenAIReasoningEffort = 'none' | 'minimal' | 'low' | 'medium' | 'high' | 'xhigh' | 'max'
export type OpenAIReasoningMode = 'standard' | 'pro'
export type AnthropicThinking = 'adaptive' | 'disabled' | 'manual'
export type AnthropicThinkingDisplay = 'summarized' | 'omitted'
export type AnthropicEffort = 'low' | 'medium' | 'high' | 'xhigh' | 'max'
export type GeminiApiMode = 'interactions' | 'generate-content'
export type GeminiThinkingLevel = 'minimal' | 'low' | 'medium' | 'high'
export type GeminiThinkingSummaries = 'auto' | 'none'
export type ThinkingToggle = 'enabled' | 'disabled'
export type DeepSeekReasoningEffort = 'high' | 'max'
export type GlmReasoningEffort = OpenAIReasoningEffort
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
  openai_reasoning_effort?: OpenAIReasoningEffort
  openai_reasoning_mode?: OpenAIReasoningMode
  anthropic_thinking?: AnthropicThinking
  anthropic_thinking_display?: AnthropicThinkingDisplay
  anthropic_effort?: AnthropicEffort
  anthropic_thinking_budget?: number
  gemini_api_mode?: GeminiApiMode
  gemini_thinking_level?: GeminiThinkingLevel
  gemini_thinking_summaries?: GeminiThinkingSummaries
  gemini_thinking_budget?: number
  deepseek_thinking?: ThinkingToggle
  deepseek_reasoning_effort?: DeepSeekReasoningEffort
  glm_thinking?: ThinkingToggle
  glm_reasoning_effort?: GlmReasoningEffort
  // Read-only compatibility for cards created before per-provider settings.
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
  // 乐观并发版本号:保存时回传,过期写会被服务端以 409 拒绝
  rev?: number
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

export interface StorageInfo extends ApiResult {
  current_root?: string
  selected_root?: string
  default_root?: string
  distribution?: string
  is_custom?: boolean
  can_choose_directory?: boolean
  migration_pending?: boolean
}

export interface StorageMoveResponse extends StorageInfo {
  copied?: string[]
  restart_required?: boolean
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
  distribution?: string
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
  apply_unavailable_reason?: string
  latest_version?: string
  current_version?: string
  channel?: 'stable' | 'beta'
  prerelease?: boolean
  asset_size?: number
  notes?: string
  release_url?: string
}
