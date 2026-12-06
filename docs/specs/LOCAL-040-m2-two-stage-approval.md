# LOCAL-040：M2 二级审批

日期：2026-12-06。责任组：G2。无外部 Issue，使用本地任务编号 LOCAL-040。用户已授权代理人实现剩余组件并自行定义所需接口。

需求：[M2-R03](../requirements.md)。基础行为见 [G2-LOCAL-002](G2-LOCAL-002-room-application.md)。

## 范围与约束

- 完成 M2-R03 尚未实现的二级审批：PENDING_L1 经批准进入 PENDING_L2，PENDING_L2 经批准进入 APPROVED。
- 一级或二级拒绝均进入 REJECTED，必须提供申请人可读理由；终态不可重复审批。
- 两个阶段都使用现有 `room:approve` 权限和现有 approve/reject API，不新增角色、权限码、状态名、表或依赖。
- 通过一级审批的账号不能再审批同一申请的二级；二级操作必须来自另一账号。被授权的审批账号可处理任一当前阶段，需求没有定义不同阶段的不同角色。
- 两个待审状态都占用房间时段，申请人可在任一待审状态撤销；拒绝或撤销后释放时段。
- `decided_by` 和 `decision_note` 继续表示最近一次处理。完整审批事件历史由 D-R05 审计需求处理，本任务不声称实现审计。
- 不改共享 schema，不调用 M1，也不增加审批通知。

## 候选方案

| 方案 | 做法 | 取舍 |
|---|---|---|
| A：沿用现有状态与权限（采用） | 用既有 PENDING_L1/PENDING_L2 状态和 `room:approve`；一级批准转 PENDING_L2，另一账号完成二级，任一级可拒绝 | 与 V1 已有状态 CHECK、时段占用规则及权限契约一致；无跨组 schema 变更；完整事件审计仍由 D-R05 负责 |
| B：按级别建立独立权限与审批事件表 | 增加分级权限码、历史表和管理配置，再让每级角色分别处理 | 能固定不同级别的角色并保留全部审批历史，但当前需求没有规定角色映射，且需 G3 共享迁移与 D-R02 契约评审；不能由 G2 单方面决定 |

采用 A，依据为用户授权代理人自行补齐组件，以及需求基线未定义分级角色；本 PR 不变更公共权限与 schema。

## API 与状态约定

- `POST /m2/applications/{id}/approve`：PENDING_L1 → PENDING_L2；PENDING_L2 → APPROVED。
- `POST /m2/applications/{id}/reject`：PENDING_L1 或 PENDING_L2 → REJECTED，`note` 必填。
- `GET /m2/applications/pending` 返回 PENDING_L1 与 PENDING_L2；响应保持现有结构并呈现当前状态。
- 二级动作由与 `decided_by` 不同的 `room:approve` 用户执行；否则返回 409 且记录不变。
- 通过第一阶段仍占用房间；REJECTED、CANCELLED、REVOKED 不占用。操作仍在 `BEGIN IMMEDIATE` 内以状态条件更新防止并发重复流转。

## 预计文件

- `app/m2/applications.py`、`app/m2/router.py`
- `web/templates/m2-approve.html`、`web/assets/m2.js`
- `tests/m2/test_applications.py`、`tests/m2/test_pages.py`
- `docs/specs/G2-LOCAL-002-room-application.md`、`docs/requirements.md`、本文

## Given–When–Then 验收

- Given PENDING_L1 申请和有 `room:approve` 权限的审批人，When 批准，Then 返回 PENDING_L2，房间时段仍被占用且申请显示在待审列表。
- Given PENDING_L2 申请和不同的审批账号，When 批准，Then 返回 APPROVED，记录最后审批人且不再出现在待审列表。
- Given PENDING_L2 申请由账号 A 完成一级批准，When 账号 A 再次批准或驳回，Then 返回 409 且申请保持 PENDING_L2。
- Given PENDING_L2 申请没有一级审批人记录，When 任一账号尝试二级审批，Then 返回 409 且不越级流转。
- Given PENDING_L1 或 PENDING_L2 申请，When 有审批权限者提供驳回理由，Then 进入 REJECTED、保存理由并释放时段；缺少理由时返回 422 且状态不变。
- Given 已 APPROVED、REJECTED 或 CANCELLED 的申请，When 再次批准或驳回，Then 返回 409 且数据不变。
- Given 无 `room:approve` 权限或未登录用户，When 访问待审列表或执行审批，Then 返回 403 或 401 且数据不变。
- Given PENDING_L1 与 PENDING_L2 申请各一条，When 审批人读取待审列表，Then 两条都出现并能识别当前阶段。

## 验证与未完成事项

- `python -m pytest tests/m2 -q`：46 passed，1 条现有 Starlette/httpx 弃用警告。
- `node --check web/assets/m2.js`、`git diff --check`：通过。
- `python scripts/ci.py`：Git 范围、Note、Python 编译检查通过；703 passed，1 条现有 Starlette/httpx 弃用警告。
- 本组件不更改 D-R05 审计范围；在审计组件合入前，`decided_by` 和 `decision_note` 仅代表最后阶段，不能查询完整的逐级历史。
- PR 当前待人工评审；演示账号和浏览器实点仍需在 PR CI 之外完成。
