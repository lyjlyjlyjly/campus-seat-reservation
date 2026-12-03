# M1 接口接入说明

HTTP 路由已挂载，依赖缺失时返回 503。G2 认证沿用服务端会话。D 适配器接入点为 `app.state.m1_spaces`，需实现 `Spaces` 读取协议。

| 方法和路径 | 请求 / 成功响应 |
|---|---|
| GET /m1/rooms/{room_id}/available-seats | 查询参数为 start_at、end_at，返回座位 ID 数组 |
| POST /m1/reservations | JSON 为 seat_id、start_at、end_at，返回 201 和预约记录 |
| GET /m1/reservations | 返回本人预约记录数组 |
| GET /m1/reservations/{reservation_id} | 返回本人预约记录 |
| POST /m1/reservations/{reservation_id}/cancel | 返回取消后的预约记录 |

下表说明 HTTP 路由底层的 Python 入口。

| Python 入口 | 输入与结果 |
|---|---|
| `interval` | 含时区的开始与结束时间，返回 UTC 整点区间 |
| `occupied` | 座位和已规范化区间，检查 BOOKED、CHECKED_IN 的交集 |
| `search` | 房间与时段，返回开放且无预约冲突的座位 ID |
| `book` | 已认证用户 ID、座位和区间，返回新记录 |
| `list_owned` | 已认证用户 ID，按开始时间倒序列出本人记录 |
| `detail` | 已认证用户 ID 和预约 ID，返回本人记录 |
| `cancel` | 已认证用户 ID 和预约 ID，取消尚未开始的 BOOKED 预约 |

记录含 `id`、`user_id`、`seat_id`、`start_at`、`end_at`、`status`。时间使用 ISO 8601 UTC 秒精度文本，区间左闭右开。应用需将显示时间转换为北京时间。当前状态转换为创建 BOOKED，以及 BOOKED → CANCELLED。CHECKED_IN 和 NO_SHOW 保留给签到及违约功能。

校验错误为 422，冲突、座位不可预约或非法取消为 409，未知或他人的预约为 404。调用方通过 `connect_database` 管理事务，业务异常须传播到连接上下文以完成回滚。预约人与座位身份由 G2 和 D 提供。
