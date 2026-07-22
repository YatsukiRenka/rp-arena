<!-- SPDX-License-Identifier: AGPL-3.0-only -->
<script setup lang="ts">
import {onMounted, ref} from 'vue'

import {getJson, postJson} from '@/api/client'
import {notify, useOverlayPlacement} from '@/composables/appFeedback'
import type {ApiResult} from '@/types'

const props = defineProps<{path: string; scopeParent?: HTMLElement | null}>()
const emit = defineEmits<{close: []}>()
const content = ref('')
const loading = ref(true)
const error = ref('')
const dialog = ref<HTMLElement | null>(null)
const textarea = ref<HTMLTextAreaElement | null>(null)
const {isScoped, overlayStyle} = useOverlayPlacement(() => props.scopeParent)

async function load(): Promise<void> {
  if (!props.path) {
    error.value = '先填文件路径'
    loading.value = false
    return
  }
  try {
    const response = await getJson<ApiResult & {content?: string}>('/api/file?path=' + encodeURIComponent(props.path))
    content.value = response.content || ''
  } catch (caught) {
    error.value = String(caught)
  } finally {
    loading.value = false
    requestAnimationFrame(() => textarea.value?.focus())
  }
}

async function save(): Promise<void> {
  try {
    await postJson('/api/file', {path: props.path, content: content.value})
    notify('文件已保存', 'success')
  } catch (caught) {
    notify(`保存失败: ${caught}`, 'error')
  }
}

function keydown(event: KeyboardEvent): void {
  if (event.key === 'Escape') {
    event.preventDefault()
    emit('close')
    return
  }
  if (event.key !== 'Tab' || !dialog.value) return
  const items = [...dialog.value.querySelectorAll<HTMLElement>('button,input,select,textarea,[tabindex]:not([tabindex="-1"])')]
    .filter(element => !element.hasAttribute('disabled') && !element.hidden && element.offsetParent !== null)
  if (!items.length) return
  if (event.shiftKey && document.activeElement === items[0]) { event.preventDefault(); items.at(-1)?.focus() }
  else if (!event.shiftKey && document.activeElement === items.at(-1)) { event.preventDefault(); items[0].focus() }
}

onMounted(() => void load())
</script>

<template>
  <div id="feditor" ref="dialog" class="overlay is-open" :class="{'is-scoped': isScoped}" :style="overlayStyle" role="dialog" aria-modal="true" aria-labelledby="fname" @keydown="keydown">
    <div class="panel" id="fpanel" data-dialog-scope="file-editor">
      <div class="file-editor-head"><b id="fname">{{ path }}</b><span /><button :disabled="loading || !!error" @click="save">保存文件</button><button class="sec" @click="emit('close')">关闭</button></div>
      <p v-if="error" class="a err">{{ error }}</p>
      <textarea v-else id="ftext" ref="textarea" v-model="content" :disabled="loading" />
    </div>
  </div>
</template>
