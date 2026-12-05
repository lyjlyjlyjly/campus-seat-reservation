# LOCAL-023：M3 报修人验收、驳回与评价

日期：2026-12-05。需求：M3-R05（验收与评价；此前延期 R1）。Issue：未创建，本地任务编号 LOCAL-023。状态：实现与本地验证完成，待 PR CI、G2/迁移评审与真实账号人工验收。负责人：用户（G3）。

## 背景与授权

LOCAL-022 已让实际受理人把 `IN_REPAIR` 工单提交为 `PENDING_ACCEPTANCE`，V4 也建好了 `DONE`、`accepted_at` 与 `rating`；但报修人没有验收或驳回入口，工单无法结束，也无法退回返修。M3-R05 因此仍是空项。

用户要求逐项补齐 M3 功能并逐项提交。本任务只增加报修人对**本人待验收工单**的验收通过（可选 1–5 星评价）与驳回返修，不实现超时升级（M3-R04）、座位下架/恢复（M3-R06）或任何 M1 写回。

## 范围与约束

- 状态规则新增 `PENDING_ACCEPTANCE → DONE` 与 `PENDING_ACCEPTANCE → IN_REPAIR`；`DONE` 为终态，不允许再次流转。不需要新迁移，V4 的 CHECK 已允许 `DONE`、验收时间和 1–5 星评价。
- 新增 `POST /m3/work-orders/{order_id}/accept`，请求体为 JSON 对象，可选 `rating`（严格 1–5 整数，省略或 `null` 表示不评价）；新增 `POST /m3/work-orders/{order_id}/reject`，请求体必须为空 JSON 对象 `{}`。
- 两个动作都要求 ACTIVE 身份、`repair:report` 权限，并在事务内确认 `reporter_id` 为当前用户；管理员或其他用户不能代替报修人验收。动作前使用 `BEGIN IMMEDIATE`，随后带 `status='PENDING_ACCEPTANCE' AND reporter_id=?` 条件 UPDATE 并检查 rowcount。
- 验收写入同一个服务端 UTC 秒值到 `accepted_at` 与 `updated_at`，保留 `completed_at`、派单与开始字段；驳回清空 `completed_at`/`accepted_at`/`rating`，保留 `started_at` 与派单字段，使维修人可再次提交完工。
- 详情响应增加只读的 `can_accept`/`can_reject` 布尔值：仅当当前查看者是报修人、工单为待验收且仍有 `repair:report` 时为 `true`；不授予正文读取权，也不作为后续写操作的授权依据。
- 工单详情页在允许时显示星级选择、“验收通过”和“驳回返修”；成功后重新加载详情，4xx 显示服务端消息，结果不明时不自动重试。
- 不修改 V1–V4、`seed.sql`、派单/开始/完工逻辑或其他模块；不新增权限 code 或角色映射。

## 候选方案

| 方案 | 收益 | 代价 | 结论 |
|---|---|---|---|
| A：复用 `repair:report` + 报修人对象校验，状态规则扩展两个转换 | 不扩大共享授权契约；与创建报修的岗位一致 | 报修人失去 `repair:report` 后不能验收 | 采用 |
| B：新增 `repair:accept` 权限 | 可独立授权 | 需新迁移与三组公共契约评审，超出本项范围 | 不采用 |
| C：管理员代验收 | 处理僵局方便 | 违背“报修人验收、他人不可验收”的验收条件 | 不采用 |

## 预计改动文件

- `app/m3/state_rules.py`、`models.py`、`repository.py`、`service.py`、`router.py`、`errors.py`
- `web/assets/m3/orders.js`、`orders.css`、`web/templates/m3/order-detail.html`
- `tests/m3/test_acceptance.py`（新增）、`test_state_rules.py`、`test_order_queries.py`、`test_start_repair.py`、`order_pages.test.cjs`
- `docs/requirements.md`、`docs/architecture.md`、`docs/m3/INTEGRATION.md`、`README.md`、`web/templates/index.html`
- 本 spec

## Given–When–Then 验收

| Given | When | Then |
|---|---|---|
| 报修人持有待验收工单且仍有 `repair:report` | 提交 `{"rating":5}` 验收 | 状态变为 `DONE`，`accepted_at` 与 `updated_at` 为同一 UTC 秒值，`rating=5`，完工、派单与开始字段保留 |
| 同上 | 提交 `{}` 或 `{"rating":null}` | 验收成功，`rating` 为 NULL |
| 报修人持有待验收工单 | 提交空 JSON 驳回 | 状态回到 `IN_REPAIR`，`completed_at`/`accepted_at`/`rating` 清空，`started_at` 保留；维修人可再次提交完工 |
| 同一工单重复验收或驳回 | 再次请求 | 409，行数据不变 |
| 非报修人（含管理员）或无 `repair:report` 的账号 | 验收/驳回 | 403，行数据不变；事务内撤权或禁用时同样拒绝 |
| 验收请求的 `rating` 为 0、6、小数、布尔、数字字符串，或包含额外字段 | 提交请求 | 422，提示 1–5 整数或仅允许 `rating`，不回显输入 |
| 驳回请求非空 JSON 或含任意字段 | 提交请求 | 422，提示只接受空 JSON 对象，不回显输入 |
| 待验收工单的详情 | 报修人 / 他人 / 管理员查看 | 报修人 `can_accept=can_reject=true`；他人为 `false`（或按权限不可见）；管理员可查看详情但不能验收 |
| 验收/驳回的 UPDATE 或 COMMIT 失败 | 执行请求 | 事务回滚，返回 409/500，不泄露 SQL；行数据与原值一致 |

## 验证计划与风险

运行 `pytest tests/m3`、Node 四个页面测试与 `scripts/ci.py`。主要风险：验收权限复用 `repair:report` 需在公共契约评审中确认；真实账号的完整报修→派单→维修→验收流程、浏览器交互与并发验收仍未执行，不能据此宣称 M3 全部验收完成。

## 实际验证

验证日期：2026-12-05。

- `python -m pytest tests/m3 -q`：457 passed（含新增验收/驳回、权限、事务回滚与页面行为相关断言）。
- `node --test tests/m3/*.test.cjs`：43 passed。
- 未执行：真实账号登录联调、浏览器人工验收、G2/迁移负责人评审、`scripts/ci.py` 全量（本地 Git 历史存在跨组提交，策略检查仍会拦截）。
