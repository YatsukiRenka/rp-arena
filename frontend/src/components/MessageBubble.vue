<!-- SPDX-License-Identifier: AGPL-3.0-only -->
<script setup lang="ts">
import {computed, onBeforeUnmount, ref} from 'vue'

import {estimateTokens, markdown, textLength} from '@/lib/markdown'
import type {Message} from '@/types'
import AppIcon from './AppIcon.vue'

const props = defineProps<{message: Message; cardId: string}>()
const copied = ref(false)
const showMeta = ref(false)
const metaTop = ref(52)
let copyResetTimer: number | undefined

const renderedMarkdown = computed(() => markdown(props.message.content))

const tokenLabel = computed(() => {
  const usage = props.message.meta?.usage
  const tokens = usage ? usage.in + usage.out + (usage.think || 0) : `~${estimateTokens(props.message.content)}`
  const elapsed = props.message.meta?.ms != null ? ` · ${(props.message.meta.ms / 1000).toFixed(1)}s` : ''
  return `${tokens} tok${elapsed}`
})

const metaText = computed(() => {
  const meta = props.message.meta || {}
  const usage = meta.usage
  const lines: string[] = []
  if (usage) {
    lines.push(`输入 tokens: ${usage.in}`, `输出 tokens: ${usage.out}`)
    if (usage.think) lines.push(`思考 tokens: ${usage.think}`)
    if (usage.cache_creation != null || usage.cache_read != null) {
      lines.push(
        `缓存创建 tokens: ${usage.cache_creation || 0}`,
        `缓存命中 tokens: ${usage.cache_read || 0}`,
        `缓存命中率: ${usage.in ? (((usage.cache_read || 0) * 100) / usage.in).toFixed(1) : '0.0'}%`,
      )
    }
    lines.push(`合计: ${usage.in + usage.out + (usage.think || 0)}`)
  } else lines.push(`输出估算: ~${estimateTokens(props.message.content)} tok（按字符数/2）`)
  if (meta.ms != null) lines.push(`总耗时: ${(meta.ms / 1000).toFixed(2)}s`)
  if (meta.first_ms != null) lines.push(`首字延迟: ${(meta.first_ms / 1000).toFixed(2)}s`)
  lines.push(`正文字符: ${textLength(props.message.content)}`)
  return lines.join('\n')
})

async function copy(): Promise<void> {
  try {
    await navigator.clipboard.writeText(props.message.content)
  } catch {
    const textarea = document.createElement('textarea')
    textarea.value = props.message.content
    document.body.appendChild(textarea)
    textarea.select()
    document.execCommand('copy')
    textarea.remove()
  }
  copied.value = true
  if (copyResetTimer !== undefined) window.clearTimeout(copyResetTimer)
  copyResetTimer = window.setTimeout(() => {
    copied.value = false
    copyResetTimer = undefined
  }, 800)
}

function toggleMeta(event: MouseEvent): void {
  if (showMeta.value) {
    showMeta.value = false
    return
  }
  const card = (event.currentTarget as HTMLElement).closest('.card') as HTMLElement | null
  if (card) {
    const buttonRect = (event.currentTarget as HTMLElement).getBoundingClientRect()
    const cardRect = card.getBoundingClientRect()
    metaTop.value = Math.min(Math.max(34, buttonRect.top - cardRect.top - 10), card.clientHeight - 140)
  }
  showMeta.value = true
}

onBeforeUnmount(() => {
  if (copyResetTimer !== undefined) window.clearTimeout(copyResetTimer)
})
</script>

<template>
  <div :class="message.role === 'user' ? 'u' : 'a'">
    <div class="markdown" v-html="renderedMarkdown" />
    <div class="mfoot">
      <button class="mcopy" title="复制原文" aria-label="复制这条消息" @click="copy"><span v-if="copied">✓</span><AppIcon v-else name="copy" /></button>
      <span style="flex:1" />
      <button v-if="message.role !== 'user'" class="mmeta sec" title="点击查看明细" @click="toggleMeta">{{ tokenLabel }}</button>
    </div>
    <div v-if="showMeta" class="mpop message-meta-pop" :style="{top: `${metaTop}px`}" role="button" tabindex="0" title="点击关闭" @click="showMeta = false" @keydown.enter="showMeta = false" @keydown.space.prevent="showMeta = false">{{ metaText }}</div>
  </div>
</template>
