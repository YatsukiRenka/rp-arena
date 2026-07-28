<!-- SPDX-License-Identifier: AGPL-3.0-only -->
<script setup lang="ts">
import {computed, reactive, ref, watch} from 'vue'

import {getJson, postJson} from '@/api/client'
import {confirmAction, notify} from '@/composables/appFeedback'
import {arena} from '@/stores/arena'
import type {ArenaConfig, Channel, ChannelType} from '@/types'
import AppSelect, {type SelectValue} from '../AppSelect.vue'

const defaultBaseUrls: Record<ChannelType, string> = {
  openai: 'https://api.openai.com/v1',
  anthropic: 'https://api.anthropic.com',
  gemini: 'https://generativelanguage.googleapis.com',
  deepseek: 'https://api.deepseek.com',
  glm: 'https://open.bigmodel.cn/api/paas/v4',
  'openai-compatible': '',
}

const channelTypeOptions: {value: ChannelType; label: string}[] = [
  {value: 'openai', label: 'OpenAI'},
  {value: 'anthropic', label: 'Anthropic'},
  {value: 'gemini', label: 'Gemini'},
  {value: 'deepseek', label: 'Deepseek'},
  {value: 'glm', label: 'GLM'},
  {value: 'openai-compatible', label: 'OpenAI兼容'},
]

const config = computed(() => arena.state.config as ArenaConfig)
const addModels = reactive<Record<string, string>>({})
const statuses = reactive<Record<string, {text: string; kind: 'idle' | 'ok' | 'error'}>>({})
const selectedId = ref<string | null>(null)

const selectedChannel = computed(() =>
  config.value.channels.find((channel) => channel.id === selectedId.value) ?? config.value.channels[0],
)
const selectedIndex = computed(() => selectedChannel.value ? config.value.channels.indexOf(selectedChannel.value) : -1)

watch(
  () => config.value.channels.map((channel) => channel.id),
  (channelIds) => {
    if (!selectedId.value || !channelIds.includes(selectedId.value)) selectedId.value = channelIds[0] ?? null
  },
  {immediate: true},
)

function selectChannel(channel: Channel): void {
  selectedId.value = channel.id
}

function addChannel(): void {
  const channelIds = new Set(config.value.channels.map((channel) => channel.id))
  let number = config.value.channels.length + 1
  while (channelIds.has(`ch${number}`)) number++
  const id = `ch${number}`
  config.value.channels.push({
    id,
    name: '',
    type: 'openai',
    base_url: defaultBaseUrls.openai,
    api_key: '',
    models: [],
  })
  selectedId.value = id
}

async function removeChannel(index: number): Promise<void> {
  const channel = config.value.channels[index]
  if (!channel || !await confirmAction(`删除渠道「${channel.id}」？`, {title: '删除渠道', confirmLabel: '删除', tone: 'danger'})) return

  const removedId = channel.id
  config.value.channels.splice(index, 1)
  if (selectedId.value === removedId) selectedId.value = config.value.channels[index]?.id ?? config.value.channels[index - 1]?.id ?? null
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
  if (selectedId.value === old) selectedId.value = next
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

function channelTypeLabel(type: ChannelType | undefined): string {
  return channelTypeOptions.find((option) => option.value === type)?.label ?? String(type || 'openai')
}

function normalizedUrl(value: string): string {
  return value.trim().replace(/\/+$/, '')
}

function isOfficialBaseUrl(value: string, type: ChannelType): boolean {
  const official = defaultBaseUrls[type]
  return Boolean(official) && normalizedUrl(value) === normalizedUrl(official)
}

function setChannelType(channel: Channel, value: SelectValue): void {
  const previousType = channel.type || 'openai'
  const nextType = String(value) as ChannelType
  if (!channel.base_url.trim() || isOfficialBaseUrl(channel.base_url, previousType)) {
    channel.base_url = defaultBaseUrls[nextType]
  }
  channel.type = nextType
}
</script>

<template>
  <div class="channel-settings">
    <div class="channel-workspace">
      <aside class="channel-sidebar" aria-label="渠道列表">
        <div class="channel-sidebar__head">
          <span class="channel-sidebar__title">渠道列表</span>
          <span class="hint">{{ config.channels.length }} 个</span>
        </div>
        <div class="channel-list" aria-label="选择要配置的渠道">
          <button v-for="channel in config.channels" :key="channel.id" type="button" class="channel-list__item" :class="{'is-selected': selectedChannel?.id === channel.id}" :aria-current="selectedChannel?.id === channel.id ? 'true' : undefined" @click="selectChannel(channel)">
            <span class="channel-list__marker" aria-hidden="true" />
            <span class="channel-list__copy">
              <strong>{{ channel.name || channel.id }}</strong>
              <span>{{ channel.id }} · {{ channelTypeLabel(channel.type) }}</span>
            </span>
            <span class="channel-list__count">{{ channel.models?.length || 0 }}</span>
          </button>
          <p v-if="!config.channels.length" class="channel-list__empty hint">尚未添加渠道</p>
        </div>
        <div class="channel-sidebar__footer">
          <button class="sec" type="button" @click="addChannel">+ 添加渠道</button>
        </div>
      </aside>

      <section class="channel-detail" aria-label="渠道设置">
        <template v-if="selectedChannel">
          <header class="channel-detail__head">
            <div>
              <p class="channel-detail__eyebrow">渠道设置</p>
              <h2>{{ selectedChannel.name || selectedChannel.id }}</h2>
              <p class="hint">{{ selectedChannel.id }} · {{ channelTypeLabel(selectedChannel.type) }} · {{ selectedChannel.models?.length || 0 }} 个模型</p>
            </div>
            <button class="warn" type="button" @click="removeChannel(selectedIndex)">删除渠道</button>
          </header>

          <div class="channel-detail__body">
            <div class="settings-note">
              <strong>协议与端点</strong>
              <span>六类渠道均按官方协议调用；前五类会预填官方端点。切换类型时，已经填写的自定义端点不会被覆盖。</span>
            </div>
            <section class="channel-section" aria-labelledby="channel-basic-heading">
              <div class="channel-section__head">
                <div>
                  <h3 id="channel-basic-heading">基本信息</h3>
                  <p class="hint">用于在卡片和配置中识别该渠道。</p>
                </div>
              </div>
              <div class="channel-field-grid">
                <label class="channel-field"><span class="lab">渠道 ID</span><input :value="selectedChannel.id" @change="renameChannel(selectedIndex, ($event.target as HTMLInputElement).value)"></label>
                <label class="channel-field"><span class="lab">名称</span><input v-model="selectedChannel.name"></label>
                <div class="channel-field"><span class="lab">类型</span><AppSelect :model-value="selectedChannel.type" :options="channelTypeOptions" aria-label="渠道类型" @update:model-value="setChannelType(selectedChannel, $event)" /></div>
              </div>
            </section>

            <section class="channel-section" aria-labelledby="channel-connection-heading">
              <div class="channel-section__head">
                <div>
                  <h3 id="channel-connection-heading">连接</h3>
                  <p class="hint">密钥保存在本地配置中；保存配置后生效。</p>
                </div>
              </div>
              <div class="channel-field-grid">
                <label class="channel-field channel-field--wide"><span class="lab">base_url</span><input v-model="selectedChannel.base_url" :placeholder="defaultBaseUrls[selectedChannel.type] || 'https://…'"></label>
                <label class="channel-field channel-field--wide"><span class="lab">api_key</span><input v-model="selectedChannel.api_key" type="password"></label>
                <label v-if="selectedChannel.type === 'anthropic'" class="channel-checkbox"><input type="checkbox" :checked="selectedChannel.cc_disguise !== false" @change="selectedChannel.cc_disguise = ($event.target as HTMLInputElement).checked"> 伪装 Claude Code</label>
              </div>
            </section>

            <section class="channel-section" aria-labelledby="channel-model-heading">
              <div class="channel-section__head">
                <div>
                  <h3 id="channel-model-heading">模型</h3>
                  <p class="hint">可供会话卡片选择；可先保存配置，再从上游同步。</p>
                </div>
                <button class="sec" type="button" @click="fetchModels(selectedChannel)">从上游获取</button>
              </div>
              <div class="mlist channel-model-list">
                <div v-if="!selectedChannel.models?.length" class="mitem hint">（空）</div>
                <div v-for="(model, modelIndex) in selectedChannel.models" :key="`${model}-${modelIndex}`" class="mitem">
                  <span>{{ model }}</span><span class="st" :class="statusFor(selectedChannel, model)?.kind">{{ statusFor(selectedChannel, model)?.text }}</span>
                  <label v-if="selectedChannel.type === 'anthropic' && model.includes('[1m]')" class="fx hint" title="模型名自带 [1m]，恒开"><input type="checkbox" checked disabled> 1m</label>
                  <label v-else-if="selectedChannel.type === 'anthropic'" class="fx" title="为该模型附带 1M 上下文 beta 头"><input type="checkbox" :checked="selectedChannel.ctx1m?.[model]" @change="toggleContext(selectedChannel, model, ($event.target as HTMLInputElement).checked)"> 1m</label>
                  <button class="sec fx" type="button" :aria-label="`测试模型 ${model}`" @click="testModel(selectedChannel, model)">测试</button><button class="warn fx" type="button" :aria-label="`删除模型 ${model}`" @click="selectedChannel.models.splice(modelIndex, 1)">删</button>
                </div>
              </div>
              <div class="channel-model-add"><input v-model="addModels[selectedChannel.id]" placeholder="模型名，手动添加" @keydown.enter.prevent="addModel(selectedChannel)"><button class="sec" type="button" @click="addModel(selectedChannel)">添加</button></div>
            </section>
          </div>
        </template>
        <div v-else class="channel-empty">
          <h2>还没有渠道</h2>
          <p class="hint">先添加一个渠道，再填写连接信息和模型列表。</p>
          <button type="button" @click="addChannel">+ 添加渠道</button>
        </div>
      </section>
    </div>
  </div>
</template>
