<!-- SPDX-License-Identifier: AGPL-3.0-only -->
<script setup lang="ts">
import {onMounted, ref} from 'vue'

import {getJson, postJson} from '@/api/client'
import {confirmAction, notify} from '@/composables/appFeedback'
import type {UsageEvent, UsageResponse} from '@/types'
import AppSelect, {type SelectValue} from '../AppSelect.vue'

const formatter = new Intl.NumberFormat('zh-CN')
const scope = ref('*')
const start = ref('')
const end = ref('')
const loading = ref(false)
const error = ref('')
const data = ref<UsageResponse | null>(null)

function number(value: unknown): string {
  return formatter.format(Number(value) || 0)
}

function usageTime(row: UsageEvent): string {
  const timestamp = String(row.timestamp || '')
  const short = timestamp.length >= 19 ? timestamp.slice(5, 19).replace('T', ' ') : timestamp
  return `${row.approx_date ? '≈' : ''}${short}`
}

function cell(value: number | null | undefined, estimated = false): string {
  if (value == null) return '—'
  return `${estimated ? '~' : ''}${number(value)}`
}

async function load(): Promise<void> {
  error.value = ''
  if (start.value && end.value && start.value > end.value) {
    error.value = '开始日期不能晚于结束日期'
    return
  }
  loading.value = true
  try {
    const query = new URLSearchParams({profile: scope.value})
    if (start.value) query.set('start', start.value)
    if (end.value) query.set('end', end.value)
    data.value = await getJson<UsageResponse>(`/api/usage?${query}`)
    scope.value = data.value.profile || scope.value
  } catch (caught) {
    error.value = String(caught)
  } finally {
    loading.value = false
  }
}

function clearDates(): void {
  start.value = ''
  end.value = ''
  void load()
}

async function reset(): Promise<void> {
  if (!await confirmAction('清空全部方案的所有用量统计记录？此操作不可恢复，不影响对话历史与配置。', {title: '清空用量统计', confirmLabel: '清空记录', tone: 'danger'})) return
  try {
    await postJson('/api/usage/reset', {})
    await load()
  } catch (caught) {
    notify(`清空失败: ${caught}`, 'error')
  }
}

function setScope(value: SelectValue): void {
  scope.value = String(value)
  void load()
}

function rangeLabel(): string {
  if (!data.value) return '打开页签后加载'
  const range = data.value.start_date || data.value.end_date ? `${data.value.start_date || '最早'} 至 ${data.value.end_date || '今天'}` : '全部日期'
  const profile = data.value.profile === '*' ? '全部方案' : `方案: ${data.value.profile}`
  const truncated = data.value.events_truncated ? ` · 仅显示最近 ${number(data.value.events?.length)} 条（另有 ${number(data.value.events_truncated)} 条较早记录计入汇总）` : ''
  return `${profile} · ${range}${truncated}`
}

onMounted(load)
</script>

<template>
  <div>
    <div class="frow usagefilters"><label>统计方案<AppSelect :model-value="scope" :options="[{value: '*', label: '全部方案'}, ...(data?.profiles || []).map(name => ({value: name, label: name}))]" aria-label="统计方案" @update:model-value="setScope" /></label><label>开始日期<input v-model="start" type="date"></label><label>结束日期<input v-model="end" type="date"></label><button :disabled="loading" @click="load">查询</button><button class="sec" @click="clearDates">全部日期</button><button class="warn" @click="reset">清空记录</button></div>
    <div class="frow"><b>用量汇总</b><span class="hint">{{ loading ? '统计中…' : rangeLabel() }}</span></div>
    <p v-if="error" class="a err">统计加载失败: {{ error }}</p>
    <div class="statgrid">
      <div class="statbox"><div class="lab">请求数</div><div class="n">{{ number(data?.summary?.requests ?? data?.summary?.replies) }}</div><div class="sub">成功完成并写入账本</div></div>
      <div class="statbox"><div class="lab">输入</div><div class="n">{{ number(data?.summary?.input_tokens) }}</div><div class="sub">总输入 tokens</div></div>
      <div class="statbox"><div class="lab">输出</div><div class="n">{{ number(data?.summary?.output_tokens) }}</div><div class="sub">输出 tokens</div></div>
      <div class="statbox"><div class="lab">缓存创建</div><div class="n">{{ number(data?.summary?.cache_creation_tokens) }}</div><div class="sub">cache write</div></div>
      <div class="statbox"><div class="lab">缓存命中</div><div class="n">{{ number(data?.summary?.cache_read_tokens) }}</div><div class="sub">cache read</div></div>
      <div class="statbox"><div class="lab">缓存命中率</div><div class="n">{{ (Number(data?.summary?.cache_hit_rate) || 0).toFixed(1) }}%</div><div class="sub">命中 ÷ 已知缓存输入</div></div>
    </div>
    <p class="hint">统计独立保存在 usage/ 账本中，撤回、清空或删除会话不会扣除已经发生的调用用量。</p>
    <div class="tablewrap"><table class="utable"><thead><tr><th>时间</th><th>方案</th><th>卡片</th><th>渠道</th><th>模型</th><th>提示词</th><th>输入</th><th>输出</th><th>思考</th><th>缓存创建</th><th>缓存命中</th><th>耗时</th></tr></thead><tbody>
      <tr v-for="(row, index) in data?.events || []" :key="`${row.timestamp}-${index}`"><td>{{ usageTime(row) }}</td><td>{{ row.profile || '' }}</td><td>#{{ row.session || '' }}</td><td>{{ row.channel || '—' }}</td><td>{{ row.model || '—' }}</td><td>{{ row.prompt || '—' }}</td><td>{{ cell(row.estimated ? null : row.input_tokens) }}</td><td>{{ row.estimated ? cell(row.estimated_output_tokens, true) : cell(row.output_tokens) }}</td><td>{{ cell(row.estimated ? null : row.thinking_tokens) }}</td><td>{{ cell(row.cache_creation_tokens) }}</td><td>{{ cell(row.cache_read_tokens) }}</td><td>{{ row.elapsed_ms != null ? `${(row.elapsed_ms / 1000).toFixed(1)}s` : '—' }}</td></tr>
      <tr v-if="!loading && !(data?.events || []).length"><td colspan="12" class="hint">该方案与日期区段没有用量记录</td></tr>
    </tbody></table></div>
  </div>
</template>
