export function fmtTime(value: string | null | undefined): string {
  if (!value) return '—'
  const d = new Date(value)
  return Number.isNaN(d.getTime()) ? value : d.toLocaleString('zh-CN', { hour12: false })
}

export function fmtBytes(n: number): string {
  if (n < 1024) return `${n} B`
  if (n < 1024 ** 2) return `${(n / 1024).toFixed(1)} KB`
  if (n < 1024 ** 3) return `${(n / 1024 ** 2).toFixed(1)} MB`
  return `${(n / 1024 ** 3).toFixed(2)} GB`
}

export function fmtPct(x: number): string {
  return `${(x * 100).toFixed(1)}%`
}

export function json(value: unknown): string {
  return JSON.stringify(value, null, 2)
}

export const STATUS_LABELS: Record<string, string> = {
  pending: '等待', running: '运行中', success: '成功', partial_success: '部分成功',
  failed: '失败', cancelled: '已取消',
  unverified: '未核验', under_review: '审核中', corroborated: '已佐证', disputed: '有争议',
  excluded: '已排除',
  authorized: '已授权', revoked: '已撤销', not_required: '无需授权',
  stored: '已存储', quarantined: '隔离', integrity_failed: '校验失败',
  scheduled: '定时', manual: '手动', retry: '重试', webhook: 'Webhook', import: '导入',
  interval: '定时', processing: '处理中', completed: '完成',
}

export const STATUS_TYPES: Record<string, 'success' | 'warning' | 'danger' | 'info' | 'primary'> = {
  success: 'success', partial_success: 'warning', failed: 'danger', running: 'primary',
  pending: 'info', cancelled: 'info',
  corroborated: 'success', disputed: 'danger', excluded: 'info', under_review: 'warning',
  unverified: 'info',
  authorized: 'success', revoked: 'danger', not_required: 'info',
  stored: 'success', quarantined: 'warning', integrity_failed: 'danger',
}
