# LOCAL-055：维修占用座位级 schema

日期：2026-12-06。需求：M3-R06、M1-R10。责任组：G3（正式迁移）。无外部 Issue，使用本地任务编号 LOCAL-055。项目负责人已授权继续实现剩余组件并逐项创建 PR；本任务采用现有 M1 占用边界扩展存储，不将授权描述为三组评审已完成。

## 背景与范围

当前 V5 `m1_maintenance_hold` 已提供无到期时间的维修占用生命周期，但只能表示整间教室；M3 报修工单已有可空 `seat_id`，维修状态尚未通过 HTTP 写回 M1。扩展这张 M1 持有的维修表，`seat_id IS NULL` 表示整间教室，非空表示单个座位；V6 `m1_room_block` 保持 M2 的有时段整室占用职责。

本任务只新增 V13 迁移、G3 schema 行为测试及相关文档说明。M1 对 seat-level block 的拦截逻辑和 M3 HTTP 调用属于后续 G1/G3 组件；本 PR 不声称跨模块链路已交付。公共字段仍须通过 PR 跨组评审。

## 候选方案

| 方案 | 做法 | 取舍 |
|---|---|---|
| A：扩展 `m1_maintenance_hold` 并由 SQLite 触发器约束（采用） | V13 重建表，增加可空 `seat_id`；空座位表示全室维修，触发器检查座位属于所记房间 | 复用 M1 已有维修记录及释放语义，避免伪造结束时间；数据库直接写入也受同房间约束 |
| B：扩展 `m1_room_block` | 将 M2 有限时段占用表改为同时表示无期限维修占用 | 需要给有限时段表引入空结束时间并改动所有区间查询，混合两种不同生命周期 |
| C：新建 `m1_seat_block` | 为座位维修占用单独创建表和生命周期 | 与已有房间维修表并行后，M1 查询与预约需要合并检查两种表，重复实现释放规则 |

采用 A。用户已授权项目负责人按该方案推进；评审记录以实际 PR review 为准。

## 预计文件

- `database/migrations/V13__m1_seat_maintenance_holds.sql`：扩展 M1 维修占用表，保留旧数据，新增座位外键、索引和同房间触发器约束。
- `database/README.md`、`database/migrations/README.md`：记录 V13 与空/非空 `seat_id` 语义。
- `tests/m3/test_m1_seat_maintenance_hold_migration.py`：覆盖空库初始化、V12 升级、外键/来源约束及幂等初始化。
- `tests/m3/conftest.py`、schema 版本断言：跟随最新迁移版本。
- `docs/architecture.md`、`docs/requirements.md`：准确标记当前迁移阶段和后续 HTTP 接入边界。

## Given–When–Then 验收

- Given 空 SQLite 数据库，When 执行完整迁移，Then `user_version` 为 13，`m1_room_block.seat_id` 可空并引用 `seat(id)`，活跃座位索引存在。
- Given V12 数据库中有 M2 整室占用、审计事件和 M3 工单，When 应用 V13，Then 原记录与状态保持不变，`foreign_key_check` 无错误。
- Given M1 整室占用，When 保留 `M2/ROOM_APPLICATION` 来源且 `seat_id` 为空，Then 数据可读写。
- Given M3 维修占用，When 写入工单号、房间和空/合法 `seat_id`，Then 数据可读写且空 `seat_id` 保持房间级兼容；座位不存在或属于其他房间时，数据库拒绝记录。
- Given V13 数据库已初始化，When 再次初始化，Then 版本和占用/审计记录均不变且不生成业务种子事件。
- Given M1 读写端与 M3 调用端尚未独立合入，When 查看需求/架构状态，Then 仅标记 schema 已准备，不能标记 M3-R06 HTTP 链路完成。

## 验证

实际结果：

- 修订后的迁移专项与 V12 审计迁移测试：`4 passed`；连同既有 M1 V5 迁移断言共 `7 passed`。
- `python scripts/check_notes.py`：通过。
- `git diff --check`：通过。
- `python scripts/ci.py`：通过单模块/提交格式、Agent Note、Python 编译及全仓行为测试；`744 passed`，耗时 184.06 秒。
- 首次全量检查发现 M1 迁移测试仍只预期 `room_id` 外键；更新为同时断言 `seat_id` 后再次全量检查通过。
- 运行环境有两条 FastAPI/Starlette 现存弃用提示。
- PR 最新提交的远端检查和跨组 review：推送后核实；不预填评审人。
