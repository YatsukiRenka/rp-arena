<!-- SPDX-License-Identifier: AGPL-3.0-only -->
<script setup lang="ts">
import {computed, onMounted, ref, watch} from 'vue'

import {downloadText, getJson, postJson} from '@/api/client'
import {confirmAction, notify, promptInput} from '@/composables/appFeedback'
import {arena} from '@/stores/arena'
import type {ArenaConfig, ApiResult, StorageInfo, StorageMoveResponse} from '@/types'
import AppSelect, {type SelectValue} from '../AppSelect.vue'

const newProfileName = ref('')
const renameProfileName = ref('')
const selectedProfile = ref('')
const profileBusy = ref(false)
const importInput = ref<HTMLInputElement | null>(null)
const storage = ref<StorageInfo | null>(null)
const storagePath = ref('')
const movingStorage = ref(false)
const storageNotice = ref('')
const config = computed(() => arena.state.config as ArenaConfig)
const profiles = computed(() => arena.state.profiles)
const currentProfile = computed(() => profiles.value?.current || '')
const isCurrentSelected = computed(() => selectedProfile.value === currentProfile.value)
const canSwitchProfile = computed(() => Boolean(selectedProfile.value) && !isCurrentSelected.value && !profileBusy.value)
const canDeleteProfile = computed(() => Boolean(selectedProfile.value) && !isCurrentSelected.value && !profileBusy.value)

watch(profiles, value => {
  const available = value?.list || []
  if (!selectedProfile.value || !available.includes(selectedProfile.value)) {
    selectedProfile.value = value?.current || available[0] || ''
  }
}, {immediate: true})

watch(selectedProfile, () => { renameProfileName.value = '' })

function ensureUi(): void {
  config.value.ui ||= {columns: 0, card_height: 540}
}

watch(config, ensureUi, {immediate: true})

function safeProfileName(name: string): string {
  const cleaned = name.trim().replace(/[\\/:*?"<>|\s]+/g, '_')
  return Array.from(cleaned).slice(0, 40).join('')
}

function targetProfileName(raw: string, field: 'new' | 'rename'): string {
  const trimmed = raw.trim()
  if (!trimmed) {
    notify(field === 'rename' ? '请输入重命名后的方案名称' : '请输入新方案名称', 'error')
    return ''
  }
  const name = safeProfileName(trimmed)
  if (field === 'rename') renameProfileName.value = name
  else newProfileName.value = name
  return name
}

function profileExists(name: string): boolean {
  return Boolean(profiles.value?.list.includes(name))
}

async function runProfileOperation(operation: () => Promise<void>, failure = '操作失败'): Promise<void> {
  if (profileBusy.value) return
  profileBusy.value = true
  try {
    await operation()
  } catch (error) {
    notify(`${failure}: ${error}`, 'error')
  } finally {
    profileBusy.value = false
  }
}

async function switchSelected(): Promise<void> {
  const name = selectedProfile.value
  if (!name || name === currentProfile.value) return
  await runProfileOperation(async () => {
    await arena.saveConfig()
    await arena.profileAction('load', name)
    selectedProfile.value = arena.state.profiles?.current || name
    notify(`已保存并切换到方案 ${name}`, 'success')
  }, '切换失败')
}

async function createProfile(): Promise<void> {
  const name = targetProfileName(newProfileName.value, 'new')
  if (!name) return
  if (profileExists(name)) {
    notify(`方案「${name}」已存在，请换个名称`, 'error')
    return
  }
  if (!await confirmAction(
    `新建方案「${name}」？\n\n当前方案会先保存；新方案仅沿用渠道，提示词档案和会话卡片从空白开始。`,
    {title: '新建配置方案', confirmLabel: '保存并新建'},
  )) return
  await runProfileOperation(async () => {
    await arena.saveConfig()
    await arena.profileAction('new', name)
    selectedProfile.value = arena.state.profiles?.current || name
    newProfileName.value = ''
    notify(`已新建并切换到方案 ${name}`, 'success')
  }, '新建失败')
}

async function saveAsProfile(): Promise<void> {
  const name = targetProfileName(newProfileName.value, 'new')
  if (!name) return
  if (profileExists(name)) {
    notify(`方案「${name}」已存在，请换个名称`, 'error')
    return
  }
  await runProfileOperation(async () => {
    await arena.saveConfig()
    await arena.profileAction('save', name)
    selectedProfile.value = arena.state.profiles?.current || name
    newProfileName.value = ''
    notify(`已复制当前配置并切换到方案 ${name}`, 'success')
  }, '复制失败')
}

async function renameSelected(): Promise<void> {
  const old = selectedProfile.value
  const name = targetProfileName(renameProfileName.value, 'rename')
  if (!old || !name) return
  if (name === old) {
    notify('新名称与当前名称相同', 'error')
    return
  }
  if (profileExists(name)) {
    notify(`方案「${name}」已存在，请换个名称`, 'error')
    return
  }
  await runProfileOperation(async () => {
    await arena.saveConfig()
    await arena.profileAction('rename', name, {old})
    selectedProfile.value = name
    renameProfileName.value = ''
    notify(`已将方案「${old}」重命名为「${name}」`, 'success')
  }, '重命名失败')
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
    if (!name) throw new Error('请输入有效的方案名称')
    if (name === profiles.value?.current) throw new Error('不能覆盖当前使用中的方案，请换个名字')
    if (profiles.value?.list.includes(name) && !await confirmAction(`方案「${name}」已存在，覆盖其配置？`, {title: '覆盖已有方案', confirmLabel: '覆盖', tone: 'danger'})) return
    await runProfileOperation(async () => {
      await arena.saveConfig()
      await postJson('/api/profiles', {action: 'import', name, data})
      await arena.reloadSettings()
      selectedProfile.value = name
      notify(`已导入方案 ${name}；已选中但尚未切换`, 'success')
    }, '导入失败')
  } catch (error) { notify(`导入失败: ${error}`, 'error') }
}

async function deleteSelected(): Promise<void> {
  const name = selectedProfile.value
  if (!name) return
  if (name === currentProfile.value) {
    notify('当前正在使用的方案不能删除，请先切换到其他方案', 'error')
    return
  }
  if (!await confirmAction(`删除方案「${name}」？其对话历史会保留在 state/ 下。`, {title: '删除配置方案', confirmLabel: '删除', tone: 'danger'})) return
  await runProfileOperation(async () => {
    await arena.saveConfig()
    await arena.profileAction('del', name)
    selectedProfile.value = arena.state.profiles?.current || ''
    notify(`已删除方案 ${name}`, 'success')
  }, '删除失败')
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
  <div class="settings-page general-settings">
    <header class="settings-page__head">
      <p class="settings-page__eyebrow">通用设置</p>
      <h2>工作区与本地配置</h2>
      <p class="hint">调整会话卡片布局、数据存放位置，以及相互独立的配置方案。</p>
    </header>

    <section class="settings-section" aria-labelledby="general-interface-heading">
      <div class="settings-section__head">
        <div><h3 id="general-interface-heading">界面与运行</h3><p class="hint">布局选项保存后生效；日志等级会立即生效。</p></div>
      </div>
      <div class="settings-field-grid">
        <label class="settings-field"><span class="lab">每行卡片数</span><AppSelect :model-value="config.ui!.columns ?? 0" :options="[{value: 0, label: '自动（按宽度铺满）'}, ...Array.from({length: 6}, (_, index) => ({value: index + 1, label: String(index + 1)}))]" aria-label="每行卡片数" @update:model-value="setColumns" /></label>
        <label class="settings-field"><span class="lab">卡片最大高度 (px)</span><input v-model.number="config.ui!.card_height" type="number" min="220" step="20"></label>
        <div class="settings-field"><span class="lab">日志等级</span><AppSelect :model-value="config.log_level || 'INFO'" :options="[{value: 'DEBUG', label: 'Debug'}, {value: 'INFO', label: 'Info'}, {value: 'WARNING', label: 'Warning'}, {value: 'ERROR', label: 'Error'}]" aria-label="日志等级" @update:model-value="setLogLevel" /></div>
      </div>
      <p class="settings-section__foot hint">桌面端会在最大高度内适配视口并尽量完整显示两行会话；窄屏保持单列。主题偏好保存在当前浏览器。</p>
    </section>

    <section class="settings-section" aria-labelledby="general-storage-heading">
      <div class="settings-section__head">
        <div><h3 id="general-storage-heading">本地数据</h3><p class="hint">配置、密钥、会话、用量、日志和自定义素材都保存在这里。</p></div>
      </div>
      <label class="settings-field" for="storage-path"><span class="lab">数据目录</span></label>
      <div class="storage-path-row">
        <input id="storage-path" v-model="storagePath" :disabled="movingStorage || storage?.migration_pending" placeholder="例如 D:\RP Arena Data">
        <div class="settings-actions">
          <button v-if="storage?.can_choose_directory" class="sec" :disabled="movingStorage || storage?.migration_pending" @click="chooseStorageDirectory">选择文件夹</button>
          <button :disabled="movingStorage || storage?.migration_pending" @click="moveStorage()">{{ movingStorage ? '迁移中…' : '迁移并重启' }}</button>
          <button v-if="storage?.is_custom" class="sec" :disabled="movingStorage || storage?.migration_pending" @click="restoreDefaultStorage">恢复默认</button>
        </div>
      </div>
      <p class="settings-section__foot hint">请选择专用文件夹；迁移会先完整复制，并在下次成功启动后清理旧副本。portable 版选到外部目录后，数据不再随解压目录移动。</p>
      <p v-if="storageNotice" class="notice">{{ storageNotice }}</p>
    </section>

    <section class="settings-section profile-manager" aria-labelledby="general-profile-heading">
      <div class="settings-section__head">
        <div><h3 id="general-profile-heading">配置方案</h3><p class="hint">每个方案包含渠道、提示词和会话卡片，并拥有独立的对话历史。</p></div>
        <span class="profile-current-badge">当前：{{ currentProfile || '—' }}</span>
      </div>
      <div class="settings-note"><strong>安全切换</strong><span>切换、创建、复制、重命名或删除前，都会先保存当前页面里的修改。</span></div>

      <div class="profile-switcher">
        <div class="settings-field">
          <span class="lab">选择方案</span>
          <AppSelect :model-value="selectedProfile" :options="(profiles?.list || []).map(name => ({value: name, label: `${name}${name === profiles?.current ? '（当前）' : ''}`}))" :disabled="profileBusy" aria-label="配置方案" @update:model-value="setSelectedProfile" />
        </div>
        <button :disabled="!canSwitchProfile" @click="switchSelected">{{ isCurrentSelected ? '正在使用' : '保存并切换' }}</button>
      </div>

      <div class="profile-action-grid">
        <div class="profile-action-card">
          <div class="profile-action-card__head"><strong>创建方案</strong><p class="hint">输入一个新名称，再选择从空白开始或复制当前配置。</p></div>
          <label class="settings-field"><span class="lab">新方案名称</span><input v-model="newProfileName" :disabled="profileBusy" placeholder="例如 写作测试" @keydown.enter.prevent="saveAsProfile"></label>
          <div class="settings-actions">
            <button class="sec" :disabled="profileBusy || !newProfileName.trim()" @click="createProfile">新建（仅沿用渠道）</button>
            <button :disabled="profileBusy || !newProfileName.trim()" @click="saveAsProfile">复制当前方案</button>
          </div>
        </div>

        <div class="profile-action-card">
          <div class="profile-action-card__head"><strong>管理所选方案</strong><p class="hint">当前选中：{{ selectedProfile || '—' }}{{ isCurrentSelected ? '（正在使用）' : '' }}</p></div>
          <label class="settings-field"><span class="lab">重命名为</span><input v-model="renameProfileName" :disabled="profileBusy || !selectedProfile" placeholder="输入新名称" @keydown.enter.prevent="renameSelected"></label>
          <div class="settings-actions">
            <button class="sec" :disabled="profileBusy || !renameProfileName.trim() || !selectedProfile" @click="renameSelected">重命名</button>
            <button class="sec" :disabled="profileBusy || !selectedProfile" title="下载所选方案为独立 JSON 文件（含渠道密钥，请注意保管）" @click="exportProfile">导出</button>
            <button class="sec" :disabled="profileBusy" @click="importInput?.click()">导入</button>
            <button class="warn" :disabled="!canDeleteProfile" :title="isCurrentSelected ? '当前方案不能删除，请先切换' : '删除所选方案'" @click="deleteSelected">删除</button>
          </div>
        </div>
      </div>

    <input ref="importInput" hidden type="file" accept=".json,application/json" @change="importProfile">
      <p class="settings-section__foot hint">导出的方案文件包含渠道 api_key，请勿外传。导入后只会选中新方案，需要点击“保存并切换”才会启用。</p>
    </section>
  </div>
</template>
