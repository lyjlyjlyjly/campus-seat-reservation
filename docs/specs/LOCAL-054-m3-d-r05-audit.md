# LOCAL-054：M3 派单操作接入 D-R05 审计

日期：2026-12-06。需求：D-R05、M3-R02。责任组：G3。Issue：未创建，使用本地任务编号 LOCAL-054。项目负责人已在 [LOCAL-050](LOCAL-050-d-r05-audit-contract.md) 记录 2026-12-06 的确认：D-R05 契约已完成协调并授权按该方案实施。本任务在独立 worktree `F:\gitlab\campus-seat-integration-local054-m3-d-r05-audit`、分支 `m3/local-054-d-r05-audit`，基线为 PR #70 合并提交 `f10635d`（PR head `3271adc` 已是其祖先）。项目负责人复核确认 G3 与 G1 无代码依赖，可各自按单组 PR 推进；G1 PR #71 已创建并保持独立，本任务已作为 G3 独立 PR #72 提交审阅；PR #72 首轮远端 CI 两项检查通过，人工审阅待完成。

## 范围与约束

- 仅为 M3 工单**初次派单**和**重新派单**调用既有 `app.d.audit.record_event(connection, actor_user_id, action_code, object_type, object_id)`。
- 初次派单固定动作码 `m3.work_order.assigned`；重新派单固定动作码 `m3.work_order.reassigned`；对象类型固定为 `work_order`，对象 ID 为工单 ID，操作者取已认证且经业务层复核的当前用户 ID。
- 审计插入与工单更新共用同一 SQLite 连接和事务。权限、对象、状态、维修人员资格或条件更新校验失败时不写审计事件；事件插入失败时回滚工单更新。
- 不改变 LOCAL-050 契约、V12 schema、认证/RBAC、M3 状态规则、其他 M3 写操作或任何其他责任组代码；不记录受理人、旧值/新值或工单内容等额外载荷。
- PR #70 已合入；本分支以其合并提交为基线。G3 实现不依赖 G1 PR #71 的代码，可独立提交为单组 PR；PR 人工审阅状态以远端记录为准。

## 候选方案

| 方案 | 做法 | 取舍 |
|---|---|---|
| A（采用）：在 M3 service 写事务内显式调用 `record_event` | 条件更新成功并读取结果后、连接上下文提交前追加固定事件 | 与工单更新原子提交；业务验证失败不调用；改动集中于 M3 服务层 |
| B：在 HTTP 路由返回成功后另开连接写事件 | 先完成派单，再单独追加事件 | 事件失败时业务已提交，违反 LOCAL-050 同成同败要求 |
| C：按请求路径自动审计 | 中间件根据响应推断动作 | 难以安全确定对象 ID 与真实事务结果，可能为已回滚操作留下事件 |

## 预计文件

- `app/m3/service.py`：初次派单和重新派单成功路径调用公共审计函数。
- `tests/m3/test_assignment.py`：断言两个成功动作各产生一条正确事件；拒绝路径无事件；审计插入失败时订单与事件均未提交。
- `docs/specs/LOCAL-054-m3-d-r05-audit.md`：范围、验收和实际验证记录。
- `docs/requirements.md`、`docs/architecture.md`、`docs/m3/INTEGRATION.md`：同步 M3 调用接入状态及前置 PR #70 依赖。

## Given–When–Then 验收

| Given | When | Then |
|---|---|---|
| 当前用户具备 `repair:assign`，工单为 `REPORTED` 且目标维修人员有效 | 对工单初次派单 | 工单更新为 `ASSIGNED`，同一事务恰好新增一条 `m3.work_order.assigned` 事件，`actor_user_id` 为当前用户，`object_type='work_order'`、`object_id` 为该工单 ID，时间为 UTC |
| 当前用户具备 `repair:assign`，工单为 `ASSIGNED`、尚未开始且目标维修人员有效 | 对工单重新派单 | 工单受理人更新，同一事务恰好新增一条 `m3.work_order.reassigned` 事件，操作者和对象引用正确 |
| 权限不足、工单不可见/不存在、工单状态不允许操作、目标无资格或请求无效 | 派单或重新派单 | 请求按原业务契约拒绝，工单不变，审计事件数不变 |
| `operation_audit_event` 对相应动作拒绝 INSERT（用隔离测试库触发器制造真实 SQL 失败） | 执行派单或重新派单 | 请求失败；工单各字段回滚且无审计事件，不向客户端泄露 SQL/触发器错误 |

## 实际验证

- Python 3.10 项目虚拟环境：`tests/m3/test_assignment.py -q`，70 passed；覆盖派单/重新派单成功事件、拒绝无事件、审计插入失败回滚，以及业务 COMMIT 失败时审计事件同步回滚。
- Python 3.10 项目虚拟环境：`tests/m3 -q`，479 passed，2 条 FastAPI/Starlette 依赖弃用警告；运行时间 111.17 秒。
- `git diff --check`：通过。
- 初次使用系统 Python 3.10.0 时未找到 pytest；改用已有项目虚拟环境运行，没有安装或修改依赖。
- 完整 `scripts/ci.py`：738 passed，2 条 FastAPI/Starlette 依赖弃用警告，206.50 秒；Git 范围门禁、Note 检查、模块编译和 CI 其余检查均通过。
- PR #70 的平台 CI、评审和合并由负责人核实（合并提交 `f10635d`）。本任务不做真实账号/浏览器验收；PR #72 首轮远端 CI 两项检查通过，人工审阅待完成。
