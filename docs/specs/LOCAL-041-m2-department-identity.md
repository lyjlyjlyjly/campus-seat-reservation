# LOCAL-041：M2 会话院系身份与管理员配置

日期：2026-12-06。责任组：G2。依赖 G3 PR #59 的 V9 `app_user.department_code` 和启用院系数据。无外部 Issue，使用本地任务编号 LOCAL-041。用户已授权代理人完成剩余组件并定义实现所需接口；院系字段与 M1 的消费方式遵从 LOCAL-038 提案，仍需 G1 跨组评审后才能视为冻结契约。

## 范围与约束

- `SessionUser` 在每次认证时从数据库取得可空 `department_code`，账号归属调整后，同一会话的下一请求即可读取新值。
- 提供仅管理员可调用的账号列表和院系配置 API：`GET /m2/auth/users`、`PUT /m2/auth/users/{user_id}/department`。
- 仅接受已存在且启用的院系；传入 `null` 清除账号归属。未登录、非管理员、目标用户不存在、院系无效分别按既有认证错误约定返回 401、403、404、422。
- 列表不返回密码哈希、会话令牌、会话期限或其他凭据；认证与权限仍由现有 D-R01/D-R02 实现负责。
- 不增加迁移、依赖、跨模块 HTTP 调用或 M1/G3 业务代码；沿用 PR #59 已合入的 V9 schema。
- 本任务使用现有认证 API 完成管理员配置，不新增需要额外院系目录契约的页面。

## 候选方案

| 方案 | 做法 | 取舍 |
|---|---|---|
| A：每次认证查询账号当前院系（采用） | 把 `department_code` 加入 `SessionUser` 和 `load_identity`；管理员通过认证模块 API 配置账号 | 同一会话下一请求即生效，M1 可复用现有身份依赖；每次身份解析多读一个字段 |
| B：登录时把院系写入会话快照 | 只在创建会话时捕获院系，后续从会话记录读取 | 需要扩展会话 schema/刷新策略，账号归属修改无法即时作用于已有会话 |

采用 A，符合 LOCAL-038 对服务端身份实时读取的约定，并避免新增迁移。

## 预计文件

- `app/d/auth/users.py`：扩展身份查询，增加安全的账号列表与院系配置数据操作。
- `app/d/auth/router.py`：增加管理员 API 与输入校验。
- `tests/d/auth/`：覆盖身份即时更新、管理员权限、隐私字段和所有拒绝路径。
- `docs/requirements.md`：仅更新 D-R01 中与会话院系身份相关的交付状态。
- 本规格：记录接口边界、验收与实际验证结果。

## Given–When–Then 验收

- Given 管理员已登录，When 请求 `GET /m2/auth/users`，Then 得到 `id/username/display_name/department_code` 账号信息，且不包含任何口令或会话字段。
- Given 未登录用户或非管理员，When 请求账号列表或修改账号院系，Then 分别返回 401 或 403，数据库不发生修改。
- Given 管理员和启用院系，When 对存在账号调用院系配置 API，Then 响应及该账号后续 `SessionUser` 均呈现新 `department_code`。
- Given 管理员提交 `department_code: null`，When 配置存在账号，Then 院系被清空，后续身份读取为 null。
- Given 不存在的用户或未知/停用院系，When 管理员提交配置，Then 分别返回 404 或 422，账号原值不变。
- Given G3 已合入 V9 的临时数据库，When 执行 D-R01 身份与 API 行为测试，Then 成功和拒绝路径均通过且无 schema 修改。

## 验证与评审

- `python -m pytest tests/d/auth -q`：38 passed，1 条现有 Starlette/httpx 弃用警告。
- 全量 `python -m pytest -q`：706 passed、5 subtests passed，1 条相同弃用警告。
- `python -m compileall -q app scripts tests`：通过；`python scripts/check_notes.py`：通过；`git diff --check`：通过。
- `python scripts/ci.py` 将在组件提交后运行，以便本地策略检查读取真实提交差异；其余 CI 项目已分别实际执行。
- `SessionUser.department_code` 是供 G1 使用的共享字段；PR 需由 G1 代表评审。未取得评审前，LOCAL-038 中该字段和消费方式仍是待评审提案。
- 真实账号和浏览器验收未在自动化测试中模拟，仍需人工完成。
