<!-- SPDX-License-Identifier: AGPL-3.0-only -->
<script setup lang="ts">
import {computed, reactive, ref, watch} from 'vue'

import {downloadText, getJson, postJson} from '@/api/client'
import {confirmAction, notify} from '@/composables/appFeedback'
import {arena} from '@/stores/arena'
import type {ApiResult, ArenaConfig, PromptProfile} from '@/types'

const emit = defineEmits<{editFile: [path: string]}>()
const config = computed(() => arena.state.config as ArenaConfig)
const previews = reactive<Record<string, {sample: string; output: string; count: string; error: string}>>({})
const importInput = ref<HTMLInputElement | null>(null)
const importIndex = ref<number | null>(null)
const selectedId = ref<string | null>(null)

const cardTemplate = {name: '', description: '', language: 'zh-Hans', summary: '', world_book: [], cg_book: [], pre_text: '', post_text: '', is_anonymous: false, banned_words: [], pre_prompt: '', cover: null, cover_tiny: '', opening_statement: '', suggested_questions: [], suggested_questions_after_answer: {enabled: true}, bg_image: '', bg_mobile: '', category: 0, builtInCss: '', mod_permission: 4, shortcut_commands: [], is_available_not_public: true, preset_type: 1, preset_chats: [], tags: [], type: 1, bgm: {tracks: [], autoplay: true}, default_sent_message_count: 4}

const selectedPrompt = computed(() =>
  config.value.prompts.find((profile) => profile.id === selectedId.value) ?? config.value.prompts[0],
)
const selectedIndex = computed(() => selectedPrompt.value ? config.value.prompts.indexOf(selectedPrompt.value) : -1)

watch(
  () => config.value.prompts.map((profile) => profile.id),
  (profileIds) => {
    if (!selectedId.value || !profileIds.includes(selectedId.value)) selectedId.value = profileIds[0] ?? null
  },
  {immediate: true},
)

function stateFor(profile: PromptProfile) {
  return previews[profile.id] ||= {sample: '', output: '', count: '', error: ''}
}

function selectPrompt(profile: PromptProfile): void {
  selectedId.value = profile.id
}

function importFileStem(profile: PromptProfile): string {
  return encodeURIComponent(profile.id).replace(/%/g, '_')
}

function addPrompt(): void {
  const promptIds = new Set(config.value.prompts.map((profile) => profile.id))
  let number = config.value.prompts.length + 1
  while (promptIds.has('p' + number)) number++
  const id = 'p' + number
  config.value.prompts.push({id, name: '', base_prompt_file: '', worldbook_file: '', persona: '', scan_depth: 10, replacements: []})
  selectedId.value = id
}

async function removePrompt(index: number): Promise<void> {
  const profile = config.value.prompts[index]
  if (!profile || !await confirmAction(`删除档案「${profile.id}」？`, {title: '删除提示词档案', confirmLabel: '删除', tone: 'danger'})) return

  const removedId = profile.id
  config.value.prompts.splice(index, 1)
  if (selectedId.value === removedId) selectedId.value = config.value.prompts[index]?.id ?? config.value.prompts[index - 1]?.id ?? null
}

function renamePrompt(index: number, raw: string, input?: HTMLInputElement): void {
  const profile = config.value.prompts[index]
  const old = profile.id
  const next = raw.trim()
  const restoreInput = () => { if (input) input.value = old }
  if (!next || next === old) {
    restoreInput()
    return
  }
  if (config.value.prompts.some((item, itemIndex) => itemIndex !== index && item.id === next)) {
    notify(`档案 id「${next}」已存在`, 'error')
    restoreInput()
    return
  }
  profile.id = next
  let changed = 0
  for (const session of config.value.sessions) if (session.prompt === old) { session.prompt = next; changed++ }
  for (const session of arena.state.sessions) if (session.prompt === old) session.prompt = next
  if (selectedId.value === old) selectedId.value = next
  if (previews[old]) { previews[next] = previews[old]; delete previews[old] }
  if (changed) notify(`${changed} 张卡片已跟随改为档案「${next}」（点「保存配置」生效）`, 'success')
}

function handleRenamePrompt(index: number, event: Event): void {
  const input = event.target as HTMLInputElement
  renamePrompt(index, input.value, input)
}

function beginImport(index: number): void {
  importIndex.value = index
  importInput.value?.click()
}

async function importCard(event: Event): Promise<void> {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  const index = importIndex.value
  importIndex.value = null
  if (!file || index == null) return
  try {
    const data = JSON.parse(await file.text()) as {pre_prompt?: string; world_book?: unknown[]; name?: string}
    const profile = config.value.prompts[index]
    const base = data.pre_prompt || ''
    const worldbook = data.world_book || []
    if (!base && !worldbook.length) throw new Error('该文件里没有 pre_prompt 或 world_book 字段')
    const fileStem = importFileStem(profile)
    if (base) {
      const path = `assets/import_${fileStem}_prompt.md`
      await postJson('/api/file', {path, content: base})
      profile.base_prompt_file = path
    }
    if (worldbook.length) {
      const path = `assets/import_${fileStem}_worldbook.json`
      await postJson('/api/file', {path, content: JSON.stringify({world_book: worldbook}, null, 1)})
      profile.worldbook_file = path
    }
    if (!profile.name && data.name) profile.name = data.name
    await arena.saveConfig()
    notify(`已导入：pre_prompt ${base.length} 字符，世界书 ${worldbook.length} 条（已写入 assets/ 并保存配置）`, 'success')
  } catch (error) {
    notify(`导入失败: ${error}`, 'error')
  }
}

async function fileContent(path: string): Promise<string> {
  if (!path) return ''
  const response = await getJson<ApiResult & {content?: string}>('/api/file?path=' + encodeURIComponent(path))
  return response.content || ''
}

async function exportCard(profile: PromptProfile): Promise<void> {
  try {
    const base = await fileContent(profile.base_prompt_file)
    let worldbook: unknown[] = []
    try { worldbook = (JSON.parse(await fileContent(profile.worldbook_file)) as {world_book?: unknown[]}).world_book || [] } catch { worldbook = [] }
    const card = {...cardTemplate, name: profile.name || profile.id, pre_prompt: base, world_book: worldbook}
    downloadText(JSON.stringify(card, null, 1), `${profile.name || profile.id}.json`)
  } catch (error) { notify(`导出失败: ${error}`, 'error') }
}

async function preview(profile: PromptProfile): Promise<void> {
  const view = stateFor(profile)
  view.error = ''
  view.count = '生成中…'
  try {
    const response = await postJson<{ok: boolean; system: string; chars: number; error?: string}>('/api/preview', {prompt: profile, sample: view.sample})
    view.output = response.system
    view.count = `${response.chars} 字符`
  } catch (error) {
    view.error = String(error)
    view.count = ''
  }
}
</script>

<template>
  <div class="prompt-settings">
    <div class="prompt-workspace">
      <aside class="prompt-sidebar" aria-label="提示词档案列表">
        <div class="prompt-sidebar__head">
          <span class="prompt-sidebar__title">提示词档案</span>
          <span class="hint">{{ config.prompts.length }} 个</span>
        </div>
        <div class="prompt-list" aria-label="选择要编辑的提示词档案">
          <button v-for="profile in config.prompts" :key="profile.id" type="button" class="prompt-list__item" :class="{'is-selected': selectedPrompt?.id === profile.id}" :aria-current="selectedPrompt?.id === profile.id ? 'true' : undefined" @click="selectPrompt(profile)">
            <span class="prompt-list__marker" aria-hidden="true" />
            <span class="prompt-list__copy">
              <strong>{{ profile.name || profile.id }}</strong>
              <span>{{ profile.id }} · 扫描 {{ profile.scan_depth ?? 10 }} 条</span>
            </span>
            <span class="prompt-list__count">{{ profile.replacements?.length || 0 }}</span>
          </button>
          <p v-if="!config.prompts.length" class="prompt-list__empty hint">尚未添加提示词档案</p>
        </div>
        <div class="prompt-sidebar__footer">
          <button class="sec" type="button" @click="addPrompt">+ 添加提示词档案</button>
        </div>
      </aside>

      <section class="prompt-detail" aria-label="提示词档案设置">
        <template v-if="selectedPrompt">
          <header class="prompt-detail__head">
            <div>
              <p class="prompt-detail__eyebrow">提示词档案</p>
              <h2>{{ selectedPrompt.name || selectedPrompt.id }}</h2>
              <p class="hint">{{ selectedPrompt.id }} · 扫描 {{ selectedPrompt.scan_depth ?? 10 }} 条消息 · {{ selectedPrompt.replacements?.length || 0 }} 条替换规则 · 修改后请点顶部“保存配置”生效</p>
            </div>
            <div class="prompt-detail__actions">
              <button class="sec" type="button" title="从风月平台游戏卡 JSON 导入 pre_prompt 与世界书" @click="beginImport(selectedIndex)">导入</button>
              <button class="sec" type="button" title="导出为风月平台游戏卡 JSON（非消息体字段留空）" @click="exportCard(selectedPrompt)">导出</button>
              <button class="warn" type="button" @click="removePrompt(selectedIndex)">删除</button>
            </div>
          </header>

          <div class="prompt-detail__body">
            <div class="settings-note">
              <strong>档案结构</strong>
              <span>框架文件、世界书、自定义提示词和替换规则会共同组成最终 System；文件路径相对工具目录，点“编辑”可直接修改内容。</span>
            </div>
            <section class="prompt-section" aria-labelledby="prompt-basic-heading">
              <div class="prompt-section__head">
                <div>
                  <h3 id="prompt-basic-heading">基本信息</h3>
                  <p class="hint">档案 ID 会同步更新引用它的会话卡片。</p>
                </div>
              </div>
              <div class="prompt-field-grid">
                <label class="prompt-field"><span class="lab">档案 ID</span><input :value="selectedPrompt.id" @change="handleRenamePrompt(selectedIndex, $event)"></label>
                <label class="prompt-field"><span class="lab">名称</span><input v-model="selectedPrompt.name"></label>
                <label class="prompt-field"><span class="lab">扫描深度</span><input v-model.number="selectedPrompt.scan_depth" type="number"></label>
              </div>
            </section>

            <section class="prompt-section" aria-labelledby="prompt-files-heading">
              <div class="prompt-section__head">
                <div>
                  <h3 id="prompt-files-heading">源文件</h3>
                  <p class="hint">路径相对工具目录；可在独立编辑器中直接修改内容。</p>
                </div>
              </div>
              <div class="prompt-file-list">
                <div v-for="key in (['base_prompt_file', 'worldbook_file'] as const)" :key="key" class="prompt-file-field">
                  <label class="lab" :for="'prompt-' + selectedPrompt.id + '-' + key">{{ key }}</label>
                  <div class="prompt-file-field__control">
                    <input :id="'prompt-' + selectedPrompt.id + '-' + key" v-model="selectedPrompt[key]">
                    <button class="sec" type="button" @click="emit('editFile', selectedPrompt[key])">编辑</button>
                  </div>
                </div>
              </div>
            </section>

            <section class="prompt-section" aria-labelledby="prompt-persona-heading">
              <div class="prompt-section__head">
                <div>
                  <h3 id="prompt-persona-heading">自定义提示词</h3>
                  <p class="hint">会以「用户自定义提示词」标签拼入 System。</p>
                </div>
              </div>
              <textarea v-model="selectedPrompt.persona" aria-label="自定义提示词" placeholder="此处输入自定义提示词，可用于填写预设人设/额外规则等内容" />
            </section>

            <section class="prompt-section" aria-labelledby="prompt-replacements-heading">
              <div class="prompt-section__head">
                <div>
                  <h3 id="prompt-replacements-heading">替换规则</h3>
                  <p class="hint">拼装完 System 后依序执行；右侧留空即可删除匹配到的内容。</p>
                </div>
                <button class="sec" type="button" @click="(selectedPrompt.replacements ||= []).push(['', ''])">+ 添加规则</button>
              </div>
              <p v-if="!selectedPrompt.replacements?.length" class="prompt-section__empty hint">尚未添加替换规则。</p>
              <div v-for="(replacement, replacementIndex) in selectedPrompt.replacements || []" :key="replacementIndex" class="prompt-replacement">
                <textarea v-model="replacement[0]" rows="1" aria-label="查找文本" placeholder="查找文本（在拼装完的 System 里整体匹配）" />
                <span class="prompt-replacement__arrow" aria-hidden="true">→</span>
                <textarea v-model="replacement[1]" rows="1" aria-label="替换文本" placeholder="替换为（留空 = 删除该段）" />
                <button class="warn" type="button" @click="selectedPrompt.replacements?.splice(replacementIndex, 1)">删</button>
              </div>
            </section>

            <section class="prompt-section" aria-labelledby="prompt-preview-heading">
              <div class="prompt-section__head">
                <div>
                  <h3 id="prompt-preview-heading">预览拼装结果</h3>
                  <p class="hint">用一条模拟消息检查世界书关键词和替换规则的最终效果。</p>
                </div>
              </div>
              <div class="prompt-preview-form">
                <label class="prompt-preview-field"><span class="lab">模拟消息</span><input v-model="stateFor(selectedPrompt).sample" placeholder="模拟最近一条玩家消息，用于触发世界书关键词（如：Jill Dana）"></label>
                <button class="sec" type="button" @click="preview(selectedPrompt)">预览</button>
                <span class="hint">{{ stateFor(selectedPrompt).count }}</span>
              </div>
              <p v-if="stateFor(selectedPrompt).error" class="err">预览失败: {{ stateFor(selectedPrompt).error }}</p>
              <textarea v-if="stateFor(selectedPrompt).output" v-model="stateFor(selectedPrompt).output" class="preview-output" aria-label="拼装后的 System 预览" readonly />
            </section>
          </div>
        </template>
        <div v-else class="prompt-empty">
          <h2>还没有提示词档案</h2>
          <p class="hint">先添加一个档案，再关联框架文件、世界书和自定义提示词。</p>
          <button type="button" @click="addPrompt">+ 添加提示词档案</button>
        </div>
      </section>
    </div>
    <input ref="importInput" hidden type="file" accept=".json,application/json" @change="importCard">
  </div>
</template>
