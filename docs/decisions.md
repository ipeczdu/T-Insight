# 技术决策记录（decisions.md）

格式：背景 → 决策 → 影响。新决策追加在末尾，不修改已有条目；推翻旧决策时新写一条并引用旧编号。

## ADR-001 processing_status 不使用 "pending_review"
- 背景：规范 6.2 示例中 `processing_status` 为 `"pending_review"`，但 6.3 列出的处理状态只有 pending/processing/completed/failed，且要求核验和处理是两个独立体系。
- 决策：以 6.3 为准。"待审核"由 `verification_status ∈ {unverified, under_review}` 表达，`processing_status` 只表示自动处理进度。
- 影响：仪表盘的"待审核材料"按 verification_status 统计。

## ADR-002 checkpoint() 在基类中提供默认实现
- 背景：规范 4.1 把 `checkpoint` 定义为抽象方法。
- 决策：基类提供默认实现（提交 fetch 暂存的游标），子类可以覆盖。
- 影响：游标“入库后才前进”的语义由基类统一保证，避免各连接器各自实现出错。

## ADR-003 页级事务
- 决策：每页文档与游标在一个事务中提交。
- 影响：崩溃时最多重做一页，重做部分由唯一约束去重，不会丢数据也不会重复入库。

## ADR-004 数据库驱动使用 psycopg 3
- 背景：需要异步驱动；asyncpg 与部分 PG 兼容层（PgBouncer 事务池、PGlite）存在兼容问题。
- 决策：`postgresql+psycopg://`，并提供 `TINSIGHT_DATABASE_DISABLE_PREPARED_STATEMENTS` 开关。

## ADR-005 管理 API 暂用单一 Bearer 令牌
- 决策：Sprint 1–4 使用 `TINSIGHT_API_TOKEN`，RBAC 在 Sprint 6 实现。所有路由已依赖 `require_principal`，届时只需替换该函数。
- 影响：审计日志中 actor 目前统一为 `admin`。

## ADR-006 Webhook 每条更新一个运行记录，且不受“单任务单运行”限制
- 背景：Telegram 可能并发投递更新。
- 决策：Webhook 运行使用 `exclusive=False`；游标按最大值合并（`_merge_cursor`）。每条更新记录一条 `sync_runs`，便于追溯。建议 `setWebhook max_connections=1`。
- 影响：测试群规模下运行记录数量可接受；高流量场景可改为按时间窗聚合。

## ADR-007 调度器在进程内运行
- 决策：APScheduler 与 API 在同一进程中，单 worker 部署。
- 影响：水平扩展时需要单独的调度进程或 Redis 锁（见 architecture.md 第 6 节）。

## ADR-008 检索暂用 PostgreSQL ILIKE
- 决策：Sprint 5 前 `GET /documents?q=` 使用转义后的 ILIKE。OpenSearch 已在 compose 的 `full` profile 中预留。

## ADR-009 原始载荷不脱敏
- 决策：`mask_pii` 只作用于标准化内容；`raw_documents` 保留原文，作为证据链。
- 影响：原始载荷的访问控制须在 Sprint 6 RBAC 中单独授权。

## ADR-010 开发环境以 PGlite 运行集成测试
- 背景：开发沙箱不能运行 Docker 或原生 PostgreSQL。
- 决策：`scripts/run-backend-tests.sh` 在未设置 `TEST_DATABASE_URL` 时启动 PGlite（WASM 版 PostgreSQL）。CI 和本地开发应优先使用 docker-compose 的 PostgreSQL 16。
- 影响：PGlite 把多个连接串行化到一个后端，因此不能验证真实的并发锁行为。
