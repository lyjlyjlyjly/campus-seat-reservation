# LOCAL-047：M3 派单与维修超时升级记录

日期：2026-12-06。需求：M3-R04。责任组：G3。无外部 Issue，使用本地任务编号 LOCAL-047。用户已授权按组件实现并分别创建 PR；用户已确认派单默认 24 小时、维修默认 72 小时且可配置，每种阶段只记录一次升级事件，不重派、不通知，并采用幂等 CLI 和 systemd timer。

## 范围与约束

- 本 PR 仅交付 G3 的 V11 schema 与迁移兼容测试。V11 为每张工单的派单超时、维修超时分别提供至多一条可追溯事件，保存实际阈值、阶段开始时间、截止时间和记录时间。
- 后续独立 M3 PR 实现可配置扫描、管理端查询、幂等 CLI 与 systemd timer；这些行为在本 PR 合入并完成所需跨组 schema 评审后开始。
- 默认阈值为派单 24 小时、维修 72 小时。处理只记录升级事件，不重派、不发通知。
- 不改写 V1–V10，不更改 `repair_order` 状态流转，不新增权限、第三方依赖、后台服务或其他组业务逻辑。
- `database/` 和 M3 迁移测试由 G3 负责；`tests/d/spaces/` 在仓库门禁中归 G3，本 PR 仅使其完整迁移版本断言跟随正式迁移链。
- 新表是共享 schema 变更，PR 需要另一组成员实际评审；不得以本地授权替代跨组评审或填写他人审批。

## 候选方案

| 方案 | 做法 | 取舍 |
|---|---|---|
| A：独立升级事件表（采用） | 新增 `repair_order_escalation`，以工单和阶段唯一约束去重，并保存当次阈值和时间点 | 保留可追溯事件，不混入工单状态；需要新增 V11 及共享 schema 评审 |
| B：在 `repair_order` 增加阶段升级时间/布尔字段 | 直接在工单行记录是否升级及发生时间 | 表面改动较少，但两阶段状态耦合工单行，难以表达每次实际阈值，也让审计记录依赖覆盖更新 |

选择方案 A。每张工单的 `ASSIGNMENT_TIMEOUT` 与 `REPAIR_TIMEOUT` 各最多记录一次；已记录的审计行通过外键限制工单删除。

## 预计文件

- `database/migrations/V11__m3_repair_order_escalations.sql`
- `database/migrations/README.md`、`database/README.md`
- `tests/m3/test_schema.py`、`tests/m3/conftest.py`、`tests/m3/test_m1_reservation_migration.py`
- `tests/d/spaces/test_d_r03.py`、`tests/test_bootstrap.py`
- `docs/requirements.md`、`docs/architecture.md`、`docs/m3/INTEGRATION.md`
- 本规格

## Given–When–Then 验收

- Given 空 SQLite 数据库，When 执行完整初始化，Then 版本为 11，`repair_order_escalation` 与时间索引存在且表中没有业务事件。
- Given V10 数据库含已派单工单，When 执行 V11，Then 版本升为 11，工单字段保持不变、外键有效，升级事件表初始为空。
- Given 一张工单，When 为两个阶段分别记录事件，Then 两种阶段均可追溯；When 重复记录同一阶段，Then 唯一约束拒绝重复事件。
- Given 事件引用不存在的工单、非法阶段或非正整数阈值，When 写入，Then SQLite 拒绝写入。
- Given V11 已应用且存在事件，When 重复执行初始化，Then 版本、工单和事件数据均保持不变。
- Given 正式迁移链新增 V11，When 执行 D-R03 全量迁移与种子测试，Then 预期版本从迁移目录读取，V8 专项升级起点仍明确为 8。

## PR 顺序与验证

本 PR 只交付迁移、schema 行为测试和受影响文档。待 PR 合入及另一组完成实际 schema 评审后，另开单组 M3 分支实现阈值扫描、管理查询、CLI 和 systemd timer；M3-R04 在行为 PR 合入前仍属于部分实现。

### 实际验证（2026-12-06）

- `python -m pytest tests/m3/test_schema.py tests/m3/test_m1_reservation_migration.py tests/d/spaces/test_d_r03.py tests/test_bootstrap.py -q`：120 passed，2 条现有依赖弃用警告。
- `python -m pytest tests/d/spaces -q`：7 passed，2 条现有依赖弃用警告。
- `python scripts/ci.py`：通过责任组/Conventional Commits、Notes、Python 编译及全仓行为测试；715 passed，耗时 162.55 秒，保留 2 条现有依赖弃用警告。
- GitHub PR CI、跨组评审、真实主机部署和人工验收：待完成；不得将未完成项标成完成。

### 合入后状态（2026-12-06）

- PR #66 已合入 `main`，两项 GitHub CI 检查通过；读取到的 PR review 列表为空，因此独立跨组 schema review 仍未记录。
- 扫描、管理员查询、CLI 与 systemd timer 模板由后续任务 [LOCAL-049](LOCAL-049-m3-timeout-escalation-processing.md) 实现，不属于本规格的 V11 schema PR。
