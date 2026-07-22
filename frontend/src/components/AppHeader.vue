<!-- SPDX-License-Identifier: AGPL-3.0-only -->
<script setup lang="ts">
import AppIcon from './AppIcon.vue'
import AppSelect, {type SelectValue} from './AppSelect.vue'

defineProps<{
  profiles: string[]
  currentProfile: string
  sessionCount: number
  theme: 'light' | 'dark'
}>()

const emit = defineEmits<{
  profile: [name: string]
  undoAll: []
  resetAll: []
  export: []
  settings: []
  theme: []
}>()

function selectProfile(value: SelectValue): void {
  emit('profile', String(value))
}
</script>

<template>
  <header class="top-dock" aria-label="RP Arena 工具栏">
    <div class="brand">
      <span class="brand-mark"><AppIcon name="sparkles" /></span>
      <span class="brand-copy"><span class="brand-title">RP Arena</span><span class="brand-subtitle">多模型角色扮演评测台</span></span>
    </div>
    <div class="profile-pill">
      <label for="profSel">当前方案</label>
      <AppSelect id="profSel" :model-value="currentProfile" :options="profiles.map(name => ({value: name, label: name}))" title="配置方案（切换时当前方案自动保存）" aria-label="当前配置方案" @update:model-value="selectProfile" />
    </div>
    <div class="workspace-summary" aria-live="polite"><span class="status-dot" />{{ sessionCount }} 个会话</div>
    <nav class="top-actions" aria-label="会话工具">
      <button type="button" class="sec" title="所有卡片撤回最近一轮" aria-label="全部撤回一轮" @click="emit('undoAll')"><AppIcon name="undo" /><span class="toolbar-label">撤回</span></button>
      <button type="button" class="warn destructive-compact" title="清空所有卡片历史" aria-label="清空全部历史" @click="emit('resetAll')"><AppIcon name="reset" /><span class="toolbar-label">清空</span></button>
      <span class="toolbar-divider" aria-hidden="true" />
      <button type="button" class="sec" aria-label="导出全部会话" @click="emit('export')"><AppIcon name="export" /><span class="toolbar-label">导出</span></button>
      <button type="button" class="sec" aria-label="打开设置" @click="emit('settings')"><AppIcon name="gear" /><span class="toolbar-label">设置</span></button>
      <button type="button" class="sec icon-action" id="themeBtn" :aria-label="`切换为${theme === 'light' ? '深色' : '浅色'}外观`" @click="emit('theme')"><AppIcon :name="theme === 'light' ? 'moon' : 'sun'" /></button>
      <a id="gh" href="https://github.com/YatsukiRenka/rp-arena" target="_blank" rel="noopener noreferrer" title="GitHub 仓库" aria-label="打开 GitHub 仓库"><svg viewBox="0 0 16 16" fill="currentColor" aria-hidden="true"><path d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27.68 0 1.36.09 2 .27 1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.01 8.01 0 0 0 16 8c0-4.42-3.58-8-8-8z"/></svg></a>
    </nav>
  </header>
</template>
