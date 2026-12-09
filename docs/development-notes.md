# Product Query Agent 开发说明

> 本文基于对当前代码库的实测得出，仅记录现状、问题与改进方向，不包含任何代码改动。
> 配套的可执行任务清单见 [`task-backlog.md`](task-backlog.md)。

## 1. 检测范围与方法

| 检测项 | 命令 | 结果 |
| --- | --- | --- |
| 测试基线 | `python -m pytest -q` | `31 passed`，1 条来自依赖的弃用警告 |
| 语法编译 | `python -m compileall -q src tests` | 通过，无语法错误 |
| 应用可导入 | `python -c "... from product_query_agent.api.app import app ..."` | 成功；应用注册 5 个路由模块 |
| 静态检查 | `python -m ruff check src tests` | 初始 55 个问题；T06 后 `All checks passed!` |
| 测试覆盖率 | `python -m pytest --cov=src/product_query_agent --cov-report=term-missing` | 初始 48%；T07 后 78.67%（94 测试） |
| 待办标记扫描 | 搜索 `TODO/FIXME/XXX/HACK/NotImplemented` | 1 处明确 TODO（库存通知渠道） |
| 进程内状态扫描 | 搜索 `MemorySaver/defaultdict/_prompt_cache/_notified/lru_cache` | 6 类进程内状态 |

## 2. 基线结论

### 2.1 已经具备的能力

- 严格单向分层：`api → services → repositories → infra → core`，SQL 集中在 `repositories/`。
- 配置统一由 `Settings` 管理，`.env` 路径与启动目录解耦，`DB_URL` 必填且无明文默认值。
- FastAPI 应用工厂 + lifespan：启动 Prometheus、后台任务、语义索引；关闭时取消任务、关闭缓存、释放连接池。
- Agent 具备写意图前置拦截、按用户限流、`ContextVar` 权限过滤、NL2SQL 只读校验、审计日志。
- 前端已从内联 HTML 拆分为 Jinja2 模板与独立 CSS/JS，SSE 普通流与思考流均可工作。
- 已有 94 个单元测试，覆盖配置、认证、权限、缓存、Prompt TTL、会话 Checkpointer、Redis 限流、Agent 编排、工具层、数据访问、语义索引、SSE 与管理接口。

### 2.2 静态检查明细（Ruff）

> 以下为初始检测快照；T06 完成后已全部清零。

| 规则 | 数量 | 含义 | 影响 |
| --- | ---: | --- | --- |
| `UP045` | 15 | 非 PEP 604 的 `Optional[X]` 写法 | 可统一为 `X | None` |
| `BLE001` | 13 | 捕获宽泛 `Exception` | 可能掩盖真实故障，需区分预期异常 |
| `UP006` | 10 | 非 PEP 585 的 `List/Dict` 写法 | 可统一为 `list/dict` |
| `UP035` | 9 | 弃用的导入来源（如 `typing` 导入） | 与 Python 3.10+ 不一致 |
| `TRY401` | 3 | `logger.exception("...%s", exc)` 多余 | `exception` 已自动记录异常 |
| `FURB167` | 2 | `re.I` 别名 | 统一为 `re.IGNORECASE` |
| `SIM102` | 1 | 可合并的嵌套 `if` | 可读性 |
| `I001` | 1 | 导入未排序 | 格式 |
| `F401` | 1 | 未使用导入 | 死代码 |

其中 31 项可自动修复，剩余 24 项需要人工判断（主要是异常边界）。

### 2.3 覆盖率短板

> 以下为初始检测快照；T07 后整体覆盖率为 **78.67%**，关键链路已覆盖。

初始覆盖率 **48%**。关键未覆盖区域：

| 模块 | 覆盖率 | 说明 |
| --- | ---: | --- |
| `services/agent.py` | 12% | 三条调用入口几乎未被直接测试 |
| `repositories/stats.py` | 16% | 看板统计 SQL 完全未测 |
| `repositories/query_log.py` | 37% | 审计写入未测 |
| `repositories/prompt.py` | 32% | Prompt 版本读取未测 |
| `infra/semantic.py` | 33% | 语义索引重建与检索未测 |
| `repositories/product.py` | 34% | 产品查询与 SQL 执行未测 |
| `services/product_tools.py` | 27% | 5 个工具主流程未测 |
| `api/routers/chat.py` | 42% | SSE 分支未测 |
| `demo.py` / `__main__.py` | 0% | CLI 与演示脚本未测 |

## 3. 待完善方向

### 3.1 安全与正确性（最高优先级）

1. **认证（T01 已解决）**：已改为服务端 JWT，`X-User-Id` 被忽略，`ChatRequest` 不再携带角色/前缀，管理路由要求 `admin`。剩余风险是开发用 `JWT_SECRET` 与 `DEMO_USERS` 必须在生产替换。
2. **`flexible_query` 权限过滤（T02 已解决）**：服务端按 `allowed_prefixes` 注入 `name LIKE '前缀%'` 条件，无前缀用户注入 `1 = 0`。
3. **SQL 校验（T02 已加固）**：改用 `sqlglot` AST 校验，拒绝写操作节点、`SELECT ... INTO`、危险函数与多语句，并要求有效期条件。生产环境仍需配置只读数据库账号。
4. **审计写入失败静默**：`log_query()` 只记 warning，看板数据可能缺失且无告警。

### 3.2 状态与水平扩展

| 状态 | 当前位置 | 多实例风险 |
| --- | --- | --- |
| 会话 | `memory` 默认 / `redis` 可切换（T03） | 需设置 `CHECKPOINTER_BACKEND=redis` 才共享 |
| 限流 | `memory` 默认 / `redis` 可切换（T04） | 需设置 `RATELIMIT_BACKEND=redis` 才共享 |
| Prompt 缓存 | `_prompt_cache` 字典 | 版本更新无法跨实例失效 |
| 语义向量 | 进程内 `numpy` 数组 | 每实例独立重建，冷启动慢且内存重复 |
| 告警去重 | `_notified` 集合 | 重复告警 |
| 指标 | 内存或 Prometheus | 内存模式统计不一致 |

### 3.3 工程质量

- 静态检查已清零并配置 pre-commit（T06）；CI 中尚未接入 `ruff` / `pytest` / 覆盖率门槛。
- 无数据库迁移工具，表结构变更依赖手工执行 `sql/schema.sql`。
- 无容器化与部署清单，无健康检查与优雅停机验证。
- 无统一错误响应模型；`HTTPException(500)` 直接把异常文本返回给客户端。
- 无请求 ID / 链路追踪，跨日志、审计、SSE 事件无法关联。

### 3.4 功能完整性

- 后端已有 `/chat/export`、`/products`、`/prompts`、`/metrics`、`/admin/semantic/rebuild`，但前端未暴露对应入口。
- 库存告警仅有 TODO，未接企业微信 / 钉钉 / 邮件。
- `decompose_node` 已实现但未注册到 LangGraph 图中。
- 语义索引冷启动需加载本地模型并扫描全表，缺少预热与增量更新策略。
- LLM 调用无超时、重试、熔断，Ollama 不可用时依赖异常兜底。

### 3.5 文档与协作

- `README.md`、`docs/architecture.md`、`docs/development-design.md` 已建立，但缺少变更日志、版本策略与发布说明。
- 任务规模较大，需要按可独立验收的粒度拆分，避免一次性大改造。

## 4. 改进优先级建议

```mermaid
graph LR
    P0[P0 安全与正确性<br/>认证 / SQL 权限 / 共享状态] --> P1[P1 工程质量<br/>静态检查 / 测试 / CI]
    P1 --> P2[P2 功能与运维<br/>通知 / 前端 / 容器 / 迁移]
```

- **P0**：先消除可被直接利用或导致数据错误的问题（身份伪造、NL2SQL 越权、多实例状态失真）。
- **P1**：建立质量门禁，保证后续改造不回退。
- **P2**：补齐产品功能与交付能力。

每个任务应单独分支、单独验收、单独合并；具体拆解见 `docs/task-backlog.md`。
