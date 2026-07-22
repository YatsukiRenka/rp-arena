<!-- SPDX-License-Identifier: AGPL-3.0-only -->
<script setup lang="ts">
import {nextTick, onMounted, reactive, ref} from 'vue'

import {notify} from '@/composables/appFeedback'
import {arena} from '@/stores/arena'
import type {SettingsTab} from '@/types'
import AboutSettings from './settings/AboutSettings.vue'
import ChannelSettings from './settings/ChannelSettings.vue'
import GeneralSettings from './settings/GeneralSettings.vue'
import PromptSettings from './settings/PromptSettings.vue'
import UsageSettings from './settings/UsageSettings.vue'

const emit = defineEmits<{close: []; editFile: [path: string]}>()
const selected = ref<SettingsTab>('ge')
const visited = reactive(new Set<SettingsTab>(['ge']))
const dialog = ref<HTMLElement | null>(null)
const tabs: {id: SettingsTab; label: string}[] = [
  {id: 'ge', label: '通用'}, {id: 'ch', label: '渠道'}, {id: 'pr', label: '提示词'}, {id: 'us', label: '用量统计'}, {id: 'ab', label: '关于'},
]

function select(tab: SettingsTab, focus = false): void {
  visited.add(tab)
  selected.value = tab
  if (focus) nextTick(() => dialog.value?.querySelector<HTMLElement>(`#tab_${tab}`)?.focus())
}

function keydown(event: KeyboardEvent): void {
  if (event.key === 'Escape') {
    emit('close')
    return
  }
  const target = event.target as HTMLElement
  if (target.classList.contains('tab') && ['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) {
    let index = tabs.findIndex(tab => tab.id === selected.value)
    if (event.key === 'Home') index = 0
    else if (event.key === 'End') index = tabs.length - 1
    else index = (index + (event.key === 'ArrowRight' ? 1 : -1) + tabs.length) % tabs.length
    event.preventDefault()
    select(tabs[index].id, true)
    return
  }
  if (event.key !== 'Tab' || !dialog.value) return
  const items = [...dialog.value.querySelectorAll<HTMLElement>('button,[href],input,select,textarea,[tabindex]:not([tabindex="-1"])')]
    .filter(element => !element.hasAttribute('disabled') && !element.hidden && element.offsetParent !== null)
  if (!items.length) return
  if (event.shiftKey && document.activeElement === items[0]) { event.preventDefault(); items.at(-1)?.focus() }
  else if (!event.shiftKey && document.activeElement === items.at(-1)) { event.preventDefault(); items[0].focus() }
}

async function save(): Promise<void> {
  try { await arena.saveConfig(); await arena.refresh(); notify('配置已保存', 'success') }
  catch (error) { notify(`保存失败: ${error}`, 'error') }
}

onMounted(() => nextTick(() => dialog.value?.querySelector<HTMLElement>('.tab.on')?.focus()))
</script>

<template>
  <div id="settings" ref="dialog" class="overlay is-open" role="dialog" aria-modal="true" aria-label="RP Arena 设置" @keydown="keydown">
    <div class="panel" data-dialog-scope="settings">
      <div class="tabs" role="tablist" aria-label="设置分类">
        <button v-for="tab in tabs" :id="`tab_${tab.id}`" :key="tab.id" type="button" class="tab" :class="{on: selected === tab.id}" role="tab" :aria-selected="selected === tab.id" :aria-controls="`t_${tab.id}`" :tabindex="selected === tab.id ? 0 : -1" @click="select(tab.id)">{{ tab.label }}</button>
        <span class="tabs-spacer" /><button @click="save">保存配置</button><button class="sec" @click="emit('close')">关闭</button>
      </div>
      <section v-if="visited.has('ge')" v-show="selected === 'ge'" id="t_ge" role="tabpanel" aria-labelledby="tab_ge"><GeneralSettings /></section>
      <section v-if="visited.has('ch')" v-show="selected === 'ch'" id="t_ch" role="tabpanel" aria-labelledby="tab_ch"><ChannelSettings /></section>
      <section v-if="visited.has('pr')" v-show="selected === 'pr'" id="t_pr" role="tabpanel" aria-labelledby="tab_pr"><PromptSettings @edit-file="emit('editFile', $event)" /></section>
      <section v-if="visited.has('us')" v-show="selected === 'us'" id="t_us" role="tabpanel" aria-labelledby="tab_us"><UsageSettings /></section>
      <section v-if="visited.has('ab')" v-show="selected === 'ab'" id="t_ab" role="tabpanel" aria-labelledby="tab_ab"><AboutSettings /></section>
    </div>
  </div>
</template>
