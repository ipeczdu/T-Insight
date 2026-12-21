<script setup lang="ts">
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  Connection, DataAnalysis, Document, Files, List, Odometer, Tickets, Upload,
} from '@element-plus/icons-vue'
import { useAuthStore } from '@/stores/auth'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const title = computed(() => (route.meta.title as string | undefined) ?? '')

const menu = [
  { path: '/dashboard', label: '运营总览', icon: Odometer },
  { path: '/sources', label: '数据源管理', icon: Connection },
  { path: '/tasks', label: '同步任务', icon: List },
  { path: '/runs', label: '运行监控', icon: DataAnalysis },
  { path: '/imports', label: '数据导入', icon: Upload },
  { path: '/documents', label: '检索与审核', icon: Document },
  { path: '/evidence', label: '材料管理', icon: Files },
  { path: '/audit', label: '操作审计', icon: Tickets },
]

function logout() {
  auth.logout()
  router.push({ name: 'login' })
}
</script>

<template>
  <el-container style="height: 100%">
    <el-aside width="200px" style="background: #001529">
      <div style="color: #fff; font-size: 18px; font-weight: 600; padding: 18px 20px">T-Insight</div>
      <el-menu
        :default-active="route.path" router background-color="#001529" text-color="#bfcbd9"
        active-text-color="#409eff" style="border-right: none"
      >
        <el-menu-item v-for="m in menu" :key="m.path" :index="m.path">
          <el-icon><component :is="m.icon" /></el-icon>
          <span>{{ m.label }}</span>
        </el-menu-item>
      </el-menu>
    </el-aside>
    <el-container>
      <el-header style="display: flex; align-items: center; background: #fff; border-bottom: 1px solid #ebeef5">
        <h3 style="margin: 0">{{ title }}</h3>
        <div style="flex: 1" />
        <el-button text @click="logout">退出</el-button>
      </el-header>
      <el-main><router-view /></el-main>
    </el-container>
  </el-container>
</template>
