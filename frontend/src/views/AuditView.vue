<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { api } from '@/api'
import type { AuditLog } from '@/api/types'
import { fmtTime, json } from '@/utils/format'

const rows = ref<AuditLog[]>([])
const total = ref(0)
const filters = reactive({ action: '', page: 1 })

async function load() {
  const params: Record<string, unknown> = { page: filters.page, size: 50 }
  if (filters.action) params.action = filters.action
  const res = await api.auditLogs(params)
  rows.value = res.items
  total.value = res.total
}
onMounted(load)
</script>

<template>
  <div class="page-toolbar">
    <el-input v-model="filters.action" placeholder="操作，如 source.create" clearable style="width: 240px" @keyup.enter="load" @clear="load" />
    <el-button @click="load">查询</el-button>
  </div>
  <el-table :data="rows" border>
    <el-table-column label="时间" width="170"><template #default="{ row }">{{ fmtTime(row.created_at) }}</template></el-table-column>
    <el-table-column prop="actor" label="操作人" width="100" />
    <el-table-column prop="action" label="操作" width="200" />
    <el-table-column prop="target_type" label="对象类型" width="120" />
    <el-table-column prop="target_id" label="对象 ID" width="290" />
    <el-table-column label="详情" min-width="200"><template #default="{ row }"><span class="mono">{{ json(row.detail) }}</span></template></el-table-column>
    <el-table-column prop="client_ip" label="IP" width="120" />
  </el-table>
  <el-pagination v-model:current-page="filters.page" :page-size="50" :total="total" layout="total, prev, pager, next" style="margin-top: 12px" @current-change="load" />
</template>
