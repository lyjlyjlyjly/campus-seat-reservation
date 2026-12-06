# LOCAL-061：按 M2 申请来源查询 M1 教室占用

日期：2026-12-06。状态：实现中。负责人：G1。

## 背景与追踪

需求 ID：`M2-R06`（审批占用 M1 教室及撤销恢复）。Issue：未创建，本地任务编号。前置任务：[M1-LOCAL-014](M1-LOCAL-014-room-blocks.md) 已提供按 `block_id` 读取和释放占用的接口；M2 尚未持久保存该编号。M2 调用方需要按稳定来源键 `M2/ROOM_APPLICATION/{application_id}` 找回记录，才能释放占用而不读写 M1 表。

本任务由用户已给出的“需要什么接口自己写”实施授权覆盖。接口属跨组契约；G1 实现和文档草案不代表 G2 已评审或三组已协调，跨组人工评审仍待完成。

## 范围与约束

- 仅增加 M1 只读内部接口，返回指定 M2 申请对应的现存占用记录；同时更新候选契约和本规格。
- 只读取 M1 的 `m1_room_block`；不改 schema、不增加依赖、不改 `app/m2/` 或其他组代码。
- 继续使用 `CAMPUS_M1_INTERNAL_TOKEN` Bearer 鉴权；来源类型固定为 `source_module=M2`、`source_type=ROOM_APPLICATION`。
- 不改变既有创建、按 `block_id` 读取和释放接口语义。找不到来源时返回 `404`，由调用方按其业务状态处理。

## 候选方案

| 方案 | 收益 | 代价 | 是否推荐及原因 |
|---|---|---|---|
| A：增加 `GET /m1/internal/room-blocks/by-source/{source_id}` | M2 无需保存 M1 自增 ID；来源唯一约束保证最多一条；能够读取 ACTIVE 和 RELEASED 历史 | 增加一条需跨组评审的内部 API | 推荐，最小化 M2 对 M1 存储实现的依赖 |
| B：M2 保存并管理 `block_id` | 查询释放只需已有 ID 接口 | 需共享 schema 变更和旧记录迁移；外部调用成功但本地保存失败时仍需补偿 | 不采用，本任务不需要新增字段或迁移 |
| C：M2 直接查询 M1 表 | 不需新增 API | 违反模块数据所有权，绑定 M1 schema 并绕开 HTTP 边界 | 不采用 |

AI 初始建议：方案 A。人的选择及授权依据：用户在当前会话授权自行设计并实现 M2-R06 所需接口；G2/G1 接口评审待完成。

## 预计改动文件

- `app/m1/room_blocks.py`：按固定 M2 申请来源查找一条记录。
- `app/m1/router.py`：增加受内部 Bearer 保护的来源查询路由。
- `tests/m1/test_room_blocks.py`：覆盖成功、已释放记录、未知来源和鉴权拒绝。
- `docs/M1_M2_API_CONTRACT.md`：记录候选路由、状态码和跨组评审状态。
- 本规格：记录验收及实际验证。

## 验收标准

- Given 有效的 `CAMPUS_M1_INTERNAL_TOKEN` 且申请来源已创建，When 调用 `GET /m1/internal/room-blocks/by-source/{source_id}`，Then 返回该申请对应的占用记录，包含 `id`、时段、来源和当前状态。
- Given 来源对应记录已释放，When 按来源查询，Then 仍返回原记录及 `RELEASED` 状态，便于重试流程判断；查询不改变 `released_at`。
- Given 正数来源编号但没有对应记录，When 按来源查询，Then 返回 `404`。
- Given 缺失或错误的 Bearer 凭据，When 请求接口，Then 返回 `401`；Given内部令牌未配置或不足 32 字节，Then 返回 `503`。
- Given 路径来源编号非正整数或超出 SQLite 整数范围，When 请求接口，Then 返回 `422`。

## 验证与风险

运行 `python -m pytest tests/m1/test_room_blocks.py -q` 与 `python scripts/ci.py`。M2 的真实 HTTP 调用和失败/重试行为属于后续 G2 独立任务；当前候选契约需 G2 人工评审后才能视为冻结。

## 实际结果

命令与输出摘要：`python -m pytest tests/m1/test_room_blocks.py -q` → 4 passed；`python scripts/ci.py` → Git 单模块/提交格式检查、Note 检查和 Python 编译检查通过，749 passed。CI 使用仓库已有虚拟环境运行。未运行项及原因：G2 的真实 HTTP 调用和业务流程验证属于后续 G2 PR。人工验收人、日期、依据：待验收；G1/G2 跨组评审待完成。
