<script setup lang="ts">
import { onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage } from 'element-plus'
import { api } from '@/api'
import type { SyncRun, SyncRunDetail } from '@/api/types'
import StatusTag from '@/components/StatusTag.vue'
import { useSourcesStore } from '@/stores/sources'
import { fmtTime, json } from '@/utils/format'

const route = useRoute()
const store = useSourcesStore()
const rows = ref<SyncRun[]>([])
const total = ref(0)
const filters = reactive({ status: '', task_id: (route.query.task_id as string) ?? '', page: 1, size: 20 })
const detail = ref<SyncRunDetail | null>(null)
const drawer = ref(false)
let timer: number | undefined

async function load() {
  const params: Record<string, unknown> = { page: filters.page, size: filters.size }
  if (filters.status) params.status = filters.status
  if (filters.task_id) params.task_id = filters.task_id
  const page = await api.runs(params)
  rows.value = page.items
  total.value = page.total
}

onMounted(async () => {
  await store.refresh()
  await load()
  timer = window.setInterval(load, 5000)
})
onBeforeUnmount(() => clearInterval(timer))

async function open(r: SyncRun) {
  detail.value = await api.run(r.id)
  drawer.value = true
}

async function retry(r: SyncRun) {
  const n = await api.retryRun(r.id)
  ElMessage.success(`已重试，新运行 ${n.id.slice(0, 8)}`)
  await load()
}

const retryable = (r: SyncRun) => ['failed', 'partial_success', 'cancelled'].includes(r.status)
</script>

<template>
  <div class="page-toolbar">
    <el-select v-model="filters.status" placeholder="状态" clearable style="width: 140px" @change="load">
      <el-option v-for="s in ['running', 'success', 'partial_success', 'failed', 'cancelled']" :key="s" :value="s" :label="s" />
    </el-select>
    <el-tag v-if="filters.task_id" closable @close="filters.task_id = ''; load()">任务 {{ filters.task_id.slice(0, 8) }}</el-tag>
    <span class="spacer" />
    <span class="muted">每 5 秒自动刷新</span>
  </div>
  <el-table :data="rows" border @row-dblclick="open">
    <el-table-column label="开始时间" width="170"><template #default="{ row }">{{ fmtTime(row.started_at) }}</template></el-table-column>
    <el-table-column label="数据源" min-width="120"><template #default="{ row }">{{ store.nameOf(row.source_id) }}</template></el-table-column>
    <el-table-column label="触发" width="90"><template #default="{ row }"><StatusTag :value="row.trigger" /></template></el-table-column>
    <el-table-column label="状态" width="100"><template #default="{ row }"><StatusTag :value="row.status" /></template></el-table-column>
    <el-table-column prop="attempt" label="尝试" width="60" />
    <el-table-column label="获取/新增/更新/重复/失败" width="200">
      <template #default="{ row }">
        {{ row.fetched_count }} / {{ row.inserted_count }} / {{ row.updated_count }} / {{ row.duplicate_count }} / {{ row.failed_count }}
      </template>
    </el-table-column>
    <el-table-column prop="error_message" label="失败原因" min-width="200" show-overflow-tooltip />
    <el-table-column label="操作" width="130" fixed="right">
      <template #default="{ row }">
        <el-button link type="primary" @click="open(row)">日志</el-button>
        <el-button v-if="retryable(row)" link type="warning" @click="retry(row)">重试</el-button>
      </template>
    </el-table-column>
  </el-table>
  <el-pagination
    v-model:current-page="filters.page" :page-size="filters.size" :total="total"
    layout="total, prev, pager, next" style="margin-top: 12px" @current-change="load"
  />

  <el-drawer v-model="drawer" title="运行详情" size="50%">
    <template v-if="detail">
      <el-descriptions :column="2" border size="small">
        <el-descriptions-item label="运行 ID"><span class="mono">{{ detail.id }}</span></el-descriptions-item>
        <el-descriptions-item label="状态"><StatusTag :value="detail.status" /></el-descriptions-item>
        <el-descriptions-item label="开始">{{ fmtTime(detail.started_at) }}</el-descriptions-item>
        <el-descriptions-item label="结束">{{ fmtTime(detail.finished_at) }}</el-descriptions-item>
        <el-descriptions-item label="页数">{{ detail.pages_processed }}</el-descriptions-item>
        <el-descriptions-item label="重试自">{{ detail.retry_of ?? '—' }}</el-descriptions-item>
        <el-descriptions-item label="游标（前）"><span class="mono">{{ json(detail.checkpoint_before) }}</span></el-descriptions-item>
        <el-descriptions-item label="游标（后）"><span class="mono">{{ json(detail.checkpoint_after) }}</span></el-descriptions-item>
      </el-descriptions>
      <h4>运行日志</h4>
      <el-timeline>
        <el-timeline-item
          v-for="(e, i) in detail.log" :key="i" :timestamp="fmtTime(e.at)"
          :type="e.level === 'error' ? 'danger' : e.level === 'warning' ? 'warning' : 'primary'"
        >
          {{ e.message }}
          <span v-if="e.external_id" class="mono muted"> [{{ e.external_id }}]</span>
          <div v-if="e.errors" class="mono muted">{{ (e.errors as string[]).join('; ') }}</div>
        </el-timeline-item>
      </el-timeline>
    </template>
  </el-drawer>
</template>
