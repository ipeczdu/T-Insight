import { createRouter, createWebHistory } from 'vue-router'
import { useAuthStore } from '@/stores/auth'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/login', name: 'login', component: () => import('@/views/LoginView.vue') },
    {
      path: '/',
      component: () => import('@/components/AppLayout.vue'),
      children: [
        { path: '', redirect: '/dashboard' },
        { path: 'dashboard', name: 'dashboard', component: () => import('@/views/DashboardView.vue'), meta: { title: '数据运营总览' } },
        { path: 'sources', name: 'sources', component: () => import('@/views/SourcesView.vue'), meta: { title: '数据源管理' } },
        { path: 'tasks', name: 'tasks', component: () => import('@/views/TasksView.vue'), meta: { title: '同步任务' } },
        { path: 'runs', name: 'runs', component: () => import('@/views/RunsView.vue'), meta: { title: '运行监控' } },
        { path: 'imports', name: 'imports', component: () => import('@/views/ImportsView.vue'), meta: { title: '数据导入' } },
        { path: 'documents', name: 'documents', component: () => import('@/views/DocumentsView.vue'), meta: { title: '内容检索与审核' } },
        { path: 'evidence', name: 'evidence', component: () => import('@/views/EvidenceView.vue'), meta: { title: '材料管理' } },
        { path: 'audit', name: 'audit', component: () => import('@/views/AuditView.vue'), meta: { title: '操作审计' } },
      ],
    },
    { path: '/:pathMatch(.*)*', redirect: '/dashboard' },
  ],
})

router.beforeEach((to) => {
  const auth = useAuthStore()
  if (to.name !== 'login' && !auth.token) {
    return { name: 'login', query: { redirect: to.fullPath } }
  }
})

export default router
