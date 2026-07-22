<!-- SPDX-License-Identifier: AGPL-3.0-only -->
<script setup lang="ts">
import {computed, nextTick, onMounted, reactive, ref, watch} from 'vue'

import {markdown} from '@/lib/markdown'
import type {ArenaConfig, Session, SessionParams, StreamView, ThinkingMode} from '@/types'
import AppIcon from './AppIcon.vue'
import AppSelect, {type SelectValue} from './AppSelect.vue'
import MessageBubble from './MessageBubble.vue'

type CardAction = 'reset' | 'remove'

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
  thinkingMode: '' | ThinkingMode
  thinkingBudget: string
}>({temperature: '', maxTokens: '', stream: true, thinkingMode: '', thinkingBudget: '4096'})

const models = computed(() => {
  const channel = props.config.channels.find(item => item.id === props.session.channel)
  return [...new Set([props.session.model, ...(channel?.models || [])].filter(Boolean))]
})

const channelOptions = computed(() => [
  ...(props.config.channels.some(item => item.id === props.session.channel) ? [] : [{value: props.session.channel, label: `⚠ ${props.session.channel}（失效）`}]),
  ...props.config.channels.map(channel => ({value: channel.id, label: channel.name || channel.id})),
])
const modelOptions = computed(() => models.value.map(model => ({value: model, label: model})))
const promptOptions = computed(() => props.config.prompts.map(prompt => ({value: prompt.id, label: prompt.name || prompt.id})))

const title = computed(() => {
  const channel = props.config.channels.find(item => item.id === props.session.channel)
  return [channel?.name || channel?.id, props.session.model].filter(Boolean).join(' · ') || '未配置模型'
})
const cardConfirmCopy = computed(() => cardConfirmAction.value === 'remove'
  ? {eyebrow: '删除会话', title: '删除会话卡片', message: `确认删除卡片 #${props.session.id}？对话历史文件会保留在 state/ 下。`, confirmLabel: '删除'}
  : {eyebrow: '清空对话', title: '清空会话', message: `清空 #${props.session.id} 的对话历史？`, confirmLabel: '清空'})

function selected(value: SelectValue, key: 'channel' | 'model' | 'prompt'): void {
  emit('setField', props.index, key, String(value))
}

function setThinkingMode(value: SelectValue): void {
  paramsDraft.thinkingMode = String(value) as '' | ThinkingMode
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
  paramsDraft.thinkingMode = params.thinking_mode || ''
  paramsDraft.thinkingBudget = String(params.thinking_budget || 4096)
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
  if (paramsDraft.temperature !== '') params.temperature = Number.parseFloat(paramsDraft.temperature)
  if (paramsDraft.maxTokens !== '') params.max_tokens = Number.parseInt(paramsDraft.maxTokens, 10)
  if (paramsDraft.thinkingMode) params.thinking_mode = paramsDraft.thinkingMode
  if (paramsDraft.thinkingMode === 'custom') params.thinking_budget = Number.parseInt(paramsDraft.thinkingBudget, 10) || 4096
  emit('saveParams', props.session.id, params)
  closeParams()
}

function scrollBottom(): void {
  nextTick(() => {
    if (history.value) history.value.scrollTop = history.value.scrollHeight
  })
}

watch(() => [props.session.messages.length, props.stream?.text], scrollBottom)
onMounted(scrollBottom)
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

    <div :id="`h_${session.id}`" ref="history" class="hist" :aria-label="`会话 #${session.id} 消息记录`">
      <MessageBubble v-for="(message, messageIndex) in session.messages" :key="`${messageIndex}-${message.role}`" :message="message" :card-id="session.id" />
      <MessageBubble v-if="pendingUser" :message="{role: 'user', content: pendingUser}" :card-id="session.id" />
      <div v-if="stream" class="a live" :class="{stopped: stream.stopped}" aria-live="polite"><div class="markdown" v-html="markdown(stream.text)" /></div>
      <div v-if="!session.messages.length && !pendingUser && !session.err" class="empty-history"><AppIcon name="bubble" /><b>等待第一条消息</b><span>独立输入，或使用页面底部群发与全部模型同时开始。</span></div>
      <div v-if="session.err" class="a err">{{ session.err }}</div>
    </div>

    <div class="row">
      <textarea :id="`in_${session.id}`" ref="composer" v-model="draft" rows="1" :aria-label="`会话 #${session.id} 输入`" placeholder="输入消息…" @input="fit" @keydown="keydown" />
      <button :id="`send_${session.id}`" class="send-button" :title="sending ? '停止生成' : '发送（⌘↵）'" :aria-label="sending ? `停止会话 #${session.id} 生成` : `发送到会话 #${session.id}`" @click="submit"><AppIcon :name="sending ? 'stop' : 'send'" /></button>
    </div>

    <div v-if="paramsOpen" class="card-popup-layer" @mousedown.self="closeParams">
      <section ref="paramsPanel" class="pop" role="dialog" :aria-labelledby="`params_${session.id}`" @keydown="paramsKeydown">
        <h4 :id="`params_${session.id}`">参数 <span class="hint">#{{ session.id }}</span></h4>
        <div class="mrow"><span>temperature</span><input v-model="paramsDraft.temperature" data-param-initial type="number" step="0.1"></div>
        <div class="mrow"><span>max_tokens</span><input v-model="paramsDraft.maxTokens" type="number" step="100"></div>
        <div class="mrow"><span>流式输出</span><AppSelect :model-value="paramsDraft.stream" :options="[{value: true, label: '开启（默认）'}, {value: false, label: '关闭'}]" aria-label="流式输出" @update:model-value="paramsDraft.stream = $event === true" /></div>
        <div class="mrow"><span>思维预算</span><AppSelect :model-value="paramsDraft.thinkingMode" :options="[{value: '', label: '不设置（跟随默认）'}, {value: 'off', label: '关闭思考'}, {value: 'low', label: '低（≈2k）'}, {value: 'medium', label: '中（≈8k）'}, {value: 'high', label: '高（≈16k）'}, {value: 'custom', label: '自定义 tokens'}]" aria-label="思维预算" @update:model-value="setThinkingMode" /></div>
        <div v-if="paramsDraft.thinkingMode === 'custom'" class="mrow"><span>预算 tokens</span><input v-model="paramsDraft.thinkingBudget" type="number" step="1024"></div>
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
