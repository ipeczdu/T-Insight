<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { ElMessage, type UploadRequestOptions } from 'element-plus'
import { api } from '@/api'
import type { SyncRun } from '@/api/types'
import StatusTag from '@/components/StatusTag.vue'
import { useSourcesStore } from '@/stores/sources'

const store = useSourcesStore()
const sourceId = ref('')
const results = ref<(SyncRun & { file: string })[]>([])
const importSources = computed(() =>
  store.sources.filter((s) => s.connector_type === 'telegram_json_import'))

onMounted(async () => {
  await store.refresh()
  sourceId.value = importSources.value[0]?.id ?? ''
})

async function upload(opts: UploadRequestOptions) {
  const run = await api.importTelegramJson(sourceId.value, opts.file)
  results.value.unshift({ ...run, file: opts.file.name })
  ElMessage.success(`${opts.file.name}：新增 ${run.inserted_count} 条`)
  return run
}
</script>

<template>
  <el-alert type="info" :closable="false" style="margin-bottom: 12px"
    title="上传 Telegram Desktop 导出的 JSON（设置 → 高级 → 导出聊天记录 → 格式选 JSON）。文件按 SHA-256 去重，同一文件不会重复导入。" />
  <el-form inline>
    <el-form-item label="导入数据源">
      <el-select v-model="sourceId" placeholder="选择 telegram_json_import 数据源" style="width: 280px">
        <el-option v-for="s in importSources" :key="s.id" :value="s.id" :label="s.name" />
      </el-select>
    </el-form-item>
  </el-form>
  <el-empty v-if="!importSources.length" description="请先在数据源管理中新增 telegram_json_import 类型的数据源" />
  <el-upload v-else drag accept=".json,application/json" :http-request="upload" :disabled="!sourceId" :show-file-list="false" multiple>
    <div class="el-upload__text">拖拽文件到此处，或 <em>点击上传</em></div>
  </el-upload>
  <el-table v-if="results.length" :data="results" border style="margin-top: 16px">
    <el-table-column prop="file" label="文件" />
    <el-table-column label="状态" width="110"><template #default="{ row }"><StatusTag :value="row.status" /></template></el-table-column>
    <el-table-column prop="fetched_count" label="读取" width="80" />
    <el-table-column prop="inserted_count" label="新增" width="80" />
    <el-table-column prop="duplicate_count" label="重复" width="80" />
    <el-table-column prop="failed_count" label="错误" width="80" />
    <el-table-column prop="error_message" label="错误信息" show-overflow-tooltip />
  </el-table>
</template>
