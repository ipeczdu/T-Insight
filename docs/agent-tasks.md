# 多智能体任务分配（agent-tasks.md）

规则见规范第 10 章：每个智能体使用独立分支 `agent<N>/<模块>-<简述>`，提交单元测试，更新接口文档和 changelog，并汇报模块依赖。主智能体负责合并和集成验收。

## 当前状态（v0.1.0）

| Sprint | 内容 | 状态 |
|---|---|---|
| 1 基础工程 | 目录、Compose、PostgreSQL、MinIO、FastAPI、Vue 3、Alembic | ✅ |
| 2 数据源管理 | Source Registry、连接器配置、API、前端页面 | ✅ |
| 3 数据接入 | Telegram Webhook/Polling、JSON Importer、REST、Mock、统一 Schema | ✅ |
| 4 自动同步 | APScheduler、增量游标、去重、失败恢复、任务监控 | ✅ |
| 5 数据分析 | 分类、OpenSearch、AI 摘要、统计、人工审核 | 🟡 统计与人工审核已完成 |
| 6 安全与部署 | RBAC、审计、备份、数据保留、部署文档 | 🟡 审计日志、Compose 部署已完成 |

## 待领取任务

| ID | 负责 | 任务 | 依赖 | 验收 |
|---|---|---|---|---|
| T5-1 | Agent 2 | OpenSearch 索引服务：入库后写索引，`GET /documents?q=` 改为全文检索（中文分词 ik/smartcn），失败时回退 ILIKE | ADR-008 | 集成测试覆盖索引、检索、重建索引 |
| T5-2 | Agent 5 | AI Provider Adapter 接口 + 一个实现，写入 `analysis_results`（provider/model/prompt_version/confidence） | T5-4 | 可通过配置切换 provider；结果与审核状态分离 |
| T5-3 | Agent 5 | 文本分类与摘要任务，按 `processing_status` 驱动（pending→processing→completed/failed） | T5-2 | 失败可重试；分析结果可追溯到原始材料 |
| T5-4 | Agent 1 | AI 结果 API 契约与前端展示方案 | — | 更新 api-contract.yaml |
| T5-5 | Agent 4 | 文档详情页展示 AI 结果和人工结论对比 | T5-3 | |
| T6-1 | Agent 2 | 用户登录（密码哈希 argon2）+ JWT + RBAC，替换 `require_principal`；原始载荷访问需单独权限（ADR-009） | — | 权限测试 |
| T6-2 | Agent 6 | 权限测试、端到端测试（Playwright）、真实 PostgreSQL 并发测试（两个 worker 同时运行同一任务） | T6-1 | CI 通过 |
| T6-3 | Agent 2 | 数据保留策略（按来源配置保留期，定期清理 + 审计） | T6-1 | |
| T6-4 | Agent 6 | 备份脚本：pg_dump + MinIO mirror 到 `backups/`，以及恢复演练文档 | — | |
| T6-5 | Agent 1 | CI（GitHub Actions：ruff、pytest + postgres service、前端 build） | — | PR 自动检查 |
| T3-x | Agent 3 | Telegram 附件下载（getFile → MinIO attachments，写 evidence_relations） | — | 文件 SHA-256 校验 |

## 模块依赖
- 连接器只依赖 `app/connectors/base.py`、`app/schemas/`、`app/ingestion/governance.py`。
- 管道依赖连接器注册表、模型和存储服务。
- 前端只依赖 `docs/api-contract.yaml` 中定义的接口。
