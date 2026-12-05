# LOCAL-024：M2 申请人撤销待审申请

日期：2026-12-05。状态：已获实施授权。负责人：项目负责人（用户授权本轮补完剩余组件）。

## 背景与追踪

需求 ID：M2-R05。Issue：本地任务，无外部 Issue。相关 ADR：不涉及。前置任务：LOCAL-012 已接入教室申请及本人申请列表；无数据库迁移依赖。

用户于 2026-12-05 明确授权实现仓库剩余组件、可使用子代理，并要求每个组件单独创建 PR。本规格只覆盖 M2 申请人撤销待审申请；本人状态查询已存在，不重复实现。

## 范围与约束

- 为已登录申请人增加 `POST /m2/applications/{application_id}/cancel`。
- 仅申请人本人可操作，且仅 `PENDING_L1`、`PENDING_L2` 可撤销；成功转为现有 `CANCELLED` 状态并返回更新后的申请。
- 状态检查和更新在同一 `BEGIN IMMEDIATE` 事务中完成，更新语句包含申请人 ID 与允许状态条件。重复撤销或审批已结束的申请返回 `409`，不存在的申请返回 `404`，他人申请返回 `403`。
- `CANCELLED` 已是 V1 schema 支持的状态，且不属于教室时段占用状态；本任务不改共享 schema、不新增权限或依赖。
- 申请页仅对本人处于上述待审状态的记录显示撤销按钮；取消后刷新列表并显示结果。
- 不允许撤销 `APPROVED` 申请。批准后的取消涉及教室占用/M1 联动和时间边界，属于 M2-R06 后续契约范围。

## 候选方案

| 方案 | 收益 | 代价 | 是否推荐及原因 |
|---|---|---|---|
| A：仅允许待审申请转为现有 `CANCELLED` | 无迁移；复用已存在的状态和占用判断；不会覆盖审批决定 | 批准后的申请不能通过此接口取消 | 采用，符合“申请人撤销”范围，且避免擅定批准后占用恢复规则 |
| B：允许批准后申请人也取消 | 申请人可在整个借用周期前自主取消 | 必须另定可取消时间、占用释放及与 M1 的同步行为，超出本任务且 M2-R06 契约未确认 | 暂不采用，待跨组契约确认后另立组件 |
| C：新增撤销申请状态/审批流程 | 可记录复杂撤销审批过程 | 需要 schema、角色和新的审批规则；当前需求没有要求撤销审批 | 不采用，增加了本轮不需要的公共契约 |

AI 初始建议：方案 A。人的选择及授权依据：用户授权本轮实现剩余组件；现有 `CANCELLED` 状态与需求中的“允许状态撤销”支持方案 A，本规格将其限定为待审状态。

## 预计改动文件

- `app/m2/applications.py`：实现带所有权和状态条件的事务性撤销。
- `app/m2/router.py`：暴露撤销接口并映射统一 M2 错误响应。
- `web/assets/m2.js`：为本人待审记录显示撤销操作并刷新列表。
- `tests/m2/test_applications.py`、`tests/m2/test_pages.py`：覆盖成功、时段释放、他人隔离、已终结状态、重复请求和 OpenAPI 状态说明。
- `docs/requirements.md`：记录实现及 PR/验证证据。
- 本规格：记录范围、验收和实际结果。

## 验收标准

- Given 本人处于 `PENDING_L1` 或 `PENDING_L2` 的申请，When 调用撤销接口，Then 返回 `200`、状态变为 `CANCELLED`，且同房间同一时段可重新申请。
- Given 不属于当前申请人的申请，When 请求撤销，Then 返回 `403` 且申请状态保持不变。
- Given 不存在的申请，When 请求撤销，Then 返回 `404`。
- Given `APPROVED`、`REJECTED`、`REVOKED` 或已 `CANCELLED` 的申请，When 请求撤销，Then 返回 `409` 且状态保持不变。
- Given 申请人打开“我的申请”，When 列表包含待一级或待二级审批的本人申请，Then 显示撤销按钮；其他状态不显示。成功撤销后列表更新且显示反馈。
- Given 未登录或无 `room:apply` 权限的账号，When 请求撤销，Then 按现有 M2 认证与权限规则拒绝。
- Given 本分支提交并推送，When 检查变更范围和提交信息，Then 仅包含 G2/M2 责任组与该组件文档，且一个 push 只更新本组件分支。

## 验证与风险

计划运行 `python -m pytest tests/m2 -q` 与 `python scripts/ci.py`。主要风险是把“撤销”误解为批准后的占用取消；本任务明确限制为待审阶段，批准后的取消需要 M2-R06 契约。

## 实际结果

命令与输出摘要：`.venv\Scripts\python.exe -m pytest tests/m2 -q` → 25 passed；`node --check web/assets/m2.js` → 通过；`git diff --check` → 通过。提交后执行 `.venv\Scripts\python.exe scripts/ci.py` → 全部检查通过，655 passed。之后补充撤销接口 OpenAPI 说明，并在 `tests/m2/test_pages.py` 验证该公开契约。全仓 CI 中 Git 范围、Note、Python 编译均通过。测试报告含两条依赖包弃用警告，不影响结果。首次使用系统 Python 直接运行 pytest 时因 Windows 缺少 IANA 时区库而未启动测试；在未修改仓库依赖的本地虚拟环境补装 `tzdata` 后重跑通过。

PR：[PR #41](https://github.com/lyjlyjlyjly/campus-seat-reservation/pull/41)。GitHub CI 最新状态以 PR 检查页为准；人工浏览器验收待完成；人工验收人、日期、依据：待验收。
