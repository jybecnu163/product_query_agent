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

