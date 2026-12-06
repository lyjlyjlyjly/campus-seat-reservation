# LOCAL-052：D-R05 G2 审计写入与查询

日期：2026-12-06。需求：D-R05。责任组：G2。依赖：[LOCAL-050 协调后的契约](LOCAL-050-d-r05-audit-contract.md)及 [LOCAL-051 V12 schema PR](LOCAL-051-d-r05-audit-schema.md)。没有外部 Issue，使用本地任务编号 LOCAL-052。

## 范围与约束

- 在 G2 `app/d/audit/` 提供同事务事件写入和受限分页读取。
- 为管理员提供 `GET /m2/audit/events?limit=50&before_id=<id>`，以及查看近期操作的页面。
- 为 G2 三类管理写操作记录固定事件：角色权限映射替换、账号院系配置、M2 申请通过/驳回。
- 保持 G2 业务写入和审计插入共用一个连接与事务；拒绝路径不能留下业务或审计记录。
- 查询只返回事件字段，不联查用户展示信息，不返回审批备注、业务描述、凭据或会话数据。
- 按模块边界只修改 G2 路径及配套文档，不实现 M1/M3 写入调用。
- 项目负责人已确认 LOCAL-050 契约完成协调并授权继续实现；记录依据见 LOCAL-050。

## 候选方案

| 方案 | 做法 | 取舍 |
|---|---|---|
| A：显式调用审计函数（采用） | 每个 G2 写事务在业务写入后调用 `record_event(connection, ...)`，再由同事务提交；查询经 admin 身份依赖授权 | 写入点清晰，失败时业务和审计一起回滚；需要在每个受保护写路径显式接入 |
| B：HTTP 中间件自动记录 | 按请求路径及响应状态推断动作并记录 | 无法可靠取得具体对象及数据库事务结果，容易在业务回滚后留下“成功”事件，因此不采用 |

## 预计文件

- `app/d/audit/`：动作目录、事务内写入与安全分页查询
- `app/d/auth/dependencies.py`、`app/d/auth/role_permissions.py`、`app/d/auth/users.py`、`app/d/auth/router.py`
- `app/m2/applications.py`、`app/m2/router.py`
- `tests/d/audit/`、`tests/d/auth/`、`tests/m2/`
- `web/templates/m2-audit.html`、`web/assets/m2/audit.js`、`docs/requirements.md`、本规格

## Given–When–Then 验收

- Given 管理员替换非 admin 角色权限，When 数据库写入和事务提交成功，Then 恰好新增一条 `auth.role.permissions_replaced` 事件，操作者为当前管理员、对象为目标角色。
- Given 管理员设置或清除账号院系，When 更新成功，Then 同一事务写入一条 `auth.user.department_assigned` 事件；账号或院系校验失败时两者均不写入。
- Given 合法待审申请，When 审批通过或驳回成功，Then 写入对应 `m2.application.approved` 或 `m2.application.rejected` 事件；权限、状态或输入拒绝时不写事件。
- Given 审计事件插入失败，When 任一 G2 管理写事务执行，Then 对应业务更新回滚。
- Given 管理员查询事件，When 使用合法分页参数，Then 返回不超过 100 条、按 id 倒序且仅含六个约定字段的结果；未登录返回 401，非管理员返回 403。
- Given 管理员打开审计页面，When API 返回事件，Then 页面以文本展示时间、操作者 ID、动作和对象引用，不显示个人姓名、审批备注、密码或会话字段。
- Given 任意非 G2 页面读取或业务查看请求，When 请求结束，Then 不产生操作审计事件。

## 验证记录

- `tests/d/audit`、`tests/d/auth`、`tests/m2`：92 项通过。
- 全量 `pytest -q`：735 项通过，另有 5 个既有参数化子测试通过。
- `scripts/check_notes.py`：通过。
- Python 编译和相对依赖分支的 G2 范围/提交格式门禁通过。
- PR #69 已合入当前 `origin/main`；项目虚拟环境执行 `scripts/ci.py` 全部通过：Git 范围与提交格式、Note、Python 编译，以及全量行为测试（735 项通过，2 条依赖弃用警告）。
- 浏览器页面验收未在本地执行，留待 PR 人工审阅。

负责人确认 LOCAL-050 契约已完成协调；本规格不代替 PR 的平台检查或人工验收。
