<!-- SPDX-License-Identifier: AGPL-3.0-only -->
<script setup lang="ts">
import {computed, ref, watch} from 'vue'

import {downloadText, getJson, postJson} from '@/api/client'
import {arena} from '@/stores/arena'
import type {ArenaConfig, ApiResult} from '@/types'

const profileName = ref('')
const selectedProfile = ref('')
const importInput = ref<HTMLInputElement | null>(null)
const config = computed(() => arena.state.config as ArenaConfig)
const profiles = computed(() => arena.state.profiles)

watch(profiles, value => { selectedProfile.value = value?.current || '' }, {immediate: true})

function ensureUi(): void {
  config.value.ui ||= {columns: 0, card_height: 540}
}

watch(config, ensureUi, {immediate: true})

function safeProfileName(name: string): string {
  return name.replace(/[\\/:*?"<>|\s]+/g, '_')
}

async function action(kind: string, name: string, extra?: Record<string, unknown>): Promise<void> {
  try {
    await arena.profileAction(kind, name, extra)
    selectedProfile.value = arena.state.profiles?.current || selectedProfile.value
  } catch (error) {
    alert(`失败: ${error}`)
  }
}

async function exportProfile(): Promise<void> {
  const name = selectedProfile.value
  if (!name) return
  try {
    if (name === profiles.value?.current) await postJson('/api/profiles', {action: 'save', name})
    const response = await getJson<ApiResult & {content?: string}>('/api/file?path=' + encodeURIComponent(`configs/${name}.json`))
    if (!response.content) throw new Error(response.error || '快照为空')
    downloadText(response.content, `${name}.rparena.json`)
  } catch (error) {
    alert(`导出失败: ${error}`)
  }
}

async function importProfile(event: Event): Promise<void> {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file) return
  try {
    const data = JSON.parse(await file.text()) as ArenaConfig
    if (!data.channels && !data.prompts && !data.sessions) throw new Error('不是 RP Arena 配置方案文件')
    const asked = prompt('导入为方案名:', data.profile || file.name.replace(/\.rparena\.json$|\.json$/i, ''))
    if (!asked) return
    const name = safeProfileName(asked)
    if (name === profiles.value?.current) throw new Error('不能覆盖当前使用中的方案，请换个名字')
    if (profiles.value?.list.includes(name) && !confirm(`方案 ${name} 已存在，覆盖其配置?`)) return
    data.profile = name
    await postJson('/api/file', {path: `configs/${name}.json`, content: JSON.stringify(data, null, 1)})
    await arena.reloadSettings()
    alert(`已导入方案 ${name}，从下拉框切换使用`)
  } catch (error) {
    alert(`导入失败: ${error}`)
  }
}

function rename(): void {
  if (!profileName.value.trim()) {
    alert('在「新方案名」里输入新名称')
    return
  }
  void action('rename', safeProfileName(profileName.value), {old: selectedProfile.value})
}

function deleteSelected(): void {
  const name = selectedProfile.value
  if (name && window.confirm(`删除方案 ${name}?（其对话历史保留在 state/ 下）`)) void action('del', name)
}

</script>

<template>
  <div>
    <div class="mrow"><span>每行卡片数</span><select v-model.number="config.ui!.columns"><option :value="0">自动（按宽度铺满）</option><option v-for="count in 6" :key="count" :value="count">{{ count }}</option></select></div>
    <div class="mrow"><span>卡片最大高度(px)</span><input v-model.number="config.ui!.card_height" type="number" min="220" step="20"></div>
    <div class="mrow"><span>日志等级</span><select v-model="config.log_level"><option value="DEBUG">Debug</option><option value="INFO">Info</option><option value="WARNING">Warning</option><option value="ERROR">Error</option></select></div>
    <p class="hint">桌面端会在该高度以内自动适配视口，保证完整显示两行会话；窄屏保持单列和设定高度。布局保存后生效；日志等级保存后立即生效。主题记在浏览器本地。</p>
    <hr>
    <div class="mrow"><span>配置方案</span><select v-model="selectedProfile"><option v-for="name in profiles?.list || []" :key="name" :value="name">{{ name }}{{ name === profiles?.current ? '（当前）' : '' }}</option></select><button class="sec" @click="action('load', selectedProfile)">切换</button><button class="sec" title="下载所选方案为独立 JSON 文件（含渠道密钥，请注意保管）" @click="exportProfile">导出所选</button><button class="warn" @click="deleteSelected">删除所选</button></div>
    <div class="mrow"><span>新方案名</span><input v-model="profileName" placeholder="输入名称后点右侧按钮"><button class="sec" @click="action('new', profileName)">新建（沿用渠道）</button><button class="sec" @click="action('save', profileName)">当前另存为</button><button class="sec" @click="rename">重命名所选</button><button class="sec" @click="importInput?.click()">导入方案文件</button></div>
    <input ref="importInput" hidden type="file" accept=".json,application/json" @change="importProfile">
    <p class="hint">方案 = 一整套配置（渠道/提示词/卡片），各方案的对话历史相互独立；导出的方案文件含渠道 api_key，请勿外传。</p>
  </div>
</template>
