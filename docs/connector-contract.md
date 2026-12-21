# Connector 契约（connector-contract.md）

所有数据源都通过继承 `app/connectors/base.py` 中的 `BaseConnector` 接入，输出统一的 `StandardDocument`（`app/schemas/document.py`）。

## 1. 必须实现

| 方法 | 约定 |
|---|---|
| `connect()` | 校验配置/凭据，做准备工作。配置或凭据错误抛 `ConnectorConfigError` / `ConnectorAuthError`（不重试） |
| `fetch() -> FetchResult` | 从**暂存游标**开始返回下一页 `RawRecord`，并更新暂存游标。`has_more` 表示是否还有下一页 |
| `validate(record) -> ValidationResult` | 只做结构校验，返回错误列表，不抛异常 |
| `normalize(record) -> StandardDocument` | 映射为统一 Schema。`document_id`、`ingestion_time`、`content_hash` 由管道填写 |
| `checkpoint() -> dict` | 返回“上一页已入库后可以持久化的游标”。基类默认实现：提交暂存游标 |
| `health_check() -> HealthStatus` | 低开销的连通性/授权探测 |

类属性：`connector_type`（注册名）、`source_type`、`description`、`config_model`（Pydantic 模型，同时生成前端看到的 JSON Schema）、`supports_polling`、`supports_webhook`。用 `@register_connector` 注册，并在 `app/connectors/__init__.py` 中 import。

## 2. 规则

1. **external_id 在来源内唯一且稳定**。同一条记录被编辑后 external_id 不变，管道会生成新版本。
2. **游标只在入库后前进**。管道在页数据提交的同一事务内调用 `checkpoint()`，`fetch()` 不能假设游标已被持久化。
3. **错误分类**：可重试错误抛 `ConnectorError(transient=True)`（网络、5xx、429）；其余错误 `transient=False`。只有可重试错误会触发自动重试。
4. **错误信息不能包含密钥**。不要把 `str(httpx_exc)` 放进错误信息，它带有 URL。
5. 密钥通过 `self.secret(env_name)` 读取，配置里只放环境变量名。
6. 使用 `self.http()` 获取共享的 `httpx.AsyncClient`（测试会注入 MockTransport），不要自己创建客户端。
7. `RawRecord.payload` 存原始数据，会被原样归档到 `raw_documents`。`origin.storage_uri` 可指向源文件。

## 3. 内置连接器

| connector_type | source_type | 游标 | 说明 |
|---|---|---|---|
| `telegram_bot` | `telegram_bot` | `{"last_update_id": n}` | Webhook（生产）或 getUpdates（测试）；external_id=`{chat_id}:{message_id}` |
| `telegram_json_import` | `telegram_export` | `{"processed_files": {sha256: {...}}}` | 上传文件或 watch_dir；按文件 SHA-256 去重 |
| `rest_api` | `rest_api` | `{"cursor": c}` 或 `{"page": n}` | 追平后保留最后一页的游标，下次重读该页并继续 |
| `mock` | `mock` | `{"offset": n}` | 可配置重复、编辑、非法记录、网络/API/鉴权故障 |

### telegram_bot 配置
```json
{
  "bot_token_env": "TELEGRAM_BOT_TOKEN",
  "webhook_secret_env": "TELEGRAM_WEBHOOK_SECRET",
  "allowed_chat_ids": [-1001234567890],
  "allowed_updates": ["message", "edited_message", "channel_post", "edited_channel_post"],
  "mask_pii": false
}
```
注册 Webhook（每个机器人一次）：
```bash
curl -X POST "https://api.telegram.org/bot$TELEGRAM_BOT_TOKEN/setWebhook" \
  -d url="https://<你的域名>/api/v1/webhooks/telegram/<source_id>" \
  -d secret_token="$TELEGRAM_WEBHOOK_SECRET" -d max_connections=1 \
  -d 'allowed_updates=["message","edited_message","channel_post","edited_channel_post"]'
```
设置 Webhook 后 getUpdates 会返回 409，即两种模式不能同时使用。机器人默认开启隐私模式，在群里只能收到命令和回复，要接收全部群消息需在 @BotFather 关闭隐私模式或把机器人设为管理员。频道消息要求机器人是频道管理员。

### rest_api 配置
```json
{
  "base_url": "https://api.example.org",
  "endpoint": "/v1/messages",
  "items_field": "items",
  "auth": {"type": "bearer", "token_env": "EXAMPLE_API_TOKEN"},
  "pagination": {"type": "cursor", "cursor_param": "cursor", "next_cursor_field": "next_cursor", "page_size_param": "limit", "page_size": 100},
  "mapping": {"external_id": "id", "content": "content", "event_time": "created_at", "metadata_fields": ["author"]}
}
```
要求服务端按时间或 ID 升序返回。字段路径支持点号（`data.items`）。

### mock 配置
```json
{"total_messages": 50, "page_size": 20, "seed": 42, "revision": 0, "edit_every": 1,
 "duplicate_every": 0, "invalid_every": 0, "fail_after_pages": null,
 "fail_mode": "network", "fail_on_connect": false}
```

## 4. 新增连接器检查清单

- [ ] 继承 `BaseConnector`，定义 `config_model`，加 `@register_connector`
- [ ] 在 `app/connectors/__init__.py` 中 import
- [ ] 如需新的 `source_type`，在 `app/schemas/enums.py` 中添加，并写 Alembic 迁移（CHECK 约束会变）
- [ ] 单元测试：分页、游标、validate 错误、normalize 映射、错误分类、密钥不泄漏
- [ ] 集成测试：通过 API 跑一次完整同步，重复运行保持幂等
- [ ] 更新本文档第 3 节和 `docs/changelog.md`
