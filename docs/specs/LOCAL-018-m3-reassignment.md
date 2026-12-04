# LOCAL-018：重新指派尚未开始维修的工单

日期：2026-12-04。需求：M3-R03（重新派单子范围）。Issue：未创建，本地任务编号 LOCAL-018。状态：实现、本地行为验证及全仓 CI 完成，待推送、PR CI 与评审。负责人：用户（项目负责人）。

## 背景与授权

PR #32 已于 2026-12-04 合入 `main`，M3 正式工单表现已由 V2 迁移提供。需求追踪与 [M3 整合交接](../m3/INTEGRATION.md) 将重新派单列为未实现能力。原手动派单规格明确不包含重新派单，且当前 `POST /m3/work-orders/{order_id}/assign` 只接受 `REPORTED` 工单。

用户此前明确授权继续实现 M3 剩余逻辑，并要求一次完成一个功能、逐项推送。本任务限于 M3 模块内维修开始前的重新指派，不改状态名、权限码、共享 schema 或跨模块接口。

## 范围与约束

- 增加独立的 `POST /m3/work-orders/{order_id}/reassign`，不改变既有 `/assign` 的 `REPORTED → ASSIGNED` 行为。
- 仅 ACTIVE 且具有 `repair:assign` 的操作员可重新指派；目标维修人员继续使用现有资格规则：ACTIVE、具有 `repairer` 角色且拥有 `repair:start`。
- 仅允许 `ASSIGNED` 工单重新指派；`IN_REPAIR` 和其他状态返回冲突，不更改任何字段。
- 成功后状态保持 `ASSIGNED`，更新当前 `assigned_to`、`assigned_by`、`assigned_at` 和 `updated_at`，`started_at` 保持 NULL。目标与当前受理人相同时拒绝且不写入。
- 在 `BEGIN IMMEDIATE` 中复核操作者、工单状态、目标资格并执行带状态条件的更新；检查 rowcount，提交后才返回。
- 在管理派单页中，当筛选 `ASSIGNED` 队列时允许选择工单并重新指派；`REPORTED` 仍执行原派单，`IN_REPAIR` 不提供变更入口。
- 不新增授权码、角色映射、数据库迁移或 assignment history 表；旧指派人和时间会被当前值覆盖。D-R05 审计历史另行处理。
- 真实 G2 权限种子及登录仍待集成；本批沿用模块现有 `repair:assign` 与人员资格逻辑，不宣称真实账号链已验收。

## 候选方案

| 方案 | 收益 | 代价 | 结论 |
|---|---|---|---|
| A：新增 `/reassign`，只处理 `ASSIGNED`；保留 `/assign` 原语义 | 派单与重新派单意图清楚；已有重复派单的 409 语义不变；不引入状态或 schema 变化 | 增加一个 M3 API 路径和页面操作分支 | 采用，范围最小且兼容既有调用方 |
| B：让 `/assign` 同时接受 `REPORTED` 和 `ASSIGNED` | API 路径较少 | 改写原规格中“已派单重复提交返回 409”的行为，难以区分重复提交与有意改派 | 不采用，可能让网络重试意外覆盖当前受理人 |
| C：新增派单历史表并记录每次分配 | 可保留完整指派轨迹 | 需要 V3 迁移、读写模型和审计查询，扩展到共享 schema 与 D-R05 | 本批不采用；当前字段仅表达最近一次指派 |

AI 初始建议及人的选择：方案 A；用户此前的逐项 M3 实现授权覆盖本任务。跨组权限映射仍未获批准，本任务不修改该契约。

## 预计改动文件

- `app/m3/router.py`、`app/m3/service.py`、`app/m3/repository.py`：新增独立重新派单入口、事务校验及条件更新。
- `web/templates/m3/dispatch.html`、`web/assets/m3/dispatch.js`：为 `ASSIGNED` 管理队列提供重新指派表单与结果反馈。
- `tests/m3/test_assignment.py`、`tests/m3/dispatch_page.test.cjs`：覆盖成功、拒绝、并发/冲突和页面行为。
- `docs/m3/INTEGRATION.md`、`docs/requirements.md`、本 spec：更新功能状态、边界和验证证据。

## Given–When–Then 验收

| Given | When | Then |
|---|---|---|
| ACTIVE 操作者具有 `repair:assign`，工单为 `ASSIGNED`，目标为另一名合法维修人员 | 提交重新指派 | 返回 200；工单仍为 `ASSIGNED`，受理人和服务端指派人/时间更新，`started_at` 仍为空，其他业务字段不变 |
| 操作者无 `repair:assign` 或已失效 | 重新指派已知或未知工单 | 按现有顺序返回 403/401，不泄漏工单存在性，数据库不变 |
| 目标不存在、失效、缺少 `repairer` 角色或缺少 `repair:start` | 重新指派 | 返回 422，原工单所有字段不变 |
| 工单为 `REPORTED`、`IN_REPAIR` 或目标与当前受理人相同 | 重新指派 | 返回 409，不更新指派人、操作者、时间及其他字段 |
| 两个管理员并发重新指派同一工单 | 两个独立连接提交不同目标 | `BEGIN IMMEDIATE` 串行复核和更新；成功事务按提交顺序生效，受理人、操作者和时间始终来自同一次更新，不出现部分写入；真实锁超时按既有错误映射返回 |
| 管理页加载 `ASSIGNED` 队列、候选为空、请求失败或结果不明 | 查看/操作重新指派 | 只对有效的已派单工单开放操作；显示明确状态；权限错误清除私有数据；未知结果不自动重发 |
| 管理页加载 `REPORTED` 或 `IN_REPAIR` 队列 | 选择工单 | `REPORTED` 继续走原派单；`IN_REPAIR` 不显示重新指派操作 |

## 验证计划与风险

运行新增 M3 API/页面行为用例、完整 M3 测试及仓库 CI；检查 `git diff --check` 和 Git 单模块门禁。主要限制是现有 `repair_order` 只保存当前分配，重新指派会覆盖旧操作者/时间；完整历史留给后续已延期的审计范围，不在本批伪称可追溯。

## 实际验证

验证日期：2026-12-04。

- `.venv\Scripts\python.exe -m pytest tests\m3\test_assignment.py -q`：67 passed，1 条既有 Starlette/httpx 弃用警告。
- `.venv\Scripts\python.exe -m pytest -q`：519 passed、5 subtests passed，1 条同类弃用警告。
- `node --test tests\m3\assigned_page.test.cjs tests\m3\dispatch_page.test.cjs tests\m3\order_pages.test.cjs tests\m3\report_page.test.cjs`：35 passed。
- `scripts/check_notes.py`、`git diff --check`：通过。
- `.venv\Scripts\python.exe scripts\ci.py`：通过；模块/Conventional Commits 门禁、Note、Python 编译和全仓 519 项测试均通过，1 条既有 Starlette/httpx 弃用警告。
- 远端 PR CI、跨组评审、真实共享账号与浏览器验收：待完成。
