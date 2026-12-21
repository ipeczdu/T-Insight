import { http } from './client'
import type {
  AuditLog, ConnectorConfig, ConnectorType, DashboardSummary, DocumentItem, DocumentTrace,
  EvidenceFile, Health, Page, Review, Source, SourceCreate, SyncRun, SyncRunDetail, SyncTask,
  SyncTaskCreate, VerificationStatus,
} from './types'

type Params = Record<string, unknown>

export const api = {
  health: () => http.get<{ status: string }>('/health').then((r) => r.data),
  connectors: () => http.get<ConnectorType[]>('/connectors').then((r) => r.data),

  sources: () => http.get<Source[]>('/sources').then((r) => r.data),
  createSource: (body: SourceCreate) => http.post<Source>('/sources', body).then((r) => r.data),
  updateSource: (id: string, body: Partial<Source>) =>
    http.patch<Source>(`/sources/${id}`, body).then((r) => r.data),
  deleteSource: (id: string) => http.delete(`/sources/${id}`),
  sourceConfig: (id: string) =>
    http.get<ConnectorConfig>(`/sources/${id}/config`).then((r) => r.data),
  putSourceConfig: (id: string, config: Record<string, unknown>) =>
    http.put<ConnectorConfig>(`/sources/${id}/config`, { config }).then((r) => r.data),
  sourceHealth: (id: string) => http.post<Health>(`/sources/${id}/health`).then((r) => r.data),

  tasks: (params?: Params) => http.get<SyncTask[]>('/sync-tasks', { params }).then((r) => r.data),
  createTask: (body: SyncTaskCreate) =>
    http.post<SyncTask>('/sync-tasks', body).then((r) => r.data),
  updateTask: (id: string, body: Partial<SyncTaskCreate>) =>
    http.patch<SyncTask>(`/sync-tasks/${id}`, body).then((r) => r.data),
  deleteTask: (id: string) => http.delete(`/sync-tasks/${id}`),
  runTask: (id: string) => http.post<SyncRun>(`/sync-tasks/${id}/run`).then((r) => r.data),
  resetCheckpoint: (id: string) =>
    http.post<SyncTask>(`/sync-tasks/${id}/reset-checkpoint`, {}).then((r) => r.data),

  runs: (params?: Params) => http.get<Page<SyncRun>>('/sync-runs', { params }).then((r) => r.data),
  run: (id: string) => http.get<SyncRunDetail>(`/sync-runs/${id}`).then((r) => r.data),
  retryRun: (id: string) => http.post<SyncRun>(`/sync-runs/${id}/retry`).then((r) => r.data),

  importTelegramJson: (sourceId: string, file: File) => {
    const form = new FormData()
    form.append('source_id', sourceId)
    form.append('file', file)
    return http.post<SyncRun>('/imports/telegram-json?wait=true', form).then((r) => r.data)
  },

  documents: (params?: Params) =>
    http
      .get<Page<DocumentItem>>('/documents', { params, paramsSerializer: { indexes: null } })
      .then((r) => r.data),
  documentTrace: (id: string) =>
    http.get<DocumentTrace>(`/documents/${id}/trace`).then((r) => r.data),
  review: (id: string, to_status: VerificationStatus, comment?: string) =>
    http.post<Review>(`/documents/${id}/reviews`, { to_status, comment }).then((r) => r.data),

  evidence: (params?: Params) =>
    http.get<Page<EvidenceFile>>('/evidence-files', { params }).then((r) => r.data),
  uploadEvidence: (file: File, documentId?: string) => {
    const form = new FormData()
    form.append('file', file)
    if (documentId) form.append('document_id', documentId)
    return http.post<EvidenceFile>('/evidence-files', form).then((r) => r.data)
  },
  downloadEvidence: (id: string) =>
    http.get<Blob>(`/evidence-files/${id}/download`, { responseType: 'blob' }),

  dashboard: () => http.get<DashboardSummary>('/dashboard/summary').then((r) => r.data),
  auditLogs: (params?: Params) =>
    http.get<Page<AuditLog>>('/audit-logs', { params }).then((r) => r.data),
  integrityCheck: () =>
    http.post<{ checked: number; failed: number }>('/system/integrity-check').then((r) => r.data),
}
