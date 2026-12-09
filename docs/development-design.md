# Product Query Agent 开发设计文档

## 1. 开发环境

| 项目     | 要求                              |
|--------|---------------------------------|
| Python | `>=3.10`                        |
| 数据库    | MySQL 8.0+（执行 `sql/schema.sql`） |
| LLM    | 本地 Ollama，默认模型 `llama3.1:8b`    |
| 缓存     | Redis 可选；不可用时自动回退内存             |
| 包管理    | `pyproject.toml` + setuptools   |

初始化：

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
python -m pip install -e ".[dev]"
copy .env.example .env      # 按需修改 DB_URL / OLLAMA_* 等
mysql -h localhost -u root -p < sql/schema.sql
ollama pull llama3.1:8b
```

常用命令：

```bash
python main.py serve --port 8000     # 启动 HTTP 服务
python main.py demo                  # 本地 Agent 演示
python -m pytest -q                  # 运行测试
python -m ruff check src tests       # 静态检查
pre-commit install                   # 安装提交前钩子（可选）
```

## 2. 代码规范与分层约束

1. **依赖方向**：`api → services → repositories → infra → core`。禁止反向导入；`core` 不导入任何业务模块。
2. **配置**：业务代码不得直接调用 `os.getenv`，统一使用 `from product_query_agent.core.config import settings`。
3. **SQL**：业务代码不得直接编写 SQL；产品、日志、反馈、Prompt、统计的 SQL 分别放在 `repositories/` 对应模块。
4. **用户上下文**：工具函数通过 `core.security.get_current_user()` 获取当前用户，不新增 `user` 参数（会污染 LLM 工具 schema）。
5. **外部资源**：数据库引擎通过 `infra.database.get_engine()` 获取；缓存通过 `infra.cache.get_cache()` 获取；禁止在模块顶层创建连接。
6. **类型注解**：对外函数必须带类型注解；异步函数使用 `async def`；返回 JSON 的工具统一返回字符串。
7. **日志**：使用 `core.logging` 中的三个 logger；禁止 `print`（`demo.py` 与 `verbose` 调试除外）。
8. **响应模型**：请求体使用 Pydantic 模型；返回联合类型时显式设置 `response_model=None`，避免 FastAPI 生成无效响应字段。

## 3. 配置管理

### 3.1 加载机制

`core/config.py` 定义 `Settings(BaseSettings)`：

- 默认 env 文件为项目根目录 `.env`，通过 `Path(__file__).resolve().parents[3]` 定位，与启动目录无关。
- 可用环境变量 `ENV_FILE=/path/to/.env` 或 `Settings(_env_file=...)` 覆盖。
- 字段名大小写不敏感，对应同名环境变量，如 `db_url` ↔ `DB_URL`。
- 优先级：**构造参数 > 环境变量 > `.env` 文件 > 默认值**。
- `get_settings()` 使用 `lru_cache(maxsize=1)`；模块导入时创建全局 `settings`。
- `DB_URL` 为必填项，代码中不保留默认数据库地址与凭据。

### 3.2 配置项分组

| 分组          | 字段                                                                         |
|-------------|----------------------------------------------------------------------------|
| 数据库         | `db_url`、`db_pool_size`、`db_max_overflow`                                  |
| 缓存 / 会话   | `redis_url`、`cache_ttl`、`checkpointer_backend`                            |
| 限流          | `rate_limit_rps`、`rate_limit_burst`、`ratelimit_backend`                   |
| 后台任务        | `low_stock_threshold`、`stock_monitor_interval`、`semantic_rebuild_interval` |
| LLM         | `ollama_host`、`ollama_port`、`ollama_model`                                 |
| 指标          | `enable_prometheus`、`prometheus_port`                                      |
| 语义搜索        | `semantic_model`、`semantic_min_score`                                      |
| Prompt / 会话 | `default_prompt_version`、`prompt_cache_ttl`、`summarize_threshold`、`keep_recent` |
| 认证 | `jwt_secret`、`jwt_algorithm`、`access_token_ttl_minutes`、`demo_users` |
| 日志 / 模型下载   | `log_level`、`log_json`、`hf_endpoint`、`hf_offline`                         |

### 3.3 新增配置项步骤

1. 在 `Settings` 中添加字段、类型与默认值（敏感项不设默认值）。
2. 在 `.env.example` 添加同名示例。
3. 在业务代码中通过 `settings.<field>` 使用。
4. 如语义发生变化，更新 `docs/architecture.md` 与本文件。

## 4. 关键设计决策

| 决策                              | 原因                                                  |
|---------------------------------|-----------------------------------------------------|
| `src/` 布局 + 根目录 `main.py` 启动脚本  | 符合标准打包习惯；未安装包时也能直接运行                                | 
| `Settings` 集中配置 + 绝对 `.env` 路径  | 避免散落的 `os.getenv`，并保证任意启动目录都能读到配置                   |
| `ContextVar` 传递用户               | LangChain `@tool` 会固定函数签名，显式加 `user` 参数会污染工具 schema |
| `raw_llm` 与 `bind_tools` 分离     | `tools` 需要裸模型做 NL2SQL，图层负责绑定工具，避免循环导入               |
| `repositories` 集中 SQL           | 审计、复用与测试替换更容易；服务层只编排业务                              |
| `Metrics.setup()` 在 lifespan 调用 | 避免模块导入时启动 HTTP 服务产生副作用                              |
| `create_app()` 工厂 + 模块级 `app`   | 测试可创建独立实例；uvicorn 仍可用 `module:app` 加载               |
| Jinja2 模板与静态资源外置                | 去除 26KB 内联 HTML，前后端可独立维护                            |
| 写意图正则前置拦截                       | 在 LLM 调用前阻断写请求，节省调用并避免“已改好”幻觉                       |
| SQL 正则白名单                       | 作为防御性边界；生产仍依赖只读数据库账号                                |

## 5. 模块设计

### 5.1 core

- `config.py`：`Settings`、`get_settings()`、`settings`，以及旧常量别名（向后兼容）。
- `constants.py`：系统 Prompt、兜底 Prompt、类别词映射 `CATEGORY_MAP`、写意图正则、节点中文标签 `NODE_LABELS`。
- `logging.py`：`logger`、`audit_logger`、`sql_logger`、`request_id_var`；`LOG_JSON=true` 时输出 JSON 行。
- `api/middleware.py`：`RequestIdMiddleware` 生成/透传 `X-Request-Id`。
- `security.py`：`UserContext.can_access()`、`current_user: ContextVar`、`get_current_user()`。

### 5.2 infra

- `database.py`：`get_engine()` 懒加载 `AsyncEngine`，注册 `before_cursor_execute` / `after_cursor_execute` 钩子记录耗时与用户；`dispose_engine()` 释放连接池。
- `cache.py`：`CacheBackend` 抽象、`RedisCache`、`MemoryCache`、`get_cache()`（懒加载 + 双重检查 + Redis 健康检查）、`close_cache()`、`make_cache_key()`。
- `checkpointer.py`：`build_checkpointer()` / `setup_checkpointer()` / `close_checkpointer()`，按 `checkpointer_backend` 选择内存或 Redis 会话存储。
- `ratelimit.py`：`TokenBucket`（内存）/`RedisTokenBucket`（Lua 原子）/`get_bucket()` 统一入口；Redis 失败回退内存，`close_ratelimit()` 释放客户端。
- `metrics.py`：`MemoryMetrics`、`Metrics` 门面、`metrics` 单例；提供 `record_query/record_cache/record_rate_limited/record_permission_denied/change_active_requests/snapshot`。
- `llm.py`：`raw_llm = ChatOllama(model=..., base_url=..., temperature=0)`。
- `semantic.py`：`ProductSemanticIndex`（惰性模型加载、文本构造、重建、向量检索）、`semantic_index`、`semantic_rebuild_task()`。

### 5.3 repositories

- `product.py`：`fetch_active_products()`、`execute_readonly_sql()`、`fetch_low_stock_products()`、`safe_fetch_active_products()`。
- `prompt.py`：`get_prompt()`（内存 TTL → `prompt_version` 表 → 兜底）、`clear_prompt_cache()`、`list_prompts()`。
- `query_log.py`：`log_query()`、`record_feedback()`；失败只记录告警，不影响主流程。
- `stats.py`：`get_admin_stats()`，聚合查询趋势、热门问题、工具使用、反馈与差评。

### 5.4 services

- `sql_generator.py`
  - `build_name_filter(question)`：把“手机/电脑”等类别词转成 `name LIKE` 条件。
  - `generate_sql(question, user)`：调用 LLM 生成 SQL，清理围栏，强制类别过滤并注入服务端权限条件。
  - `apply_permission_filter(sql, user)`：按 `allowed_prefixes` 注入 `name LIKE '前缀%'`；无前缀用户注入 `1 = 0`。
  - `validate_readonly_sql(sql)`：用 `sqlglot` AST 校验单条 `SELECT`，拒绝写操作节点、`INTO`、危险函数与缺少有效期条件的 SQL。
  - `run_flexible_query(question, user)`：生成 → 校验 → 执行 → JSON 结果。
- `product_tools.py`
  - `query_active_product`：缓存 → 数据库 → 权限过滤 → 回写缓存 → 指标/审计。
  - `query_products_batch` / `compare_products`：复用单产品查询。
  - `flexible_query`：委托 `run_flexible_query`。
  - `semantic_search_products`：向量检索 → 权限过滤 → 查询日志。
- `agent_graph.py`
  - 图：`START → summarize → agent ⇄ tools → END`。
  - `summarize_node` 在消息数超过 `summarize_threshold` 时压缩历史。
  - `decompose_node` 已实现但默认未注册到图中，可在 `build_graph()` 中启用。
- `agent.py`：`ask_async()` 负责普通查询的完整生命周期；`ask_stream()` 与 `ask_stream_with_thinking()` 负责 SSE 事件。
- `tasks.py`：低库存监控；语义重建任务由 `infra.semantic` 转出供应用统一导入。

### 5.5 api

- `app.py`：应用工厂、静态挂载 `/static`、注册 5 个路由模块、`lifespan`。
- `auth.py`：JWT 签发/校验、`DEMO_USERS` 解析、`get_authenticated_user()` 与 `require_admin()`。
- `deps.py`：统一暴露认证依赖；不再从请求头/请求体读取身份。
- `schemas.py`：`ChatRequest`、`FeedbackRequest`、`FeedbackResponse`、`RebuildResponse`。
- `routers/`：按业务域拆分的 APIRouter。
- `templating.py`：`Jinja2Templates` 指向包内 `templates/`。

## 6. 接口契约

| 方法   | 路径                        | 请求                              | 成功响应                                            |
|------|---------------------------|---------------------------------|-------------------------------------------------|
| GET  | `/`, `/test`              | 无                               | `test.html`                                     |
| GET  | `/admin`                  | 无                               | `admin.html`                                    |
| POST | `/auth/login`             | `LoginRequest`                  | `{"access_token", "token_type"}`                |
| POST | `/chat`                   | `ChatRequest` + Bearer 凭证     | `{"answer", "user_id", "thread_id"}`            |
| POST | `/chat/stream`            | `ChatRequest`                   | `text/event-stream`，`data: <token>`，结束 `[DONE]` |
| POST | `/chat/stream_thinking`   | `ChatRequest`                   | `text/event-stream`，逐行 `data: {"type": ...}`    |
| POST | `/chat/export`            | `ChatRequest`（`question` 作为产品名） | `text/csv` 或 `{"error": ...}`                   |
| GET  | `/products`               | 无                               | `{"found", "products"}`                         |
| POST | `/feedback`               | `FeedbackRequest`               | `{"success", "message"}`                        |
| GET  | `/metrics`                | 无                               | 指标快照字典                                          |
| GET  | `/admin/stats?days=7`     | 查询参数 `days`                     | 看板统计字典                                          |
| GET  | `/prompts`                | 无                               | `{"prompts": [...]}`                            |
| POST | `/admin/semantic/rebuild` | 无                               | `{"success", "count"}`                          |

除页面与 `/auth/login` 外，所有接口均需在 `Authorization` 头携带 `Bearer <token>`；管理路由额外要求 `role=admin`。

SSE 公共响应头：`Cache-Control: no-cache`、`Connection: keep-alive`、`X-Accel-Buffering: no`。

## 7. 数据库设计

| 表                | 关键字段                                                                                                            | 说明                                              |
|------------------|-----------------------------------------------------------------------------------------------------------------|-------------------------------------------------|
| `product`        | `id`、`name`、`stock`、`price`、`start_time`、`end_time`、`version`                                                   | 有效期由 `NOW() BETWEEN start_time AND end_time` 判定 |
| `query_log`      | `thread_id`、`user_id`、`question`、`tools_used`、`duration_ms`、`status`、`from_cache`、`prompt_version`、`created_at` | 审计与看板数据源                                        |
| `feedback`       | `thread_id`、`user_id`、`question`、`answer`、`rating`、`comment`、`tool_calls`、`prompt_version`、`created_at`         | `rating` 取 `1` 或 `-1`                           |
| `prompt_version` | `version`（唯一）、`description`、`content`、`is_active`、`created_at`                                                  | 仅读取 `is_active = 1` 的版本                         |

## 8. 错误处理约定

| 场景             | 处理方式                                               |
|----------------|----------------------------------------------------|
| 请求参数非法         | Pydantic 返回 422                                    |
| 写意图命中          | 直接返回只读提示，写 `query_log(status=write_rejected)`      |
| 限流拒绝           | 返回/流中提示“请求过于频繁”，写 `query_log(status=rate_limited)` |
| Agent 执行异常     | 记录 `status=error`，普通接口返回友好文案；SSE 发 `error` 事件      |
| 数据库查询失败        | 工具返回 `found=false` 及安全提示，避免堆栈泄露                    |
| 审计写入失败         | 只记 warning，不影响主流程                                  |
| 看板/Prompt 查询失败 | 路由转通用 `HTTPException(500)`，由全局处理器统一封装      |

## 9. 测试策略

现有测试覆盖：

| 文件                      | 覆盖点                          |
|-------------------------|------------------------------|
| `test_config.py`        | `.env` 加载、`DB_URL` 必填、环境变量覆盖 |
| `test_checkpointer.py`  | 内存/Redis 后端切换与生命周期            |
| `test_prompt.py`        | Prompt TTL 缓存、过期重读与兜底          |
| `test_security.py`      | 角色与前缀权限、匿名上下文                |
| `test_sql_generator.py` | 类别过滤、合法/危险 SQL 校验            |
| `test_cache.py`         | 内存缓存读写、过期、缓存键                |
| `test_ratelimit.py`     | 令牌消耗、补充、按用户隔离、Redis 后端与回退 |
| `test_metrics.py`       | 内存指标计数与平均值                   |
| `test_api.py`           | 页面、静态资源、API、参数校验（mock 外部依赖）  |
| `test_agent.py`         | 写意图拦截、限流、普通流与思考流                 |
| `test_product_tools.py` | 缓存、权限过滤、批量/对比/语义搜索工具          |
| `test_repositories.py`  | 产品查询、审计写入、看板统计聚合                 |
| `test_semantic.py`      | 索引重建、向量检索与后台任务                     |

测试约定：

- `pytest` 配置位于 `pyproject.toml`：`pythonpath = ["src"]`、`asyncio_mode = "auto"`，并通过 `addopts` 强制 `--cov-fail-under=75`。
- 禁止测试连接真实 MySQL / Ollama / Redis；使用 `unittest.mock.AsyncMock` 替换。
- API 测试通过 `create_app()` 与 `TestClient`，并 mock `semantic_index.rebuild()` 与后台任务。
- 新增工具时，至少测试纯函数部分（过滤条件、SQL 校验、结果序列化）。

## 10. 扩展指南

### 10.1 新增 Agent 工具

1. 在 `repositories/` 添加数据访问函数（如需 SQL）。
2. 在 `services/product_tools.py` 用 `@tool` 定义函数，写明 `Args` / `Returns` 文档字符串。
3. 在 `tools` 列表注册；图层会自动 `bind_tools`。
4. 在 `core/constants.py` 的 System Prompt 中说明何时使用该工具。
5. 补充单元测试。

### 10.2 新增 HTTP 接口

1. 在 `api/schemas.py` 定义请求/响应模型。
2. 在 `api/routers/` 对应模块添加路由，路由层只做协议适配，不写业务逻辑。
3. 在 `api/app.py` 的注册列表中确认模块已包含（若新建模块）。
4. 在 `tests/test_api.py` 添加 mock 测试。

### 10.3 切换共享会话/限流

- 会话：设置 `CHECKPOINTER_BACKEND=redis`，由 `infra.checkpointer` 工厂注入 `AsyncRedisSaver`。
- 限流：设置 `RATELIMIT_BACKEND=redis`，`get_bucket()` 返回 Redis 原子令牌桶。
- 缓存：确保 `REDIS_URL` 可用；否则会静默回退内存，多实例行为不一致。

### 10.4 接入真实认证

1. 在 `api/deps.py` 从 JWT / Session 解析 `user_id`、`role`、`allowed_prefixes`。
2. 从 `ChatRequest` 移除客户端自带的 `role` / `allowed_prefixes`。
3. 为 `api/routers/admin.py` 的路由增加管理员依赖。
4. 为 `flexible_query` 增加基于服务端身份的前缀过滤。

## 11. 已知问题与技术债

| 问题                                        | 位置                                                           | 建议                         |
|-------------------------------------------|--------------------------------------------------------------|----------------------------|
| 开发用 JWT 密钥与演示用户需替换                        | `core/config.py`、`api/auth.py`                               | 接入企业身份系统与强随机密钥      |
| 生产环境尚未配置只读数据库账号 | `sql/schema.sql`、`DB_URL`                                   | 使用最小权限账号，密码从密钥管理注入      |
| 指标、Prompt 缓存、向量索引仍为进程内状态；会话/限流默认内存     | `infra/*`、`repositories/prompt.py`                            | 多实例部署前配置 `CHECKPOINTER_BACKEND` / `RATELIMIT_BACKEND` |
| 语义索引冷启动需加载模型并查全表                          | `infra/semantic.py`                                          | 预构建向量、异步预热或独立服务            |
| `decompose_node` 已实现但未注册                  | `services/agent_graph.py`                                    | 评估收益后在 `build_graph()` 中启用 |
| 缓存关闭早期遗漏                                  | 已在 `api/app.py` lifespan 中补充 `close_cache()`                 | 保持资源回收逻辑随生命周期测试覆盖          |
