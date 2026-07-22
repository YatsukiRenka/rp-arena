// SPDX-License-Identifier: AGPL-3.0-only
import {nextTick, onBeforeUnmount, onMounted, reactive, ref, watchEffect} from 'vue'

export type NoticeTone = 'info' | 'success' | 'error'
export type DialogTone = 'default' | 'danger'

export interface DialogOptions {
  title?: string
  detail?: string
  confirmLabel?: string
  cancelLabel?: string
  tone?: DialogTone
  parent?: HTMLElement | 'viewport'
}

interface DialogBase {
  id: number
  message: string
  parent: HTMLElement | null
  title?: string
  detail?: string
  confirmLabel?: string
  cancelLabel?: string
  tone?: DialogTone
}

export interface ConfirmDialog extends DialogBase {
  kind: 'confirm'
  resolve: (value: boolean) => void
}

export interface PromptDialog extends DialogBase {
  kind: 'prompt'
  defaultValue: string
  placeholder?: string
  resolve: (value: string | null) => void
}

export type ActiveDialog = ConfirmDialog | PromptDialog

export interface AppNotice {
  id: number
  message: string
  tone: NoticeTone
}

export const appFeedback = reactive({
  active: null as ActiveDialog | null,
  notices: [] as AppNotice[],
})

let nextId = 0
const dialogQueue: ActiveDialog[] = []
const noticeTimers = new Map<number, number>()

function resolveDialogParent(parent?: DialogOptions['parent']): HTMLElement | null {
  if (parent === 'viewport') return null
  if (typeof HTMLElement !== 'undefined' && parent instanceof HTMLElement) return parent
  if (typeof document === 'undefined') return null
  const activeElement = document.activeElement
  return activeElement instanceof HTMLElement ? activeElement.closest<HTMLElement>('[data-dialog-scope]') : null
}

export function useOverlayPlacement(resolveParent: () => HTMLElement | null | undefined) {
  const isScoped = ref(false)
  const overlayStyle = ref<Record<string, string>>({})

  function updateOverlayPlacement(): void {
    if (typeof window === 'undefined') return
    const parent = resolveParent()
    if (!parent?.isConnected) {
      isScoped.value = false
      overlayStyle.value = {}
      return
    }
    const rect = parent.getBoundingClientRect()
    const left = Math.max(0, Math.min(rect.left, window.innerWidth))
    const top = Math.max(0, Math.min(rect.top, window.innerHeight))
    const right = Math.max(left, Math.min(rect.right, window.innerWidth))
    const bottom = Math.max(top, Math.min(rect.bottom, window.innerHeight))
    if (right - left < 1 || bottom - top < 1) {
      isScoped.value = false
      overlayStyle.value = {}
      return
    }
    isScoped.value = true
    overlayStyle.value = {left: `${left}px`, top: `${top}px`, width: `${right - left}px`, height: `${bottom - top}px`}
  }

  watchEffect(() => {
    const parent = resolveParent()
    if (!parent) {
      isScoped.value = false
      overlayStyle.value = {}
      return
    }
    void nextTick(updateOverlayPlacement)
  })

  onMounted(() => {
    window.addEventListener('resize', updateOverlayPlacement)
    document.addEventListener('scroll', updateOverlayPlacement, true)
    updateOverlayPlacement()
  })

  onBeforeUnmount(() => {
    window.removeEventListener('resize', updateOverlayPlacement)
    document.removeEventListener('scroll', updateOverlayPlacement, true)
  })

  return {isScoped, overlayStyle, updateOverlayPlacement}
}

function showNextDialog(): void {
  if (!appFeedback.active) appFeedback.active = dialogQueue.shift() || null
}

function queueDialog(dialog: ActiveDialog): void {
  if (appFeedback.active) dialogQueue.push(dialog)
  else appFeedback.active = dialog
}

export function notify(message: string, tone: NoticeTone = 'info'): void {
  const id = ++nextId
  appFeedback.notices.push({id, message, tone})
  noticeTimers.set(id, window.setTimeout(() => dismissNotice(id), tone === 'error' ? 7000 : 4500))
}

export function dismissNotice(id: number): void {
  const timer = noticeTimers.get(id)
  if (timer) window.clearTimeout(timer)
  noticeTimers.delete(id)
  const index = appFeedback.notices.findIndex(item => item.id === id)
  if (index >= 0) appFeedback.notices.splice(index, 1)
}

export function confirmAction(message: string, options: DialogOptions = {}): Promise<boolean> {
  return new Promise(resolve => {
    const {parent, ...dialogOptions} = options
    queueDialog({id: ++nextId, kind: 'confirm', message, parent: resolveDialogParent(parent), resolve, ...dialogOptions})
  })
}

export function promptInput(message: string, defaultValue = '', options: DialogOptions & {placeholder?: string} = {}): Promise<string | null> {
  return new Promise(resolve => {
    const {parent, ...dialogOptions} = options
    queueDialog({id: ++nextId, kind: 'prompt', message, defaultValue, parent: resolveDialogParent(parent), resolve, ...dialogOptions})
  })
}

export function resolveDialog(value: boolean | string | null): void {
  const dialog = appFeedback.active
  if (!dialog) return
  appFeedback.active = null
  if (dialog.kind === 'confirm') dialog.resolve(value === true)
  else dialog.resolve(typeof value === 'string' ? value : null)
  showNextDialog()
}

export function cancelDialog(): void {
  resolveDialog(null)
}
