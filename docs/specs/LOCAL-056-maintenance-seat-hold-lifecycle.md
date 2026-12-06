# LOCAL-056：无期限座位维修占用

日期：2026-12-06。需求：M3-R06、M1-R10。责任组：G3（正式迁移）。无外部 Issue，使用本地任务编号 LOCAL-056。项目负责人已授权按组件实现并分别创建 PR；本规格不把授权写作未发生的跨组会议或评审。

## 背景与范围

PR #73 已将 V13 合入 main，为 `m1_room_block` 增加 seat-level、有时间区间的占用。维修占用则从 `IN_REPAIR` 持续到验收，结束时间未知。V5 已有 M1 自有的 `m1_maintenance_hold`，按工单号幂等创建、通过 `released_at` 释放，正好表示无期限维修占用，但目前只能下架整间教室。

本任务新增 V14，仅扩展 `m1_maintenance_hold` 的可选 `seat_id`、外键和同房间触发器；保持 V13 不变，保留其迁移历史和已有数据。空 `seat_id` 表示既有房间级维修；非空表示单座位维修。M1 HTTP 接收端和 G3 M3 调用端另按 G1/G3 责任分组交付。

## 候选方案

| 方案 | 做法 | 取舍 |
|---|---|---|
| A：扩展现有 `m1_maintenance_hold`（采用） | 新增 V14，加入可空座位外键和同房间触发器 | 复用按工单号幂等、无到期、可释放的既有模型；V13 保持不可变 |
| B：把 V13 的 `m1_room_block` 改成无期限表 | 将有限区间结束时间改成可空，再调整所有时段冲突查询 | 需要重解释已合入 V13，并把 M2 定时占用与 M3 维修生命周期混在一起 |
| C：新建专用座位维修表 | 新增表和新的创建/释放模型 | M1 必须同时查旧房间维修表和新表，重复状态与幂等处理 |

采用 A。项目负责人授权按现有表扩展方案继续；schema PR 仍需受影响组实际评审。

## 预计文件

- `database/migrations/V14__m1_maintenance_seat_holds.sql`：给维修占用增加 seat_id、索引和同房间触发器，复制保留 V13 全部数据。
- `tests/m3/test_m1_seat_maintenance_hold_v14.py`、现有迁移测试：覆盖 V13→V14、约束、原数据和重放。
- `database/README.md`、`database/migrations/README.md`、`docs/architecture.md`、`docs/requirements.md`：区分 V13 区间占用与 V14 无期限维修占用。
- 本规格及后续 G1/G3 接入任务链接。

## Given–When–Then 验收

- Given V13 数据库有房间级维修、M2/M3 时段占用和审计记录，When 应用 V14，Then 原行、状态、释放时间不变，时段占用和审计记录保持不变。
- Given 维修工单号、房间和空或同房间 seat_id，When 写入 `m1_maintenance_hold`，Then 分别创建房间级或单座位无期限占用。
- Given seat_id 属于其他房间或不存在，When 插入或更新维修占用，Then 外键/触发器拒绝变更。
- Given 已有房间级维修占用，When 查询 schema 和重放 V14，Then 旧数据 seat_id 为 NULL、版本保持 14、业务记录不重复。
- Given M1 接收 API 与 G3 调用端尚未合入，When 查看 M3-R06 状态，Then 只记录迁移已准备，不声称 HTTP 链路完成。

## 验证计划

实际结果：

- V14、V13 与受影响的 M1 迁移专项测试：`7 passed`。
- `python scripts/check_notes.py` 与 `git diff --check`：通过。
- `python scripts/ci.py`：单模块/提交格式、Agent Note、Python 编译及全仓行为测试通过；`746 passed`，耗时 200.67 秒。
- 运行环境有两条 FastAPI/Starlette 现存弃用提示。
- PR 远端检查与 G1/G2 schema review：推送后核实，不预填评审人。
