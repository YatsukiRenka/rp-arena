<!-- SPDX-License-Identifier: AGPL-3.0-only -->
<script setup lang="ts">
import {computed, onMounted, ref} from 'vue'

import {getJson, postJson} from '@/api/client'
import {confirmAction, notify} from '@/composables/appFeedback'
import type {UsageEvent, UsageResponse} from '@/types'
import AppSelect, {type SelectValue} from '../AppSelect.vue'

const formatter = new Intl.NumberFormat('zh-CN')
const PAGE_SIZE = 100
const scope = ref('*')
const start = ref('')
const end = ref('')
const page = ref(1)
const loading = ref(false)
const error = ref('')
const data = ref<UsageResponse | null>(null)
let loadRequest = 0
const events = computed(() => data.value?.events || [])
const pageCount = computed(() => Math.max(1, Math.ceil(events.value.length / PAGE_SIZE)))
const visibleEvents = computed(() => {
  const offset = (page.value - 1) * PAGE_SIZE
  return events.value.slice(offset, offset + PAGE_SIZE)
})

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
  const requestId = ++loadRequest
  error.value = ''
  if (start.value && end.value && start.value > end.value) {
    loading.value = false
    error.value = '开始日期不能晚于结束日期'
    return
  }
  loading.value = true
  try {
    const query = new URLSearchParams({profile: scope.value})
    if (start.value) query.set('start', start.value)
    if (end.value) query.set('end', end.value)
    const response = await getJson<UsageResponse>(`/api/usage?${query}`)
    if (requestId !== loadRequest) return
    data.value = response
    scope.value = data.value.profile || scope.value
    page.value = 1
  } catch (caught) {
    if (requestId !== loadRequest) return
    error.value = String(caught)
  } finally {
    if (requestId === loadRequest) loading.value = false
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

function changePage(nextPage: number): void {
  page.value = Math.min(Math.max(1, nextPage), pageCount.value)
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
  <div class="settings-page usage-settings">
    <header class="settings-page__head">
      <p class="settings-page__eyebrow">用量统计</p>
      <h2>调用账本</h2>
      <p class="hint">{{ loading ? '正在汇总用量…' : rangeLabel() }}</p>
    </header>

    <section class="settings-section usage-query" aria-labelledby="usage-query-heading">
      <div class="settings-section__head">
        <div><h3 id="usage-query-heading">统计范围</h3><p class="hint">按方案与日期筛选；不填写日期时显示全部记录。</p></div>
      </div>
      <div class="usagefilters">
        <label><span class="lab">统计方案</span><AppSelect :model-value="scope" :options="[{value: '*', label: '全部方案'}, ...(data?.profiles || []).map(name => ({value: name, label: name}))]" aria-label="统计方案" @update:model-value="setScope" /></label>
        <label><span class="lab">开始日期</span><input v-model="start" type="date"></label>
        <label><span class="lab">结束日期</span><input v-model="end" type="date"></label>
        <div class="settings-actions usagefilters__actions">
          <button :disabled="loading" @click="load">{{ loading ? '查询中…' : '查询' }}</button>
          <button class="sec" @click="clearDates">全部日期</button>
          <button class="warn" @click="reset">清空记录</button>
        </div>
      </div>
      <p v-if="error" class="a err">统计加载失败: {{ error }}</p>
    </section>

    <section class="settings-section" aria-labelledby="usage-summary-heading">
      <div class="settings-section__head">
        <div><h3 id="usage-summary-heading">用量汇总</h3><p class="hint">成功完成并写入账本的调用。</p></div>
      </div>
      <div class="statgrid">
        <div class="statbox"><div class="lab">请求数</div><div class="n">{{ number(data?.summary?.requests ?? data?.summary?.replies) }}</div><div class="sub">成功完成并写入账本</div></div>
        <div class="statbox"><div class="lab">输入</div><div class="n">{{ number(data?.summary?.input_tokens) }}</div><div class="sub">总输入 tokens</div></div>
        <div class="statbox"><div class="lab">输出</div><div class="n">{{ number(data?.summary?.output_tokens) }}</div><div class="sub">输出 tokens</div></div>
        <div class="statbox"><div class="lab">缓存创建</div><div class="n">{{ number(data?.summary?.cache_creation_tokens) }}</div><div class="sub">cache write</div></div>
        <div class="statbox"><div class="lab">缓存命中</div><div class="n">{{ number(data?.summary?.cache_read_tokens) }}</div><div class="sub">cache read</div></div>
        <div class="statbox"><div class="lab">缓存命中率</div><div class="n">{{ (Number(data?.summary?.cache_hit_rate) || 0).toFixed(1) }}%</div><div class="sub">命中 ÷ 已知缓存输入</div></div>
      </div>
      <div class="settings-note"><strong>独立记账</strong><span>撤回、清空或删除会话不会扣除已经发生的调用用量。</span></div>
    </section>

    <section class="settings-section usage-events" aria-labelledby="usage-events-heading">
      <div class="settings-section__head">
        <div><h3 id="usage-events-heading">请求记录</h3><p class="hint">详细记录横向滚动查看，表头会保持可见。</p></div>
      </div>
      <div class="tablewrap"><table class="utable" aria-labelledby="usage-events-heading"><thead><tr><th>时间</th><th>方案</th><th>卡片</th><th>渠道</th><th>模型</th><th>提示词</th><th>输入</th><th>输出</th><th>思考</th><th>缓存创建</th><th>缓存命中</th><th>耗时</th></tr></thead><tbody>
        <tr v-for="(row, index) in visibleEvents" :key="`${row.timestamp}-${(page - 1) * PAGE_SIZE + index}`"><td>{{ usageTime(row) }}</td><td>{{ row.profile || '' }}</td><td>#{{ row.session || '' }}</td><td>{{ row.channel || '—' }}</td><td>{{ row.model || '—' }}</td><td>{{ row.prompt || '—' }}</td><td>{{ cell(row.estimated ? null : row.input_tokens) }}</td><td>{{ row.estimated ? cell(row.estimated_output_tokens, true) : cell(row.output_tokens) }}</td><td>{{ cell(row.estimated ? null : row.thinking_tokens) }}</td><td>{{ cell(row.cache_creation_tokens) }}</td><td>{{ cell(row.cache_read_tokens) }}</td><td>{{ row.elapsed_ms != null ? `${(row.elapsed_ms / 1000).toFixed(1)}s` : '—' }}</td></tr>
        <tr v-if="!loading && !visibleEvents.length"><td colspan="12" class="hint">该方案与日期区段没有用量记录</td></tr>
      </tbody></table></div>
      <nav v-if="events.length > PAGE_SIZE" class="usage-pagination" aria-label="请求记录分页">
        <span>第 {{ page }} / {{ pageCount }} 页 · 共 {{ number(events.length) }} 条</span>
        <div class="settings-actions">
          <button class="sec" :disabled="page <= 1" @click="changePage(page - 1)">上一页</button>
          <button class="sec" :disabled="page >= pageCount" @click="changePage(page + 1)">下一页</button>
        </div>
      </nav>
    </section>
  </div>
</template>
