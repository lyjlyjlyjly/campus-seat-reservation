# M1 接口接入说明

HTTP 路由已挂载，依赖缺失时返回 503。G2 认证沿用服务端会话。D 适配器接入点为 `app.state.m1_spaces`，需实现 `Spaces` 读取协议。

| 方法和路径 | 请求 / 成功响应 |
|---|---|
| GET /m1/booking | 自习座位预约页面 |
| GET /m1/operations | 教室码、运营统计和维修记录页面 |
| GET /m1/operations/rooms/{room_id}/maintenance-history | 管理员查询该房间工单来源和下架、恢复时间 |
| POST /m1/internal/maintenance-holds | 使用 `order_id`、`room_id`、可选 `seat_id` 幂等创建 M3 维修占用；首建 201、重试 200 |
| DELETE /m1/internal/maintenance-holds/{order_id} | 幂等释放该工单占用并保留追溯记录 |
| GET /m1/operations/rooms/{room_id}/code | 现有 admin 角色可读取指定启用教室的今日码 |
| GET /m1/operations/rooms/{room_id}/statistics?day=YYYY-MM-DD | 现有 admin 角色可查询指定教室北京时间当日预约、签到、违约、取消数量 |
| GET /m1/operations/rooms/{room_id}/opening-hours | 管理员读取教室每周预约开放时段 |
| PUT /m1/operations/rooms/{room_id}/opening-hours/{weekday} | 管理员写入 open_hour、close_hour，星期一为 0，星期日为 6 |
| DELETE /m1/operations/rooms/{room_id}/opening-hours/{weekday} | 管理员恢复该星期的默认开放规则，返回 204 |
| GET /m1/rooms | 从共享 V1 读取启用房间的 ID、名称及容量 |
| GET /m1/rooms/{room_id} | 查询单间启用房间，未知或停用房间返回 404 |
| GET /m1/rooms/{room_id}/seats | 查询参数为 start_at、end_at 和可选 power_only；返回 id、label、location、has_power、status |
| GET /m1/rooms/{room_id}/available-seats | 查询参数为 start_at、end_at，返回座位 ID 数组 |
| POST /m1/reservations | JSON 为 seat_id、start_at、end_at，返回 201 和预约记录 |
| GET /m1/reservations | 返回本人预约记录数组 |
| GET /m1/reservation-reminders | 返回本人当前阶段的站内提醒 |
| GET /m1/reservations/{reservation_id}/history | 返回本人预约状态历史、时间、来源模块和业务引用 |
| GET /m1/reservations/{reservation_id} | 返回本人预约记录 |
| POST /m1/reservations/{reservation_id}/cancel | 返回取消后的预约记录 |
| POST /m1/reservations/{reservation_id}/check-in | 传入 room_id 和 8 位数字字符串 code，返回 CHECKED_IN 记录 |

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

记录含 `id`、`user_id`、`seat_id`、`start_at`、`end_at`、`status`。时间使用 ISO 8601 UTC 秒精度文本，区间左闭右开且开始须在未来。搜索与预约共用进程变量 `CAMPUS_M1_MAX_HOURS`，默认 4，允许配置为 1–4 中的整数。非法配置返回 503。应用需将显示时间转换为北京时间。当前状态转换为创建 BOOKED，以及 BOOKED → CANCELLED。CHECKED_IN 和 NO_SHOW 保留给签到及违约功能。

校验错误为 422，冲突、座位不可预约或非法取消为 409，未知或他人的预约为 404。调用方通过 `connect_database` 管理事务，业务异常须传播到连接上下文以完成回滚。预约人与座位身份由 G2 和 D 提供。

座位详情要求适配器实现 M1 内部的 `SeatCatalog.seats` 读取方法。状态为 AVAILABLE、RESERVED、MAINTENANCE 或 UNAVAILABLE，后者包含开放时段或其他源的不可约状态。M1 不落库维护位置和插座。

签到使用共享会话提供的用户身份和服务器时间。部署须通过 `CAMPUS_M1_CHECK_IN_SECRET` 提供至少 32 字节的随机密钥。密钥缺失或过短返回 503。

开放时段以北京时间整点表示，关闭时间允许填写 24。开放和关闭值相同表示全天关闭。搜索与创建共同校验每个涉及日，已有预约仍可查询和取消。

M3 维修占用由 M1 独立接收并写入 V14 `m1_maintenance_hold`。`seat_id` 为空表示整间教室，非空仅表示对应座位。内部接口必须携带 `Authorization: Bearer ...`；服务端读取至少 32 字节的 `CAMPUS_M1_MAINTENANCE_TOKEN`，且该值必须与 M2 整室占用使用的 `CAMPUS_M1_INTERNAL_TOKEN` 不同。专用令牌缺失、过短或与 M2 令牌相同返回 503；认证失败返回 401。相同 `order_id` 的相同位置重试返回原记录，换位置返回 409；释放是幂等的，未知工单返回 404。维修记录包含 `seat_id`、M3 来源工单号和首次下架/恢复时间。活动占用会在搜索、预约与签到路径拦截对应座位；既有预约保留，不被自动取消。

G3 调用端在 `IN_REPAIR` 前执行创建，在 M3 状态提交后完成 HTTP；`CAMPUS_M1_BASE_URL` 默认为 `http://127.0.0.1:8000`，仅接受 HTTP loopback 地址，客户端请求不使用系统代理。开始维修遇到 M1 失败时工单保持原状态；验收已提交 `DONE` 后若释放失败，接口会说明状态已保存，沿用相同验收评价重试释放。M3 侧细节见 [M3 整合交接](m3/INTEGRATION.md) 和 [LOCAL-058](specs/LOCAL-058-m3-maintenance-http.md)；跨组接口评审结果以 PR #75 及调用端 PR 的实际记录为准。
