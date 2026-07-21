<!-- SPDX-License-Identifier: AGPL-3.0-only -->
<script setup lang="ts">
import {nextTick, onMounted, ref, watch} from 'vue'

import {arena} from '@/stores/arena'
import AppHeader from './components/AppHeader.vue'
import BroadcastDock from './components/BroadcastDock.vue'
import FileEditorDialog from './components/FileEditorDialog.vue'
import IconSprite from './components/IconSprite.vue'
import SessionGrid from './components/SessionGrid.vue'
import SettingsDialog from './components/SettingsDialog.vue'

const settingsOpen = ref(false)
const filePath = ref('')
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
  } catch (error) {
    alert(`设置加载失败: ${error}`)
  }
}

function closeSettings(): void {
  settingsOpen.value = false
  void arena.refresh()
  const target = settingsReturnFocus
  settingsReturnFocus = null
  void nextTick(() => { if (target?.isConnected) target.focus() })
}

function openFile(path: string): void {
  if (!path) {
    alert('先填文件路径')
    return
  }
  fileReturnFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null
  filePath.value = path
}

function closeFile(): void {
  filePath.value = ''
  const target = fileReturnFocus
  fileReturnFocus = null
  void nextTick(() => { if (target?.isConnected) target.focus() })
}

async function switchProfile(name: string): Promise<void> {
  try { await arena.profileAction('load', name) }
  catch (error) { alert(`切换方案失败: ${error}`) }
}

async function undoAll(): Promise<void> {
  if (!confirm('对所有卡片撤回最近一轮?')) return
  try { await arena.undoAll() } catch (error) { alert(`全部撤回失败: ${error}`) }
}

async function resetAll(): Promise<void> {
  if (!confirm('清空所有卡片的对话历史?')) return
  try { await arena.resetAll() } catch (error) { alert(`全部清空失败: ${error}`) }
}

function broadcast(content: string): void {
  for (const session of arena.state.sessions) void arena.send(session.id, content)
}

onMounted(() => void arena.refresh().catch(() => undefined))
</script>

<template>
  <IconSprite />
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
  <FileEditorDialog v-if="filePath" :key="filePath" :path="filePath" @close="closeFile" />
</template>
