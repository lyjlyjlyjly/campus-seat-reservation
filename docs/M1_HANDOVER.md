# M1 交接

- `app/m1/reservations.py` 提供区间校验、冲突读取、预约、本人查询和取消。
- `app/m1/sql/reservations.sql` 定义预约与状态历史草案。历史通过 reservation_id 关联预约，并记录状态和 UTC 状态变更时间。草案已引用共享 V1 的用户表。G3 确认目标版本及座位外键后，将 SQL 纳入独立的版本迁移，再由 `python -m app.bootstrap` 重放。
- `tests/m1/test_reservations.py` 使用独立 SQLite 测试库运行真实业务代码。开放时段和座位用仅测试可用的适配器提供。
- 本地可执行 `python3 -m unittest discover -s tests/m1 -v` 验证核心。完整仓库检查为 `python scripts/ci.py`，应用启动为 `python -m uvicorn app.main:app --reload`。M1 HTTP 路由已挂载，正常业务流程仍依赖公共接入，预约页面可访问 `/m1/booking`，包括房间选择、搜索、预约确认、本人列表、详情、取消与再约。报修表单可访问 `/m1/repair`，从预约页进入时会带入选中房间。表单调用真实 M3 API，工单详情和查询使用 M3 页面。V1 当前仅提供启用房间的名称和容量，座位页面已支持位置、设施及插座筛选，正式数据、房间用途和开放时段待 D 接入。
- G2 开发分支的共享会话已用临时应用通过登录、预约和退出 HTTP 演练，正式应用仍需接入该会话与权限；G3 需提供 D 房间、座位、开放时段与正式迁移，并确认 M3 回写。签到、提醒、违约、再约、统计和状态来源追溯保留在需求基线。

部署可通过 `CAMPUS_M1_MAX_HOURS` 收紧单次预约上限。默认 4 小时，搜索与创建采用相同校验。

详见 [任务规格](specs/M1-IMPLEMENTATION.md)、[M1 业务入口](M1_API.md)、[M2 候选契约](M1_M2_API_CONTRACT.md) 和 [M3 接入](M1_M3_INTEGRATION.md)。

签到、违约和统计核心位于 `app/m1/attendance.py`。签到验证服务端提供的每日码，预约开始后的 15 分钟内允许本人签到。内部超时处理将已过签到窗口的 BOOKED 更新为 NO_SHOW，同时记录一次状态变更。房间统计按北京时间的预约开始日汇总。预约页已接入本人签到操作；生成签到码时需配置 `CAMPUS_M1_CHECK_IN_SECRET`。部署方可通过 `python -m app.m1.attendance_cli code <room_id>` 获取有效教室的当日码，通过 `python -m app.m1.attendance_cli expire` 执行一次超时处理。管理员在 `/m1/operations` 可以显示今日教室码和查询运营统计。M1-R06 的轮询可通过 `python -m app.m1.attendance_cli watch --interval 30` 或 [systemd service 模板](specs/LOCAL-031-m1-no-show-scheduler.md)运行；真实服务器 service 仍待安装和启用。浏览器验收与提醒渠道待确认。详见 [签到、违约与统计规格](specs/M1-LOCAL-008-attendance.md)。

预约页支持查询站内提醒和本人预约状态历史。提醒随页面查询生成，外部发送及投递计划待确认。预约历史携带 M1 来源与预约引用，M2/M3 回写源待确认。详见 [站内提醒与状态来源](specs/M1-LOCAL-011-reminders-and-history.md)。

管理员可在 `/m1/operations` 配置每周预约开放时段。持久化表 `m1_room_opening_hours` 已列入 M1 SQL 草案并由测试迁移应用。该规则与 D 可预约时段取交集。PR #59 提供 D 院系范围 adapter，PR #61 提供会话院系；LOCAL-042 在 M1 房间/座位目录和预约写事务中消费该身份，[PR #62](https://github.com/lyjlyjlyjly/campus-seat-reservation/pull/62) 的本地和 GitHub CI 已通过，待人工评审/合入与真实账号/浏览器验收。角色动态授权仍由 G2 负责。详见 [开放时段规格](specs/M1-LOCAL-012-opening-hours.md) 与 [院系访问规格](specs/LOCAL-038-m1-department-visibility.md)。

维修占用记录已纳入 M1 SQL 草案，运营页可查询来源工单及下架、恢复时间。搜索与预约执行 M1 的维修占用限制。M3 调用身份和回写入口待 G3 确认。详见 [维修占用规格](specs/M1-LOCAL-013-maintenance-holds.md)。
