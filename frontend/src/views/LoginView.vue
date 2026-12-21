<script setup lang="ts">
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { http } from '@/api/client'
import { useAuthStore } from '@/stores/auth'

const token = ref('')
const loading = ref(false)
const auth = useAuthStore()
const router = useRouter()
const route = useRoute()

async function submit() {
  if (!token.value.trim()) return
  loading.value = true
  auth.login(token.value)
  try {
    await http.get('/sources')
    router.replace((route.query.redirect as string) || '/dashboard')
  } catch {
    auth.logout()
    ElMessage.error('令牌无效')
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <div style="display: flex; height: 100%; align-items: center; justify-content: center">
    <el-card style="width: 380px">
      <template #header><b>T-Insight 多源信息汇聚与智能研判平台</b></template>
      <el-form @submit.prevent="submit">
        <el-form-item label="API 令牌">
          <el-input v-model="token" type="password" show-password placeholder="TINSIGHT_API_TOKEN" />
        </el-form-item>
        <el-button type="primary" native-type="submit" :loading="loading" style="width: 100%">登录</el-button>
      </el-form>
    </el-card>
  </div>
</template>
