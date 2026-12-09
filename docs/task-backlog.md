# 开发任务清单

> 配套文档：[`development-notes.md`](development-notes.md)（检测结果与改进方向）。
> 本清单**只描述任务**，不包含代码实现。每个任务都应在独立分支完成、独立验收、独立合并。

## 执行约定

1. **顺序**：建议按表中顺序执行；除显式标注外，任务之间没有硬依赖，可单独领取。
2. **独立完成**：一个任务结束后必须保持“可运行、可测试、可合并”状态，不留半成品。
3. **验证**：每个任务的验收命令必须全部通过才允许合并。
4. **范围**：任务描述中列出的“影响文件”是主要改动点，允许补充必要测试与文档。
5. **回归**：任何任务均不得降低现有 31 个测试的通过率，不得绕过安全校验。

## 任务总览

| ID | 任务 | 优先级 | 前置 | 预计规模 | 可独立验收 |
| --- | --- | --- | --- | --- | --- |
| T01 | 接入服务端认证与角色授权 | P0 | 无 | 大 | 已完成 |
| T02 | 加固 NL2SQL 权限与只读边界 | P0 | 无 | 大 | 已完成 |
| T03 | 会话状态迁移到共享 Checkpointer | P0 | 无 | 中 | 已完成 |
| T04 | 限流桶迁移到 Redis | P0 | 无 | 中 | 已完成 |
| T05 | Prompt 缓存失效与缓存一致性 | P1 | 无 | 中 | 已完成 |
| T06 | 静态检查清零与 pre-commit | P1 | 无 | 小 | 已完成 |
| T07 | 测试覆盖率提升至 75% | P1 | T06 建议 | 大 | 已完成 |
| T08 | 统一错误响应与接口契约 | P1 | 无 | 中 | 已完成 |
| T09 | 请求 ID 与结构化日志 | P1 | 无 | 中 | 已完成 |
| T10 | 指标口径统一 | P1 | 无 | 小 | 已完成 |
| T11 | 库存告警通知渠道 | P2 | 无 | 中 | 已完成 |
| T12 | 语义索引持久化与增量更新 | P2 | T03 建议 | 大 | 已完成 |
| T13 | 前端补全后端已有功能入口 | P2 | 无 | 中 | 是 |
| T14 | 引入 Alembic 数据库迁移 | P2 | 无 | 中 | 是 |
| T15 | 容器化与本地一键启动 | P2 | T14 建议 | 中 | 是 |
| T16 | CI 流水线与发布文档 | P2 | T06/T07 建议 | 中 | 是 |

---

## P0：安全与正确性

### T01 接入服务端认证与角色授权

- **目标**：移除客户端自带身份，所有接口使用服务端可信身份；管理接口仅管理员可访问。
- **影响文件**：`api/deps.py`、`api/schemas.py`、`api/routers/admin.py`、`api/routers/feedback.py`、`static/js/chat.js`、`tests/test_api.py`。
- **交付内容**：
  - 认证依赖从 JWT / Session 解析 `user_id`、`role`、`allowed_prefixes`。
  - `ChatRequest` 不再接收 `role` / `allowed_prefixes`。
  - 管理路由增加管理员依赖。
  - 前端改为携带服务端签发的凭证，不再直接传身份字段。
- **验收标准**：
  - 伪造 `X-User-Id` 无法提升权限。
  - 普通用户访问 `/admin/stats`、`/admin/semantic/rebuild` 返回 403。
  - 现有页面与 `/chat` 流程仍可用。
- **验证命令**：`python -m pytest -q`

### T02 加固 NL2SQL 权限与只读边界

- **目标**：让 `flexible_query` 与其他工具遵循同一权限模型，并提升 SQL 校验强度。
- **影响文件**：`services/sql_generator.py`、`repositories/product.py`、`services/product_tools.py`、`sql/schema.sql`、`tests/test_sql_generator.py`。
- **交付内容**：
  - 在 SQL 生成阶段注入服务端 `allowed_prefixes` 条件，普通用户无法查询越权产品。
  - 使用 SQL 解析器（如 `sqlglot`）替代纯正则白名单，校验单条 `SELECT`、禁止危险函数与子查询写操作。
  - 强制校验有效时间条件。
  - 文档中给出只读数据库账号的最小授权示例。
- **验收标准**：
  - 受限用户的 `flexible_query` 无法返回 MacBook/iPad 之外数据。
  - 危险 SQL、多语句、无效时间条件均被拒绝并有测试覆盖。
  - 普通查询行为不回退。
- **验证命令**：`python -m pytest -q --cov=src/product_query_agent --cov-report=term-missing`

### T03 会话状态迁移到共享 Checkpointer

- **目标**：消除多实例部署时会话丢失。
- **影响文件**：`services/agent_graph.py`、`core/config.py`、`infra/` 新增 Checkpointer 模块、`tests/test_api.py`。
- **交付内容**：
  - 用 Redis / DB Checkpointer 替换 `MemorySaver`。
  - 新增配置开关，单机开发可继续使用内存实现。
  - 文档说明多实例下 `thread_id` 的行为。
- **验收标准**：
  - 同一 `thread_id` 在两个应用实例间可延续多轮对话。
  - 未配置共享存储时应用仍能启动并给出明确日志。
- **验证命令**：`python -m pytest -q` + 双实例手工多轮对话验证

### T04 限流桶迁移到 Redis

- **目标**：让限流阈值在多实例下全局生效。
- **影响文件**：`infra/ratelimit.py`、`core/config.py`、`tests/test_ratelimit.py`。
- **交付内容**：
  - 基于 Redis 原子操作的令牌桶实现，保留 `get_bucket()` 接口。
  - Redis 不可用时回退内存并告警。
  - 补充并发测试。
- **验收标准**：
  - 两实例共享用户限流计数，累计请求超过阈值被拒绝。
  - 单测不依赖真实 Redis。
- **验证命令**：`python -m pytest -q`

---

## P1：工程质量

### T05 Prompt 缓存失效与缓存一致性

- **目标**：避免 Prompt 版本更新后各实例读到旧内容，并补齐缓存生命周期。
- **影响文件**：`repositories/prompt.py`、`infra/cache.py`、`api/app.py`、`tests/test_config.py`。
- **交付内容**：
  - Prompt 缓存增加 TTL 或基于 `version` 的失效机制。
  - 缓存关闭逻辑纳入生命周期测试覆盖（当前 `close_cache()` 已实现但未被测试覆盖）。
  - 明确 Redis 回退内存时的行为文档。
- **验收标准**：
  - 修改 `prompt_version` 后，最多一个 TTL 周期内生效。
  - 应用关闭时缓存客户端被释放。
- **验证命令**：`python -m pytest -q`

### T06 静态检查清零与 pre-commit

- **目标**：把 Ruff 报告的 55 个问题清零并建立本地门禁。
- **影响文件**：全项目 Python 文件、`pyproject.toml`、`.pre-commit-config.yaml`。
- **交付内容**：
  - 31 个自动修复项统一修复；24 个人工项逐项处理，宽泛 `except Exception` 改为明确异常或记录后重抛。
  - 配置 pre-commit：Ruff 格式化与检查。
  - 修复 `logger.exception("...%s", exc)` 冗余用法。
- **验收标准**：
  - `python -m ruff check src tests` 输出 `All checks passed!`
  - 提交前自动执行检查。
- **验证命令**：`python -m ruff check src tests`

### T07 测试覆盖率提升至 75%

- **目标**：补齐核心链路测试，整体覆盖率从 48% 提升到 75% 以上。
- **影响文件**：`tests/` 全部、`pyproject.toml`（覆盖率配置）。
- **交付内容**：
  - 为 `services/agent.py`（12%）、`api/routers/chat.py`（42%）、`repositories/*`、`services/product_tools.py` 增加 mock 测试。
  - 覆盖 SSE 事件、写意图拦截、限流、审计写入、Prompt 兜底。
  - CLI 与 `demo.py` 至少做冒烟测试。
  - 在 CI 中设置覆盖率下限。
- **验收标准**：
  - 总覆盖率 ≥75%。
  - 不允许通过 `pragma: no cover` 大范围豁免。
- **验证命令**：`python -m pytest -q --cov=src/product_query_agent --cov-report=term-missing --cov-fail-under=75`

### T08 统一错误响应与接口契约

- **目标**：对外提供稳定、可机器解析的错误格式。
- **影响文件**：`api/schemas.py`、`api/routers/*.py`、`api/app.py`、`tests/test_api.py`。
- **交付内容**：
  - 定义统一错误响应模型（错误码、消息、请求 ID、详情）。
  - 全局异常处理器替代路由内 `HTTPException(500, detail=str(exc))`。
  - 为所有接口补充 `response_model` 与 OpenAPI 描述。
- **验收标准**：
  - 所有 4xx/5xx 响应结构一致。
  - `/docs` 中每个接口都有请求/响应示例。
- **验证命令**：`python -m pytest -q` + 访问 `/docs` 人工核对

### T09 请求 ID 与结构化日志

- **目标**：把 HTTP 请求、审计日志、SSE 事件串联起来。
- **影响文件**：`core/logging.py`、`api/app.py`、`services/agent.py`、`static/js/chat.js`。
- **交付内容**：
  - 中间件生成 / 透传 `X-Request-Id`。
  - 日志改为结构化 JSON，包含 `request_id`、`user_id`、`thread_id`。
  - SSE 事件携带 `request_id`，前端展示或上报。
- **验收标准**：
  - 一次请求在主日志、审计日志、`query_log` 中可通过同一 ID 检索。
- **验证命令**：`python -m pytest -q` + 手工请求核对日志

### T10 指标口径统一

- **目标**：消除 Prometheus 导出器与 `GET /metrics` 内存快照的口径差异。
- **影响文件**：`infra/metrics.py`、`api/routers/admin.py`、`docs/architecture.md`。
- **交付内容**：
  - 明确两种模式的字段映射；启用 Prometheus 时 `/metrics` 返回同一数据源或跳转说明。
  - 补充指标命名与标签说明。
- **验收标准**：
  - 两种模式下查询结果语义一致。
  - 文档与实现一致。
- **验证命令**：`python -m pytest -q`

---

## P2：功能与运维

### T11 库存告警通知渠道

- **目标**：把 `services/tasks.py` 中的 TODO 变成可配置通知。
- **影响文件**：`services/tasks.py`、`core/config.py`、`.env.example`、`tests/test_ratelimit.py` 或新增测试。
- **交付内容**：
  - 支持企业微信 / 钉钉 / 邮件之一或全部，通过配置启用。
  - 通知失败不影响监控循环，且有退避策略。
  - 告警去重从进程内集合迁移至共享存储（可与 T03/T04 共用 Redis 抽象）。
- **验收标准**：
  - 低库存产品触发一次通知，重启后不重复告警。
  - 未配置渠道时仅记录日志。
- **验证命令**：`python -m pytest -q`

### T12 语义索引持久化与增量更新

- **目标**：降低冷启动成本与多实例内存重复。
- **影响文件**：`infra/semantic.py`、`services/tasks.py`、`core/config.py`、`repositories/product.py`。
- **交付内容**：
  - 向量支持落盘或外部向量库；启动时优先加载。
  - 基于产品 `version` 或更新时间做增量重建。
  - 增加重建状态与失败告警。
- **验收标准**：
  - 重启后首次语义搜索无需全量重算。
  - 产品变更后索引在配置周期内更新。
- **验证命令**：`python -m pytest -q` + 冷启动耗时对比

### T13 前端补全后端已有功能入口

- **目标**：让测试台/看板暴露已有接口。
- **影响文件**：`templates/test.html`、`templates/admin.html`、`static/js/chat.js`、`static/js/admin.js`。
- **交付内容**：
  - 增加 CSV 导出、产品列表、Prompt 列表、语义重建、指标查看入口。
  - 统一 loading / error / empty 状态。
  - 前端不再传 `role` / `allowed_prefixes`（依赖 T01）。
- **验收标准**：
  - 每个后端接口都能从页面触达并展示结果。
  - 请求失败有可见提示，不静默失败。
- **验证命令**：`python -m pytest -q` + 浏览器手工验收

### T14 引入 Alembic 数据库迁移

- **目标**：让表结构变更可版本化、可回滚。
- **影响文件**：新增 `alembic/`、`pyproject.toml`、`README.md`、`sql/schema.sql`。
- **交付内容**：
  - 初始化 Alembic，把 4 张表纳入版本管理。
  - 提供初始迁移与回滚脚本。
  - 明确 `schema.sql` 与迁移脚本的关系（演示数据与结构分离）。
- **验收标准**：
  - 空库执行 `alembic upgrade head` 后结构与 `schema.sql` 一致。
  - 可降级到空库。
- **验证命令**：`alembic upgrade head && alembic downgrade base`

### T15 容器化与本地一键启动

- **目标**：提供可复现的运行环境。
- **影响文件**：新增 `Dockerfile`、`docker-compose.yml`、`.dockerignore`、`README.md`。
- **交付内容**：
  - 应用镜像、MySQL、Redis、Ollama 编排。
  - 健康检查与优雅停机。
  - 环境变量从 `.env` 注入，不写入镜像。
- **验收标准**：
  - `docker compose up` 后页面与 `/chat` 可用。
  - 镜像中无凭据与 `.env`。
- **验证命令**：`docker compose up --build` + 访问 `/test`

### T16 CI 流水线与发布文档

- **目标**：自动化质量门禁，并补齐版本管理资料。
- **影响文件**：新增 `.github/workflows/ci.yml`、`CHANGELOG.md`、`docs/release.md`、`pyproject.toml`。
- **交付内容**：
  - CI 执行 Ruff、pytest、覆盖率门槛、构建。
  - 版本号与变更日志规范。
  - 发布清单：环境要求、配置清单、回滚步骤。
- **验收标准**：
  - PR 必须全部检查通过才能合并。
  - 可按发布文档完成一次可回滚部署。
- **验证命令**：在本地执行与 CI 相同的四条命令

---

## 完成定义（DoD）

一个任务视为完成，必须同时满足：

1. 对应验收标准全部满足。
2. 验证命令在本地通过。
3. 相关文档（`README.md`、`docs/architecture.md`、`docs/development-design.md`）同步更新。
4. 不引入新的静态检查错误，不降低测试覆盖率。
5. 提交信息说明任务 ID、动机与验证结果。
