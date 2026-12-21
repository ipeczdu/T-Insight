# 架构说明（architecture.md）

本文描述当前已实现的架构（Sprint 1–4），以及尚未实现部分的接入点。设计依据为《T-Insight 项目总体技术路线与多智能体协作开发规范 V1.1》。

## 1. 分层与代码位置

| 层 | 职责 | 代码位置 | 状态 |
|---|---|---|---|
| L1 数据来源 | Telegram Bot、Desktop 导出、REST API、模拟源 | `source_registry` 表 | 已实现 |
| L2 数据接入 | Connector 插件、Webhook、导入、定时同步 | `app/connectors/`, `app/api/routes/webhooks.py`, `app/api/routes/imports.py`, `app/scheduler/` | 已实现 |
| L3 数据治理 | 标准化、时间统一、去重、哈希、脱敏、质量标记 | `app/ingestion/governance.py`, `app/ingestion/store.py` | 已实现（分类待 Sprint 5） |
| L4 存储 | PostgreSQL、MinIO（本地磁盘回退）、OpenSearch、Redis | `app/models/`, `app/services/storage.py` | PG + MinIO 已实现；OpenSearch/Redis 仅在 compose 中预留 |
| L5 分析 | 统计、质量面板、人工审核；AI 分析 | `app/analytics/`, `app/services/review.py`, `analysis_results` 表 | 统计/审核已实现；AI 待 Sprint 5 |
| L6 应用 | Vue 3 前端 | `frontend/` | 已实现 9 个页面 |

## 2. 统一数据管道

```
Connector.fetch ─► validate ─► normalize ─► apply_governance ─► store_document ─► 审核队列
   (一页)          (结构校验)   (StandardDocument)  (清洗/哈希/脱敏)   (幂等+版本)     (verification_status)
```

- 实现：`app/ingestion/pipeline.py` 的 `PipelineExecutor`。
- 拉取（定时/手动/重试/导入）走 `execute_run()`；推送（Webhook）走 `execute_records()`，两者共用 `_process_records()`。
- **每页一个事务**：一页文档和该页之后的同步游标在同一事务内提交。进程崩溃时最多重做一页，不会跳过数据；重做的数据被唯一约束去重。
- 单条记录校验失败只计入 `failed_count` 并写运行日志，不影响整页。有失败记录的运行状态为 `partial_success`。

## 3. 运行与调度

- `SyncManager`（`app/services/sync_manager.py`）负责启动运行、手动重试、自动重试和异常运行恢复。
- `SchedulerService`（`app/scheduler/service.py`，APScheduler `AsyncIOScheduler`）注册以下作业：
  - 每个启用的 `interval` 任务一个作业（`max_instances=1`, `coalesce=True`）；
  - 瞬时错误（网络、5xx、429）后按 `retry_backoff_seconds × attempt` 安排一次性重试作业，最多 `max_retries` 次；
  - 每日证据文件 SHA-256 完整性检查；
  - 每 10 分钟把超时仍为 `running` 的运行标记为 `failed`。
- 并发保护：`create_run()` 锁定 `sync_tasks` 行，同一任务同时只允许一个运行（Webhook 例外，见 decisions.md ADR-006）。
- **部署约束**：调度器在进程内运行，只能有一个进程开启（`TINSIGHT_SCHEDULER_ENABLED=true`，uvicorn `--workers 1`）。启动时会把所有 `running` 状态的运行标记为中断。如需多副本，其余副本须设置 `TINSIGHT_SCHEDULER_ENABLED=false`。

## 4. 安全

- 管理 API 使用 Bearer 令牌（`TINSIGHT_API_TOKEN`，常量时间比较），未设置令牌时应用拒绝启动。用户/角色/权限表已建好，RBAC 在 Sprint 6 替换 `app/security/auth.py`。
- Telegram Webhook 只接受与 `webhook_secret_env` 指向的环境变量一致的 `X-Telegram-Bot-Api-Secret-Token`；未配置密钥时一律返回 403。
- 密钥只存在于环境变量中。连接器配置只保存环境变量**名**。Telegram 网络错误信息中不包含 URL（URL 里含 bot token）。
- 采集前置条件：数据源必须 `enabled` 且 `authorization_status ∈ {authorized, not_required}`，否则返回 409。
- 数据最小化：Telegram `allowed_chat_ids` 白名单；可选 `mask_pii`，只对标准化内容脱敏，原始载荷保持不变。
- 上传有大小限制，文件名经过清洗，存储键禁止路径穿越，导入目录限制在 `TINSIGHT_IMPORT_WATCH_ROOT` 内。
- 所有管理操作写入 `audit_logs`，与业务变更在同一事务中提交。

## 5. 可追溯链路

`normalized_documents` → `document_versions`（每个版本对应 `raw_document_id`、`sync_run_id`）→ `raw_documents`（原始载荷、`payload_sha256`、导入文件 `storage_uri`）→ `sync_runs`（触发方式、游标前后、日志）→ `source_registry`。接口：`GET /api/v1/documents/{id}/trace`。

## 6. 尚未实现（接入点）

| 功能 | 计划接入点 |
|---|---|
| OpenSearch 全文检索 | 在 `store_document` 之后加索引步骤；`GET /documents?q=` 改查 OpenSearch。当前是 PostgreSQL ILIKE |
| AI 分析 | 新建 `app/analytics/providers/`（Provider Adapter），结果写入已建好的 `analysis_results` 表 |
| 内容分类 | `content_categories` 表和 `normalized_documents.category_id` 已建好 |
| RBAC / 登录 | 替换 `require_principal`；路由签名不变 |
| Redis | 多副本调度时用于分布式锁 |
