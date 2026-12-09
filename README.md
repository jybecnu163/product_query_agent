# Product Query Agent

基于 FastAPI + LangGraph 的产品数据库**只读**查询助手。支持普通查询、SSE 流式输出、思考过程展示、RBAC 权限过滤、Redis 缓存、限流、语义搜索、审计日志与管理看板。

## 项目结构

```
product_query_agent/
├── pyproject.toml               # 依赖与工具配置
├── .env.example                 # 环境变量模板
├── main.py                      # 未安装包时的启动入口
├── sql/schema.sql               # MySQL 建表与演示数据
├── tests/                       # pytest 测试
├── src/product_query_agent/
│   ├── api/                     # HTTP 层
│   │   ├── app.py               # 应用工厂 + lifespan
│   │   ├── deps.py              # 请求依赖注入
│   │   ├── schemas.py           # Pydantic 请求模型
│   │   ├── templating.py        # Jinja2 实例
│   │   └── routers/             # 按业务域拆分的路由
│   ├── core/                    # 配置、日志、安全与常量
│   ├── infra/                   # 数据库、缓存、限流、指标、LLM、语义索引
│   ├── repositories/            # 数据访问层（所有 SQL 集中于此）
│   ├── services/                # 业务服务层（工具、Agent 图、编排、后台任务）
│   ├── templates/               # Jinja2 模板
│   ├── static/                  # CSS / JS
│   └── demo.py                  # 本地演示脚本
```

依赖方向：`api → services → repositories → infra → core`，禁止反向依赖。

## 文档

- [项目架构文档](docs/architecture.md)：分层、运行时视图、数据与状态、安全与部署约束
- [开发设计文档](docs/development-design.md)：开发规范、配置管理、模块设计、接口契约与扩展指南
- [开发说明](docs/development-notes.md)：项目实测结果、现状评估与改进方向
- [开发任务清单](docs/task-backlog.md)：可依次独立执行的任务拆解与验收标准
- [开发日志](docs/dev-log.md)：每个任务的实际改动与验收记录

## 快速开始

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
pip install -e ".[dev]"
cp .env.example .env          # Windows: copy .env.example .env
mysql -h localhost -u root -p < sql/schema.sql
ollama pull llama3.1:8b
```

启动服务：

```bash
python main.py serve --host 0.0.0.0 --port 8000
# 或安装后
product-query-agent serve
# 打开 http://localhost:8000/（测试台）与 http://localhost:8000/admin（看板）
```

本地演示（不启动 HTTP）：

```bash
python main.py demo
```

## 主要接口

| 方法   | 路径                        | 说明            |
|------|---------------------------|---------------|
| GET  | `/`, `/test`              | 测试台页面         |
| GET  | `/admin`                  | 管理看板          |
| POST | `/chat`                   | 普通 JSON 查询    |
| POST | `/chat/stream`            | SSE 流式回答      |
| POST | `/chat/stream_thinking`   | SSE 思考过程 + 回答 |
| POST | `/chat/export`            | 按产品名导出 CSV    |
| GET  | `/products`               | 全部有效产品        |
| POST | `/feedback`               | 提交点赞 / 点踩     |
| GET  | `/metrics`                | 指标快照          |
| GET  | `/admin/stats?days=7`     | 看板统计          |
| GET  | `/prompts`                | Prompt 版本列表   |
| POST | `/admin/semantic/rebuild` | 重建语义索引        |

请求示例：

```bash
# 1. 登录获取凭证（演示用户见 .env.example 的 DEMO_USERS）
TOKEN=$(curl -s -X POST http://localhost:8000/auth/login \
  -H "Content-Type: application/json" \
  -d '{"user_id":"admin_001","password":"admin123"}' | python -c "import sys,json;print(json.load(sys.stdin)['access_token'])")

# 2. 携带 Bearer 凭证调用接口
curl -X POST http://localhost:8000/chat \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $TOKEN" \
  -d '{"question":"iPhone 15 的库存和价格？","thread_id":"demo-1"}'
```

## 配置

所有配置均可通过环境变量或 `.env` 设置，字段说明见 `.env.example`，定义见 `src/product_query_agent/core/config.py`。默认读取项目根目录的 `.env`（与启动目录无关）；也可设置 `ENV_FILE=/path/to/.env` 指定其他文件。关键项：`DB_URL`、`REDIS_URL`、`OLLAMA_MODEL`、`RATE_LIMIT_RPS`、`SEMANTIC_MIN_SCORE`、`ENABLE_PROMETHEUS`。环境变量优先级高于 `.env` 文件。`DB_URL` 为必填项，代码中不再保留默认数据库地址与凭据。

## 测试

```bash
pytest
```

## 安全说明

- Agent 仅允许只读查询：写意图先由正则拦截，LLM 生成的 SQL 还要经过 `sqlglot` AST 白名单校验，并按用户注入权限过滤；**生产环境仍应使用只读数据库账号**。
- 身份由服务端 JWT 提供，客户端不再提交 `role` / `allowed_prefixes`；`X-User-Id` 已被忽略。生产环境必须替换 `JWT_SECRET` 并将 `DEMO_USERS` 接入真实用户系统。
- 会话状态与限流默认使用内存实现；设置 `CHECKPOINTER_BACKEND=redis` 和 `RATELIMIT_BACKEND=redis` 可跨实例共享。指标、Prompt 缓存与语义索引仍为进程内状态。
