# LOCAL-026：M1 预约与占用表正式迁移

本地任务，无外部 Issue。原始实现基线：`origin/main` 提交 `183b93a`。2026-12-05 为 PR 重建的分支基线：`origin/main` 提交 `3dc66e5`。依据本会话用户授权补齐未完成组件。任务归 G3 数据库迁移汇总；迁移范围涉及 G1 所有的预约表，实际合入前仍需 G1/G3 对 schema 评审。负责人：G3/项目负责人，待分配。

## 范围与约束

把已有的 `app/m1/sql/reservations.sql` 候选定义纳入正式迁移链，新增 V5，包含 `reservation`、`reservation_status_history`、`m1_room_opening_hours` 和 `m1_maintenance_hold`。不改写 V1–V4，不新增依赖，不改动 `app/m1/`、M1 API、种子或其他业务模块。

`seat_id` 暂保留正整数检查，不增加外键：D-R03 尚无座位表或已确认的座位键。`m1_maintenance_hold.order_id` 保留现有不透明正整数引用，不增加 M3 工单外键：M3→M1 写回契约仍未冻结。该迁移只安装表结构，不回填业务记录、不创建预约或占用。

方案 A：将现有候选 SQL 原样归档为一个 V5，和完整 M1 schema 一次安装。好处是 V1–V4 不变，已有代码所需的表一次可用；代价是 seat/order 引用保持弱约束，必须等相关契约确认后另行演进。

方案 B：等待 D-R03 与 M3→M1 契约完全冻结后，再统一设计所有外键并发布迁移。好处是可以一次确定更强关系；代价是阻止不依赖座位外键的预约、开放时段和维修占用表进入正式初始化。

依据当前授权和已有 M1 候选 schema，先实施方案 A；它不宣告 seat/order 契约已获相关组批准。任何增加外键、修改字段或回填策略的变化都需先获得 G1/G3 及受影响组同意。

## 预计文件

- `database/migrations/V5__m1_reservations.sql`
- `database/migrations/README.md`、`database/README.md`
- `README.md`、`docs/architecture.md`
- `docs/m3/INTEGRATION.md`
- `tests/m3/conftest.py`、`tests/m3/test_schema.py`、`tests/m3/test_m1_reservation_migration.py`（只验证正式迁移链与 schema）
- `docs/specs/LOCAL-026-m1-formal-migration.md`

## Given–When–Then 验收

- Given 空 SQLite 文件，When 运行正式 bootstrap，Then 连续应用 V1–V5，预约、预约历史、开放时段和维修占用表存在，版本为 5。
- Given 已运行 V1–V4 且含虚构用户、房间、申请及报修记录，When 执行 V5，Then 旧表数据完整保留，新增表为空且可用。
- Given 有有效用户和正 `seat_id`，When 写入有效预约及状态历史，Then 可保存；不存在用户、非正座位 ID、非法状态或结束不晚于开始时，Then 数据库拒绝写入且不留下部分记录。
- Given 有效房间，When 写入合法开放时段或维修占用，Then 可保存；无效房间、越界星期/小时、关闭早于开放时或非正工单引用，Then 数据库拒绝写入。
- Given V5 已执行并有旧表和预约数据，When 再次运行 bootstrap，Then 版本仍为 5、schema 不重复创建且记录保持不变。

## 验证状态

验证日期：2026-12-05。

- `python -m pytest tests/m3/test_m1_reservation_migration.py -q`：3 passed。
- `python -m pytest tests/m3 -q`：460 passed。输出 1 条既有 `StarletteDeprecationWarning`（`httpx` 与 `starlette.testclient` 的弃用提示），未影响结果。
- 未运行 `python scripts/ci.py`；本轮仅验证 G3 迁移与 M3 测试范围。

迁移上线前仍需 G1/G3 schema 评审；D-R03 座位适配器和 M3 回写契约未包含在本任务内，因此不能据此宣称 M1 可预约 API 已在默认应用中可用。

2026-12-05 PR 分支重建：将原候选提交 `56e1034` cherry-pick 到以 `3dc66e5` 为基线的 `m3/local-026-m1-reservation-migration-repair`，新提交为 `284869f`；V5 SQL blob 保持一致。本节前述 pytest 结果来自原候选分支，本次重建后未在本机重跑。PR [#46](https://github.com/lyjlyjlyjly/campus-seat-reservation/pull/46) 初始 head `f4966f1` 的 push 与 PR CI 均通过；记录更新后的最新 head 状态以 PR 检查页为准。G1/G3 schema 评审及迁移顺序确认仍待完成。
