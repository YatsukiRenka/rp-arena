<!-- SPDX-License-Identifier: AGPL-3.0-only -->
<script setup lang="ts">
import {ref} from 'vue'

import AppIcon from './AppIcon.vue'

const emit = defineEmits<{send: [content: string]}>()
const draft = ref('')
const input = ref<HTMLTextAreaElement | null>(null)

function fit(): void {
  if (!input.value) return
  input.value.style.height = 'auto'
  input.value.style.height = `${Math.min(input.value.scrollHeight, 112)}px`
}

function submit(): void {
  const content = draft.value.trim()
  if (!content) return
  emit('send', content)
  draft.value = ''
  requestAnimationFrame(fit)
}

function keydown(event: KeyboardEvent): void {
  if (event.key === 'Enter' && (event.metaKey || event.ctrlKey)) {
    event.preventDefault()
    submit()
  }
}
</script>

<template>
  <footer class="broadcast-dock" aria-label="群发消息">
    <div class="broadcast-field">
      <span class="broadcast-icon"><AppIcon name="broadcast" /></span>
      <textarea id="bc" ref="input" v-model="draft" rows="1" aria-label="群发输入" placeholder="向所有会话发送同一条消息…" @input="fit" @keydown="keydown" />
      <span class="broadcast-hint">⌘ ↵ 发送</span>
      <button type="button" aria-label="向所有会话群发" @click="submit"><AppIcon name="send" /><span>群发</span></button>
    </div>
  </footer>
</template>
