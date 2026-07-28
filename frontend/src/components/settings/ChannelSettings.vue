<!-- SPDX-License-Identifier: AGPL-3.0-only -->
<script setup lang="ts">
import {computed, onMounted, reactive, ref, watch} from 'vue'

import {getJson, postJson} from '@/api/client'
import {confirmAction, notify} from '@/composables/appFeedback'
import {arena} from '@/stores/arena'
import type {
  ArenaConfig,
  Channel,
  ChannelType,
  ProviderCatalog,
  ProviderPreset,
} from '@/types'
import AppSelect, {type SelectValue} from '../AppSelect.vue'

const defaultBaseUrls: Record<ChannelType, string> = {
  openai: 'https://api.openai.com/v1',
  anthropic: 'https://api.anthropic.com',
  gemini: 'https://generativelanguage.googleapis.com',
  deepseek: 'https://api.deepseek.com',
  glm: 'https://api.z.ai/api/paas/v4',
  'openai-compatible': '',
  'openai-responses': 'https://api.openai.com',
  'openai-chat-completion': 'https://api.openai.com',
  'claude-code': 'https://api.anthropic.com',
  'google-ai-studio': 'https://generativelanguage.googleapis.com',
  'google-vertex-ai': 'https://aiplatform.googleapis.com',
  'google-antigravity': 'https://daily-cloudcode-pa.sandbox.googleapis.com',
  'google-gemini-cli': 'https://cloudcode-pa.googleapis.com',
  'github-copilot': 'https://api.githubcopilot.com',
  'openai-codex': 'https://chatgpt.com/backend-api/codex/responses',
  'xai-grok-build': 'https://api.x.ai',
  ollama: 'http://localhost:11434/api',
  zed: 'https://zed.dev',
}

const channelTypeOptions: {value: ChannelType; label: string}[] = [
  {value: 'openai', label: 'OpenAI'},
  {value: 'anthropic', label: 'Anthropic'},
  {value: 'gemini', label: 'Gemini'},
  {value: 'deepseek', label: 'Deepseek'},
  {value: 'glm', label: 'Z.AI（兼容旧 glm 配置）'},
  {value: 'openai-compatible', label: 'OpenAI兼容'},
  {value: 'openai-responses', label: 'OpenAI Responses'},
  {value: 'openai-chat-completion', label: 'OpenAI Chat Completions'},
  {value: 'claude-code', label: 'Claude Code'},
  {value: 'google-ai-studio', label: 'Google AI Studio'},
  {value: 'google-vertex-ai', label: 'Google Vertex AI'},
  {value: 'google-antigravity', label: 'Google Antigravity'},
  {value: 'google-gemini-cli', label: 'Google Gemini CLI'},
  {value: 'github-copilot', label: 'GitHub Copilot'},
  {value: 'openai-codex', label: 'OpenAI Codex'},
  {value: 'xai-grok-build', label: 'xAI Grok Build'},
  {value: 'ollama', label: 'Ollama'},
  {value: 'zed', label: 'Zed'},
]

const config = computed(() => arena.state.config as ArenaConfig)
const catalog = ref<ProviderCatalog | null>(null)
const catalogError = ref('')
const addModels = reactive<Record<string, string>>({})
const statuses = reactive<Record<string, {text: string; kind: 'idle' | 'ok' | 'error'}>>({})
const selectedId = ref<string | null>(null)
const advancedDrafts = reactive<Record<string, {
  extraHeaders: string
  extraBody: string
  modelOptions: string
}>>({})

const selectedChannel = computed(() =>
  config.value.channels.find((channel) => channel.id === selectedId.value) ?? config.value.channels[0],
)
const selectedIndex = computed(() => selectedChannel.value ? config.value.channels.indexOf(selectedChannel.value) : -1)
const providerPresetOptions = computed(() => [
  {value: '', label: '自定义 / 旧版兼容渠道'},
  ...(catalog.value?.providers || []).map((provider) => ({
    value: provider.key,
    label: `${provider.category} · ${provider.name}`,
  })),
])
const selectedPreset = computed(() => presetFor(selectedChannel.value))
const selectedTypeDefinition = computed(() => catalog.value?.provider_types.find(
  (definition) => definition.id === selectedChannel.value?.type,
))
const selectedConnectionFields = computed(() => selectedTypeDefinition.value?.connection_fields || [])
const selectedAuthOptions = computed(() => (selectedPreset.value?.auth_types || []).map(
  (value) => ({value, label: value}),
))
const advancedDraft = computed(() => {
  const channel = selectedChannel.value
  if (!channel) return {extraHeaders: '', extraBody: '', modelOptions: ''}
  return ensureAdvancedDraft(channel)
})

watch(
  () => config.value.channels.map((channel) => channel.id),
  (channelIds) => {
    if (!selectedId.value || !channelIds.includes(selectedId.value)) selectedId.value = channelIds[0] ?? null
  },
  {immediate: true},
)
watch(selectedId, () => {
  if (selectedChannel.value) syncAdvancedDraft(selectedChannel.value)
})

onMounted(() => void loadCatalog())

async function loadCatalog(): Promise<void> {
  try {
    catalog.value = await getJson<ProviderCatalog>('/api/catalog')
    catalogError.value = ''
  } catch (error) {
    catalogError.value = String(error)
  }
}

function presetFor(channel?: Channel): ProviderPreset | undefined {
  const key = channel?.provider || channel?.provider_id
  return catalog.value?.providers.find((provider) => provider.key === key)
}

function prettyJson(value: unknown): string {
  if (!value || typeof value !== 'object' || !Object.keys(value).length) return ''
  return JSON.stringify(value, null, 2)
}

function ensureAdvancedDraft(channel: Channel) {
  advancedDrafts[channel.id] ||= {
    extraHeaders: prettyJson(channel.extra_headers),
    extraBody: prettyJson(channel.extra_body),
    modelOptions: prettyJson(channel.model_options),
  }
  return advancedDrafts[channel.id]
}

function syncAdvancedDraft(channel: Channel): void {
  advancedDrafts[channel.id] = {
    extraHeaders: prettyJson(channel.extra_headers),
    extraBody: prettyJson(channel.extra_body),
    modelOptions: prettyJson(channel.model_options),
  }
}

function parseObjectJson(raw: string, label: string): Record<string, unknown> | undefined {
  if (!raw.trim()) return undefined
  let value: unknown
  try {
    value = JSON.parse(raw)
  } catch (error) {
    throw new Error(`${label} 不是有效 JSON：${error}`)
  }
  if (!value || typeof value !== 'object' || Array.isArray(value)) {
    throw new Error(`${label} 必须是 JSON 对象`)
  }
  return value as Record<string, unknown>
}

function saveAdvanced(channel: Channel): void {
  const draft = ensureAdvancedDraft(channel)
  try {
    const headers = parseObjectJson(draft.extraHeaders, 'extra_headers')
    if (headers && Object.values(headers).some((value) => typeof value !== 'string')) {
      throw new Error('extra_headers 的值必须全部是字符串')
    }
    channel.extra_headers = headers as Record<string, string> | undefined
    channel.extra_body = parseObjectJson(draft.extraBody, 'extra_body')
    channel.model_options = parseObjectJson(
      draft.modelOptions, 'model_options',
    ) as Record<string, Record<string, unknown>> | undefined
    notify('高级字段已写入当前配置草稿；点「保存配置」后生效', 'success')
  } catch (error) {
    notify(String(error), 'error')
  }
}

function selectChannel(channel: Channel): void {
  selectedId.value = channel.id
}

function addChannel(): void {
  const channelIds = new Set(config.value.channels.map((channel) => channel.id))
  let number = config.value.channels.length + 1
  while (channelIds.has(`ch${number}`)) number++
  const id = `ch${number}`
  const preset = catalog.value?.providers.find((provider) => provider.key === 'open-ai')
  const channel: Channel = {
    id,
    name: preset?.name || '',
    type: preset?.type || 'openai',
    base_url: preset?.base_url || defaultBaseUrls.openai,
    api_key: '',
    models: [...(preset?.model_ids || [])],
  }
  if (preset) {
    channel.provider = preset.key
    channel.auth_type = preset.auth_types[0]
    channel.use_raw_base_url = preset.use_raw_base_url
  }
  config.value.channels.push(channel)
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

function setProviderPreset(channel: Channel, value: SelectValue): void {
  const key = String(value || '')
  if (!key) {
    delete channel.provider
    delete channel.provider_id
    return
  }
  const preset = catalog.value?.providers.find((provider) => provider.key === key)
  if (!preset) return
  channel.provider = preset.key
  delete channel.provider_id
  channel.type = preset.type
  channel.name ||= preset.name
  channel.base_url = preset.base_url
  channel.auth_type = preset.auth_types[0]
  channel.use_raw_base_url = preset.use_raw_base_url
  channel.models = [...new Set([...(channel.models || []), ...preset.model_ids])]
}

function setChannelType(channel: Channel, value: SelectValue): void {
  const previousType = channel.type || 'openai'
  const nextType = String(value) as ChannelType
  if (!channel.base_url.trim() || isOfficialBaseUrl(channel.base_url, previousType)) {
    channel.base_url = defaultBaseUrls[nextType]
  }
  channel.type = nextType
  delete channel.provider
  delete channel.provider_id
  delete channel.auth_type
  delete channel.use_raw_base_url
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
              <strong>统一渠道目录</strong>
              <span v-if="catalog">内置 {{ catalog.counts.providers }} 个渠道预设、{{ catalog.counts.models }} 个模型和 {{ catalog.provider_types.length }} 类协议，来源版本 {{ catalog.source.commit?.slice(0, 12) }}。旧配置继续兼容。</span>
              <span v-else-if="catalogError">目录加载失败：{{ catalogError }}</span>
              <span v-else>正在加载内置渠道目录…</span>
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
                <div class="channel-field channel-field--wide"><span class="lab">渠道预设</span><AppSelect :model-value="selectedChannel.provider || selectedChannel.provider_id || ''" :options="providerPresetOptions" aria-label="渠道预设" @update:model-value="setProviderPreset(selectedChannel, $event)" /></div>
                <div class="channel-field"><span class="lab">类型</span><AppSelect :model-value="selectedChannel.type" :options="channelTypeOptions" aria-label="渠道类型" @update:model-value="setChannelType(selectedChannel, $event)" /></div>
              </div>
              <p v-if="selectedTypeDefinition?.manual_auth" class="hint">此账号型协议在 Alpha 版使用手动凭据模式：请填入已经取得的 {{ selectedTypeDefinition.credential }}；不会自动发起 VS Code 扩展中的 OAuth / 设备登录。</p>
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
                <label class="channel-field channel-field--wide"><span class="lab">api_key / token</span><input v-model="selectedChannel.api_key" type="password"></label>
                <div v-if="selectedAuthOptions.length > 1" class="channel-field"><span class="lab">凭据类型</span><AppSelect :model-value="selectedChannel.auth_type || selectedAuthOptions[0]?.value" :options="selectedAuthOptions" aria-label="凭据类型" @update:model-value="selectedChannel.auth_type = String($event)" /></div>
                <label v-if="selectedConnectionFields.includes('project')" class="channel-field"><span class="lab">project</span><input v-model="selectedChannel.project" placeholder="Google Cloud project ID"></label>
                <label v-if="selectedConnectionFields.includes('location')" class="channel-field"><span class="lab">location</span><input v-model="selectedChannel.location" placeholder="global"></label>
                <label v-if="selectedConnectionFields.includes('account_id')" class="channel-field"><span class="lab">account_id</span><input v-model="selectedChannel.account_id" placeholder="ChatGPT account ID"></label>
                <div v-if="selectedConnectionFields.includes('api_format')" class="channel-field"><span class="lab">api_format</span><AppSelect :model-value="selectedChannel.api_format || 'chat'" :options="[{value: 'chat', label: 'Chat Completions'}, {value: 'responses', label: 'Responses'}, {value: 'messages', label: 'Anthropic Messages'}]" aria-label="Copilot API 格式" @update:model-value="selectedChannel.api_format = String($event) as 'chat' | 'responses' | 'messages'" /></div>
                <div v-if="selectedChannel.type === 'zed'" class="channel-field"><span class="lab">Zed 上游协议</span><AppSelect :model-value="selectedChannel.zed_upstream_provider || 'open_ai'" :options="[{value: 'open_ai', label: 'OpenAI Responses'}, {value: 'anthropic', label: 'Anthropic'}, {value: 'google', label: 'Google'}, {value: 'x_ai', label: 'xAI'}]" aria-label="Zed 上游协议" @update:model-value="selectedChannel.zed_upstream_provider = String($event) as 'anthropic' | 'open_ai' | 'google' | 'x_ai'" /></div>
                <label v-if="selectedChannel.type === 'anthropic' || selectedChannel.type === 'claude-code'" class="channel-checkbox"><input type="checkbox" :checked="selectedChannel.cc_disguise ?? selectedChannel.type === 'claude-code'" @change="selectedChannel.cc_disguise = ($event.target as HTMLInputElement).checked"> Claude Code 请求标识</label>
              </div>
            </section>

            <section class="channel-section" aria-labelledby="channel-advanced-heading">
              <div class="channel-section__head">
                <div>
                  <h3 id="channel-advanced-heading">渠道特有字段</h3>
                  <p class="hint">用于上游目录中的 extraHeaders、extraBody 和逐模型覆盖；结构字段与认证标头会由后端保护，不能在这里覆盖。</p>
                </div>
              </div>
              <div class="channel-field-grid">
                <label class="channel-field channel-field--wide"><span class="lab">extra_headers (JSON)</span><textarea v-model="advancedDraft.extraHeaders" rows="4" placeholder="{&#10;  &quot;X-Custom&quot;: &quot;value&quot;&#10;}"></textarea></label>
                <label class="channel-field channel-field--wide"><span class="lab">extra_body (JSON)</span><textarea v-model="advancedDraft.extraBody" rows="5" placeholder="{&#10;  &quot;provider_option&quot;: true&#10;}"></textarea></label>
                <label class="channel-field channel-field--wide"><span class="lab">model_options (JSON)</span><textarea v-model="advancedDraft.modelOptions" rows="5" placeholder="{&#10;  &quot;model-id&quot;: {&quot;temperature&quot;: 0.7}&#10;}"></textarea></label>
              </div>
              <button class="sec" type="button" @click="saveAdvanced(selectedChannel)">应用高级字段</button>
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
                  <label v-if="['anthropic', 'claude-code'].includes(selectedChannel.type) && model.includes('[1m]')" class="fx hint" title="模型名自带 [1m]，恒开"><input type="checkbox" checked disabled> 1m</label>
                  <label v-else-if="['anthropic', 'claude-code'].includes(selectedChannel.type)" class="fx" title="为该模型附带 1M 上下文 beta 头"><input type="checkbox" :checked="selectedChannel.ctx1m?.[model]" @change="toggleContext(selectedChannel, model, ($event.target as HTMLInputElement).checked)"> 1m</label>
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
