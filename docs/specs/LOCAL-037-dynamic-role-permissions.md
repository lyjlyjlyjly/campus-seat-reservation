# LOCAL-037：D-R02 角色权限管理

日期：2026-12-06。责任组：G2（D/auth）。无外部 Issue，使用本地任务编号 LOCAL-037。用户已授权代理人补齐剩余组件并定义接口。

## 范围与约束

- 完成 D-R02 的管理部分：管理员可查看固定角色及权限，并替换非 `admin` 角色的权限映射。
- 仅写现有 `role_permission` 表；不新增角色、权限码、用户分配、迁移或依赖。
- 管理身份通过当前会话中的 `admin` 角色判断；当前用户角色和权限按请求从数据库重新读取，映射更新对后续请求立即生效。
- 内置 `admin` 角色映射保持固定，防止管理页面通过误操作移除管理员访问能力。
- D-R05 审计仍单独处理；本组件不记录口令、会话令牌或用户浏览行为。

## 候选方案

| 方案 | 做法 | 取舍 |
|---|---|---|
| A：管理员页面替换现有角色的权限映射（采用） | 增加 admin-only 查询/更新 API 和页面，更新 `role_permission` 后下一请求重新计算授权 | 满足动态授权效果；保留固定角色和权限目录；不改 schema |
| B：增加权限映射管理表及版本化配置 | 保存映射历史，再由新配置层计算授权 | 需额外 schema、迁移和授权历史规则；超过 D-R02 最小管理范围 |

采用 A，依据是当前 RBAC 表已能表达授权变化，且本地规范要求动态变更须影响真实访问结果。

## 接口约定

- `GET /m2/auth/roles`：仅 `admin` 可用，返回角色目录、每个角色当前的 permission code，以及可用权限的 `code/description` 目录；不包含用户、凭据或会话字段。
- `PUT /m2/auth/roles/{role_code}/permissions`：仅 `admin` 可用，请求体为 `{"permission_codes": [...]}`，语义为完整替换映射。
- `GET /m2/auth/roles/page`：仅 `admin` 可用，提供静态管理页面。
- 修改 `admin` 角色返回 409；角色不存在返回 404；未知或重复 permission code 返回 422；未登录返回 401，非管理员返回 403。

## 预计文件

- `app/d/auth/role_permissions.py`、`app/d/auth/router.py`
- `web/templates/m2-role-permissions.html`、`web/templates/m2-approve.html`、`web/assets/d/auth/roles.js`、`web/assets/d/auth/admin-nav.js`
- `tests/d/auth/`、`docs/specs/G2-LOCAL-001-auth-session-rbac.md`、`docs/requirements.md` 与本文

## Given–When–Then 验收

- Given 未登录或非管理员，When 查询/修改角色权限或打开管理页，Then 分别返回 401 或 403，数据库不变。
- Given 管理员，When 查看角色目录，Then 仅返回角色名称、code 和已分配 permission code，不返回账号、凭据或会话字段。
- Given 管理员将 `room:apply` 从 `teacher` 移除，When 同一演示教师会话随后提交 M2 申请，Then 返回 403；恢复映射后该教师的后续请求重新获准。
- Given 请求包含未知/重复权限码、未知角色或 `admin` 目标角色，When 更新映射，Then 返回对应 422/404/409 且原映射完整保留。
- Given 管理员提交有效权限集合，When 映射更新成功，Then 返回完整新集合，重复相同 PUT 不制造重复行。

## 实际验证与限制

- `python -m pytest tests/d/auth -q`：33 passed。
- `node --check web/assets/d/auth/roles.js`、`node --check web/assets/d/auth/admin-nav.js` 与 `git diff --check`：通过。
- `python scripts/ci.py`：684 passed，所有检查通过；有 1 条 Starlette/httpx 弃用警告。
- 浏览器实点和真实账号验收依赖演示环境；管理员映射管理需 G2 及另一责任组人工评审。
