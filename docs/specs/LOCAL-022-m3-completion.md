# LOCAL-022：M3 维修完工提交

日期：2026-12-05。需求：M3-R03（状态流转首阶段的完工部分）。Issue：未创建，本地任务编号 LOCAL-022。状态：实现与本地验证完成，待 PR CI、G2/迁移评审与真实账号人工验收。负责人：用户（G3）。

## 背景与授权

main 的 M3 工单只能从 `REPORTED` 派单到 `ASSIGNED`、再开始维修到 `IN_REPAIR`。维修人员完成后没有提交入口，工单永久停在 `IN_REPAIR`，报修人无法进入后续验收；M3-R03 的完工部分和 M3-R05 的前置状态因此缺失。

用户要求逐项补齐 M3 功能并逐项提交。本任务只增加“维修人员提交完工”这一状态推进，不实现报修人验收、驳回、评价，也不写回 M1 座位状态。完工复用既有 `repair:start` 权限并要求实际受理人，不新增权限 code 或角色映射，避免再次扩大共享授权契约。

## 范围与约束

- 新增 `database/migrations/V4__m3_repair_completion.sql`。SQLite 无法就地扩展 CHECK，按官方建议重建 `repair_order`：新增 `PENDING_ACCEPTANCE`、`DONE` 状态与 `completed_at`、`accepted_at`、`rating` 列，原行逐列复制。
- 本批只开放 `IN_REPAIR → PENDING_ACCEPTANCE`；`DONE`、`accepted_at`、`rating` 仅作为后续验收的 schema 预留，状态规则仍视为不可达。
- 新增 `POST /m3/work-orders/{order_id}/complete`，请求体必须为空 JSON 对象 `{}`。事务内复核 ACTIVE 身份、`repair:start` 权限、实际受理人、当前状态，再执行带 `status='IN_REPAIR' AND assigned_to=?` 条件的 UPDATE 并检查 rowcount。
- 本人受理列表增加 `completed_at` 与 `can_complete`；页面为 `IN_REPAIR` 且具备权限的行提供“提交完工”按钮，成功后进入“待验收”。筛选新增 `PENDING_ACCEPTANCE`。
- 不修改 V1/V2/V3、`seed.sql`、既有派单/开始逻辑或其他模块；不新增验收、评价或 M1 写回接口。
- 同步需求基线、架构、迁移说明、M3 交接与 README；本 spec 记录实际验证。

## 候选方案

| 方案 | 收益 | 代价 | 结论 |
|---|---|---|---|
| A：新增 V4 重建表并增加完工状态 | 已提交迁移不改写；旧库自动升级；新列与约束集中在一个版本 | 需重建表、重建索引并接受共享迁移评审 | 采用 |
| B：修改 V2 的 CHECK 与列 | 文件数少 | 违反“已提交迁移不改写”，旧库无法升级 | 不采用 |
| C：运行时 `ALTER TABLE` 或应用层补状态 | 无需迁移 | 隐式改 schema、重复执行难控，绕过初始化边界 | 不采用 |

## 预计改动文件

- `database/migrations/V4__m3_repair_completion.sql`
- `app/m3/state_rules.py`、`repository.py`、`service.py`、`router.py`、`errors.py`
- `web/assets/m3/assigned.js`、`web/assets/m3/orders.js`、`web/templates/m3/assigned.html`
- `tests/m3/conftest.py`、`test_schema.py`、`test_state_rules.py`、`test_start_repair.py`、`test_repository.py`、`test_order_queries.py`、`assigned_page.test.cjs`
- `docs/requirements.md`、`docs/architecture.md`、`docs/m3/INTEGRATION.md`、`database/README.md`、`database/migrations/README.md`、`README.md`
- 本 spec

## Given–When–Then 验收

| Given | When | Then |
|---|---|---|
| 仅有 V1–V3 的旧库，含 `IN_REPAIR` 工单 | 执行 `python -m app.bootstrap` | 升级到 `user_version=4`；原工单各已有字段不变，`completed_at`/`accepted_at`/`rating` 为 NULL，三个索引重建 |
| 已完成 V4 的数据库 | 再次初始化 | 版本保持 4，工单与共享数据不变 |
| `maint01` 等实际受理人且具备 `repair:start` | 对 `IN_REPAIR` 工单提交空 JSON | 状态改为 `PENDING_ACCEPTANCE`，`completed_at` 与 `updated_at` 为同一服务端 UTC 秒值，派单与开始字段保留 |
| 同一工单再次提交完工 | 重复请求 | 409，`completed_at` 不被覆盖，其他数据不变 |
| 非受理人、无 `repair:start`、或非 `IN_REPAIR` 工单 | 提交完工 | 分别返回 403 或 409，工单不变；事务内撤权/禁用时同样拒绝 |
| 请求体含状态、时间或身份字段 | 提交完工 | 422，提示只接受空 JSON 对象，不回显输入 |
| 本人在 `IN_REPAIR` 工单 | 查询 `/m3/work-orders/assigned` | 返回 `completed_at` 和 `can_complete`；无权限时 `can_complete=false`，页面不显示完工按钮 |

## 验证计划与风险

运行 `pytest tests/m3`、`tests/m1/test_m3_integration.py`、`tests/d/auth`、Node 页面测试与 `scripts/ci.py`。主要风险：V4 重建表需由迁移负责人评审；`DONE`/评价列虽已建但本批不开放，不能据此宣称 M3-R05 完成；真实账号登录与浏览器验收仍需单独执行。

## 实际验证

验证日期：2026-12-05。

- `python -m pytest tests/m3 -q`：399 passed（含新增完工、V3→V4 升级与约束测试）。
- `node --test tests/m3/assigned_page.test.cjs`：12 passed。
- 未执行：真实账号登录联调、浏览器人工验收、G2/迁移负责人评审。
