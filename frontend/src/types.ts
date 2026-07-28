// SPDX-License-Identifier: AGPL-3.0-only

export type ChannelType =
  | 'openai'
  | 'anthropic'
  | 'gemini'
  | 'deepseek'
  | 'glm'
  | 'openai-compatible'
  | 'openai-responses'
  | 'openai-chat-completion'
  | 'claude-code'
  | 'google-ai-studio'
  | 'google-vertex-ai'
  | 'google-antigravity'
  | 'google-gemini-cli'
  | 'github-copilot'
  | 'openai-codex'
  | 'xai-grok-build'
  | 'ollama'
  | 'zed'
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
  top_k?: number
  top_p?: number
  frequency_penalty?: number
  presence_penalty?: number
  parallel_tool_calls?: boolean
  service_tier?: string
  verbosity?: 'low' | 'medium' | 'high'
  reasoning_effort?: OpenAIReasoningEffort
  reasoning_summary?: 'auto' | 'concise' | 'detailed'
  reasoning_mode?: OpenAIReasoningMode
  thinking_type?: 'auto' | 'enabled' | 'disabled'
  api_format?: 'chat' | 'responses' | 'messages'
  web_search?: Record<string, unknown>
  multi_agent?: Record<string, unknown>
  extra_headers?: Record<string, string>
  extra_body?: Record<string, unknown>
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
  provider?: string
  provider_id?: string
  auth_type?: string
  project?: string
  project_id?: string
  location?: string
  api_version?: string
  account_id?: string
  api_format?: 'chat' | 'responses' | 'messages'
  zed_upstream_provider?: 'anthropic' | 'open_ai' | 'google' | 'x_ai'
  use_raw_base_url?: boolean
  keep_alive?: string | number
  extra_headers?: Record<string, string>
  extra_body?: Record<string, unknown>
  model_options?: Record<string, Record<string, unknown>>
  cc_disguise?: boolean
  ctx1m?: Record<string, boolean>
}

export interface ProviderTypeDefinition {
  id: ChannelType
  label: string
  protocol: string
  credential: string
  manual_auth?: boolean
  connection_fields?: string[]
}

export interface ProviderPreset {
  key: string
  name: string
  category: string
  type: ChannelType
  base_url: string
  auth_types: string[]
  model_ids: string[]
  auto_fetch_official_models: boolean
  use_raw_base_url: boolean
}

export interface ProviderCatalog {
  schema?: number
  source: {
    repository?: string
    url?: string
    commit?: string
    license?: string
  }
  counts: {
    providers: number
    models: number
    declared_provider_models?: number
  }
  provider_types: ProviderTypeDefinition[]
  legacy_type_aliases: Record<string, string>
  providers: ProviderPreset[]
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
