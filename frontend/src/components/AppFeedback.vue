<!-- SPDX-License-Identifier: AGPL-3.0-only -->
<script setup lang="ts">
import {computed, nextTick, ref, watch} from 'vue'

import {appFeedback, cancelDialog, dismissNotice, resolveDialog, useOverlayPlacement} from '@/composables/appFeedback'

const panel = ref<HTMLElement | null>(null)
const promptField = ref<HTMLInputElement | null>(null)
const inputValue = ref('')
let returnFocus: HTMLElement | null = null

const active = computed(() => appFeedback.active)
const {isScoped, overlayStyle} = useOverlayPlacement(() => active.value?.parent)

watch(active, (dialog, previous) => {
  if (dialog) {
    if (!previous) returnFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null
    inputValue.value = dialog.kind === 'prompt' ? dialog.defaultValue : ''
    void nextTick(() => (dialog.kind === 'prompt' ? promptField.value : panel.value?.querySelector<HTMLElement>('[data-dialog-confirm]'))?.focus())
  } else if (previous) {
    const target = returnFocus
    returnFocus = null
    void nextTick(() => { if (target?.isConnected) target.focus() })
  }
})

function confirm(): void {
  const dialog = active.value
  if (!dialog) return
  resolveDialog(dialog.kind === 'prompt' ? inputValue.value : true)
}

function keydown(event: KeyboardEvent): void {
  if (event.key === 'Escape') {
    event.preventDefault()
    cancelDialog()
    return
  }
  if (event.key === 'Enter' && active.value?.kind === 'prompt') {
    event.preventDefault()
    confirm()
    return
  }
  if (event.key !== 'Tab' || !panel.value) return
  const items = [...panel.value.querySelectorAll<HTMLElement>('button,input,[tabindex]:not([tabindex="-1"])')]
    .filter(element => !element.hasAttribute('disabled') && !element.hidden && element.offsetParent !== null)
  if (!items.length) return
  if (event.shiftKey && document.activeElement === items[0]) { event.preventDefault(); items.at(-1)?.focus() }
  else if (!event.shiftKey && document.activeElement === items.at(-1)) { event.preventDefault(); items[0].focus() }
}
</script>

<template>
  <Teleport to="body">
    <div class="app-notices" aria-live="polite" aria-atomic="false">
      <div v-for="notice in appFeedback.notices" :key="notice.id" class="app-notice" :class="`is-${notice.tone}`" role="status">
        <span>{{ notice.message }}</span><button type="button" class="sec" aria-label="关闭提示" @click="dismissNotice(notice.id)">×</button>
      </div>
    </div>
    <div v-if="active" class="feedback-overlay" :class="{'is-scoped': isScoped}" :style="overlayStyle" @mousedown.self="cancelDialog">
      <section ref="panel" class="feedback-dialog" :class="{'is-danger': active.tone === 'danger'}" :role="active.kind === 'confirm' ? 'alertdialog' : 'dialog'" :aria-modal="isScoped ? undefined : 'true'" :aria-labelledby="`feedback-title-${active.id}`" :aria-describedby="`feedback-message-${active.id}`" @keydown="keydown">
        <p class="feedback-dialog__eyebrow">{{ active.kind === 'prompt' ? '输入内容' : '请确认操作' }}</p>
        <h2 :id="`feedback-title-${active.id}`">{{ active.title || (active.kind === 'prompt' ? '请输入方案名称' : '确认继续') }}</h2>
        <p :id="`feedback-message-${active.id}`" class="feedback-dialog__message">{{ active.message }}</p>
        <p v-if="active.detail" class="feedback-dialog__detail">{{ active.detail }}</p>
        <input v-if="active.kind === 'prompt'" ref="promptField" v-model="inputValue" class="feedback-dialog__input" :placeholder="active.placeholder || ''" />
        <div class="feedback-dialog__actions"><button type="button" class="sec" @click="cancelDialog">{{ active.cancelLabel || '取消' }}</button><button type="button" :class="{warn: active.tone === 'danger'}" data-dialog-confirm @click="confirm">{{ active.confirmLabel || (active.kind === 'prompt' ? '继续' : '确认') }}</button></div>
      </section>
    </div>
  </Teleport>
</template>
