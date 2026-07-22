// SPDX-License-Identifier: AGPL-3.0-only
import {reactive} from 'vue'

export type NoticeTone = 'info' | 'success' | 'error'
export type DialogTone = 'default' | 'danger'

export interface DialogOptions {
  title?: string
  detail?: string
  confirmLabel?: string
  cancelLabel?: string
  tone?: DialogTone
}

interface DialogBase {
  id: number
  message: string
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
    queueDialog({id: ++nextId, kind: 'confirm', message, resolve, ...options})
  })
}

export function promptInput(message: string, defaultValue = '', options: DialogOptions & {placeholder?: string} = {}): Promise<string | null> {
  return new Promise(resolve => {
    queueDialog({id: ++nextId, kind: 'prompt', message, defaultValue, resolve, ...options})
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
