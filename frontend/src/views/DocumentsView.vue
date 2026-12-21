<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { api } from '@/api'
import type { DocumentItem, DocumentTrace, VerificationStatus } from '@/api/types'
import StatusTag from '@/components/StatusTag.vue'
import { useSourcesStore } from '@/stores/sources'
import { STATUS_LABELS, fmtTime, json } from '@/utils/format'

const store = useSourcesStore()
const rows = ref<DocumentItem[]>([])
const total = ref(0)
const loading = ref(false)
const filters = reactive({
  q: '', source_id: '', verification_status: [] as VerificationStatus[],
  range: null as [Date, Date] | null, page: 1, size: 20,
})
const trace = ref<DocumentTrace | null>(null)
const drawer = ref(false)
const review = reactive({ to_status: '' as VerificationStatus | '', comment: '' })

// Mirrors backend/app/services/review.py ALLOWED_TRANSITIONS.
const TRANSITIONS: Record<VerificationStatus, VerificationStatus[]> = {
  unverified: ['under_review', 'excluded'],
  under_review: ['corroborated', 'disputed', 'excluded', 'unverified'],
  corroborated: ['under_review'],
  disputed: ['under_review'],
  excluded: ['under_review'],
}
const nextStatuses = computed(() =>
  trace.value ? TRANSITIONS[trace.value.document.verification_status] : [])

async function load() {
  loading.value = true
  try {
    const params: Record<string, unknown> = { page: filters.page, size: filters.size }
    if (filters.q) params.q = filters.q
    if (filters.source_id) params.source_id = filters.source_id
    if (filters.verification_status.length) params.verification_status = filters.verification_status
    if (filters.range) {
      params.event_from = filters.range[0].toISOString()
      params.event_to = filters.range[1].toISOString()
    }
    const page = await api.documents(params)
    rows.value = page.items
    total.value = page.total
  } finally {
    loading.value = false
  }
}

onMounted(async () => {
  await store.refresh()
  await load()
})

function search() {
  filters.page = 1
  load()
}

async function open(d: DocumentItem) {
  trace.value = await api.documentTrace(d.document_id)
  review.to_status = ''
  review.comment = ''
  drawer.value = true
}

async function submitReview() {
  if (!trace.value || !review.to_status) return
  await api.review(trace.value.document.document_id, review.to_status, review.comment || undefined)
  ElMessage.success('审核结果已记录')
  trace.value = await api.documentTrace(trace.value.document.document_id)
  review.to_status = ''
  review.comment = ''
  load()
}
</script>

<template>
  <div class="page-toolbar">
    <el-input v-model="filters.q" placeholder="关键词" clearable style="width: 220px" @keyup.enter="search" />
    <el-select v-model="filters.source_id" placeholder="来源" clearable style="width: 180px">
      <el-option v-for="s in store.sources" :key="s.id" :value="s.id" :label="s.name" />
    </el-select>
    <el-select v-model="filters.verification_status" placeholder="核验状态" multiple clearable collapse-tags style="width: 200px">
      <el-option v-for="s in Object.keys(TRANSITIONS)" :key="s" :value="s" :label="STATUS_LABELS[s]" />
    </el-select>
    <el-date-picker v-model="filters.range" type="datetimerange" start-placeholder="事件开始" end-placeholder="事件结束" />
    <el-button type="primary" @click="search">检索</el-button>
  </div>
  <el-table v-loading="loading" :data="rows" border @row-dblclick="open">
    <el-table-column label="事件时间" width="170"><template #default="{ row }">{{ fmtTime(row.event_time) }}</template></el-table-column>
    <el-table-column label="来源" width="140"><template #default="{ row }">{{ store.nameOf(row.source_id) }}</template></el-table-column>
    <el-table-column prop="content_type" label="类型" width="90" />
    <el-table-column label="内容" min-width="300">
      <template #default="{ row }"><div class="content-cell">{{ row.content.length > 200 ? row.content.slice(0, 200) + '…' : row.content || '（空）' }}</div></template>
    </el-table-column>
    <el-table-column prop="version" label="版本" width="60" />
    <el-table-column label="核验" width="100"><template #default="{ row }"><StatusTag :value="row.verification_status" /></template></el-table-column>
    <el-table-column label="操作" width="90" fixed="right">
      <template #default="{ row }"><el-button link type="primary" @click="open(row)">溯源/审核</el-button></template>
    </el-table-column>
  </el-table>
  <el-pagination
    v-model:current-page="filters.page" :page-size="filters.size" :total="total"
    layout="total, prev, pager, next" style="margin-top: 12px" @current-change="load"
  />

  <el-drawer v-model="drawer" title="文档溯源" size="60%">
    <template v-if="trace">
      <el-descriptions :column="2" border size="small">
        <el-descriptions-item label="文档 ID"><span class="mono">{{ trace.document.document_id }}</span></el-descriptions-item>
        <el-descriptions-item label="来源">{{ trace.source_name }}</el-descriptions-item>
        <el-descriptions-item label="外部 ID"><span class="mono">{{ trace.document.external_id }}</span></el-descriptions-item>
        <el-descriptions-item label="事件时间">{{ fmtTime(trace.document.event_time) }}</el-descriptions-item>
        <el-descriptions-item label="入库时间">{{ fmtTime(trace.document.ingestion_time) }}</el-descriptions-item>
        <el-descriptions-item label="内容哈希"><span class="mono">{{ trace.document.content_hash.slice(0, 16) }}…</span></el-descriptions-item>
        <el-descriptions-item label="核验状态"><StatusTag :value="trace.document.verification_status" /></el-descriptions-item>
        <el-descriptions-item label="处理状态"><StatusTag :value="trace.document.processing_status" /></el-descriptions-item>
      </el-descriptions>
      <p class="content-cell">{{ trace.document.content }}</p>

      <el-card shadow="never" header="人工审核" style="margin-bottom: 12px">
        <el-form inline>
          <el-form-item label="变更为">
            <el-select v-model="review.to_status" style="width: 140px">
              <el-option v-for="s in nextStatuses" :key="s" :value="s" :label="STATUS_LABELS[s]" />
            </el-select>
          </el-form-item>
          <el-form-item label="说明"><el-input v-model="review.comment" style="width: 300px" placeholder="已佐证/有争议/已排除需填写理由" /></el-form-item>
          <el-button type="primary" :disabled="!review.to_status" @click="submitReview">提交</el-button>
        </el-form>
        <el-timeline v-if="trace.reviews.length">
          <el-timeline-item v-for="r in trace.reviews" :key="r.id" :timestamp="fmtTime(r.created_at)">
            {{ r.reviewer }}：{{ STATUS_LABELS[r.from_status] }} → {{ STATUS_LABELS[r.to_status] }}
            <span v-if="r.comment" class="muted">（{{ r.comment }}）</span>
          </el-timeline-item>
        </el-timeline>
      </el-card>

      <el-tabs>
        <el-tab-pane :label="`版本历史 (${trace.versions.length})`">
          <el-collapse>
            <el-collapse-item v-for="v in trace.versions" :key="v.id" :title="`v${v.version} · ${fmtTime(v.created_at)}`">
              <p class="content-cell">{{ v.content }}</p>
              <pre class="json-block">{{ json(v.metadata) }}</pre>
            </el-collapse-item>
          </el-collapse>
        </el-tab-pane>
        <el-tab-pane :label="`原始材料 (${trace.raw_documents.length})`">
          <div v-for="r in trace.raw_documents" :key="r.id" style="margin-bottom: 12px">
            <div class="muted mono">
              {{ fmtTime(r.received_at) }} · sha256 {{ r.payload_sha256.slice(0, 16) }}… · 运行 {{ r.sync_run_id?.slice(0, 8) ?? '—' }}
              <span v-if="r.storage_uri"> · {{ r.storage_uri }}</span>
            </div>
            <pre class="json-block">{{ json(r.payload) }}</pre>
          </div>
        </el-tab-pane>
        <el-tab-pane label="元数据"><pre class="json-block">{{ json(trace.document.metadata) }}</pre></el-tab-pane>
      </el-tabs>
    </template>
  </el-drawer>
</template>
