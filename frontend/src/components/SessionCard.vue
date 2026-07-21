<!-- SPDX-License-Identifier: AGPL-3.0-only -->
<script setup lang="ts">
import {computed, nextTick, onMounted, reactive, ref, watch} from 'vue'

import {markdown} from '@/lib/markdown'
import type {ArenaConfig, Session, SessionParams, StreamView, ThinkingMode} from '@/types'
import AppIcon from './AppIcon.vue'
import MessageBubble from './MessageBubble.vue'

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

const title = computed(() => {
  const channel = props.config.channels.find(item => item.id === props.session.channel)
  return [channel?.name || channel?.id, props.session.model].filter(Boolean).join(' · ') || '未配置模型'
})

function selected(event: Event, key: 'channel' | 'model' | 'prompt'): void {
  emit('setField', props.index, key, (event.target as HTMLSelectElement).value)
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
    paramsOpen.value = false
    return
  }
  const params = props.config.sessions.find(item => item.id === props.session.id)?.params || {}
  paramsDraft.temperature = params.temperature == null ? '' : String(params.temperature)
  paramsDraft.maxTokens = params.max_tokens == null ? '' : String(params.max_tokens)
  paramsDraft.stream = params.stream !== false
  paramsDraft.thinkingMode = params.thinking_mode || ''
  paramsDraft.thinkingBudget = String(params.thinking_budget || 4096)
  paramsOpen.value = true
}

function saveParams(): void {
  const params: SessionParams = {stream: paramsDraft.stream}
  if (paramsDraft.temperature !== '') params.temperature = Number.parseFloat(paramsDraft.temperature)
  if (paramsDraft.maxTokens !== '') params.max_tokens = Number.parseInt(paramsDraft.maxTokens, 10)
  if (paramsDraft.thinkingMode) params.thinking_mode = paramsDraft.thinkingMode
  if (paramsDraft.thinkingMode === 'custom') params.thinking_budget = Number.parseInt(paramsDraft.thinkingBudget, 10) || 4096
  emit('saveParams', props.session.id, params)
  paramsOpen.value = false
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
  <article class="card" :class="{busy: sending, 'compact-card': height < 360}" :style="{height: `${height}px`}" :id="`c_${session.id}`" :aria-label="`会话 #${session.id}`" :aria-busy="sending">
    <div class="chead">
      <div class="card-identity"><span class="cid">#{{ session.id }}</span><span class="card-title" :title="title">{{ title }}</span></div>
      <div class="card-actions" :aria-label="`会话 #${session.id} 工具`">
        <button class="sec" title="撤销一轮" :disabled="sending" :aria-label="`撤销会话 #${session.id} 最近一轮`" @click="emit('undo', session.id)"><AppIcon name="undo" /></button>
        <button class="sec" title="清空历史" :disabled="sending" :aria-label="`清空会话 #${session.id} 历史`" @click="emit('reset', session.id)"><AppIcon name="reset" /></button>
        <button class="sec" title="生成参数" :disabled="sending" :aria-label="`设置会话 #${session.id} 参数`" @click="openParams"><AppIcon name="sliders" /></button>
        <button class="warn" title="删除会话" :disabled="sending" :aria-label="`删除会话 #${session.id}`" @click="emit('remove', session.id)"><AppIcon name="trash" /></button>
      </div>
      <div class="card-selectors">
        <select title="渠道" :disabled="sending" :aria-label="`会话 #${session.id} 渠道`" :value="session.channel" @change="selected($event, 'channel')">
          <option v-if="!config.channels.some(item => item.id === session.channel)" :value="session.channel">⚠ {{ session.channel }}（失效）</option>
          <option v-for="channel in config.channels" :key="channel.id" :value="channel.id">{{ channel.name || channel.id }}</option>
        </select>
        <select title="模型" :disabled="sending" :aria-label="`会话 #${session.id} 模型`" :value="session.model" @change="selected($event, 'model')">
          <option v-for="model in models" :key="model" :value="model">{{ model }}</option>
        </select>
        <select title="提示词" :disabled="sending" :aria-label="`会话 #${session.id} 提示词`" :value="session.prompt" @change="selected($event, 'prompt')">
          <option v-for="prompt in config.prompts" :key="prompt.id" :value="prompt.id">{{ prompt.name || prompt.id }}</option>
        </select>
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

    <div v-if="paramsOpen" class="pop">
      <h4>参数 <span class="hint">#{{ session.id }}</span></h4>
      <div class="mrow"><span>temperature</span><input v-model="paramsDraft.temperature" type="number" step="0.1"></div>
      <div class="mrow"><span>max_tokens</span><input v-model="paramsDraft.maxTokens" type="number" step="100"></div>
      <div class="mrow"><span>流式输出</span><select v-model="paramsDraft.stream"><option :value="true">开启（默认）</option><option :value="false">关闭</option></select></div>
      <div class="mrow"><span>思维预算</span><select v-model="paramsDraft.thinkingMode"><option value="">不设置（跟随默认）</option><option value="off">关闭思考</option><option value="low">低（≈2k）</option><option value="medium">中（≈8k）</option><option value="high">高（≈16k）</option><option value="custom">自定义 tokens</option></select></div>
      <div v-if="paramsDraft.thinkingMode === 'custom'" class="mrow"><span>预算 tokens</span><input v-model="paramsDraft.thinkingBudget" type="number" step="1024"></div>
      <div class="pop-actions"><button class="sec" @click="paramsOpen = false">取消</button><button @click="saveParams">保存</button></div>
    </div>
  </article>
</template>
