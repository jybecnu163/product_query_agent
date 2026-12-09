# Product Query Agent 项目架构文档

## 1. 文档目的与范围

本文描述系统的**静态结构、运行时视图、数据/状态分布、安全边界与部署约束**，面向需要理解、部署或改造系统的开发者与运维人员。

系统定位：基于 **FastAPI + LangGraph** 的产品数据库**只读**查询助手。用户以自然语言提问，Agent 选择工具查询 MySQL，最终返回结构化答案；同时提供 SSE 流式输出、思考过程展示、权限过滤、缓存、限流、语义搜索与审计看板。

## 2. 总体架构

系统采用严格的分层架构，依赖方向单向向下：

```mermaid
graph TD
    A[api 路由层] --> B[services 业务服务层]
    B --> C[repositories 数据访问层]
    B --> D[infra 基础设施层]
    C --> D
    D --> E[core 核心层]
    A --> E
```

| 层 | 目录 | 职责 | 允许依赖 |
| --- | --- | --- | --- |
| 路由层 | `src/product_query_agent/api/` | HTTP 协议适配、参数校验、SSE 封装、页面渲染 | `services`、`core`、`repositories`（少量只读查询） |
| 服务层 | `src/product_query_agent/services/` | Agent 编排、工具实现、NL2SQL、后台任务 | `repositories`、`infra`、`core` |
| 数据访问层 | `src/product_query_agent/repositories/` | 所有 SQL 与外部存储读写 | `infra`、`core` |
| 基础设施层 | `src/product_query_agent/infra/` | 数据库引擎、缓存、限流、指标、LLM、语义索引 | `core` |
| 核心层 | `src/product_query_agent/core/` | 配置、日志、权限上下文、领域常量 | 无（最底层） |

**架构约束**：禁止反向依赖（如下层不得导入上层）；业务代码不得直接拼接 SQL，必须经 `repositories`；业务代码不得直接读取环境变量，必须经 `core.config.settings`。

## 3. 目录结构

```text
product_query_agent/
├── pyproject.toml                  # 依赖、脚本、pytest/ruff 配置
├── .env.example                    # 环境变量模板
├── main.py                         # 未安装包时的启动入口
├── sql/schema.sql                  # MySQL 建表与演示数据
├── docs/                           # 架构与设计文档
├── tests/                          # pytest 测试
└── src/product_query_agent/
    ├── __init__.py                 # HF 镜像/离线环境变量、版本号
    ├── __main__.py                 # CLI：serve / demo
    ├── demo.py                     # 本地演示
    ├── api/
    │   ├── app.py                  # 应用工厂、lifespan、静态挂载、路由注册
    │   ├── deps.py                 # 认证依赖注入
    │   ├── auth.py                 # JWT 签发/校验、演示用户、管理员依赖
    │   ├── schemas.py              # Pydantic 请求/响应模型
    │   ├── templating.py           # Jinja2Templates 实例
    │   └── routers/                # pages / auth / chat / products / feedback / admin
    ├── core/
    │   ├── config.py               # Settings 与全局 settings
    │   ├── constants.py            # Prompt、类别映射、写意图正则、节点标签
    │   ├── logging.py              # 主日志 / 审计日志 / SQL 日志
    │   └── security.py             # UserContext、ContextVar
    ├── infra/
    │   ├── database.py             # 异步引擎 + SQL 审计钩子
    │   ├── cache.py                # Redis / 内存缓存
    │   ├── ratelimit.py            # 按用户令牌桶
    │   ├── metrics.py              # Prometheus / 内存指标
    │   ├── llm.py                  # Ollama 裸模型
    │   └── semantic.py             # 语义索引
    ├── repositories/
    │   ├── product.py              # 产品查询、只读 SQL、低库存查询
    │   ├── prompt.py               # Prompt 版本
    │   ├── query_log.py            # 查询日志与反馈
    │   └── stats.py                # 看板统计
    ├── services/
    │   ├── agent.py                # 调用编排：限流、拦截、审计、流式事件
    │   ├── agent_graph.py          # LangGraph 图
    │   ├── product_tools.py        # 5 个 LangChain 工具
    │   ├── sql_generator.py        # NL2SQL 与安全校验
    │   └── tasks.py                # 后台低库存监控
    ├── templates/                  # Jinja2 页面
    └── static/                     # CSS / JS
```

## 4. 核心组件职责

| 组件 | 关键对象 | 说明 |
| --- | --- | --- |
| 配置 | `Settings`、`settings`、`get_settings()` | 从环境变量 / `.env` 读取；`DB_URL` 必填；`ENV_FILE` 可覆盖路径 |
| 安全上下文 | `UserContext`、`current_user` | `ContextVar` 让工具函数无需改变签名即可获得当前用户 |
| 数据库 | `get_engine()`、`dispose_engine()` | 懒加载异步引擎；注册 SQL 前后钩子记录耗时与用户 |
| 缓存 | `get_cache()`、`close_cache()` | Redis 优先，健康检查失败回退内存 TTL |
| 会话 Checkpointer | `build_checkpointer()`、`setup_checkpointer()` | `memory` / `redis` 可切换，多实例共享会话 |
| 限流 | `TokenBucket`、`RedisTokenBucket`、`get_bucket()` | 按 `user_id` 分桶，可选 Redis 原子共享 |
| 指标 | `Metrics`、`metrics` | Prometheus 可用则暴露指标，否则内存统计；`GET /metrics` 返回快照 |
| LLM | `raw_llm` | `ChatOllama` 裸模型，工具绑定在图层完成以避免循环依赖 |
| 语义索引 | `ProductSemanticIndex`、`semantic_index` | 惰性加载 `sentence-transformers`，启动时与定时重建向量 |
| Agent 图 | `graph`、`build_graph()` | `START → summarize → agent ⇄ tools → END`，Checkpointer 由 `infra.checkpointer` 工厂提供 |
| 工具集 | `tools`、`tools_by_name` | 单产品、批量、对比、灵活查询、语义搜索 |
| 调用编排 | `ask_async()`、`ask_stream()`、`ask_stream_with_thinking()` | 写意图拦截、限流、Prompt、图调用、审计、事件流 |
| 应用装配 | `create_app()`、`lifespan()` | 应用工厂、静态挂载、后台任务与资源回收 |

## 5. 运行时视图

### 5.1 启动流程

```mermaid
sequenceDiagram
    participant Uvicorn
    participant App as api/app.py
    participant Metrics
    participant Semantic
    participant Tasks

    Uvicorn->>App: create_app()
    App->>App: 挂载 /static，注册 5 个路由模块
    Uvicorn->>App: lifespan 启动
    App->>Metrics: setup()（按配置启动 Prometheus）
    App->>Tasks: 创建库存监控、语义重建任务
    App->>Semantic: await rebuild()
    App-->>Uvicorn: yield（服务就绪）
    Note over App: 服务运行
    Uvicorn->>App: lifespan 关闭
    App->>Tasks: cancel + await
    App->>App: close_cache()
    App->>App: dispose_engine()
```

### 5.2 请求处理链（以 `POST /chat` 为例）

```mermaid
sequenceDiagram
    participant C as 客户端
    participant R as api/routers/chat.py
    participant D as api/deps.py
    participant A as services/agent.py
    participant G as services/agent_graph.py
    participant T as services/product_tools.py
    participant Repo as repositories
    participant Infra as infra（缓存/DB/LLM）

    C->>R: POST /chat（question、thread_id、Authorization: Bearer）
    R->>D: get_authenticated_user() 解析 JWT 构造 UserContext
    R->>A: ask_async()
    A->>A: 写意图正则拦截 → 令牌桶限流 → 设置 ContextVar
    A->>Repo: get_prompt()（内存 → DB → 兜底）
    A->>G: graph.ainvoke()
    G->>Infra: LLM 推理（绑定工具）
    alt LLM 产生 tool_calls
        G->>T: tool_node 分发
        T->>Infra: 缓存查询
        alt 未命中
            T->>Repo: fetch_active_products()
            Repo->>Infra: get_engine() 执行 SQL
            T->>T: can_access() 权限过滤
            T->>Infra: 写回缓存
        end
        T-->>G: ToolMessage
        G->>Infra: LLM 基于工具结果生成回答
    end
    G-->>A: 最终消息
    A->>Repo: log_query() 写审计
    A-->>R: answer
    R-->>C: JSON 响应
```

### 5.3 流式链路

- `POST /chat/stream` → `ask_stream()`：监听 `on_chat_model_stream`，逐 token 输出 `data: ...\n\n`，以 `[DONE]` / `[ERROR]` 结束。
- `POST /chat/stream_thinking` → `ask_stream_with_thinking()`：输出结构化 JSON 事件，前端按 `type` 渲染：

| `type` | 含义 |
| --- | --- |
| `node_start` / `node_end` | 图节点开始 / 结束，附带中文标签 |
| `thinking` | 模型思考内容或摘要/分解节点输出 |
| `token` | 最终回答的增量 token |
| `tool_start` / `tool_end` | 工具调用参数与结果预览 |
| `done` / `error` | 正常结束 / 异常结束 |

### 5.4 后台任务

| 任务 | 周期 | 作用 |
| --- | --- | --- |
| `stock_monitor_task()` | `stock_monitor_interval`（默认 60s） | 查询低库存产品并记录告警，进程内集合去重 |
| `semantic_rebuild_task()` | `semantic_rebuild_interval`（默认 300s） | 从数据库重建产品向量索引 |

## 6. 数据与状态分布

### 6.1 数据库表（`sql/schema.sql`）

| 表 | 用途 |
| --- | --- |
| `product` | 产品主数据：名称、库存、价格、有效期、版本 |
| `query_log` | 查询审计：用户、问题、工具、耗时、状态、Prompt 版本 |
| `feedback` | 用户反馈：评分、评论、回答快照 |
| `prompt_version` | 可热切换的 System Prompt 版本 |

### 6.2 状态位置

| 状态 | 存储 | 多实例影响 |
| --- | --- | --- |
| 产品/日志/反馈/Prompt | MySQL | 共享 |
| 查询结果缓存 | Redis（不可用时内存） | Redis 共享；回退内存时不一致 |
| 会话状态 | `memory`（默认）或 `redis` Checkpointer | 需设置 `CHECKPOINTER_BACKEND=redis` 才共享 |
| 限流桶 | `memory` 默认 / `redis` 可切换（T04） | 需设置 `RATELIMIT_BACKEND=redis` 才共享 |
| 指标 | Prometheus 或进程内内存（同口径快照，含 `source`） | 内存模式不共享 |
| Prompt 版本缓存 | 进程内字典 + TTL（T05） | 不共享，TTL 到期后自然生效 |
| 语义向量 | 进程内内存 | 不共享，每实例独立重建 |
| 低库存告警去重 | 进程内集合 | 不共享，可能重复告警 |

## 7. 外部依赖

| 依赖 | 用途 | 配置 |
| --- | --- | --- |
| MySQL + `aiomysql` | 业务数据、审计、Prompt 版本 | `DB_URL`（必填） |
| Redis | 查询结果缓存 | `REDIS_URL`，不可用时自动回退内存 |
| Ollama | LLM 推理与 NL2SQL | `OLLAMA_HOST`、`OLLAMA_PORT`、`OLLAMA_MODEL` |
| HuggingFace 镜像 | 语义模型下载 | `HF_ENDPOINT`、`HF_OFFLINE` |
| Prometheus | 指标导出 | `ENABLE_PROMETHEUS`、`PROMETHEUS_PORT` |
| ECharts CDN | 管理看板图表 | 前端 `admin.html` 引入 |

## 8. 安全架构

1. **写意图前置拦截**：`core.constants.WRITE_INTENT_PATTERN` 在调用 LLM 前拦截修改/删除类请求，避免幻觉与无谓调用。
2. **SQL 只读白名单**：`services.sql_generator.validate_readonly_sql()` 使用 `sqlglot` AST 校验，禁止多语句、写操作节点、`SELECT ... INTO`、危险函数，并强制有效期条件；`apply_permission_filter()` 在服务端注入用户前缀过滤。
3. **权限过滤**：`UserContext.can_access()` 基于 `allowed_prefixes` 过滤产品；`admin` 角色拥有全权限。
4. **审计留痕**：SQL 执行钩子、业务审计日志、`query_log` / `feedback` 表三层记录。
5. **认证与授权**：身份由服务端 JWT 提供，`X-User-Id` 已被忽略，`role` / `allowed_prefixes` 不再由客户端提交；管理路由要求 `admin` 角色。生产环境必须替换 `JWT_SECRET` 并将 `DEMO_USERS` 接入真实用户系统。
6. **数据库账号**：当前校验是防御性措施而非安全边界；生产环境应使用**只读数据库账号**。

## 9. 可观测性

- **日志**：`product_agent`（主日志）、`product_agent.audit`（业务审计）、`product_agent.sql`（SQL 耗时与用户）。
- **指标**：`product_query_total`、`product_cache_total`、`product_query_latency_seconds`、`product_active_requests`、`product_rate_limit_total`、`product_permission_denied_total`；未启用 Prometheus 时通过 `GET /metrics` 返回内存快照。
- **看板**：`GET /admin/stats` 汇总查询趋势、热门问题、工具分布、反馈与差评案例。

## 10. 部署视图与演进方向

```mermaid
graph LR
    Browser[浏览器] --> Nginx
    Nginx --> App1[FastAPI 实例]
    Browser --> App1
    App1 --> MySQL
    App1 --> Redis
    App1 --> Ollama
    App1 --> Prometheus
```

单机开发可直接 `python main.py serve`。多实例部署前需解决：

- 设置 `CHECKPOINTER_BACKEND=redis`，使用共享 Checkpointer。
- 设置 `RATELIMIT_BACKEND=redis`；指标、Prompt 缓存、语义索引、告警去重仍需迁移到共享存储。
- 替换开发用 `JWT_SECRET` 与 `DEMO_USERS`，接入企业统一身份系统。
- 为 NL2SQL 账号配置最小权限，并在生产环境使用只读数据库账号。
