<!-- SPDX-License-Identifier: AGPL-3.0-only -->
<script setup lang="ts">
import {computed, nextTick, onBeforeUnmount, ref} from 'vue'

export type SelectValue = string | number | boolean

export interface AppSelectOption {
  value: SelectValue
  label: string
  disabled?: boolean
}

const props = withDefaults(defineProps<{
  id?: string
  modelValue: SelectValue
  options: AppSelectOption[]
  disabled?: boolean
  ariaLabel?: string
  title?: string
}>(), {disabled: false, ariaLabel: '', title: ''})

const emit = defineEmits<{'update:modelValue': [value: SelectValue]}>()

let sequence = 0
let typeaheadTimer: number | undefined
let typeahead = ''
let listenersAttached = false
const scrollListenerOptions = {capture: true, passive: true} as const
const generatedId = `app-select-${++sequence}`
const root = ref<HTMLElement | null>(null)
const trigger = ref<HTMLButtonElement | null>(null)
const menu = ref<HTMLElement | null>(null)
const open = ref(false)
const activeIndex = ref(-1)
const menuStyle = ref<Record<string, string>>({})

const controlId = computed(() => props.id || generatedId)
const listboxId = computed(() => `${controlId.value}-listbox`)
const selectedIndex = computed(() => props.options.findIndex(option => option.value === props.modelValue))
const selectedOption = computed(() => props.options[selectedIndex.value])
const isDisabled = computed(() => props.disabled || !props.options.some(option => !option.disabled))

function enabled(index: number): boolean {
  return index >= 0 && index < props.options.length && !props.options[index].disabled
}

function nextEnabled(index: number, direction: 1 | -1): number {
  for (let step = 1; step <= props.options.length; step++) {
    const candidate = (index + direction * step + props.options.length) % props.options.length
    if (enabled(candidate)) return candidate
  }
  return -1
}

function syncActiveOption(): void {
  void nextTick(() => menu.value?.querySelector<HTMLElement>(`[data-option-index="${activeIndex.value}"]`)?.scrollIntoView({block: 'nearest'}))
}

function setActive(index: number): void {
  if (!enabled(index)) return
  activeIndex.value = index
  syncActiveOption()
}

function updatePosition(): void {
  const rect = trigger.value?.getBoundingClientRect()
  if (!rect) return
  const viewportWidth = window.innerWidth
  const viewportHeight = window.innerHeight
  const side = 8
  const gap = 6
  const width = Math.min(rect.width, viewportWidth - side * 2)
  const spaceBelow = viewportHeight - rect.bottom - side - gap
  const spaceAbove = rect.top - side - gap
  const above = spaceBelow < 180 && spaceAbove > spaceBelow
  const maxHeight = Math.max(108, Math.min(288, above ? spaceAbove : spaceBelow))
  const left = Math.max(side, Math.min(rect.left, viewportWidth - width - side))
  menuStyle.value = {
    left: `${left}px`,
    top: `${above ? rect.top - gap : rect.bottom + gap}px`,
    minWidth: `${width}px`,
    maxWidth: `calc(100vw - ${side * 2}px)`,
    maxHeight: `${maxHeight}px`,
    transform: above ? 'translateY(-100%)' : 'none',
  }
}

function openMenu(direction?: 1 | -1): void {
  if (isDisabled.value) return
  if (!open.value) {
    open.value = true
    attachGlobalListeners()
    const preferred = selectedIndex.value >= 0 && enabled(selectedIndex.value) ? selectedIndex.value : nextEnabled(direction === -1 ? 0 : -1, direction || 1)
    activeIndex.value = preferred
    void nextTick(() => { updatePosition(); syncActiveOption() })
  } else if (direction) {
    setActive(nextEnabled(activeIndex.value < 0 ? (direction === 1 ? -1 : 0) : activeIndex.value, direction))
  }
}

function closeMenu(refocus = false): void {
  open.value = false
  activeIndex.value = -1
  detachGlobalListeners()
  if (refocus) void nextTick(() => trigger.value?.focus())
}

function choose(index: number): void {
  if (!enabled(index)) return
  emit('update:modelValue', props.options[index].value)
  closeMenu(true)
}

function typeaheadSearch(key: string): void {
  typeahead += key.toLocaleLowerCase()
  if (typeaheadTimer) window.clearTimeout(typeaheadTimer)
  typeaheadTimer = window.setTimeout(() => { typeahead = '' }, 500)
  const index = props.options.findIndex(option => !option.disabled && option.label.toLocaleLowerCase().startsWith(typeahead))
  if (index >= 0) {
    openMenu()
    setActive(index)
  }
}

function keydown(event: KeyboardEvent): void {
  if (isDisabled.value || event.altKey || event.ctrlKey || event.metaKey) return
  if (event.key === 'ArrowDown') { event.preventDefault(); openMenu(1); return }
  if (event.key === 'ArrowUp') { event.preventDefault(); openMenu(-1); return }
  if (event.key === 'Home') { event.preventDefault(); openMenu(); setActive(nextEnabled(-1, 1)); return }
  if (event.key === 'End') { event.preventDefault(); openMenu(); setActive(nextEnabled(0, -1)); return }
  if (event.key === 'Enter' || event.key === ' ') {
    event.preventDefault()
    if (open.value) choose(activeIndex.value)
    else openMenu()
    return
  }
  if (event.key === 'Escape') { if (open.value) { event.preventDefault(); closeMenu() }; return }
  if (event.key === 'Tab') { closeMenu(); return }
  if (event.key.length === 1) typeaheadSearch(event.key)
}

function handlePointerDown(event: PointerEvent): void {
  if (!open.value) return
  const target = event.target as Node | null
  if (target && (root.value?.contains(target) || menu.value?.contains(target))) return
  closeMenu()
}

function handleViewportChange(): void {
  if (open.value) updatePosition()
}

function attachGlobalListeners(): void {
  if (listenersAttached) return
  listenersAttached = true
  document.addEventListener('pointerdown', handlePointerDown, {passive: true})
  window.addEventListener('resize', handleViewportChange, {passive: true})
  window.addEventListener('scroll', handleViewportChange, scrollListenerOptions)
}

function detachGlobalListeners(): void {
  if (!listenersAttached) return
  listenersAttached = false
  document.removeEventListener('pointerdown', handlePointerDown)
  window.removeEventListener('resize', handleViewportChange)
  window.removeEventListener('scroll', handleViewportChange, scrollListenerOptions)
}

onBeforeUnmount(() => {
  detachGlobalListeners()
  if (typeaheadTimer) window.clearTimeout(typeaheadTimer)
})
</script>

<template>
  <div ref="root" class="app-select" :class="{open, disabled: isDisabled}">
    <button ref="trigger" :id="controlId" type="button" class="app-select__trigger" role="combobox" :disabled="isDisabled" :title="title" :aria-label="ariaLabel || undefined" aria-haspopup="listbox" :aria-expanded="open" :aria-controls="listboxId" :aria-activedescendant="open && activeIndex >= 0 ? `${listboxId}-option-${activeIndex}` : undefined" @click="open ? closeMenu() : openMenu()" @keydown="keydown">
      <span class="app-select__value">{{ selectedOption?.label || '未选择' }}</span><span class="app-select__chevron" aria-hidden="true" />
    </button>
    <Teleport to="body">
      <div v-if="open" ref="menu" :id="listboxId" class="app-select__menu" role="listbox" :aria-label="ariaLabel || undefined" :style="menuStyle">
        <button v-for="(option, index) in options" :id="`${listboxId}-option-${index}`" :key="`${String(option.value)}-${index}`" type="button" class="app-select__option" :class="{'is-active': activeIndex === index, 'is-selected': selectedIndex === index}" role="option" :data-option-index="index" :aria-selected="selectedIndex === index" :disabled="option.disabled" @mouseenter="setActive(index)" @click="choose(index)"><span>{{ option.label }}</span><span class="app-select__check" aria-hidden="true">✓</span></button>
      </div>
    </Teleport>
  </div>
</template>
