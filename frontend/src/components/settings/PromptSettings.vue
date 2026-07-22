<!-- SPDX-License-Identifier: AGPL-3.0-only -->
<script setup lang="ts">
import {computed, reactive, ref} from 'vue'

import {downloadText, getJson, postJson} from '@/api/client'
import {confirmAction, notify} from '@/composables/appFeedback'
import {arena} from '@/stores/arena'
import type {ApiResult, ArenaConfig, PromptProfile} from '@/types'

const emit = defineEmits<{editFile: [path: string]}>()
const config = computed(() => arena.state.config as ArenaConfig)
const open = reactive(new Set<string>())
const previews = reactive<Record<string, {sample: string; output: string; count: string; error: string}>>({})
const importInput = ref<HTMLInputElement | null>(null)
const importIndex = ref<number | null>(null)

const cardTemplate = {name: '', description: '', language: 'zh-Hans', summary: '', world_book: [], cg_book: [], pre_text: '', post_text: '', is_anonymous: false, banned_words: [], pre_prompt: '', cover: null, cover_tiny: '', opening_statement: '', suggested_questions: [], suggested_questions_after_answer: {enabled: true}, bg_image: '', bg_mobile: '', category: 0, builtInCss: '', mod_permission: 4, shortcut_commands: [], is_available_not_public: true, preset_type: 1, preset_chats: [], tags: [], type: 1, bgm: {tracks: [], autoplay: true}, default_sent_message_count: 4}

function stateFor(profile: PromptProfile) {
  return previews[profile.id] ||= {sample: '', output: '', count: '', error: ''}
}

function toggle(profile: PromptProfile): void {
  open.has(profile.id) ? open.delete(profile.id) : open.add(profile.id)
}

function addPrompt(): void {
  const id = `p${config.value.prompts.length + 1}`
  config.value.prompts.push({id, name: '', base_prompt_file: '', worldbook_file: '', persona: '', scan_depth: 10, replacements: []})
  open.add(id)
}

async function removePrompt(index: number): Promise<void> {
  const profile = config.value.prompts[index]
  if (profile && await confirmAction(`删除档案「${profile.id}」？`, {title: '删除提示词档案', confirmLabel: '删除', tone: 'danger'})) config.value.prompts.splice(index, 1)
}

function renamePrompt(index: number, raw: string): void {
  const profile = config.value.prompts[index]
  const old = profile.id
  const next = raw.trim()
  if (!next || next === old) return
  if (config.value.prompts.some((item, itemIndex) => itemIndex !== index && item.id === next)) {
    notify(`档案 id「${next}」已存在`, 'error')
    return
  }
  profile.id = next
  let changed = 0
  for (const session of config.value.sessions) if (session.prompt === old) { session.prompt = next; changed++ }
  for (const session of arena.state.sessions) if (session.prompt === old) session.prompt = next
  if (open.delete(old)) open.add(next)
  if (previews[old]) { previews[next] = previews[old]; delete previews[old] }
  if (changed) notify(`${changed} 张卡片已跟随改为档案「${next}」（点「保存配置」生效）`, 'success')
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
    if (base) {
      const path = `assets/import_${profile.id}_prompt.md`
      await postJson('/api/file', {path, content: base})
      profile.base_prompt_file = path
    }
    if (worldbook.length) {
      const path = `assets/import_${profile.id}_worldbook.json`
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
  <div>
    <p class="hint">提示词档案由框架文件、世界书、自定义提示词和替换规则组成。文件路径相对工具目录，点「编辑」直接改内容。</p>
    <div v-for="(profile, index) in config.prompts" :key="profile.id" class="pbox">
      <div class="frow collapsible-head">
        <button class="collapse-label" type="button" :aria-expanded="open.has(profile.id)" @click="toggle(profile)">{{ open.has(profile.id) ? '▾' : '▸' }} {{ profile.id }}</button>
        <span class="hint">{{ profile.name || '' }}</span><span class="head-spacer" />
        <button class="sec fx" title="从风月平台游戏卡 JSON 导入 pre_prompt 与世界书" @click="beginImport(index)">导入</button>
        <button class="sec fx" title="导出为风月平台游戏卡 JSON（非消息体字段留空）" @click="exportCard(profile)">导出</button>
        <button class="warn fx" @click="removePrompt(index)">删除</button>
      </div>
      <template v-if="open.has(profile.id)">
        <div class="frow"><span class="lab">id</span><input class="compact-input" :value="profile.id" @change="renamePrompt(index, ($event.target as HTMLInputElement).value)"><span class="lab">名称</span><input v-model="profile.name" class="compact-input"><span class="lab">扫描深度</span><input v-model.number="profile.scan_depth" class="tiny-input" type="number"></div>
        <div v-for="key in (['base_prompt_file', 'worldbook_file'] as const)" :key="key" class="frow"><span class="lab file-label">{{ key }}</span><input v-model="profile[key]"><button class="sec fx" @click="emit('editFile', profile[key])">编辑</button></div>
        <div class="prompt-persona"><span class="lab">自定义提示词（以 [用户自定义提示词] 标签拼入 System）</span><textarea v-model="profile.persona" placeholder="此处输入自定义提示词，可用于填写预设人设/额外规则等内容" /></div>
        <div class="prompt-explain"><span class="lab">替换规则 —— 拼装完 System 后依序执行：左框文本被整体替换为右框文本（右框留空即删除）。不改源文件即可做删协议、改措辞、A/B 消融等变体。</span></div>
        <div v-for="(replacement, replacementIndex) in profile.replacements || []" :key="replacementIndex" class="frow reprow"><textarea v-model="replacement[0]" rows="1" placeholder="查找文本（在拼装完的 System 里整体匹配）" /><span class="fx">→</span><textarea v-model="replacement[1]" rows="1" placeholder="替换为（留空 = 删除该段）" /><button class="warn fx" @click="profile.replacements?.splice(replacementIndex, 1)">删</button></div>
        <div class="frow"><button class="sec fx" @click="(profile.replacements ||= []).push(['', ''])">+ 添加规则</button></div>
        <div class="frow preview-row"><span class="lab fx">预览用模拟消息</span><input v-model="stateFor(profile).sample" placeholder="模拟最近一条玩家消息，用于触发世界书关键词（如：Jill Dana）"><button class="sec fx" @click="preview(profile)">预览拼装结果</button><span class="hint fx">{{ stateFor(profile).count }}</span></div>
        <p v-if="stateFor(profile).error" class="err">预览失败: {{ stateFor(profile).error }}</p>
        <textarea v-if="stateFor(profile).output" v-model="stateFor(profile).output" class="preview-output" readonly />
      </template>
    </div>
    <input ref="importInput" hidden type="file" accept=".json,application/json" @change="importCard">
    <button class="sec" @click="addPrompt">+ 添加提示词档案</button>
  </div>
</template>
