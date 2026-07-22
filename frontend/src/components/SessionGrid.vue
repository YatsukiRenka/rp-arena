<!-- SPDX-License-Identifier: AGPL-3.0-only -->
<script setup lang="ts">
import {computed, onBeforeUnmount, onMounted, ref} from 'vue'

import {confirmAction, notify} from '@/composables/appFeedback'
import {arena} from '@/stores/arena'
import AppIcon from './AppIcon.vue'
import SessionCard from './SessionCard.vue'

const grid = ref<HTMLElement | null>(null)
const width = ref(window.innerWidth)
const viewportHeight = ref(window.innerHeight)
let observer: ResizeObserver | null = null

const config = computed(() => arena.state.config)
const itemCount = computed(() => Math.max(1, arena.state.sessions.length + 1))
const columns = computed(() => {
  const requested = Number(config.value?.ui?.columns || 0)
  const available = Math.max(Math.min(width.value, 1920) - 32, 240)
  const autoMin = available >= 1280 ? 400 : 320
  const autoFit = Math.max(1, Math.floor((available + 12) / (autoMin + 12)))
  const denseFit = Math.max(1, Math.floor((available + 12) / 312))
  return requested > 0 ? Math.min(requested, denseFit) : Math.min(autoFit, itemCount.value)
})

const cardHeight = computed(() => {
  const preferred = config.value?.ui?.card_height || 540
  if (width.value < 744) return preferred
  const dock = document.querySelector('.broadcast-dock') as HTMLElement | null
  const dockHeight = Math.max(dock?.offsetHeight || 0, 62)
  const twoRowFit = Math.floor((viewportHeight.value - dockHeight - 52) / 2)
  return Math.max(220, Math.min(preferred, twoRowFit))
})

function measure(): void {
  width.value = grid.value?.clientWidth || window.innerWidth
  viewportHeight.value = window.innerHeight
}

async function add(): Promise<void> {
  try { await arena.addSession() } catch (error) { notify(`添加会话失败: ${error}`, 'error') }
}

async function undo(id: string): Promise<void> {
  try { await arena.undo(id) } catch (error) { notify(`撤回失败: ${error}`, 'error') }
}

async function reset(id: string): Promise<void> {
  if (!await confirmAction(`清空 #${id} 的对话历史？`, {title: '清空会话', confirmLabel: '清空', tone: 'danger'})) return
  try { await arena.resetSession(id) } catch (error) { notify(`清空失败: ${error}`, 'error') }
}

async function remove(id: string): Promise<void> {
  if (!await confirmAction(`确认删除卡片 #${id}？对话历史文件会保留在 state/ 下。`, {title: '删除会话卡片', confirmLabel: '删除', tone: 'danger'})) return
  try { await arena.deleteSession(id) } catch (error) { notify(`删除失败: ${error}`, 'error') }
}

onMounted(() => {
  observer = new ResizeObserver(measure)
  if (grid.value) observer.observe(grid.value)
  window.addEventListener('resize', measure)
  measure()
})

onBeforeUnmount(() => {
  observer?.disconnect()
  window.removeEventListener('resize', measure)
})
</script>

<template>
  <main class="workspace">
    <div v-if="config" id="grid" ref="grid" :style="{gridTemplateColumns: `repeat(${columns}, minmax(0, 1fr))`}">
      <SessionCard
        v-for="(session, index) in arena.state.sessions"
        :key="session.id"
        :session="session"
        :index="index"
        :config="config"
        :height="cardHeight"
        :sending="arena.isSending(session.id)"
        :pending-user="arena.state.pendingUsers[session.id]"
        :stream="arena.state.streams[session.id]"
        @set-field="arena.setSessionField"
        @undo="undo"
        @reset="reset"
        @remove="remove"
        @save-params="arena.saveSessionParams"
        @send="arena.send"
        @stop="arena.stopSend"
      />
      <div id="addcard" :class="{busy: arena.state.addCardPending}" :style="{height: `${cardHeight}px`}" tabindex="0" role="button" aria-label="添加会话" :aria-busy="arena.state.addCardPending" @click="add" @keydown.enter.prevent="add" @keydown.space.prevent="add">
        <span class="add-icon"><AppIcon name="plus" /></span><span class="add-title">添加会话</span><span class="add-subtitle">创建一个独立模型对话</span>
      </div>
    </div>
  </main>
</template>
