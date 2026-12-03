# M1 与 M2 教室占用候选契约

状态为待 G2/G3 确认。

| 候选入口 | 行为 |
|---|---|
| POST /m1/internal/room-blocks | 按教室、UTC 半开区间及申请引用创建占用 |
| GET /m1/internal/room-blocks/{block_id} | 查询占用及当前状态 |
| DELETE /m1/internal/room-blocks/{block_id} | 幂等释放并保留可审计记录 |

服务器从内部认证凭据确定调用方。候选记录包含 room_id、start_at、end_at、source_module、source_type、source_id 和 status。相同来源引用和相同请求内容重试应返回原记录，内容不同应返回冲突。释放后保留来源记录，避免延迟创建重试重新锁定。创建应与预约在同一 SQLite 写事务边界内检查冲突，遇到已有预约返回 409 并保留原预约。查询与预约均须检查有效教室占用。

待确认内部身份与权限、错误结构、来源键、DB 版本和审批失败的处理顺序。当前三个 HTTP 入口及 room_block 持久化均待实现。
