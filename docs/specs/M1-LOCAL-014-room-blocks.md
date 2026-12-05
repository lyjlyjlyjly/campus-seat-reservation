# M1-LOCAL-014：整教室占用 `m1_room_block` 内部接口与预约拦截

日期：2026-12-05。状态：已实现待验收。负责人：G1。

## 背景与追踪

需求 ID：`M1-R10`（跨模块状态来源追溯与整教室占用拦截）。Issue：未创建。相关 ADR：[ADR-003 座位状态边界与后续 HTTP 写回](../../.agents/notes/proposed/architecture/2026-10-20-adr-003-seat-state-integration.md)、[M1 与 M2 教室占用候选契约](../M1_M2_API_CONTRACT.md)。前置任务：[M1-LOCAL-013](M1-LOCAL-013-maintenance-holds.md)。

## 范围与约束

- 允许改动范围：仅限 G1 负责目录（`app/m1/`、`tests/m1/`）与契约/任务文档（`docs/specs/M1-LOCAL-014-room-blocks.md`、`docs/M1_M2_API_CONTRACT.md`），不改动 `database/`、`app/m2/`、`app/m3/`、`app/d/`。
- 接口与数据边界：
  - M1 SQL 草案 `app/m1/sql/reservations.sql` 新增 `m1_room_block` 表与有效占用索引；
  - `app/m1/room_blocks.py` 封装创建、查询、释放与教室历史查询；
  - `app/m1/reservations.py`（`search`、`book`）与 `app/m1/seats.py`（`list_seats`）接入有效整教室占用校验；
  - `app/m1/router.py` 提供 `POST /m1/internal/room-blocks`、`GET /m1/internal/room-blocks/{block_id}`、`DELETE /m1/internal/room-blocks/{block_id}`（由环境变量 `CAMPUS_M1_INTERNAL_TOKEN` Bearer 令牌鉴权）以及管理员只读历史接口 `GET /m1/operations/rooms/{room_id}/room-blocks`。
- 本任务不做项：正式数据库迁移与 M2 审批端发起 HTTP 调用。V5 已由 PR #46 纳入预约及维护占用；`m1_room_block` 后续正式迁移由 [LOCAL-032](LOCAL-032-room-block-migration.md) 以 V6 处理，来源字段待跨组评审。M2 调用与失败回滚仍待 G2 对接确认。

## 候选方案

| 方案 | 收益 | 代价 | 是否推荐及原因 |
|---|---|---|---|
| A：M1 独立维护 `m1_room_block`，通过内部 Bearer 令牌暴露幂等 HTTP 接口，并在同一 SQLite 写事务内检查预约与占用冲突 | 遵守模块数据所有权，支持幂等重放、释放防重锁、预约冲突原子拦截与来源追溯 | 需协调 `CAMPUS_M1_INTERNAL_TOKEN` 配置及后续正式迁移号 | 推荐。与 ADR-003 及 `docs/M1_M2_API_CONTRACT.md` 完全一致 |
| B：M1 查询/预约直接读取 M2 `room_application` 表推断占用 | 无需新增 `m1_room_block` 与内部 HTTP 接口 | 跨模块耦合未冻结的 M2 内部状态，无法演示真实 HTTP 边界与幂等释放语义 | 不推荐 |

AI 初始建议：采用方案 A。人的选择及授权依据：用户于当前会话指定先推进 P2 的 M2→M1 `m1_room_block` 接口。

## 预计改动文件

- `docs/specs/M1-LOCAL-014-room-blocks.md`：本任务规格与验证记录
- `docs/M1_M2_API_CONTRACT.md`：更新接口实现与鉴权约定说明
- `app/m1/sql/reservations.sql`：新增 `m1_room_block` 表及有效占用索引
- `app/m1/room_blocks.py`：整教室占用持久化、幂等重放、释放与冲突校验
- `app/m1/reservations.py`：在 `search()` 与 `book()` 中拦截有效教室占用
- `app/m1/seats.py`：在 `list_seats()` 中将有效占用教室座位标记为 `UNAVAILABLE`
- `app/m1/router.py`：新增 `/m1/internal/room-blocks*` 与管理员历史接口及内部 Bearer 鉴权
- `tests/m1/test_room_blocks.py`：覆盖鉴权、幂等重放、冲突保留、释放防重锁、半开区间与历史查询

## 验收标准

- Given 未配置或过短的 `CAMPUS_M1_INTERNAL_TOKEN`，When 调用 `/m1/internal/room-blocks*`，Then 返回 `503`；Given 缺失或错误的 Bearer 凭据，Then 返回 `401`。
- Given 有效内部凭据与可用教室时段，When `POST /m1/internal/room-blocks`，Then 返回 `201` 并写入 `ACTIVE` 记录；相同 `source_id` 与相同内容重试返回 `200` 原记录；相同 `source_id` 但内容不同返回 `409`。
- Given 时段内已有 `BOOKED`/`CHECKED_IN` 预约或另一有效整教室占用，When 创建整教室占用，Then 返回 `409` 并完整保留原预约。
- Given 存在有效整教室占用，When 查询 `/m1/rooms/{id}/available-seats`、`/m1/rooms/{id}/seats` 或提交 `/m1/reservations`，Then 返回空列表、`UNAVAILABLE` 或 `409` 拒绝预约；半开区间边界贴合及非重叠时段不受影响。
- Given 对已创建占用执行 `DELETE /m1/internal/room-blocks/{block_id}`，Then 状态更新为 `RELEASED` 且记录 `released_at`；重复 `DELETE` 幂等返回首次释放记录；延迟到达的同 `source_id` 创建重试仍返回该 `RELEASED` 记录且不会重新锁定教室。
- Given 管理员身份查询 `GET /m1/operations/rooms/{room_id}/room-blocks`，Then 可查看 `source_module=M2`、`source_type=ROOM_APPLICATION`、`source_id` 等完整来源历史；非管理员返回 `403`。

## 验证与风险

- 计划运行 `.venv\Scripts\python.exe -m pytest tests/m1 -q` 与全仓 `.venv\Scripts\python.exe scripts/ci.py` 验证 M1-R10、幂等性、边界条件及 Git 单模块策略。
- 风险：`app/m1/sql/reservations.sql` 保留为 M1 SQL 草案；正式 `m1_room_block` 表由 G3 的 LOCAL-032/V6 纳入迁移链。上线前仍需 G1/G2 评审来源字段并与 M2 联调。

## 实际结果

命令与输出摘要：`.venv\Scripts\python.exe -m pytest tests/m1 -q` 通过（38 passed, 5 subtests passed）；全仓 `.venv\Scripts\python.exe scripts/ci.py` 通过（Git 策略、Note 检查、编译检查与全部 651 项 pytest 用例均通过）。未运行项及原因：G2 审批端真实跨模块调用联调与正式 `V5` 迁移尚未执行（待 G2/G3 对接确认）。人工验收人、日期、依据：待验收。
