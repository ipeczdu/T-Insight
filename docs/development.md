# 开发指南（development.md）

## 环境要求
Python 3.12+、Node.js 20+（推荐 22）、Docker（可选，用于 PostgreSQL/MinIO）。

## 方式一：Docker Compose（推荐）
```bash
cp .env.example .env              # 修改所有 CHANGE-ME
docker compose up -d --build
# 前端  http://localhost:8080   （使用 .env 中的 TINSIGHT_API_TOKEN 登录）
# API   http://localhost:8000/api/v1/docs
# MinIO http://localhost:9001
```
后端容器启动时会自动执行 `alembic upgrade head`。

## 方式二：本地运行
```bash
docker compose up -d postgres minio      # 或使用已有的 PostgreSQL 16

cd backend
python3.12 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
cp ../.env.example .env                  # 把 TINSIGHT_DATABASE_URL 改为本地地址
alembic upgrade head
uvicorn app.main:get_app --factory --reload --port 8000

cd ../frontend
npm install
npm run dev                               # http://localhost:5173，/api 代理到 :8000
```

## 5 分钟体验（无需 Telegram）
1. 设置 `TINSIGHT_ENABLE_MOCK_API=true`，然后登录前端。
2. 数据源管理 → 新增：连接器选 `mock`，授权状态选“无需授权”，配置填 `{"total_messages": 60, "duplicate_every": 10, "invalid_every": 25}`。
3. 再新增一个 `rest_api` 数据源，配置填 `{"base_url": "http://localhost:8000/api/v1/mock", "endpoint": "/messages"}`。
4. 同步任务 → 为两个数据源各建一个定时任务（例如 60 秒）→ 点击“立即运行”。
5. 数据导入 → 新增 `telegram_json_import` 数据源，上传 `backend/tests/fixtures/telegram_export_chat.json`。
6. 在运行监控、检索与审核、运营总览中查看结果。可以用 mock 配置 `fail_after_pages: 2` 观察中断后的断点续传。

## 接入自有 Telegram 机器人
1. 用 @BotFather 创建机器人，把 token 写入 `.env` 的 `TELEGRAM_BOT_TOKEN`，生成 `TELEGRAM_WEBHOOK_SECRET`。
2. 把机器人拉进**自己的**测试群/频道（频道需设为管理员），按需关闭隐私模式。
3. 新增 `telegram_bot` 数据源，`allowed_chat_ids` 填测试群 ID，授权状态设为 `authorized`，并在授权说明中写明依据。
4. 本地测试：建一个手动任务，点击“立即运行”（getUpdates 拉取）。
5. 生产：服务部署在 HTTPS 域名后，按 `docs/connector-contract.md` 调用 `setWebhook`。

## 测试
```bash
# 单元 + 集成（自动启动一次性数据库：未设置 TEST_DATABASE_URL 时用 PGlite，需要 npx）
./scripts/run-backend-tests.sh -q

# 使用 docker-compose 中的 PostgreSQL（postgres-init.sql 已创建 tinsight_test 库）
TEST_DATABASE_URL=postgresql+psycopg://tinsight:<密码>@localhost:5432/tinsight_test \
  ./scripts/run-backend-tests.sh -q

# 仅单元测试（无需数据库）
cd backend && pytest tests/unit -q

# 代码检查 / 前端类型检查与构建
cd backend && ruff check app tests && ruff format --check app
cd frontend && npm run build
```
集成测试会清空测试库 `public` schema，**不要指向业务数据库**。

## 修改 API / 数据库时
- API：修改后运行 `cd backend && python ../scripts/export_openapi.py`。测试 `test_openapi_contract_is_up_to_date` 会检查契约文件是否同步。
- 数据库：修改模型 → `alembic revision --autogenerate -m "..."` → 人工检查 → `pytest`（`test_models_match_migrations` 会检查一致性）。
- 在 `docs/changelog.md` 中记录变更。

## 代码约定
- 后端：ruff（line-length 100），async SQLAlchemy 2.x，所有 API 入参/出参使用 Pydantic Schema。
- 路由在调用 `SyncManager` 之前必须结束自身的数据库事务（`await session.commit()`），避免长时间持有空闲事务。
- 前端：Vue 3 `<script setup lang="ts">`，Element Plus，API 调用统一写在 `src/api/index.ts`，类型写在 `src/api/types.ts`。
