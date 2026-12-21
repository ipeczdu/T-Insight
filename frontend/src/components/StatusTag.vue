<script setup lang="ts">
import { STATUS_LABELS, STATUS_TYPES } from '@/utils/format'

defineProps<{ value: string | null | undefined }>()
</script>

<template>
  <el-tag v-if="value" :type="STATUS_TYPES[value] ?? 'info'" size="small" disable-transitions>
    {{ STATUS_LABELS[value] ?? value }}
  </el-tag>
  <span v-else class="muted">—</span>
</template>
