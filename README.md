# T-Insight 多源信息汇聚与智能研判平台

可插拔数据接入、自动增量同步、统一标准化、全链路溯源和人工审核的数据平台。技术栈：Python 3.12 · FastAPI · SQLAlchemy 2 · PostgreSQL 16 · MinIO · APScheduler · Vue 3 · Element Plus · ECharts。

当前版本 **v0.1.0**，完成规范中 Sprint 1–4 的全部内容，以及 Sprint 5/6 中的统计、人工审核、审计和 Compose 部署。进度和待办见 [docs/agent-tasks.md](docs/agent-tasks.md)。

## 快速开始
```bash
cp .env.example .env          # 修改所有 CHANGE-ME
docker compose up -d --build
open http://localhost:8080    # 使用 TINSIGHT_API_TOKEN 登录
```
不用 Docker 的本地运行方式和 5 分钟体验流程见 [docs/development.md](docs/development.md)。

## 能力一览
| 能力 | 实现 |
|---|---|
| 多源接入 | `telegram_bot`（官方 Bot API）、`telegram_json_import`（Desktop 导出）、`rest_api`、`mock` |
| 实时接入 | Telegram Webhook，校验 secret token，按 update_id 去重 |
| 自动更新 | APScheduler 定时任务，导入目录扫描 |
| 增量与断点续传 | 每个任务维护游标；页数据和游标在同一事务提交 |
| 幂等 | `UNIQUE(source_id, external_id)`，内容变化时生成新版本 |
| 文件完整性 | SHA-256 内容寻址，每日校验，下载时校验 |
| 溯源 | 文档 → 版本 → 原始载荷 → 运行记录 → 数据源 |
| 任务管理 | 运行状态、日志、自动/手动重试、异常运行恢复 |
| 人工审核 | 核验状态机，最终结论必须填写说明，与处理状态分离 |
| 审计 | 所有管理操作写入 `audit_logs` |

## 目录
```
backend/        FastAPI 应用、Alembic 迁移、测试
frontend/       Vue 3 前端
infrastructure/ Dockerfile、nginx、数据库初始化
docs/           架构、数据库、API 契约、连接器契约、决策、任务、变更记录、开发指南
scripts/        测试与 OpenAPI 导出脚本
storage/        本地存储目录（raw/normalized/attachments/exports/quarantine/backups）
```

## 合规说明
只接入有授权的数据源：自有机器人、自有测试群/频道、合法导出文件、具备正式 API 的系统。数据源的 `authorization_status` 不是 `authorized`（或模拟数据的 `not_required`）时，系统拒绝同步。请在数据源的“授权说明”中记录授权依据。
