<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { api } from '@/api'
import type { SyncTask, SyncTaskCreate } from '@/api/types'
import StatusTag from '@/components/StatusTag.vue'
import { useSourcesStore } from '@/stores/sources'
import { fmtTime, json } from '@/utils/format'

const store = useSourcesStore()
const tasks = ref<SyncTask[]>([])
const loading = ref(false)
const dialog = ref(false)
const form = reactive<SyncTaskCreate>({
  source_id: '', name: '', trigger_type: 'interval', interval_seconds: 900,
  enabled: true, max_retries: 3, max_pages_per_run: 100,
})

async function load() {
  loading.value = true
  try {
    await store.refresh()
    tasks.value = await api.tasks()
  } finally {
    loading.value = false
  }
}
onMounted(load)

function openCreate() {
  Object.assign(form, { source_id: store.sources[0]?.id ?? '', name: '', trigger_type: 'interval',
    interval_seconds: 900, enabled: true, max_retries: 3, max_pages_per_run: 100 })
  dialog.value = true
}

async function save() {
  await api.createTask({ ...form,
    interval_seconds: form.trigger_type === 'interval' ? form.interval_seconds : null })
  dialog.value = false
  ElMessage.success('任务已创建')
  await load()
}

async function run(t: SyncTask) {
  const r = await api.runTask(t.id)
  ElMessage.success(`已启动运行 ${r.id.slice(0, 8)}，请在运行监控中查看进度`)
  setTimeout(load, 1500)
}

async function toggle(t: SyncTask) {
  await api.updateTask(t.id, { enabled: !t.enabled })
  await load()
}

async function reset(t: SyncTask) {
  await ElMessageBox.confirm('清空同步游标后，下次运行将从头读取。已入库数据按 (source_id, external_id) 去重，不会重复入库。',
    '重置同步游标', { type: 'warning' })
  await api.resetCheckpoint(t.id)
  await load()
}

async function remove(t: SyncTask) {
  await ElMessageBox.confirm(`删除任务「${t.name}」及其运行记录？`, '删除任务', { type: 'warning' })
  await api.deleteTask(t.id)
  await load()
}
</script>

<template>
  <div class="page-toolbar">
    <el-button type="primary" :disabled="!store.sources.length" @click="openCreate">新增任务</el-button>
    <el-button @click="load">刷新</el-button>
  </div>
  <el-table v-loading="loading" :data="tasks" border>
    <el-table-column prop="name" label="任务" min-width="140" />
    <el-table-column label="数据源" min-width="120"><template #default="{ row }">{{ store.nameOf(row.source_id) }}</template></el-table-column>
    <el-table-column label="触发" width="80"><template #default="{ row }"><StatusTag :value="row.trigger_type" /></template></el-table-column>
    <el-table-column label="周期" width="80"><template #default="{ row }">{{ row.interval_seconds ? `${row.interval_seconds}s` : '—' }}</template></el-table-column>
    <el-table-column label="状态" width="100"><template #default="{ row }"><StatusTag :value="row.last_sync_status" /></template></el-table-column>
    <el-table-column label="最近成功" width="170"><template #default="{ row }">{{ fmtTime(row.last_success_time) }}</template></el-table-column>
    <el-table-column label="同步游标" min-width="160">
      <template #default="{ row }"><span class="mono">{{ row.last_checkpoint ? json(row.last_checkpoint) : '—' }}</span></template>
    </el-table-column>
    <el-table-column label="启用" width="70"><template #default="{ row }"><el-switch :model-value="row.enabled" @change="toggle(row)" /></template></el-table-column>
    <el-table-column label="操作" width="220" fixed="right">
      <template #default="{ row }">
        <el-button link type="primary" @click="run(row)">立即运行</el-button>
        <el-button link @click="$router.push({ name: 'runs', query: { task_id: row.id } })">运行记录</el-button>
        <el-button link @click="reset(row)">重置游标</el-button>
        <el-button link type="danger" @click="remove(row)">删除</el-button>
      </template>
    </el-table-column>
  </el-table>

  <el-dialog v-model="dialog" title="新增同步任务" width="520px">
    <el-form label-width="110px">
      <el-form-item label="数据源">
        <el-select v-model="form.source_id">
          <el-option v-for="s in store.sources" :key="s.id" :value="s.id" :label="s.name" />
        </el-select>
      </el-form-item>
      <el-form-item label="名称"><el-input v-model="form.name" /></el-form-item>
      <el-form-item label="触发方式">
        <el-radio-group v-model="form.trigger_type">
          <el-radio value="interval">定时</el-radio>
          <el-radio value="manual">手动 / Webhook / 导入</el-radio>
        </el-radio-group>
      </el-form-item>
      <el-form-item v-if="form.trigger_type === 'interval'" label="间隔（秒）">
        <el-input-number v-model="form.interval_seconds" :min="10" :step="60" />
      </el-form-item>
      <el-form-item label="自动重试次数"><el-input-number v-model="form.max_retries" :min="0" :max="10" /></el-form-item>
      <el-form-item label="每次最多页数"><el-input-number v-model="form.max_pages_per_run" :min="1" /></el-form-item>
    </el-form>
    <template #footer>
      <el-button @click="dialog = false">取消</el-button>
      <el-button type="primary" :disabled="!form.source_id || !form.name" @click="save">创建</el-button>
    </template>
  </el-dialog>
</template>
