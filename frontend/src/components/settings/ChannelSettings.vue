<!-- SPDX-License-Identifier: AGPL-3.0-only -->
<script setup lang="ts">
import {computed, reactive} from 'vue'

import {getJson, postJson} from '@/api/client'
import {confirmAction, notify} from '@/composables/appFeedback'
import {arena} from '@/stores/arena'
import type {ArenaConfig, Channel, ChannelType} from '@/types'
import AppSelect, {type SelectValue} from '../AppSelect.vue'

const config = computed(() => arena.state.config as ArenaConfig)
const open = reactive(new Set<string>())
const addModels = reactive<Record<string, string>>({})
const statuses = reactive<Record<string, {text: string; kind: 'idle' | 'ok' | 'error'}>>({})

function toggle(channel: Channel): void {
  open.has(channel.id) ? open.delete(channel.id) : open.add(channel.id)
}

function addChannel(): void {
  const id = `ch${config.value.channels.length + 1}`
  config.value.channels.push({id, name: '', type: 'openai', base_url: '', api_key: '', models: []})
  open.add(id)
}

async function removeChannel(index: number): Promise<void> {
  const channel = config.value.channels[index]
  if (channel && await confirmAction(`删除渠道「${channel.id}」？`, {title: '删除渠道', confirmLabel: '删除', tone: 'danger'})) config.value.channels.splice(index, 1)
}

function renameChannel(index: number, raw: string): void {
  const channel = config.value.channels[index]
  const old = channel.id
  const next = raw.trim()
  if (!next || next === old) return
  if (config.value.channels.some((item, itemIndex) => itemIndex !== index && item.id === next)) {
    notify(`渠道 id「${next}」已存在`, 'error')
    return
  }
  channel.id = next
  let changed = 0
  for (const session of config.value.sessions) if (session.channel === old) { session.channel = next; changed++ }
  for (const session of arena.state.sessions) if (session.channel === old) session.channel = next
  if (open.delete(old)) open.add(next)
  if (changed) notify(`${changed} 张卡片已跟随改为渠道「${next}」（点「保存配置」生效）`, 'success')
}

function addModel(channel: Channel): void {
  const value = (addModels[channel.id] || '').trim()
  if (!value) return
  channel.models ||= []
  channel.models.push(value)
  addModels[channel.id] = ''
}

async function fetchModels(channel: Channel): Promise<void> {
  try {
    await arena.saveConfig()
    const response = await getJson<string[]>('/api/models?channel=' + encodeURIComponent(channel.id))
    const current = channel.models || []
    const merged = [...new Set([...current, ...response])]
    const added = merged.length - current.length
    channel.models = merged
    notify(`上游返回 ${response.length} 个，新增 ${added} 个，当前共 ${merged.length} 个`, 'success')
  } catch (error) {
    notify(`失败: ${error}`, 'error')
  }
}

async function testModel(channel: Channel, model: string): Promise<void> {
  const key = `${channel.id}\u0000${model}`
  statuses[key] = {text: '测试中…', kind: 'idle'}
  try {
    await arena.saveConfig()
    const response = await postJson<{ok: boolean; latency?: number; reply?: string; error?: string}>('/api/test_model', {channel: channel.id, model})
    statuses[key] = response.ok
      ? {text: `✓ ${response.latency}s ${response.reply || ''}`, kind: 'ok'}
      : {text: `✗ ${response.error}`, kind: 'error'}
  } catch (error) {
    statuses[key] = {text: `✗ ${error}`, kind: 'error'}
  }
}

function toggleContext(channel: Channel, model: string, checked: boolean): void {
  channel.ctx1m ||= {}
  if (checked) channel.ctx1m[model] = true
  else delete channel.ctx1m[model]
}

function statusFor(channel: Channel, model: string) {
  return statuses[`${channel.id}\u0000${model}`]
}

function setChannelType(channel: Channel, value: SelectValue): void {
  channel.type = String(value) as ChannelType
}
</script>

<template>
  <div>
    <p class="hint">type: openai=OpenAI兼容 · anthropic=Claude原生 · gemini=Gemini原生。模型列表供卡片下拉选择；「测试」会发一条 ping 验证可用性。</p>
    <div v-for="(channel, index) in config.channels" :key="channel.id" class="chbox">
      <div class="frow collapsible-head" @click.self="toggle(channel)">
        <button class="collapse-label" type="button" :aria-expanded="open.has(channel.id)" @click="toggle(channel)">{{ open.has(channel.id) ? '▾' : '▸' }} {{ channel.id }}</button>
        <span class="hint">{{ channel.name || '' }} · {{ channel.type || 'openai' }} · {{ channel.models?.length || 0 }} 个模型</span>
        <span class="head-spacer" />
        <button class="warn fx" @click="removeChannel(index)">删除渠道</button>
      </div>
      <template v-if="open.has(channel.id)">
        <div class="frow">
          <span class="lab">id</span><input class="compact-input" :value="channel.id" @change="renameChannel(index, ($event.target as HTMLInputElement).value)">
          <span class="lab">名称</span><input v-model="channel.name" class="compact-input">
          <span class="lab">type</span><AppSelect class="fx" :model-value="channel.type" :options="(['openai', 'anthropic', 'gemini'] as ChannelType[]).map(type => ({value: type, label: type}))" aria-label="渠道类型" @update:model-value="setChannelType(channel, $event)" />
          <label v-if="channel.type === 'anthropic'" class="fx"><input type="checkbox" :checked="channel.cc_disguise !== false" @change="channel.cc_disguise = ($event.target as HTMLInputElement).checked"> 伪装 Claude Code</label>
        </div>
        <div class="frow"><span class="lab base-label">base_url</span><input v-model="channel.base_url"></div>
        <div class="frow"><span class="lab base-label">api_key</span><input v-model="channel.api_key" type="password"></div>
        <div class="lab">模型列表</div>
        <div class="mlist">
          <div v-if="!channel.models?.length" class="mitem hint">（空）</div>
          <div v-for="(model, modelIndex) in channel.models" :key="`${model}-${modelIndex}`" class="mitem">
            <span>{{ model }}</span><span class="st" :class="statusFor(channel, model)?.kind">{{ statusFor(channel, model)?.text }}</span>
            <label v-if="channel.type === 'anthropic' && model.includes('[1m]')" class="fx hint" title="模型名自带 [1m]，恒开"><input type="checkbox" checked disabled> 1m</label>
            <label v-else-if="channel.type === 'anthropic'" class="fx" title="为该模型附带 1M 上下文 beta 头"><input type="checkbox" :checked="channel.ctx1m?.[model]" @change="toggleContext(channel, model, ($event.target as HTMLInputElement).checked)"> 1m</label>
            <button class="sec fx" @click="testModel(channel, model)">测试</button><button class="warn fx" @click="channel.models.splice(modelIndex, 1)">删</button>
          </div>
        </div>
        <div class="frow"><input v-model="addModels[channel.id]" placeholder="模型名，手动添加" @keydown.enter.prevent="addModel(channel)"><button class="sec fx" @click="addModel(channel)">添加</button><button class="sec fx" @click="fetchModels(channel)">从上游获取</button></div>
      </template>
    </div>
    <button class="sec" @click="addChannel">+ 添加渠道</button>
  </div>
</template>
