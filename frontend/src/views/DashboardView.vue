<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { api } from '@/api'
import type { DashboardSummary } from '@/api/types'
import EChart from '@/components/EChart.vue'
import { fmtPct, fmtTime } from '@/utils/format'

const data = ref<DashboardSummary>()
let timer: number | undefined

async function load() {
  data.value = await api.dashboard()
}
onMounted(() => {
  load()
  timer = window.setInterval(load, 15_000)
})
onBeforeUnmount(() => clearInterval(timer))

const cards = computed(() => {
  const d = data.value
  if (!d) return []
  return [
    { label: '已登记数据源', value: d.source_count },
    { label: '正常运行数据源', value: d.healthy_source_count },
    { label: '同步任务', value: d.task_count },
    { label: '成功运行', value: d.run_success_count },
    { label: '失败运行', value: d.run_failed_count },
    { label: '入库文档', value: d.document_count },
    { label: '待审核材料', value: d.pending_review_count },
    { label: '最近同步', value: fmtTime(d.last_sync_time) },
  ]
})

const trendOption = computed(() => ({
  tooltip: { trigger: 'axis' },
  grid: { left: 40, right: 20, top: 20, bottom: 30 },
  xAxis: { type: 'category', data: data.value?.ingestion_trend.map((p) => p.day.slice(5)) ?? [] },
  yAxis: { type: 'value', minInterval: 1 },
  series: [{ type: 'line', smooth: true, areaStyle: {}, data: data.value?.ingestion_trend.map((p) => p.count) ?? [] }],
}))

const distOption = computed(() => ({
  tooltip: { trigger: 'item' },
  legend: { bottom: 0, type: 'scroll' },
  series: [{
    type: 'pie', radius: ['40%', '65%'],
    data: data.value?.source_distribution.map((s) => ({ name: s.source_name, value: s.count })) ?? [],
  }],
}))
</script>

<template>
  <div v-if="data">
    <el-row :gutter="12">
      <el-col v-for="c in cards" :key="c.label" :xs="12" :sm="6" style="margin-bottom: 12px">
        <el-card shadow="never"><el-statistic :title="c.label" :value="c.value as any" /></el-card>
      </el-col>
    </el-row>
    <el-row :gutter="12">
      <el-col :md="14" style="margin-bottom: 12px">
        <el-card shadow="never" header="数据入库趋势（近 14 天）"><EChart :option="trendOption" /></el-card>
      </el-col>
      <el-col :md="10" style="margin-bottom: 12px">
        <el-card shadow="never" header="各来源数据分布"><EChart :option="distOption" /></el-card>
      </el-col>
    </el-row>
    <el-card shadow="never" header="数据质量">
      <el-descriptions :column="5" border>
        <el-descriptions-item label="重复率">{{ fmtPct(data.quality.duplicate_rate) }}</el-descriptions-item>
        <el-descriptions-item label="空内容比例">{{ fmtPct(data.quality.empty_content_ratio) }}</el-descriptions-item>
        <el-descriptions-item label="格式错误数">{{ data.quality.format_error_count }}</el-descriptions-item>
        <el-descriptions-item label="平均延迟">
          {{ data.quality.avg_latency_seconds == null ? '—' : `${Math.round(data.quality.avg_latency_seconds)} 秒` }}
        </el-descriptions-item>
        <el-descriptions-item label="审核完成率">{{ fmtPct(data.quality.review_completion_rate) }}</el-descriptions-item>
      </el-descriptions>
    </el-card>
  </div>
  <el-skeleton v-else :rows="8" animated />
</template>
