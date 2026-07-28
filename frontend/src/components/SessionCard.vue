<!-- SPDX-License-Identifier: AGPL-3.0-only -->
<script setup lang="ts">
import {computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch} from 'vue'

import {markdown} from '@/lib/markdown'
import {cancelStreamRender, queueStreamRender} from '@/lib/streamRenderQueue'
import type {
  AnthropicEffort,
  AnthropicThinking,
  AnthropicThinkingDisplay,
  ArenaConfig,
  ChannelType,
  DeepSeekReasoningEffort,
  GeminiApiMode,
  GeminiThinkingLevel,
  GeminiThinkingSummaries,
  GlmReasoningEffort,
  OpenAIReasoningEffort,
  OpenAIReasoningMode,
  Session,
  SessionParams,
  StreamView,
  ThinkingMode,
  ThinkingToggle,
} from '@/types'
import AppIcon from './AppIcon.vue'
import AppSelect, {type SelectValue} from './AppSelect.vue'
import MessageBubble from './MessageBubble.vue'

type CardAction = 'reset' | 'remove'
const STREAM_MARKDOWN_INTERVAL_MS = 120
const MESSAGE_WINDOW_SIZE = 80

const props = defineProps<{
  session: Session
  index: number
  config: ArenaConfig
  height: number
  sending: boolean
  pendingUser?: string
  stream?: StreamView
}>()

const emit = defineEmits<{
  setField: [index: number, key: 'channel' | 'model' | 'prompt', value: string]
  undo: [id: string]
  reset: [id: string]
  remove: [id: string]
  saveParams: [id: string, params: SessionParams]
  send: [id: string, content: string]
  stop: [id: string]
}>()

const draft = ref('')
const composer = ref<HTMLTextAreaElement | null>(null)
const history = ref<HTMLElement | null>(null)
const streamRenderText = ref('')
const streamMarkdown = computed(() => markdown(streamRenderText.value))
const visibleMessageCount = ref(MESSAGE_WINDOW_SIZE)
const visibleMessageStart = computed(() => Math.max(
  0,
  props.session.messages.length - visibleMessageCount.value,
))
const visibleMessages = computed(() => props.session.messages.slice(visibleMessageStart.value))
const hiddenMessageCount = computed(() => visibleMessageStart.value)
let followTail = true
let scrollFrame: number | undefined
let streamMarkdownTimer: number | undefined
const paramsOpen = ref(false)
const paramsPanel = ref<HTMLElement | null>(null)
const paramsTrigger = ref<HTMLButtonElement | null>(null)
const cardConfirmAction = ref<CardAction | null>(null)
const cardConfirmPanel = ref<HTMLElement | null>(null)
const cardActionTrigger = ref<HTMLElement | null>(null)
const paramsDraft = reactive<{
  temperature: string
  maxTokens: string
  stream: boolean
  openaiReasoningEffort: '' | OpenAIReasoningEffort
  openaiReasoningMode: '' | OpenAIReasoningMode
  anthropicThinking: '' | AnthropicThinking
  anthropicThinkingDisplay: AnthropicThinkingDisplay
  anthropicEffort: '' | AnthropicEffort
  anthropicThinkingBudget: string
  geminiApiMode: GeminiApiMode
  geminiThinkingLevel: '' | GeminiThinkingLevel
  geminiThinkingSummaries: '' | GeminiThinkingSummaries
  geminiThinkingBudget: string
  deepseekThinking: ThinkingToggle
  deepseekReasoningEffort: '' | DeepSeekReasoningEffort
  glmThinking: '' | ThinkingToggle
  glmReasoningEffort: '' | GlmReasoningEffort
}>({
  temperature: '',
  maxTokens: '',
  stream: true,
  openaiReasoningEffort: '',
  openaiReasoningMode: '',
  anthropicThinking: '',
  anthropicThinkingDisplay: 'summarized',
  anthropicEffort: '',
  anthropicThinkingBudget: '4096',
  geminiApiMode: 'interactions',
  geminiThinkingLevel: '',
  geminiThinkingSummaries: '',
  geminiThinkingBudget: '',
  deepseekThinking: 'enabled',
  deepseekReasoningEffort: '',
  glmThinking: '',
  glmReasoningEffort: '',
})

const channelTypeLabels: Record<ChannelType, string> = {
  openai: 'OpenAI',
  anthropic: 'Anthropic',
  gemini: 'Gemini',
  deepseek: 'Deepseek',
  glm: 'GLM',
  'openai-compatible': 'OpenAI兼容',
}

const openaiReasoningEffortOptions = [
  {value: '', label: '不设置（模型默认）'},
  {value: 'none', label: 'none（不推理）'},
  {value: 'minimal', label: 'minimal'},
  {value: 'low', label: 'low'},
  {value: 'medium', label: 'medium'},
  {value: 'high', label: 'high'},
  {value: 'xhigh', label: 'xhigh'},
  {value: 'max', label: 'max'},
]
const openaiReasoningModeOptions = [
  {value: '', label: '不设置（标准）'},
  {value: 'standard', label: 'standard'},
  {value: 'pro', label: 'pro（仅支持的模型）'},
]
const anthropicThinkingOptions = [
  {value: '', label: '不设置（模型默认）'},
  {value: 'adaptive', label: 'adaptive（推荐）'},
  {value: 'disabled', label: 'disabled'},
  {value: 'manual', label: '手动预算（旧模型）'},
]
const anthropicThinkingDisplayOptions = [
  {value: 'summarized', label: 'summarized'},
  {value: 'omitted', label: 'omitted'},
]
const anthropicEffortOptions = [
  {value: '', label: '不设置（模型默认）'},
  {value: 'low', label: 'low'},
  {value: 'medium', label: 'medium'},
  {value: 'high', label: 'high'},
  {value: 'xhigh', label: 'xhigh'},
  {value: 'max', label: 'max'},
]
const geminiApiModeOptions = [
  {value: 'interactions', label: 'Interactions（默认）'},
  {value: 'generate-content', label: 'GenerateContent（兼容）'},
]
const geminiThinkingLevelOptions = [
  {value: '', label: '不设置（模型默认）'},
  {value: 'minimal', label: 'minimal'},
  {value: 'low', label: 'low'},
  {value: 'medium', label: 'medium'},
  {value: 'high', label: 'high'},
]
const geminiThinkingSummariesOptions = [
  {value: '', label: '不设置（模型默认）'},
  {value: 'auto', label: 'auto'},
  {value: 'none', label: 'none'},
]
const enabledDisabledOptions = [
  {value: 'enabled', label: 'enabled'},
  {value: 'disabled', label: 'disabled'},
]
const glmThinkingOptions = [
  {value: '', label: '不设置（模型默认）'},
  ...enabledDisabledOptions,
]
const deepseekEffortOptions = [
  {value: '', label: '不设置（模型默认）'},
  {value: 'high', label: 'high'},
  {value: 'max', label: 'max'},
]

const currentChannel = computed(() => props.config.channels.find(item => item.id === props.session.channel))
const channelType = computed<ChannelType>(() => {
  const type = currentChannel.value?.type
  return type && type in channelTypeLabels ? type : 'openai'
})

const models = computed(() => {
  return [...new Set([props.session.model, ...(currentChannel.value?.models || [])].filter(Boolean))]
})

const channelOptions = computed(() => [
  ...(props.config.channels.some(item => item.id === props.session.channel) ? [] : [{value: props.session.channel, label: `⚠ ${props.session.channel}（失效）`}]),
  ...props.config.channels.map(channel => ({value: channel.id, label: channel.name || channel.id})),
])
const modelOptions = computed(() => models.value.map(model => ({value: model, label: model})))
const promptOptions = computed(() => props.config.prompts.map(prompt => ({value: prompt.id, label: prompt.name || prompt.id})))

const title = computed(() => {
  return [currentChannel.value?.name || currentChannel.value?.id, props.session.model].filter(Boolean).join(' · ') || '未配置模型'
})
const cardConfirmCopy = computed(() => cardConfirmAction.value === 'remove'
  ? {eyebrow: '删除会话', title: '删除会话卡片', message: `确认删除卡片 #${props.session.id}？对话历史文件会保留在 state/ 下。`, confirmLabel: '删除'}
  : {eyebrow: '清空对话', title: '清空会话', message: `清空 #${props.session.id} 的对话历史？`, confirmLabel: '清空'})

function selected(value: SelectValue, key: 'channel' | 'model' | 'prompt'): void {
  if (key === 'channel' && paramsOpen.value) closeParams()
  emit('setField', props.index, key, String(value))
}

function channelTypeLabel(type: ChannelType): string {
  return channelTypeLabels[type]
}

function setDraftValue(key: string, value: SelectValue): void {
  const draftValues = paramsDraft as unknown as Record<string, string | boolean>
  draftValues[key] = typeof draftValues[key] === 'boolean' ? value === true : String(value)
}

function legacyMode(params: SessionParams): '' | ThinkingMode {
  const mode = params.thinking_mode
  return mode === 'off' || mode === 'low' || mode === 'medium' || mode === 'high' || mode === 'custom'
    ? mode
    : ''
}

function legacyBudget(params: SessionParams): number {
  const budget = params.thinking_budget
  return typeof budget === 'number' && Number.isFinite(budget) && budget > 0 ? Math.trunc(budget) : 4096
}

function legacyOpenAIReasoningEffort(params: SessionParams): '' | OpenAIReasoningEffort {
  switch (legacyMode(params)) {
    case 'off': return 'none'
    case 'low': return 'low'
    case 'medium': return 'medium'
    case 'high':
    case 'custom': return 'high'
    default: return ''
  }
}

function legacyAnthropicThinking(params: SessionParams): '' | AnthropicThinking {
  const mode = legacyMode(params)
  if (mode === 'off') return 'disabled'
  return mode ? 'manual' : ''
}

function legacyGeminiThinkingLevel(params: SessionParams): '' | GeminiThinkingLevel {
  switch (legacyMode(params)) {
    case 'off': return 'minimal'
    case 'low': return 'low'
    case 'medium': return 'medium'
    case 'high': return 'high'
    default: return ''
  }
}

function legacyGeminiBudget(params: SessionParams): number | undefined {
  switch (legacyMode(params)) {
    case 'off': return 0
    case 'low': return 2048
    case 'medium': return 8192
    case 'high': return 16384
    case 'custom': return legacyBudget(params)
    default: return undefined
  }
}

function legacyVendorThinking(params: SessionParams): '' | ThinkingToggle {
  const mode = legacyMode(params)
  if (mode === 'off') return 'disabled'
  return mode ? 'enabled' : ''
}

function legacyDeepseekEffort(params: SessionParams): '' | DeepSeekReasoningEffort {
  return legacyMode(params) === 'high' ? 'high' : ''
}

function legacyGlmEffort(params: SessionParams): '' | GlmReasoningEffort {
  switch (legacyMode(params)) {
    case 'off': return 'none'
    case 'low': return 'low'
    case 'medium': return 'medium'
    case 'high':
    case 'custom': return 'high'
    default: return ''
  }
}

function integerOrUndefined(value: string): number | undefined {
  const parsed = Number(value)
  return Number.isInteger(parsed) && parsed >= 0 ? parsed : undefined
}

function fit(): void {
  if (!composer.value) return
  composer.value.style.height = 'auto'
  composer.value.style.height = `${Math.min(composer.value.scrollHeight, 96)}px`
}

function submit(): void {
  if (props.sending) {
    emit('stop', props.session.id)
    return
  }
  const content = draft.value.trim()
  if (!content) return
  emit('send', props.session.id, content)
  draft.value = ''
  requestAnimationFrame(fit)
}

function keydown(event: KeyboardEvent): void {
  if (event.key === 'Enter' && (event.metaKey || event.ctrlKey)) {
    event.preventDefault()
    submit()
  }
}

function openParams(): void {
  if (paramsOpen.value) {
    closeParams()
    return
  }
  const params = props.config.sessions.find(item => item.id === props.session.id)?.params || {}
  paramsDraft.temperature = params.temperature == null ? '' : String(params.temperature)
  paramsDraft.maxTokens = params.max_tokens == null ? '' : String(params.max_tokens)
  paramsDraft.stream = params.stream !== false
  paramsDraft.openaiReasoningEffort = params.openai_reasoning_effort || legacyOpenAIReasoningEffort(params)
  paramsDraft.openaiReasoningMode = params.openai_reasoning_mode || ''
  paramsDraft.anthropicThinking = params.anthropic_thinking || legacyAnthropicThinking(params)
  paramsDraft.anthropicThinkingDisplay = params.anthropic_thinking_display || 'summarized'
  paramsDraft.anthropicEffort = params.anthropic_effort || ''
  paramsDraft.anthropicThinkingBudget = String(params.anthropic_thinking_budget ?? legacyBudget(params))
  paramsDraft.geminiApiMode = params.gemini_api_mode || 'interactions'
  paramsDraft.geminiThinkingLevel = params.gemini_thinking_level || legacyGeminiThinkingLevel(params)
  paramsDraft.geminiThinkingSummaries = params.gemini_thinking_summaries || ''
  const geminiBudget = params.gemini_thinking_budget ?? legacyGeminiBudget(params)
  paramsDraft.geminiThinkingBudget = geminiBudget == null ? '' : String(geminiBudget)
  paramsDraft.deepseekThinking = params.deepseek_thinking || legacyVendorThinking(params) || 'enabled'
  paramsDraft.deepseekReasoningEffort = params.deepseek_reasoning_effort || legacyDeepseekEffort(params)
  paramsDraft.glmThinking = params.glm_thinking || legacyVendorThinking(params)
  paramsDraft.glmReasoningEffort = params.glm_reasoning_effort || legacyGlmEffort(params)
  paramsOpen.value = true
  void nextTick(() => paramsPanel.value?.querySelector<HTMLElement>('[data-param-initial]')?.focus())
}

function closeParams(): void {
  if (!paramsOpen.value) return
  paramsOpen.value = false
  void nextTick(() => paramsTrigger.value?.focus())
}

function trapTab(event: KeyboardEvent, panel: HTMLElement | null): void {
  if (event.key !== 'Tab' || !panel) return
  const items = [...panel.querySelectorAll<HTMLElement>('button,input,[tabindex]:not([tabindex="-1"])')]
    .filter(element => !element.hasAttribute('disabled') && !element.hidden && element.offsetParent !== null)
  if (!items.length) return
  if (event.shiftKey && document.activeElement === items[0]) { event.preventDefault(); items.at(-1)?.focus() }
  else if (!event.shiftKey && document.activeElement === items.at(-1)) { event.preventDefault(); items[0].focus() }
}

function paramsKeydown(event: KeyboardEvent): void {
  if (event.key === 'Escape') {
    event.preventDefault()
    closeParams()
    return
  }
  trapTab(event, paramsPanel.value)
}

function openCardConfirm(action: CardAction, event: MouseEvent): void {
  cardActionTrigger.value = event.currentTarget instanceof HTMLElement ? event.currentTarget : null
  cardConfirmAction.value = action
  void nextTick(() => cardConfirmPanel.value?.querySelector<HTMLElement>('[data-card-confirm]')?.focus())
}

function restoreCardActionFocus(): void {
  const target = cardActionTrigger.value
  void nextTick(() => { if (target?.isConnected) target.focus() })
}

function closeCardConfirm(): void {
  if (!cardConfirmAction.value) return
  cardConfirmAction.value = null
  restoreCardActionFocus()
}

function confirmCardAction(): void {
  const action = cardConfirmAction.value
  if (!action) return
  cardConfirmAction.value = null
  restoreCardActionFocus()
  if (action === 'reset') emit('reset', props.session.id)
  else emit('remove', props.session.id)
}

function cardConfirmKeydown(event: KeyboardEvent): void {
  if (event.key === 'Escape') {
    event.preventDefault()
    closeCardConfirm()
    return
  }
  trapTab(event, cardConfirmPanel.value)
}

function saveParams(): void {
  const params: SessionParams = {stream: paramsDraft.stream}
  const temperature = Number(paramsDraft.temperature)
  const maxTokens = integerOrUndefined(paramsDraft.maxTokens)
  if (channelType.value !== 'openai' && paramsDraft.temperature !== '' && Number.isFinite(temperature)) {
    params.temperature = temperature
  }
  if (maxTokens !== undefined) params.max_tokens = maxTokens

  switch (channelType.value) {
    case 'openai':
      if (paramsDraft.openaiReasoningEffort) params.openai_reasoning_effort = paramsDraft.openaiReasoningEffort
      if (paramsDraft.openaiReasoningMode) params.openai_reasoning_mode = paramsDraft.openaiReasoningMode
      break
    case 'anthropic':
      if (paramsDraft.anthropicThinking) params.anthropic_thinking = paramsDraft.anthropicThinking
      if (paramsDraft.anthropicThinking === 'adaptive') {
        params.anthropic_thinking_display = paramsDraft.anthropicThinkingDisplay
      }
      if (paramsDraft.anthropicEffort) params.anthropic_effort = paramsDraft.anthropicEffort
      if (paramsDraft.anthropicThinking === 'manual') {
        const budget = integerOrUndefined(paramsDraft.anthropicThinkingBudget)
        params.anthropic_thinking_budget = budget && budget > 0 ? budget : 4096
      }
      break
    case 'gemini':
      params.gemini_api_mode = paramsDraft.geminiApiMode
      if (paramsDraft.geminiApiMode === 'interactions') {
        if (paramsDraft.geminiThinkingLevel) params.gemini_thinking_level = paramsDraft.geminiThinkingLevel
        if (paramsDraft.geminiThinkingSummaries) params.gemini_thinking_summaries = paramsDraft.geminiThinkingSummaries
      } else {
        const budget = integerOrUndefined(paramsDraft.geminiThinkingBudget)
        if (budget !== undefined) params.gemini_thinking_budget = budget
      }
      break
    case 'deepseek':
      params.deepseek_thinking = paramsDraft.deepseekThinking
      if (paramsDraft.deepseekThinking === 'enabled' && paramsDraft.deepseekReasoningEffort) {
        params.deepseek_reasoning_effort = paramsDraft.deepseekReasoningEffort
      }
      break
    case 'glm':
      if (paramsDraft.glmThinking) params.glm_thinking = paramsDraft.glmThinking
      if (paramsDraft.glmThinking !== 'disabled' && paramsDraft.glmReasoningEffort) {
        params.glm_reasoning_effort = paramsDraft.glmReasoningEffort
      }
      break
    case 'openai-compatible':
      break
  }
  emit('saveParams', props.session.id, params)
  closeParams()
}

function updateScrollIntent(): void {
  const element = history.value
  if (!element) return
  followTail = element.scrollHeight - element.scrollTop - element.clientHeight <= 48
}

async function loadOlderMessages(): Promise<void> {
  const element = history.value
  if (!element || visibleMessageStart.value === 0) return
  const previousHeight = element.scrollHeight
  const previousTop = element.scrollTop
  visibleMessageCount.value = Math.min(
    props.session.messages.length,
    visibleMessageCount.value + MESSAGE_WINDOW_SIZE,
  )
  await nextTick()
  element.scrollTop = previousTop + element.scrollHeight - previousHeight
  followTail = false
}

function scrollBottom(force = false): void {
  if ((!force && !followTail) || scrollFrame !== undefined) return
  scrollFrame = window.requestAnimationFrame(() => {
    scrollFrame = undefined
    const element = history.value
    if (!element || (!force && !followTail)) return
    element.scrollTop = element.scrollHeight
    followTail = true
  })
}

function scheduleStreamMarkdown(): void {
  if (streamMarkdownTimer !== undefined) return
  streamMarkdownTimer = window.setTimeout(() => {
    streamMarkdownTimer = undefined
    queueStreamRender(commitStreamMarkdown)
  }, STREAM_MARKDOWN_INTERVAL_MS)
}

function commitStreamMarkdown(): void {
  streamRenderText.value = props.stream?.text || ''
}

function syncStreamMarkdown(text: string | undefined): void {
  if (text) {
    scheduleStreamMarkdown()
    return
  }
  if (streamMarkdownTimer !== undefined) {
    window.clearTimeout(streamMarkdownTimer)
    streamMarkdownTimer = undefined
  }
  cancelStreamRender(commitStreamMarkdown)
  streamRenderText.value = ''
}

watch(() => props.stream?.text, syncStreamMarkdown, {immediate: true})
watch(
  () => props.session,
  () => {
    visibleMessageCount.value = MESSAGE_WINDOW_SIZE
    followTail = true
    scrollBottom(true)
  },
  {flush: 'post'},
)
watch(
  () => props.session.messages.length,
  (length, previousLength) => {
    if (previousLength === undefined) return
    const delta = length - previousLength
    if (delta < 0) {
      visibleMessageCount.value = MESSAGE_WINDOW_SIZE
    } else if (delta > 0 && !followTail) {
      visibleMessageCount.value = Math.min(
        length,
        visibleMessageCount.value + delta,
      )
    }
  },
)
watch(
  () => props.pendingUser,
  value => {
    if (!value) return
    followTail = true
    scrollBottom(true)
  },
  {flush: 'post'},
)
watch(
  [() => props.session.messages.length, streamRenderText],
  () => scrollBottom(),
  {flush: 'post'},
)
onMounted(() => scrollBottom(true))
onBeforeUnmount(() => {
  if (scrollFrame !== undefined) window.cancelAnimationFrame(scrollFrame)
  if (streamMarkdownTimer !== undefined) window.clearTimeout(streamMarkdownTimer)
  cancelStreamRender(commitStreamMarkdown)
})
</script>

<template>
  <article class="card" data-dialog-scope="card" :class="{busy: sending, 'compact-card': height < 360}" :style="{height: `${height}px`}" :id="`c_${session.id}`" :aria-label="`会话 #${session.id}`" :aria-busy="sending">
    <div class="chead">
      <div class="card-identity"><span class="cid">#{{ session.id }}</span><span class="card-title" :title="title">{{ title }}</span></div>
      <div class="card-actions" :aria-label="`会话 #${session.id} 工具`">
        <button class="sec" title="撤销一轮" :disabled="sending" :aria-label="`撤销会话 #${session.id} 最近一轮`" @click="emit('undo', session.id)"><AppIcon name="undo" /></button>
        <button class="sec" title="清空历史" :disabled="sending" :aria-label="`清空会话 #${session.id} 历史`" @click="openCardConfirm('reset', $event)"><AppIcon name="reset" /></button>
        <button ref="paramsTrigger" class="sec" title="生成参数" :disabled="sending" :aria-label="`设置会话 #${session.id} 参数`" @click="openParams"><AppIcon name="sliders" /></button>
        <button class="warn" title="删除会话" :disabled="sending" :aria-label="`删除会话 #${session.id}`" @click="openCardConfirm('remove', $event)"><AppIcon name="trash" /></button>
      </div>
      <div class="card-selectors">
        <AppSelect title="渠道" :disabled="sending" :aria-label="`会话 #${session.id} 渠道`" :model-value="session.channel" :options="channelOptions" @update:model-value="selected($event, 'channel')" />
        <AppSelect title="模型" :disabled="sending" :aria-label="`会话 #${session.id} 模型`" :model-value="session.model" :options="modelOptions" @update:model-value="selected($event, 'model')" />
        <AppSelect title="提示词" :disabled="sending" :aria-label="`会话 #${session.id} 提示词`" :model-value="session.prompt" :options="promptOptions" @update:model-value="selected($event, 'prompt')" />
      </div>
    </div>

    <div :id="`h_${session.id}`" ref="history" class="hist" :aria-label="`会话 #${session.id} 消息记录`" @scroll.passive="updateScrollIntent">
      <div v-if="hiddenMessageCount" class="history-window-control">
        <button type="button" class="sec history-load-older" :aria-label="`加载会话 #${session.id} 更早的消息，尚有 ${hiddenMessageCount} 条`" @click="loadOlderMessages">
          加载更早消息（{{ hiddenMessageCount }}）
        </button>
      </div>
      <MessageBubble v-for="(message, messageIndex) in visibleMessages" :key="`${visibleMessageStart + messageIndex}-${message.role}`" :message="message" :card-id="session.id" />
      <MessageBubble v-if="pendingUser" :message="{role: 'user', content: pendingUser}" :card-id="session.id" />
      <div v-if="stream" class="a live" :class="{stopped: stream.stopped}" aria-live="polite"><div class="markdown" v-html="streamMarkdown" /></div>
      <div v-if="!session.messages.length && !pendingUser && !session.err" class="empty-history"><AppIcon name="bubble" /><b>等待第一条消息</b><span>独立输入，或使用页面底部群发与全部模型同时开始。</span></div>
      <div v-if="session.err" class="a err">{{ session.err }}</div>
    </div>

    <div class="row">
      <textarea :id="`in_${session.id}`" ref="composer" v-model="draft" rows="1" :aria-label="`会话 #${session.id} 输入`" placeholder="输入消息…" @input="fit" @keydown="keydown" />
      <button :id="`send_${session.id}`" class="send-button" :title="sending ? '停止生成' : '发送（⌘↵）'" :aria-label="sending ? `停止会话 #${session.id} 生成` : `发送到会话 #${session.id}`" @click="submit"><AppIcon :name="sending ? 'stop' : 'send'" /></button>
    </div>

    <div v-if="paramsOpen" class="card-popup-layer" @mousedown.self="closeParams">
      <section ref="paramsPanel" class="pop" role="dialog" :aria-labelledby="`params_${session.id}`" @keydown="paramsKeydown">
        <h4 :id="`params_${session.id}`">参数 <span class="hint">#{{ session.id }} · {{ channelTypeLabel(channelType) }}</span></h4>
        <div v-if="channelType !== 'openai'" class="mrow"><span>temperature</span><input v-model="paramsDraft.temperature" type="number" step="0.1"></div>
        <div class="mrow"><span>{{ channelType === 'openai' ? 'max_output_tokens' : 'max_tokens' }}</span><input v-model="paramsDraft.maxTokens" data-param-initial type="number" step="100"></div>
        <div class="mrow"><span>流式输出</span><AppSelect :model-value="paramsDraft.stream" :options="[{value: true, label: '开启（默认）'}, {value: false, label: '关闭'}]" aria-label="流式输出" @update:model-value="paramsDraft.stream = $event === true" /></div>
        <template v-if="channelType === 'openai'">
          <div class="mrow"><span>推理强度</span><AppSelect :model-value="paramsDraft.openaiReasoningEffort" :options="openaiReasoningEffortOptions" aria-label="OpenAI 推理强度" @update:model-value="setDraftValue('openaiReasoningEffort', $event)" /></div>
          <div class="mrow"><span>推理模式</span><AppSelect :model-value="paramsDraft.openaiReasoningMode" :options="openaiReasoningModeOptions" aria-label="OpenAI 推理模式" @update:model-value="setDraftValue('openaiReasoningMode', $event)" /></div>
          <p class="hint">官方 OpenAI 使用 Responses API。推理强度和 pro 模式仅会发送给支持它们的模型。</p>
        </template>
        <template v-else-if="channelType === 'anthropic'">
          <div class="mrow"><span>思考模式</span><AppSelect :model-value="paramsDraft.anthropicThinking" :options="anthropicThinkingOptions" aria-label="Anthropic 思考模式" @update:model-value="setDraftValue('anthropicThinking', $event)" /></div>
          <div v-if="paramsDraft.anthropicThinking === 'adaptive'" class="mrow"><span>思考展示</span><AppSelect :model-value="paramsDraft.anthropicThinkingDisplay" :options="anthropicThinkingDisplayOptions" aria-label="Anthropic 思考展示" @update:model-value="setDraftValue('anthropicThinkingDisplay', $event)" /></div>
          <div class="mrow"><span>输出强度</span><AppSelect :model-value="paramsDraft.anthropicEffort" :options="anthropicEffortOptions" aria-label="Anthropic 输出强度" @update:model-value="setDraftValue('anthropicEffort', $event)" /></div>
          <div v-if="paramsDraft.anthropicThinking === 'manual'" class="mrow"><span>思考预算 tokens</span><input v-model="paramsDraft.anthropicThinkingBudget" type="number" min="1" step="1024"></div>
          <p class="hint">adaptive 是当前推荐方式；手动预算仅用于仍要求 budget_tokens 的旧模型。</p>
        </template>
        <template v-else-if="channelType === 'gemini'">
          <div class="mrow"><span>调用接口</span><AppSelect :model-value="paramsDraft.geminiApiMode" :options="geminiApiModeOptions" aria-label="Gemini 调用接口" @update:model-value="setDraftValue('geminiApiMode', $event)" /></div>
          <template v-if="paramsDraft.geminiApiMode === 'interactions'">
            <div class="mrow"><span>思考等级</span><AppSelect :model-value="paramsDraft.geminiThinkingLevel" :options="geminiThinkingLevelOptions" aria-label="Gemini 思考等级" @update:model-value="setDraftValue('geminiThinkingLevel', $event)" /></div>
            <div class="mrow"><span>思考摘要</span><AppSelect :model-value="paramsDraft.geminiThinkingSummaries" :options="geminiThinkingSummariesOptions" aria-label="Gemini 思考摘要" @update:model-value="setDraftValue('geminiThinkingSummaries', $event)" /></div>
          </template>
          <div v-else class="mrow"><span>思考预算 tokens</span><input v-model="paramsDraft.geminiThinkingBudget" type="number" min="0" step="1024" placeholder="不设置"></div>
          <p class="hint">Interactions 是默认接口；GenerateContent 保留给依赖旧路由的兼容场景。</p>
        </template>
        <template v-else-if="channelType === 'deepseek'">
          <div class="mrow"><span>思考模式</span><AppSelect :model-value="paramsDraft.deepseekThinking" :options="enabledDisabledOptions" aria-label="DeepSeek 思考模式" @update:model-value="setDraftValue('deepseekThinking', $event)" /></div>
          <div v-if="paramsDraft.deepseekThinking === 'enabled'" class="mrow"><span>推理强度</span><AppSelect :model-value="paramsDraft.deepseekReasoningEffort" :options="deepseekEffortOptions" aria-label="DeepSeek 推理强度" @update:model-value="setDraftValue('deepseekReasoningEffort', $event)" /></div>
          <p class="hint">开启思考时，DeepSeek 官方要求不传 temperature；应用会自动处理。</p>
        </template>
        <template v-else-if="channelType === 'glm'">
          <div class="mrow"><span>思考模式</span><AppSelect :model-value="paramsDraft.glmThinking" :options="glmThinkingOptions" aria-label="GLM 思考模式" @update:model-value="setDraftValue('glmThinking', $event)" /></div>
          <div v-if="paramsDraft.glmThinking !== 'disabled'" class="mrow"><span>推理强度</span><AppSelect :model-value="paramsDraft.glmReasoningEffort" :options="openaiReasoningEffortOptions" aria-label="GLM 推理强度" @update:model-value="setDraftValue('glmReasoningEffort', $event)" /></div>
          <p class="hint">GLM 可单独指定思考开关与推理强度；`reasoning_effort` 仅适用于 GLM-5.2 及以上模型，不设置时交由所选模型决定。</p>
        </template>
        <template v-else>
          <p class="hint">OpenAI 兼容渠道只发送通用 Chat Completions 参数，不会自动发送任何厂商私有的推理字段。</p>
        </template>
        <div class="pop-actions"><button type="button" class="sec" @click="closeParams">取消</button><button type="button" @click="saveParams">保存</button></div>
      </section>
    </div>
    <div v-if="cardConfirmAction" class="card-popup-layer card-confirm-layer" @mousedown.self="closeCardConfirm">
      <section ref="cardConfirmPanel" class="pop card-confirm-dialog" role="dialog" :aria-labelledby="`card-confirm-title-${session.id}`" :aria-describedby="`card-confirm-message-${session.id}`" @keydown="cardConfirmKeydown">
        <p class="card-confirm-dialog__eyebrow">{{ cardConfirmCopy.eyebrow }}</p>
        <h4 :id="`card-confirm-title-${session.id}`">{{ cardConfirmCopy.title }}</h4>
        <p :id="`card-confirm-message-${session.id}`" class="card-confirm-dialog__message">{{ cardConfirmCopy.message }}</p>
        <div class="card-confirm-dialog__actions"><button type="button" class="sec" @click="closeCardConfirm">取消</button><button type="button" class="warn" data-card-confirm @click="confirmCardAction">{{ cardConfirmCopy.confirmLabel }}</button></div>
      </section>
    </div>
  </article>
</template>
