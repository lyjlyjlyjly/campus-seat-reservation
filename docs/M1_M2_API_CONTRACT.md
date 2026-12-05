# M1 与 M2 教室占用候选契约

状态：M1 侧内部接口与 `m1_room_block` 已实现；LOCAL-032 增加 V6 正式迁移。来源字段和共享 schema 仍待 G1/G2 跨组评审，M2 调用方接入待完成。

| 候选入口 | 行为 |
|---|---|
| POST /m1/internal/room-blocks | 按教室、UTC 半开区间及申请引用创建占用（首次 `201`，相同来源与内容重试 `200`） |
| GET /m1/internal/room-blocks/{block_id} | 查询占用及当前状态 |
| DELETE /m1/internal/room-blocks/{block_id} | 幂等释放并保留可审计记录 |

服务器从内部 Bearer 凭据（环境变量 `CAMPUS_M1_INTERNAL_TOKEN`，至少 32 字节；未配置返回 `503`，认证失败返回 `401`）确定调用方。记录包含 `id`、`room_id`、`start_at`、`end_at`、`source_module`、`source_type`、`source_id`、`status`、`created_at` 与 `released_at`。相同来源引用和相同请求内容重试返回原记录，内容不同返回 `409`。释放后保留来源记录，避免延迟创建重试重新锁定。创建与预约在同一 SQLite `BEGIN IMMEDIATE` 写事务边界内检查冲突，遇到已有 `BOOKED`/`CHECKED_IN` 预约或重叠占用返回 `409` 并保留原预约。查询与预约均检查有效教室占用。

V6 迁移安装该表；`room_application` 继续由 M2 管理，M1 只保存来源引用。M2 审批链路发起调用与失败回滚顺序仍待 G1/G2 确认并实现。
