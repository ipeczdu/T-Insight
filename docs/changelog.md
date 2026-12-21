# 变更记录（changelog.md）

格式参考 Keep a Changelog。每个智能体合并前在 `Unreleased` 下追加条目。

## [Unreleased]

## [0.1.0] - Sprint 1–4 基础交付

### 新增
- 工程骨架：`backend/`（FastAPI + SQLAlchemy 2 async + Alembic）、`frontend/`（Vue 3 + TS + Vite + Element Plus + Pinia + ECharts）、`infrastructure/`、`docs/`、`scripts/`、`storage/`。
- Docker Compose：PostgreSQL 16、MinIO、backend、frontend（nginx）；`full` profile 预留 OpenSearch、Redis。
- 数据库迁移 `0001_initial_schema`：规范 6.1 的全部 15 张核心表，另加 `document_versions`、`analysis_results` 和 RBAC 关联表。
- Connector 框架：`BaseConnector`、插件注册表、配置 JSON Schema。
- 连接器：`telegram_bot`（Webhook + getUpdates）、`telegram_json_import`（上传 + 监视目录）、`rest_api`（cursor/page 分页、字段映射、鉴权）、`mock`（重复/编辑/非法记录/故障注入）。
- 统一管道：校验 → 标准化 → 治理（清洗、UTC 时间、SHA-256、可选脱敏、质量标记）→ 幂等存储与版本 → 审核队列。
- 同步：APScheduler 定时任务、页级游标提交、断点续传、瞬时错误自动重试、手动重试、异常运行恢复、单任务互斥。
- API（25 个路径）：数据源、连接器配置、健康检查、同步任务、运行记录、Telegram Webhook、JSON 导入、文档检索/溯源/审核、材料上传/下载、仪表盘、审计日志、完整性检查。
- 开发用模拟 REST API `/api/v1/mock`（`TINSIGHT_ENABLE_MOCK_API`）。
- 前端页面：登录、运营总览、数据源管理、同步任务、运行监控、数据导入、检索与审核（含溯源）、材料管理、操作审计。
- 测试：53 个单元测试 + 33 个集成测试；OpenAPI 契约同步检查；模型与迁移一致性检查。
