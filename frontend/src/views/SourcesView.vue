<script setup lang="ts">
import { computed, h, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { api } from '@/api'
import type { AuthorizationStatus, Source, SourceCreate } from '@/api/types'
import StatusTag from '@/components/StatusTag.vue'
import { useSourcesStore } from '@/stores/sources'
import { fmtTime, json } from '@/utils/format'

const store = useSourcesStore()
const loading = ref(false)
const dialog = ref(false)
const editing = ref<Source | null>(null)
const configText = ref('{}')
const form = reactive<SourceCreate>({
  name: '', source_type: 'mock', connector_type: 'mock', description: '',
  authorization_status: 'pending', authorization_note: '', enabled: true, config: {},
})

const AUTH_OPTIONS: { value: AuthorizationStatus; label: string }[] = [
  { value: 'pending', label: '待确认' }, { value: 'authorized', label: '已授权' },
  { value: 'not_required', label: '无需授权（模拟数据）' }, { value: 'revoked', label: '已撤销' },
]

const selectedConnector = computed(() =>
  store.connectors.find((c) => c.connector_type === form.connector_type))

async function load() {
  loading.value = true
  try {
    await Promise.all([store.refresh(), store.loadConnectors()])
  } finally {
    loading.value = false
  }
}
onMounted(load)

function openCreate() {
  editing.value = null
  Object.assign(form, { name: '', connector_type: 'mock', source_type: 'mock', description: '',
    authorization_status: 'pending', authorization_note: '', enabled: true })
  configText.value = '{}'
  dialog.value = true
}

async function openEdit(s: Source) {
  editing.value = s
  Object.assign(form, { name: s.name, connector_type: s.connector_type, source_type: s.source_type,
    description: s.description ?? '', authorization_status: s.authorization_status,
    authorization_note: s.authorization_note ?? '', enabled: s.enabled })
  configText.value = json((await api.sourceConfig(s.id)).config)
  dialog.value = true
}

function onConnectorChange(type: string) {
  const c = store.connectors.find((x) => x.connector_type === type)
  if (c) form.source_type = c.source_type
}

async function save() {
  let config: Record<string, unknown>
  try {
    config = JSON.parse(configText.value || '{}')
  } catch {
    ElMessage.error('配置不是合法 JSON')
    return
  }
  if (editing.value) {
    const id = editing.value.id
    await api.updateSource(id, { name: form.name, description: form.description,
      authorization_status: form.authorization_status,
      authorization_note: form.authorization_note, enabled: form.enabled })
    await api.putSourceConfig(id, config)
  } else {
    await api.createSource({ ...form, config })
  }
  ElMessage.success('已保存')
  dialog.value = false
  await load()
}

async function toggle(s: Source) {
  await api.updateSource(s.id, { enabled: !s.enabled })
  await load()
}

async function health(s: Source) {
  const result = await api.sourceHealth(s.id)
  ElMessageBox.alert(h('pre', { class: 'mono' }, json(result)), result.ok ? '连接正常' : '连接异常',
    { type: result.ok ? 'success' : 'error' })
}

async function remove(s: Source) {
  await ElMessageBox.confirm(`删除数据源「${s.name}」会同时删除其任务、运行记录和全部文档。建议改为禁用。确认删除？`,
    '删除数据源', { type: 'warning', confirmButtonText: '删除' })
  await api.deleteSource(s.id)
  await load()
}
</script>

<template>
  <div class="page-toolbar">
    <el-button type="primary" @click="openCreate">新增数据源</el-button>
    <el-button @click="load">刷新</el-button>
  </div>
  <el-table v-loading="loading" :data="store.sources" border>
    <el-table-column prop="name" label="名称" min-width="140" />
    <el-table-column prop="source_type" label="来源类型" width="130" />
    <el-table-column prop="connector_type" label="连接器" width="160" />
    <el-table-column label="授权" width="100"><template #default="{ row }"><StatusTag :value="row.authorization_status" /></template></el-table-column>
    <el-table-column label="同步周期" width="100">
      <template #default="{ row }">{{ row.sync_frequency_seconds ? `${row.sync_frequency_seconds}s` : '—' }}</template>
    </el-table-column>
    <el-table-column label="最近同步" width="170"><template #default="{ row }">{{ fmtTime(row.last_sync_time) }}</template></el-table-column>
    <el-table-column label="同步状态" width="100"><template #default="{ row }"><StatusTag :value="row.sync_status" /></template></el-table-column>
    <el-table-column prop="document_count" label="文档数" width="80" />
    <el-table-column label="启用" width="70">
      <template #default="{ row }"><el-switch :model-value="row.enabled" @change="toggle(row)" /></template>
    </el-table-column>
    <el-table-column label="操作" width="200" fixed="right">
      <template #default="{ row }">
        <el-button link type="primary" @click="openEdit(row)">编辑</el-button>
        <el-button link @click="health(row)">健康检查</el-button>
        <el-button link type="danger" @click="remove(row)">删除</el-button>
      </template>
    </el-table-column>
  </el-table>

  <el-dialog v-model="dialog" :title="editing ? '编辑数据源' : '新增数据源'" width="640px">
    <el-form label-width="96px">
      <el-form-item label="名称"><el-input v-model="form.name" /></el-form-item>
      <el-form-item label="连接器">
        <el-select v-model="form.connector_type" :disabled="!!editing" @change="onConnectorChange">
          <el-option v-for="c in store.connectors" :key="c.connector_type" :value="c.connector_type" :label="c.connector_type" />
        </el-select>
        <div v-if="selectedConnector" class="muted" style="margin-left: 8px">{{ selectedConnector.description }}</div>
      </el-form-item>
      <el-form-item label="描述"><el-input v-model="form.description" /></el-form-item>
      <el-form-item label="授权状态">
        <el-select v-model="form.authorization_status">
          <el-option v-for="o in AUTH_OPTIONS" :key="o.value" :value="o.value" :label="o.label" />
        </el-select>
      </el-form-item>
      <el-form-item label="授权说明">
        <el-input v-model="form.authorization_note" type="textarea" :rows="2" placeholder="授权依据、负责人、范围" />
      </el-form-item>
      <el-form-item label="连接配置">
        <el-input v-model="configText" type="textarea" :rows="10" class="mono" />
        <div class="muted">只填写环境变量名（如 bot_token_env），不要在此填写密钥本身。未填写的字段使用默认值。</div>
      </el-form-item>
      <el-form-item label="启用"><el-switch v-model="form.enabled" /></el-form-item>
    </el-form>
    <template #footer>
      <el-button @click="dialog = false">取消</el-button>
      <el-button type="primary" @click="save">保存</el-button>
    </template>
  </el-dialog>
</template>
