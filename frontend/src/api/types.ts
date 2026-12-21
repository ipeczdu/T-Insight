// Mirrors backend/app/schemas (see docs/api-contract.yaml).

export type SourceType = 'telegram_bot' | 'telegram_export' | 'rest_api' | 'mock' | 'upload'
export type AuthorizationStatus = 'pending' | 'authorized' | 'revoked' | 'not_required'
export type SyncStatus =
  | 'pending' | 'running' | 'success' | 'partial_success' | 'failed' | 'cancelled'
export type SyncTrigger = 'scheduled' | 'manual' | 'retry' | 'webhook' | 'import'
export type TaskTriggerType = 'interval' | 'manual'
export type VerificationStatus =
  | 'unverified' | 'under_review' | 'corroborated' | 'disputed' | 'excluded'
export type ProcessingStatus = 'pending' | 'processing' | 'completed' | 'failed'

export interface Page<T> {
  items: T[]
  total: number
  page: number
  size: number
}

export interface ConnectorType {
  connector_type: string
  source_type: SourceType
  description: string
  supports_polling: boolean
  supports_webhook: boolean
  config_schema: Record<string, unknown>
}

export interface Source {
  id: string
  name: string
  source_type: SourceType
  connector_type: string
  description: string | null
  authorization_status: AuthorizationStatus
  authorization_note: string | null
  enabled: boolean
  created_at: string
  updated_at: string
  sync_frequency_seconds?: number | null
  last_sync_time?: string | null
  sync_status?: SyncStatus | null
  document_count?: number
}

export interface SourceCreate {
  name: string
  source_type: SourceType
  connector_type: string
  description?: string | null
  authorization_status: AuthorizationStatus
  authorization_note?: string | null
  enabled: boolean
  config: Record<string, unknown>
}

export interface ConnectorConfig {
  source_id: string
  config: Record<string, unknown>
  version: number
  updated_at: string
}

export interface Health {
  ok: boolean
  detail: string
  checked_at: string
  extra: Record<string, unknown>
}

export interface SyncTask {
  id: string
  source_id: string
  name: string
  trigger_type: TaskTriggerType
  interval_seconds: number | null
  enabled: boolean
  max_retries: number
  max_pages_per_run: number
  last_success_time: string | null
  last_external_id: string | null
  last_checkpoint: Record<string, unknown> | null
  last_sync_status: SyncStatus | null
  last_run_at: string | null
  created_at: string
  updated_at: string
}

export interface SyncTaskCreate {
  source_id: string
  name: string
  trigger_type: TaskTriggerType
  interval_seconds: number | null
  enabled: boolean
  max_retries: number
  max_pages_per_run: number
}

export interface SyncRun {
  id: string
  task_id: string
  source_id: string
  status: SyncStatus
  trigger: SyncTrigger
  attempt: number
  retry_of: string | null
  started_at: string
  finished_at: string | null
  pages_processed: number
  fetched_count: number
  inserted_count: number
  updated_count: number
  duplicate_count: number
  failed_count: number
  checkpoint_before: Record<string, unknown> | null
  checkpoint_after: Record<string, unknown> | null
  error_message: string | null
}

export interface RunLogEntry {
  at: string
  level: 'info' | 'warning' | 'error'
  message: string
  [key: string]: unknown
}

export interface SyncRunDetail extends SyncRun {
  log: RunLogEntry[]
  params: Record<string, unknown> | null
}

export interface DocumentItem {
  document_id: string
  source_id: string
  source_type: SourceType
  external_id: string
  content_type: string
  content: string
  event_time: string | null
  ingestion_time: string
  updated_at: string
  content_hash: string
  verification_status: VerificationStatus
  processing_status: ProcessingStatus
  metadata: Record<string, unknown>
  version: number
  category_id: string | null
  raw_document_id: string | null
  last_sync_run_id: string | null
}

export interface DocumentVersion {
  id: string
  version: number
  content_type: string
  content: string
  content_hash: string
  metadata: Record<string, unknown>
  event_time: string | null
  raw_document_id: string | null
  sync_run_id: string | null
  created_at: string
}

export interface RawDocument {
  id: string
  source_id: string
  sync_run_id: string | null
  external_id: string
  payload: Record<string, unknown>
  payload_sha256: string
  storage_uri: string | null
  received_at: string
}

export interface Review {
  id: string
  document_id: string
  reviewer: string
  from_status: VerificationStatus
  to_status: VerificationStatus
  comment: string | null
  created_at: string
}

export interface DocumentTrace {
  document: DocumentItem
  source_name: string
  versions: DocumentVersion[]
  raw_documents: RawDocument[]
  reviews: Review[]
}

export interface EvidenceFile {
  id: string
  source_id: string | null
  file_name: string
  mime_type: string | null
  size_bytes: number
  sha256: string
  storage_uri: string
  status: 'stored' | 'quarantined' | 'integrity_failed'
  uploaded_by: string
  created_at: string
  last_verified_at: string | null
}

export interface AuditLog {
  id: string
  actor: string
  action: string
  target_type: string
  target_id: string | null
  detail: Record<string, unknown>
  client_ip: string | null
  created_at: string
}

export interface DashboardSummary {
  source_count: number
  healthy_source_count: number
  task_count: number
  run_success_count: number
  run_failed_count: number
  run_running_count: number
  document_count: number
  pending_review_count: number
  last_sync_time: string | null
  ingestion_trend: { day: string; count: number }[]
  source_distribution: { source_id: string; source_name: string; count: number }[]
  quality: {
    duplicate_rate: number
    empty_content_ratio: number
    format_error_count: number
    avg_latency_seconds: number | null
    review_completion_rate: number
  }
}
