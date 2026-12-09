# 开发日志

按 [`task-backlog.md`](task-backlog.md) 的任务顺序记录。每个任务独立分支/提交、独立验证。

## T01 接入服务端认证与角色授权（2026-12-09）

- **状态**：完成
- **目标**：移除客户端自带身份，所有接口使用服务端可信 JWT；管理接口仅管理员可访问。
- **改动摘要**：
  - 新增 `api/auth.py`：JWT 签发/校验、`DEMO_USERS` 演示用户、管理员依赖。
  - 新增 `api/routers/auth.py`：`POST /auth/login`。
  - `ChatRequest` 移除 `role` / `allowed_prefixes`；所有聊天与反馈接口改用 `Depends(get_authenticated_user)`。
  - `api/routers/admin.py` 全部端点增加 `require_admin` 依赖。
  - 测试台与管理看板增加登录入口，前端改为发送 `Authorization: Bearer <token>`，不再发送 `X-User-Id`。
  - `Settings` 增加 JWT 配置；`.env.example` / `.env` 增加演示用户与密钥。
  - `pyproject.toml` 增加 `PyJWT>=2.8`。
- **验收结果**：
  - 伪造 `X-User-Id` 不影响身份（测试通过）。
  - 普通用户访问 `/metrics`、`/admin/stats`、`/admin/semantic/rebuild` 返回 403。
  - 无凭证访问 `/chat` 返回 401；登录与 token 往返测试通过。
- **验证命令**：`python -m pytest -q` → `39 passed`
- **注意**：`JWT_SECRET` 当前为开发默认值，生产部署前必须替换为强随机密钥；`DEMO_USERS` 仅用于本地演示。

## T02 加固 NL2SQL 权限与只读边界（2026-12-09）

- **状态**：完成
- **目标**：让 `flexible_query` 遵循与工具一致的权限模型，并用 SQL 解析器加固只读边界。
- **改动摘要**：
  - `services/sql_generator.py` 改用 `sqlglot` 解析 SQL，拒绝多语句、写操作节点、`SELECT ... INTO` 与危险函数。
  - 新增加服务端权限过滤 `apply_permission_filter()`：普通用户按 `allowed_prefixes` 注入 `name LIKE '前缀%'`，无前缀用户注入 `1 = 0`。
  - 强制校验 SQL 包含 `start_time` / `end_time` 与 `NOW()` 有效期条件。
  - `flexible_query` 工具与 `decompose_node` 均传入当前用户上下文。
  - `sql/schema.sql` 增加只读数据库账号的最小授权示例注释。
  - `pyproject.toml` 增加 `sqlglot>=25.0`。
- **验收结果**：
  - 受限用户的 NL2SQL 无法查询授权前缀之外的产品。
  - 危险 SQL、多语句、`INTO OUTFILE`、缺少有效期条件的 SQL 均被拒绝。
- **验证命令**：`python -m pytest -q` → `47 passed`

## T03 会话状态迁移到共享 Checkpointer（2026-12-09）

- **状态**：完成
- **目标**：多实例部署时同一 `thread_id` 可延续多轮对话。
- **改动摘要**：
  - 新增 `infra/checkpointer.py`：`build_checkpointer()` / `setup_checkpointer()` / `close_checkpointer()`。
  - 默认 `memory` 后端；`CHECKPOINTER_BACKEND=redis` 时使用 `AsyncRedisSaver(redis_url=REDIS_URL)`。
  - `services/agent_graph.py` 改用工厂创建 Checkpointer；`api/app.py` 在 lifespan 中初始化与释放。
  - `pyproject.toml` 增加 `langgraph-checkpoint-redis>=0.6`；`.env.example` / `.env` 增加 `CHECKPOINTER_BACKEND`。
- **验收结果**：内存后端保持原有行为；Redis 后端的 setup/close 生命周期被测试覆盖；依赖缺失或未知后端回退内存并告警。
- **验证命令**：`python -m pytest -q` → `50 passed`
- **注意**：真正的跨实例会话延续需在有 Redis 的环境将 `CHECKPOINTER_BACKEND` 设为 `redis` 后手工验证。

## T04 限流桶迁移到 Redis（2026-12-09）

- **状态**：完成
- **目标**：多实例部署时按用户共享限流计数。
- **改动摘要**：
  - `infra/ratelimit.py` 增加 `RedisTokenBucket` 与 `RedisRateLimiter`，用 Lua 脚本原子更新令牌。
  - 保留 `get_bucket()` 接口；`RATELIMIT_BACKEND=redis` 时走 Redis，异常回退内存并只告警一次。
  - `api/app.py` 关闭阶段调用 `close_ratelimit()`；`.env.example` / `.env` 增加 `RATELIMIT_BACKEND`。
- **验收结果**：内存后端行为不变；Redis 后端返回共享桶；Redis 失败回退内存；关闭时释放客户端。
- **验证命令**：`python -m pytest -q` → `53 passed`

## T05 Prompt 缓存失效与缓存一致性（2026-12-09）

- **状态**：完成
- **目标**：Prompt 版本更新后可在 TTL 内生效，并补齐缓存关闭覆盖。
- **改动摘要**：
  - `repositories/prompt.py` 的 `_prompt_cache` 改为 `(content, expires_at)`，TTL 由 `PROMPT_CACHE_TTL` 控制（默认 300 秒）。
  - 新增 `clear_prompt_cache()` 供测试/运维主动失效。
  - `.env.example` / `.env` 增加 `PROMPT_CACHE_TTL`。
- **验收结果**：缓存命中、TTL 过期重读、缺失兜底、主动清空均被测试覆盖；`close_cache()` 关闭路径也被覆盖。
- **验证命令**：`python -m pytest -q` → `58 passed`

## T06 静态检查清零与 pre-commit（2026-12-09）

- **状态**：完成
- **目标**：Ruff 检查清零并建立提交前门禁。
- **改动摘要**：
  - 自动修复 43 项（类型注解、导入、正则别名、未用导入等）。
  - 16 处有意的宽泛 `except` 添加带说明的 `noqa`；FastAPI `Depends` 的 B008 通过 per-file ignore 豁免。
  - `logger.exception` 冗余异常对象移除；测试中的宽泛 `pytest.raises` 改为 `HTTPException`。
  - 新增 `.pre-commit-config.yaml`，dev 依赖增加 `pre-commit`。
- **验收结果**：`python -m ruff check src tests` → `All checks passed!`；58 个测试全部通过。
- **验证命令**：`python -m ruff check src tests` + `python -m pytest -q`

## T07 测试覆盖率提升至 75%（2026-12-09）

- **状态**：完成
- **目标**：核心链路可回归，覆盖率从 56% 提升至 75% 以上。
- **改动摘要**：
  - 新增 `test_agent.py`、`test_product_tools.py`、`test_repositories.py`、`test_semantic.py`，并扩展 `test_api.py`。
  - 覆盖 Agent 三条入口、5 个工具、数据访问层、语义索引、SSE、导出、认证与管理接口。
  - `pyproject.toml` 增加 `pytest-cov` 与 `addopts`（`--cov-fail-under=75`）。
- **验收结果**：94 个测试通过，总覆盖率 78.67%，Ruff 检查通过。
- **验证命令**：`python -m pytest -q` + `python -m ruff check src tests`

## T08 统一错误响应与接口契约（2026-12-09）

- **状态**：完成
- **目标**：所有 4xx/5xx 使用统一错误体，避免异常文本泄露。
- **改动摘要**：
  - `api/schemas.py` 新增 `ErrorDetail` / `ErrorResponse` / `ChatResponse` / `ProductListResponse`。
  - `api/app.py` 注册 HTTPException、参数校验、未处理异常三类全局处理器。
  - 管理路由改为返回通用错误文案；`/chat`、`/products` 增加响应模型与摘要。
- **验收结果**：97 个测试通过；错误响应统一为 `{"error": {code, message, request_id, details}}`，500 不泄露异常细节。
- **验证命令**：`python -m pytest -q` + `python -m ruff check src tests`

## T09 请求 ID 与结构化日志（2026-12-09）

- **状态**：完成
- **目标**：请求、日志、审计与 SSE 事件可通过同一 ID 关联。
- **改动摘要**：
  - 新增 `api/middleware.py`：生成/透传 `X-Request-Id`，写入响应头并绑定 ContextVar。
  - `core/logging.py` 支持 `LOG_JSON=true` 的 JSON 行日志，所有日志自动带 `request_id`。
  - 错误响应与思考流 `done` / `error` 事件携带 `request_id`。
- **验收结果**：98 个测试通过；请求 ID 透传、错误体关联均被测试覆盖。
- **验证命令**：`python -m pytest -q`

## T10 指标口径统一（2026-12-09）

- **状态**：完成
- **目标**：Prometheus 与内存模式返回同口径快照。
- **改动摘要**：`infra/metrics.py` 的 `snapshot()` 在 Prometheus 模式下直接读取 Counter/Histogram，返回与内存模式相同的字段，并增加 `source` 标识。
- **验收结果**：99 个测试通过；两种模式字段一致，Prometheus 数值按标签聚合。
- **验证命令**：`python -m pytest -q`

## T11 库存告警通知渠道（2026-12-09）

- **状态**：完成
- **目标**：低库存告警可推送到企业微信/钉钉/飞书，且跨实例去重。
- **改动摘要**：
  - 新增 `infra/notifier.py`，按 `ALERT_WEBHOOK_TYPE` 构造消息体；未配置 URL 时只记日志。
  - `services/tasks.py` 使用缓存键 `alert:low_stock:{id}` + TTL 去重，替代原进程内集合。
  - `pyproject.toml` 将 `httpx` 提升为运行时依赖；新增告警相关配置项。
- **验收结果**：102 个测试通过；去重逻辑与三种消息体被覆盖。
- **验证命令**：`python -m pytest -q`

## T12 语义索引持久化与增量更新（2026-12-09）

- **状态**：完成
- **目标**：降低冷启动成本，产品未变化时复用磁盘索引。
- **改动摘要**：
  - `infra/semantic.py` 使用 `SEMANTIC_INDEX_PATH` 保存向量与数据签名。
  - 启动时对比产品签名，一致则直接加载，不一致才重新编码；支持 `rebuild(force=True)`。
  - 缓存损坏/写入失败自动回退全量重建，不影响查询。
- **验收结果**：103 个测试通过；冷启动复用与强制重建路径被覆盖。
- **验证命令**：`python -m pytest -q`

