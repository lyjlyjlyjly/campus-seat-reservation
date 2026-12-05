# LOCAL-032：M1 整教室占用正式迁移

日期：2026-12-05。状态：PR #52 已通过两项 CI 检查；待 G1/G2 schema 评审及人工合并。责任范围：G3（数据库迁移）。无外部 Issue。用户已授权按组件实现剩余工作并逐项创建 PR。

## 范围与约束

PR #50 已将 M1 整教室占用逻辑合入 main；[M1-LOCAL-014](M1-LOCAL-014-room-blocks.md) 将正式 schema migration 留给 G3。V5 已合入，不能改写。本任务新增 V6，为 `m1_room_block` 安装正式表和索引，并更新当前 schema 版本说明及依赖该版本号的 G3 迁移断言。

- 保留 M1 草案中已使用的字段、默认值、检查条件、来源唯一约束及有效占用索引。
- `room_id` 引用 V1 的 `room.id`；来源引用保持不透明，不添加到 M2 `room_application` 的外键。
- 不修改 M1/M2 业务代码、V5、座位外键策略或 M2 调用方；来源字段语义仍需 G1/G2 跨组审阅。
- 保留原工作区中的未提交改动；仅在本任务专用工作树操作。

## 候选方案

| 方案 | 做法 | 收益与代价 |
|---|---|---|
| A：增加 V6（采用） | 复制 M1 已使用的占用 schema，作为新的连续迁移版本安装 | 保留不可变迁移历史；需要 G1/G2 评审共享表字段 |
| B：把表追加到 V5 或运行时创建 | 复用现有版本或绕过初始化迁移 | 会改写已合入的 V5，或让数据库结构取决于业务请求顺序，违反迁移规范 |

采用 A。该选择只落实 M1-LOCAL-014 已描述的结构，不代表 G1/G2 已批准候选来源契约。跨组评审是合并前置条件。

## 预计文件

- `database/migrations/V6__m1_room_blocks.sql`：创建占用记录与有效占用索引。
- `database/README.md`、`database/migrations/README.md`、`docs/m3/INTEGRATION.md`：说明 V6 与 schema 版本。
- `docs/requirements.md`、`docs/architecture.md`、`README.md`、`docs/M1_M2_API_CONTRACT.md`、`docs/specs/M1-LOCAL-014-room-blocks.md`：同步当前迁移与待确认边界。
- `tests/m3/conftest.py`、`tests/m3/test_schema.py`、`tests/m3/test_m1_reservation_migration.py`：更新“完整迁移链”版本断言。

## Given–When–Then 验收

- Given 空 SQLite 数据库，When 执行完整初始化，Then `PRAGMA user_version` 为 `6`，且 `m1_room_block` 与仅索引 `ACTIVE` 行的 `m1_room_block_active` 存在。
- Given 已有 V5 数据库及有效预约/维修占用记录，When 执行 V6，Then 新表可用、既有记录保留且 `PRAGMA foreign_key_check` 无违规。
- Given 已完成 V6 初始化的数据库，When 再次初始化，Then schema 版本和既有整教室占用记录不变。
- Given 数据库已初始化，When M1 房间占用服务读写 `m1_room_block`，Then 服务使用正式迁移创建的表，不依赖请求触发建表。
- Given 跨组 schema PR 尚未完成评审，When 审查 PR 状态，Then 不将字段契约记为已确认，也不将跨组调用标记为已交付。

## 验证计划与实际结果

- 本地不运行测试；PR CI 已对实现提交 `d5ca322` 执行仓库检查和测试，两项 `check` 均通过。
- `git diff --check` 与 pre-push 单模块/Conventional Commits 检查通过。
- G1/G2 的 schema 评审及 M2 审批端联调仍待完成；本 PR 不声称这些事项已完成。
