# 数据库设计（database.md）

PostgreSQL 16+。所有变更通过 Alembic（`backend/migrations/`）进行。当前版本：`0001_initial_schema`。

状态类字段使用 `VARCHAR(32) + CHECK` 约束保存（SQLAlchemy `Enum(native_enum=False)`），新增枚举值需要写迁移来更新 CHECK 约束。测试 `test_models_match_migrations` 保证模型与迁移一致。

## 表

| 表 | 说明 | 关键约束 |
|---|---|---|
| `users` / `roles` / `permissions` / `user_roles` / `role_permissions` | RBAC（Sprint 6 启用） | username、role name、permission code 唯一 |
| `source_registry` | 数据源 | `name` 唯一；`authorization_status` 控制能否采集 |
| `connector_configs` | 连接器配置（不含密钥），带 `version` | `source_id` 唯一 |
| `sync_tasks` | 同步任务及增量状态：`last_success_time`、`last_external_id`、`last_checkpoint`、`last_sync_status` | |
| `sync_runs` | 运行记录：状态、触发方式、尝试次数、`retry_of`、计数、游标前后、日志（JSONB，最多 200 条）、`params` | 索引 `(task_id, started_at)`、`status` |
| `raw_documents` | 原始载荷归档 | **UNIQUE(source_id, external_id, payload_sha256)** |
| `normalized_documents` | 标准化文档（规范 6.2） | **UNIQUE(source_id, external_id)**；索引 event_time、ingestion_time、content_hash、verification_status |
| `document_versions` | 内容历史 | UNIQUE(document_id, version) |
| `content_categories` | 分类（层级） | `code` 唯一 |
| `claims_registry` | 待核实陈述 | |
| `evidence_files` | 材料文件（内容寻址） | `sha256` 唯一 |
| `evidence_relations` | 材料与文档/陈述的关联 | CHECK(document_id 或 claim_id 非空) |
| `review_records` | 人工审核记录 | |
| `analysis_results` | AI 分析结果（规范第 7 章字段），与审核分开存放 | |
| `audit_logs` | 操作审计 | 索引 actor、action、created_at |

## 幂等与版本

- 同一来源的同一记录（`source_id, external_id`）只有一条 `normalized_documents`。
- `content_hash` = SHA-256(content_type, content, 附件标识)。只改元数据不产生新版本。
- 哈希相同 → `duplicate`，不写入。哈希不同 → `version+1`，并新增一行 `document_versions`。
- 若文档已被审核为 `corroborated` / `disputed`，内容变化时自动回到 `under_review`，并由 `system` 写一条审核记录。

## 两套独立状态

- `verification_status`（人工核验）：`unverified → under_review → corroborated | disputed | excluded`，具体转换规则见 `app/services/review.py`。`corroborated`、`disputed`、`excluded` 必须填写说明。
- `processing_status`（自动处理）：`pending | processing | completed | failed`。入库时为 `pending`，等待 Sprint 5 的分析/索引步骤。

## 迁移命令

```bash
cd backend
alembic upgrade head                           # 升级
alembic revision --autogenerate -m "说明"      # 修改模型后生成迁移，提交前人工检查
alembic downgrade -1                           # 回退一步
```
