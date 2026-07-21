<!-- SPDX-License-Identifier: AGPL-3.0-only -->
<script setup lang="ts">
defineProps<{name: string}>()
</script>

<template>
  <svg class="icon" aria-hidden="true"><use :href="`#i-${name}`" /></svg>
</template>
