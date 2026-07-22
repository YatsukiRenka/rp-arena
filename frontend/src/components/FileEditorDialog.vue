<!-- SPDX-License-Identifier: AGPL-3.0-only -->
<script setup lang="ts">
import {onMounted, ref} from 'vue'

import {getJson, postJson} from '@/api/client'
import {notify} from '@/composables/appFeedback'
import type {ApiResult} from '@/types'

const props = defineProps<{path: string}>()
const emit = defineEmits<{close: []}>()
const content = ref('')
const loading = ref(true)
const error = ref('')
const textarea = ref<HTMLTextAreaElement | null>(null)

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

onMounted(load)
</script>

<template>
  <div id="feditor" class="overlay is-open" role="dialog" aria-modal="true" aria-labelledby="fname" @keydown.esc="emit('close')">
    <div class="panel" id="fpanel">
      <div class="file-editor-head"><b id="fname">{{ path }}</b><span /><button :disabled="loading || !!error" @click="save">保存文件</button><button class="sec" @click="emit('close')">关闭</button></div>
      <p v-if="error" class="a err">{{ error }}</p>
      <textarea v-else id="ftext" ref="textarea" v-model="content" :disabled="loading" />
    </div>
  </div>
</template>
