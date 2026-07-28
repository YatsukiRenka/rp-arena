<!-- SPDX-License-Identifier: AGPL-3.0-only -->
<script setup lang="ts">
import {nextTick, onMounted, ref, watch} from 'vue'

import {confirmAction, notify} from '@/composables/appFeedback'
import {arena} from '@/stores/arena'
import AppFeedback from './components/AppFeedback.vue'
import AppHeader from './components/AppHeader.vue'
import BroadcastDock from './components/BroadcastDock.vue'
import FileEditorDialog from './components/FileEditorDialog.vue'
import IconSprite from './components/IconSprite.vue'
import SessionGrid from './components/SessionGrid.vue'
import SettingsDialog from './components/SettingsDialog.vue'

const settingsOpen = ref(false)
const filePath = ref('')
const fileScopeParent = ref<HTMLElement | null>(null)
const theme = ref<'light' | 'dark'>((localStorage.getItem('rpa_theme') as 'light' | 'dark') || 'light')
let settingsReturnFocus: HTMLElement | null = null
let fileReturnFocus: HTMLElement | null = null

watch(theme, value => {
  document.body.classList.toggle('light', value === 'light')
  localStorage.setItem('rpa_theme', value)
}, {immediate: true})

async function openSettings(): Promise<void> {
  const returnTarget = document.activeElement instanceof HTMLElement ? document.activeElement : null
  try {
    await arena.reloadSettings()
    settingsReturnFocus = returnTarget
    settingsOpen.value = true
  } catch (error) { notify(`设置加载失败: ${error}`, 'error') }
}

function closeSettings(refreshRequired = true): void {
  settingsOpen.value = false
  if (refreshRequired) void arena.refresh()
  const target = settingsReturnFocus
  settingsReturnFocus = null
  void nextTick(() => { if (target?.isConnected) target.focus() })
}

function dialogScopeFromActiveElement(): HTMLElement | null {
  const activeElement = document.activeElement
  return activeElement instanceof HTMLElement ? activeElement.closest<HTMLElement>('[data-dialog-scope]') : null
}

function openFile(path: string): void {
  if (!path) {
    notify('先填文件路径', 'error')
    return
  }
  fileReturnFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null
  fileScopeParent.value = dialogScopeFromActiveElement()
  filePath.value = path
}

function closeFile(): void {
  filePath.value = ''
  fileScopeParent.value = null
  const target = fileReturnFocus
  fileReturnFocus = null
  void nextTick(() => { if (target?.isConnected) target.focus() })
}

async function switchProfile(name: string): Promise<void> {
  try { await arena.profileAction('load', name) }
  catch (error) { notify(`切换方案失败: ${error}`, 'error') }
}

async function undoAll(): Promise<void> {
  if (!await confirmAction('对所有卡片撤回最近一轮？', {title: '撤回全部会话', confirmLabel: '撤回'})) return
  try { await arena.undoAll() } catch (error) { notify(`全部撤回失败: ${error}`, 'error') }
}

async function resetAll(): Promise<void> {
  if (!await confirmAction('清空所有卡片的对话历史？此操作不会影响渠道、提示词或用量统计。', {title: '清空全部历史', confirmLabel: '清空', tone: 'danger'})) return
  try { await arena.resetAll() } catch (error) { notify(`全部清空失败: ${error}`, 'error') }
}

function broadcast(content: string): void {
  for (const session of arena.state.sessions) void arena.send(session.id, content)
}

onMounted(() => void arena.refresh().catch(() => undefined))
</script>

<template>
  <div id="app-shell" data-dialog-scope="application">
    <IconSprite />
    <AppFeedback />
    <AppHeader
      :profiles="arena.state.profiles?.list || []"
      :current-profile="arena.state.profiles?.current || ''"
      :session-count="arena.sessionCount.value"
      :theme="theme"
      @profile="switchProfile"
      @undo-all="undoAll"
      @reset-all="resetAll"
      @export="arena.exportSessions"
      @settings="openSettings"
      @theme="theme = theme === 'light' ? 'dark' : 'light'"
    />
    <div v-if="arena.state.loading && !arena.state.config" class="boot-state"><b>正在加载 RP Arena…</b></div>
    <div v-else-if="arena.state.loadError && !arena.state.config" class="boot-state error-state"><b>无法连接后端</b><span>{{ arena.state.loadError }}</span><button @click="arena.refresh">重试</button></div>
    <SessionGrid v-else />
    <BroadcastDock @send="broadcast" />
    <SettingsDialog v-if="settingsOpen && arena.state.config" @close="closeSettings" @edit-file="openFile" />
    <FileEditorDialog v-if="filePath" :key="filePath" :path="filePath" :scope-parent="fileScopeParent" @close="closeFile" />
  </div>
</template>
