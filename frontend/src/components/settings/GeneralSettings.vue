<!-- SPDX-License-Identifier: AGPL-3.0-only -->
<script setup lang="ts">
import {computed, onMounted, ref, watch} from 'vue'

import {downloadText, getJson, postJson} from '@/api/client'
import {confirmAction, notify, promptInput} from '@/composables/appFeedback'
import {arena} from '@/stores/arena'
import type {ArenaConfig, ApiResult, StorageInfo, StorageMoveResponse} from '@/types'
import AppSelect, {type SelectValue} from '../AppSelect.vue'

const profileName = ref('')
const selectedProfile = ref('')
const importInput = ref<HTMLInputElement | null>(null)
const storage = ref<StorageInfo | null>(null)
const storagePath = ref('')
const movingStorage = ref(false)
const storageNotice = ref('')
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
  } catch (error) { notify(`失败: ${error}`, 'error') }
}

async function exportProfile(): Promise<void> {
  const name = selectedProfile.value
  if (!name) return
  try {
    const response = await getJson<ApiResult & {content?: string}>('/api/profiles/export?name=' + encodeURIComponent(name))
    if (!response.content) throw new Error(response.error || '快照为空')
    downloadText(response.content, `${name}.rparena.json`)
  } catch (error) { notify(`导出失败: ${error}`, 'error') }
}

async function importProfile(event: Event): Promise<void> {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file) return
  try {
    const data = JSON.parse(await file.text()) as ArenaConfig
    if (!data.channels && !data.prompts && !data.sessions) throw new Error('不是 RP Arena 配置方案文件')
    const asked = await promptInput('导入为方案名：', data.profile || file.name.replace(/\.rparena\.json$|\.json$/i, ''), {title: '导入配置方案', confirmLabel: '导入', placeholder: '方案名称'})
    if (!asked) return
    const name = safeProfileName(asked)
    if (name === profiles.value?.current) throw new Error('不能覆盖当前使用中的方案，请换个名字')
    if (profiles.value?.list.includes(name) && !await confirmAction(`方案「${name}」已存在，覆盖其配置？`, {title: '覆盖已有方案', confirmLabel: '覆盖', tone: 'danger'})) return
    await postJson('/api/profiles', {action: 'import', name, data})
    await arena.reloadSettings()
    notify(`已导入方案 ${name}，从下拉框切换使用`, 'success')
  } catch (error) { notify(`导入失败: ${error}`, 'error') }
}

function rename(): void {
  if (!profileName.value.trim()) {
    notify('在「新方案名」里输入新名称', 'error')
    return
  }
  void action('rename', safeProfileName(profileName.value), {old: selectedProfile.value})
}

async function deleteSelected(): Promise<void> {
  const name = selectedProfile.value
  if (name && await confirmAction(`删除方案「${name}」？其对话历史会保留在 state/ 下。`, {title: '删除配置方案', confirmLabel: '删除', tone: 'danger'})) void action('del', name)
}

function setColumns(value: SelectValue): void { config.value.ui!.columns = Number(value) }
function setLogLevel(value: SelectValue): void { config.value.log_level = String(value) }
function setSelectedProfile(value: SelectValue): void { selectedProfile.value = String(value) }

async function loadStorage(): Promise<void> {
  try {
    storage.value = await getJson<StorageInfo>('/api/storage')
    storagePath.value = storage.value.selected_root || storage.value.current_root || ''
  } catch (error) {
    storageNotice.value = '无法读取本地数据位置：' + String(error)
  }
}

async function chooseStorageDirectory(): Promise<void> {
  try {
    const result = await postJson<ApiResult & {path?: string}>(
      '/api/storage/choose-directory', {},
      {headers: {'X-RP-Arena-Storage': '1'}},
    )
    if (result.path) storagePath.value = result.path
  } catch (error) {
    notify('无法选择文件夹：' + String(error), 'error')
  }
}

async function moveStorage(target = storagePath.value): Promise<void> {
  const path = target.trim()
  if (!path) {
    notify('请选择或输入新的本地数据目录', 'error')
    return
  }
  if (!await confirmAction(
    '将配置、会话、日志、自定义素材和更新缓存复制到：\n' + path
      + '\n\n迁移完成后会停止写入当前目录。请关闭并重新打开 RP Arena，'
      + '确认新目录可用后旧副本才会清理。',
    {title: '迁移本地数据目录', confirmLabel: '迁移并重启'},
  )) return
  movingStorage.value = true
  try {
    await arena.saveConfig()
    const result = await postJson<StorageMoveResponse>(
      '/api/storage/move', {path},
      {headers: {'X-RP-Arena-Storage': '1'}},
    )
    storage.value = result
    storagePath.value = result.selected_root || path
    storageNotice.value = result.restart_required
      ? '数据已复制到 ' + storagePath.value
        + '。请关闭“RP Arena 正在运行”窗口，再重新打开程序。'
      : '本地数据目录没有变化。'
    notify('本地数据迁移已准备完成', 'success')
  } catch (error) {
    notify('迁移失败：' + String(error), 'error')
  } finally {
    movingStorage.value = false
  }
}

function restoreDefaultStorage(): void {
  const path = storage.value?.default_root
  if (path) void moveStorage(path)
}

onMounted(() => { void loadStorage() })

</script>

<template>
  <div>
    <div class="mrow"><span>每行卡片数</span><AppSelect :model-value="config.ui!.columns ?? 0" :options="[{value: 0, label: '自动（按宽度铺满）'}, ...Array.from({length: 6}, (_, index) => ({value: index + 1, label: String(index + 1)}))]" aria-label="每行卡片数" @update:model-value="setColumns" /></div>
    <div class="mrow"><span>卡片最大高度(px)</span><input v-model.number="config.ui!.card_height" type="number" min="220" step="20"></div>
    <div class="mrow"><span>日志等级</span><AppSelect :model-value="config.log_level || 'INFO'" :options="[{value: 'DEBUG', label: 'Debug'}, {value: 'INFO', label: 'Info'}, {value: 'WARNING', label: 'Warning'}, {value: 'ERROR', label: 'Error'}]" aria-label="日志等级" @update:model-value="setLogLevel" /></div>
    <p class="hint">桌面端会在该高度以内自动适配视口，保证完整显示两行会话；窄屏保持单列和设定高度。布局保存后生效；日志等级保存后立即生效。主题记在浏览器本地。</p>
    <hr>
    <div class="mrow"><span>本地数据目录</span><input v-model="storagePath" :disabled="movingStorage || storage?.migration_pending" placeholder="例如 D:\RP Arena Data" aria-label="本地数据目录"><button v-if="storage?.can_choose_directory" class="sec" :disabled="movingStorage || storage?.migration_pending" @click="chooseStorageDirectory">选择文件夹</button><button :disabled="movingStorage || storage?.migration_pending" @click="moveStorage()">迁移并重启</button><button v-if="storage?.is_custom" class="sec" :disabled="movingStorage || storage?.migration_pending" @click="restoreDefaultStorage">恢复默认</button></div>
    <p class="hint">这里保存配置、API 密钥、会话、用量、日志和自定义素材。请选择一个专用文件夹；迁移会先完整复制，再在下次成功启动后清理旧副本。portable 版选到外部目录后，数据将不再随解压目录移动。</p>
    <p v-if="storageNotice" class="notice">{{ storageNotice }}</p>
    <hr>
    <div class="mrow"><span>配置方案</span><AppSelect :model-value="selectedProfile" :options="(profiles?.list || []).map(name => ({value: name, label: `${name}${name === profiles?.current ? '（当前）' : ''}`}))" aria-label="配置方案" @update:model-value="setSelectedProfile" /><button class="sec" @click="action('load', selectedProfile)">切换</button><button class="sec" title="下载所选方案为独立 JSON 文件（含渠道密钥，请注意保管）" @click="exportProfile">导出所选</button><button class="warn" @click="deleteSelected">删除所选</button></div>
    <div class="mrow"><span>新方案名</span><input v-model="profileName" placeholder="输入名称后点右侧按钮"><button class="sec" @click="action('new', profileName)">新建（沿用渠道）</button><button class="sec" @click="action('save', profileName)">当前另存为</button><button class="sec" @click="rename">重命名所选</button><button class="sec" @click="importInput?.click()">导入方案文件</button></div>
    <input ref="importInput" hidden type="file" accept=".json,application/json" @change="importProfile">
    <p class="hint">方案 = 一整套配置（渠道/提示词/卡片），各方案的对话历史相互独立；导出的方案文件含渠道 api_key，请勿外传。</p>
  </div>
</template>
