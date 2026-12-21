<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { ElMessage, type UploadRequestOptions } from 'element-plus'
import { api } from '@/api'
import type { EvidenceFile } from '@/api/types'
import StatusTag from '@/components/StatusTag.vue'
import { fmtBytes, fmtTime } from '@/utils/format'

const rows = ref<EvidenceFile[]>([])
const total = ref(0)
const page = ref(1)

async function load() {
  const res = await api.evidence({ page: page.value, size: 20 })
  rows.value = res.items
  total.value = res.total
}
onMounted(load)

async function upload(opts: UploadRequestOptions) {
  const f = await api.uploadEvidence(opts.file)
  ElMessage.success(`已存储 ${f.file_name}（SHA-256 ${f.sha256.slice(0, 12)}…）`)
  await load()
  return f
}

async function download(f: EvidenceFile) {
  const res = await api.downloadEvidence(f.id)
  const url = URL.createObjectURL(res.data)
  const a = document.createElement('a')
  a.href = url
  a.download = f.file_name
  a.click()
  URL.revokeObjectURL(url)
}

async function integrity() {
  const r = await api.integrityCheck()
  ElMessage[r.failed ? 'error' : 'success'](`已校验 ${r.checked} 个文件，失败 ${r.failed} 个`)
  await load()
}
</script>

<template>
  <div class="page-toolbar">
    <el-upload :http-request="upload" :show-file-list="false"><el-button type="primary">上传材料</el-button></el-upload>
    <el-button @click="integrity">完整性校验</el-button>
    <span class="spacer" />
    <span class="muted">按 SHA-256 内容寻址；相同内容只存储一份。</span>
  </div>
  <el-table :data="rows" border>
    <el-table-column prop="file_name" label="文件名" min-width="180" />
    <el-table-column label="大小" width="100"><template #default="{ row }">{{ fmtBytes(row.size_bytes) }}</template></el-table-column>
    <el-table-column label="SHA-256" min-width="200"><template #default="{ row }"><span class="mono">{{ row.sha256 }}</span></template></el-table-column>
    <el-table-column label="状态" width="100"><template #default="{ row }"><StatusTag :value="row.status" /></template></el-table-column>
    <el-table-column label="上传时间" width="170"><template #default="{ row }">{{ fmtTime(row.created_at) }}</template></el-table-column>
    <el-table-column label="最近校验" width="170"><template #default="{ row }">{{ fmtTime(row.last_verified_at) }}</template></el-table-column>
    <el-table-column label="操作" width="80"><template #default="{ row }"><el-button link type="primary" @click="download(row)">下载</el-button></template></el-table-column>
  </el-table>
  <el-pagination v-model:current-page="page" :page-size="20" :total="total" layout="total, prev, pager, next" style="margin-top: 12px" @current-change="load" />
</template>
