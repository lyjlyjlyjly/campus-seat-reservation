# M1 与 M2 教室占用候选契约

状态：M1 侧内部接口与 `m1_room_block` 已实现，来源查询随 PR #79 合入；LOCAL-062 的 G2 调用与失败/重试顺序由用户确认已协调，调用端随 [PR #80](https://github.com/lyjlyjlyjly/campus-seat-reservation/pull/80) 于 2026-12-06 合入，PR CI 通过。跨组代码评审及真实浏览器/账号验收记录仍待补。

| 候选入口 | 行为 |
|---|---|
| POST /m1/internal/room-blocks | 按教室、UTC 半开区间及申请引用创建占用（首次 `201`，相同来源与内容重试 `200`） |
| GET /m1/internal/room-blocks/{block_id} | 查询占用及当前状态 |
| GET /m1/internal/room-blocks/by-source/{source_id} | 查询 `M2/ROOM_APPLICATION` 来源的占用（含 `ACTIVE` 和 `RELEASED`）；无记录返回 `404` |
| DELETE /m1/internal/room-blocks/{block_id} | 幂等释放并保留可审计记录 |

服务器从内部 Bearer 凭据（环境变量 `CAMPUS_M1_INTERNAL_TOKEN`，至少 32 字节；未配置返回 `503`，认证失败返回 `401`）确定调用方。记录包含 `id`、`room_id`、`start_at`、`end_at`、`source_module`、`source_type`、`source_id`、`status`、`created_at` 与 `released_at`。相同来源引用和相同请求内容重试返回原记录，内容不同返回 `409`。释放后保留来源记录，避免延迟创建重试重新锁定。创建与预约在同一 SQLite `BEGIN IMMEDIATE` 写事务边界内检查冲突，遇到已有 `BOOKED`/`CHECKED_IN` 预约或重叠占用返回 `409` 并保留原预约。查询与预约均检查有效教室占用。

V6 迁移安装该表；`room_application` 继续由 M2 管理，M1 只保存来源引用。以上路由均使用 `CAMPUS_M1_INTERNAL_TOKEN` Bearer 认证。LOCAL-062 的候选调用顺序为：M2 最终审批前幂等创建占用，冲突/不可用时保持待审；撤销先保存 `REVOKED`，再按来源查找并释放；释放失败返回 `503`，重复同一撤销接口重试。取消、驳回和超时 CLI 会清理终态来源占用。M2 不保存 M1 自增 ID，也不持有 SQLite 写事务等待 HTTP。以上顺序仍待 G1/G2 跨组人工评审，不代表评审已完成。实现见 [LOCAL-061](specs/LOCAL-061-m1-room-block-source-lookup.md) 与 [LOCAL-062](specs/LOCAL-062-m2-room-application-blocks.md)。
