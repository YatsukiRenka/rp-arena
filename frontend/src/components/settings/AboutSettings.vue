<!-- SPDX-License-Identifier: AGPL-3.0-only -->
<script setup lang="ts">
import {computed, onMounted, ref} from 'vue'

import {getJson, postJson} from '@/api/client'
import {confirmAction} from '@/composables/appFeedback'
import {markdown} from '@/lib/markdown'
import {arena} from '@/stores/arena'
import type {AboutResponse, UpdateResponse} from '@/types'

const about = ref<AboutResponse | null>(null)
const aboutError = ref('')
const update = ref<UpdateResponse | null>(null)
const updateStatus = ref('尚未检查')
const checking = ref(false)
const applying = ref(false)

const privacy = computed(() => about.value?.local_only && about.value?.telemetry === false
  ? '配置、密钥、会话和统计均保存在本地；应用仅监听本机且不包含遥测上传。'
  : '请检查当前实例的网络与遥测配置。')

function bytes(value: number | undefined): string {
  const size = Number(value) || 0
  if (!size) return '未知大小'
  if (size < 1024) return `${size} B`
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`
  return `${(size / 1024 / 1024).toFixed(1)} MB`
}

async function load(): Promise<void> {
  try { about.value = await getJson<AboutResponse>('/api/about') }
  catch (error) { aboutError.value = String(error) }
}

async function checkUpdate(): Promise<void> {
  checking.value = true
  update.value = null
  updateStatus.value = '正在连接 GitHub…'
  try {
    const response = await getJson<UpdateResponse>('/api/update/check', {cache: 'no-store'})
    update.value = response
    if (response.available) updateStatus.value = `发现 v${response.latest_version} · ${bytes(response.asset_size)}${response.can_apply ? '' : ' · Release 缺少可校验安装包'}`
    else if (response.ahead) updateStatus.value = `当前 v${response.current_version} 高于最新 Release v${response.latest_version}`
    else updateStatus.value = `当前 v${response.current_version} 已是最新版`
  } catch (error) {
    updateStatus.value = `检查失败: ${error}`
  } finally {
    checking.value = false
  }
}

async function applyUpdate(): Promise<void> {
  if (!update.value?.available || !update.value.can_apply) return
  const target = update.value.latest_version || ''
  if (!await confirmAction(`更新到 v${target}？\n\n当前设置会先保存，服务随后重启；程序文件会自动备份，健康检查失败时自动回滚。`, {title: '安装软件更新', confirmLabel: '下载并更新'})) return
  applying.value = true
  updateStatus.value = '正在保存配置并下载更新…'
  try {
    await arena.saveConfig()
    await postJson('/api/update/apply', {}, {headers: {'X-RP-Arena-Update': '1'}})
    updateStatus.value = `v${target} 已下载并校验，正在重启…`
    await waitForVersion(target)
  } catch (error) {
    updateStatus.value = `更新失败: ${error}`
    applying.value = false
  }
}

async function waitForVersion(target: string): Promise<void> {
  await new Promise(resolve => window.setTimeout(resolve, 1800))
  for (let index = 0; index < 60; index++) {
    try {
      const response = await getJson<AboutResponse>(`/api/about?update_poll=${Date.now()}`, {cache: 'no-store'})
      if (response.version === target) {
        updateStatus.value = `已更新到 v${target}，正在刷新页面…`
        location.replace(`/?updated=${Date.now()}`)
        return
      }
    } catch {
      // The service is expected to be briefly unavailable while the updater swaps files.
    }
    await new Promise(resolve => window.setTimeout(resolve, 1500))
  }
  updateStatus.value = '未能自动确认更新结果，请查看更新窗口或 .updates/updater.log 后手动刷新。'
  applying.value = false
}

onMounted(load)
</script>

<template>
  <div class="aboutcard">
    <h2>RP Arena <span class="hint">{{ aboutError ? '信息加载失败' : `v${about?.version || ''}` }}</span></h2><div class="hint">多模型角色扮演提示词并行测试台</div>
    <div class="aboutgrid"><div class="k">当前方案</div><div>{{ about?.profile || '—' }}</div><div class="k">Python</div><div>{{ about?.python || '—' }}</div><div class="k">日志等级</div><div>{{ about?.log_level || '—' }}</div><div class="k">运行方式</div><div>仅监听本机 127.0.0.1</div><div class="k">开源许可</div><div><a :href="about?.license_url || 'https://github.com/YatsukiRenka/rp-arena/blob/main/LICENSE'" target="_blank" rel="noopener noreferrer">{{ about?.license || 'AGPL-3.0-only' }}</a></div><div class="k">版权所有</div><div>{{ about?.copyright || 'Copyright (C) 2026 Yatsuki Renka' }}</div></div>
    <div class="notice">{{ privacy }}</div>
    <div class="updatebox"><div class="updatehead"><b>软件更新</b><span class="hint" role="status" aria-live="polite">{{ updateStatus }}</span><button class="sec" :disabled="checking || applying" @click="checkUpdate">检查更新</button><button v-if="update?.available" :disabled="!update.can_apply || applying" @click="applyUpdate">下载并更新</button></div><div v-if="update?.notes" class="updatenotes markdown update-notes-visible" v-html="markdown(update.notes)" /><a v-if="update?.release_url" class="updatelink update-link-visible" :href="update.release_url" target="_blank" rel="noopener noreferrer">查看 GitHub Release</a><div class="hint update-copy">只在点击后连接 GitHub。更新器不会覆盖本地配置、密钥、会话、日志和自定义素材。</div></div>
    <p class="hint">本程序不提供任何担保。你可以按照 GNU Affero General Public License v3.0 的条款重新分发和/或修改本程序。</p>
    <div class="aboutlinks"><a href="https://github.com/YatsukiRenka/rp-arena" target="_blank" rel="noopener noreferrer">GitHub 仓库</a><a href="https://github.com/YatsukiRenka/rp-arena/blob/main/README.md" target="_blank" rel="noopener noreferrer">使用说明</a><a href="https://github.com/YatsukiRenka/rp-arena/blob/main/CHANGELOG.md" target="_blank" rel="noopener noreferrer">更新日志</a></div>
  </div>
</template>
