# LOCAL-028：D-R03 楼宇/座位主数据与 M1 adapter 契约

日期：2026-12-05。状态：方案由项目负责人授权代理人选择并在 [LOCAL-033](LOCAL-033-d-r03-space-master-data.md) 实施；G1/G2/G3 的独立评审仍待 PR 审查，不代表三组已共同确认。责任组：G3。Issue：未创建，使用本地任务编号 LOCAL-028。PR #45 已合入本文，但 GitHub Review API 没有评审记录。

## 背景与追踪

需求：[D-R03](../requirements.md)；受影响的消费方包括 M1-R01、M1-R03、M1-R07、M1-R10 和现有 M2/M3 房间引用。架构分工见[架构说明](../architecture.md)。相关规格：[M1-LOCAL-004 座位详情](M1-LOCAL-004-seat-details.md)、[M1-LOCAL-007 预约迁移候选](M1-LOCAL-007-reservation-migration.md)、[M1-LOCAL-012 开放时段](M1-LOCAL-012-opening-hours.md)、[M1-LOCAL-013 维修占用](M1-LOCAL-013-maintenance-holds.md)。持久取舍仍以 [ADR-001 公共层归属](../../.agents/notes/proposed/architecture/2026-10-20-adr-001-public-layer-ownership.md) 和 [ADR-003 座位状态边界](../../.agents/notes/proposed/architecture/2026-10-20-adr-003-seat-state-integration.md) 为准；二者当前均为 proposed，不因本规格而采纳。

截至 2026-12-05，`origin/main=286fa4b` 的正式迁移为 V1–V6。PR #46 将 M1 预约、预约状态历史、开放时段和维修占用表纳入 V5；PR #52 通过 V6 安装整教室占用表。LOCAL-033 在当前 G3 工作分支增加 V7；该分支尚未合入 `main`。`reservation.seat_id` 目前只有正整数检查，没有引用 seat 表的外键。V1 的 `room` 含 `id/name/capacity/is_active`；演示种子有 3 间虚构教室，没有 building 或 seat 表。V2/V4 的 `repair_order.room_id` 和 V1 的 `room_application.room_id` 都引用 `room.id`。M1 已有读取协议和座位展示逻辑，但 `app/main.py` 未设置 `application.state.m1_spaces`，所以依赖该 adapter 的 M1 查座、预约与签到等路由在当前装配下 fail closed 并返回 503。

PJ-计划书 §4 的 D-R03 硬性要求是楼宇、房间（类型、院系、容量）、座位（编号、插座）的空间主数据，提供增删改查和种子数据。LOCAL-033 已在 G3 工作分支实现 schema、种子、管理 CRUD 与 M1 只读 adapter；PR 尚待提交和跨组评审。`app.main` 挂载、M1 院系访问过滤和浏览器人工验收不属于该 G3 PR。

M1 目前的协议形状来自 `app/m1/reservations.py`、`app/m1/seats.py`：

- `Spaces.seat_ids(db, room_id) -> Iterable[int]`
- `Spaces.available(db, seat_id, start, end) -> bool`
- `SeatCatalog.seats(db, room_id) -> Iterable[Seat]`，其中 `Seat` 字段为 `id`、`label`、`location`、`has_power`

`available()` 只检查 seat、room 以及其 building/department 的静态启用状态；M1 自己检查预约冲突、开放时段、维修 hold 和整教室占用。仓库规则明确 M1 管预约时段和可预约状态，D 管座位身份、位置、插座等主数据；因此不能把 M1 预约或维修状态复制成 D 的座位状态。

## 范围与约束

- LOCAL-033 选择并实现 D-R03 的 building/department/room/seat schema、可重复执行的演示种子、管理员管理 API，以及 M1 需要的只读 adapter。公共 schema 与 consumer protocol 仍需受影响组通过 PR 评审。
- 保留 V1 的 `room.id/name/capacity/is_active` 及现有含义；对共享表只做经确认的向后兼容扩展，不改写已提交迁移。
- D 维护空间与座位主数据；M1 继续写入自己的预约与预约历史。D adapter 只读，不得写 M1 表；M1 不写 D 主数据。
- 在同一 FastAPI/SQLite 单体中采用传入调用方连接的 Python adapter；不增加独立 D 服务或内部 HTTP 读取接口。此选择不授权 M3→M1 写回。
- 管理 API 使用当前固定 `admin` 角色，不新增 G2 permission code；删除采用软停用，外键限制物理删除。API 覆盖楼宇、院系、房间和座位的列表、详情、创建、更新与停用，并拒绝未登录和非管理员写入。该角色复用和字段语义仍应由 G2/G1 在 PR 中审阅。
- 不添加图片、楼层/坐标/GIS、空间搜索等未被现有需求和 M1 consumer protocol 要求的字段或功能；如使用这些信息，先开新范围评估。
- 不修改 M3 `repair_order` 契约，不增加座位报修或维修图片，不实现 M3→M1 写回。

## 候选方案

### Schema 候选

| 方案 | 设计 | 收益 | 代价 |
|---|---|---|---|
| A：规范化 building → room → seat | 增加 building 主表；room 通过外键归属 building；seat 有稳定整数主键并通过外键归属 room；保留现有 `room.id/name/capacity/is_active`，增加房间类型和院系归属；座位保存编号与插座属性 | 符合 D 的主数据职责；room/seat 关系有外键；现有 M1 整数 `seat_id` 和 `Seat.id` 可直接使用；覆盖 D-R03 规定的房间类型、院系、容量及座位编号/插座 | 需协调 room 扩列及预约迁移顺序；类型词表、院系主数据来源和删除策略需各组确认 |
| B：在 room 中内嵌楼宇/座位信息 | room 添加楼宇文本字段、类型和院系字段，座位用复合键或序列化字段随 room 保存 | 初始表数量较少 | 楼宇/院系信息易重复；座位难以独立引用和约束；复合键不兼容现有整数 `seat_id`，序列化字段不能提供座位外键 |

### Adapter 候选

| 方案 | 设计 | 收益 | 代价 |
|---|---|---|---|
| A：D 提供只读 Python adapter，由应用装配注入 | 实现现有 `Spaces` / `SeatCatalog` 协议，使用 M1 传入的 SQLite connection；由协调人负责在 `app/main.py` 装配 | 与当前 M1 调用形状一致，不新增服务、路由或依赖 | 必须明确 `available()` 边界及 adapter 缺失、数据不存在时的行为 |
| B：为 D 增加内部 HTTP 读取接口 | M1 经 HTTP 请求楼宇/房间/座位数据 | 进程调用边界清楚 | 增加路径、响应、鉴权、超时和失败契约；当前没有独立 D 服务或此读取链路的要求 |

**选定方案：** A 的规范化关系模型 + A 的只读 Python adapter；院系采用稳定 code 目录，管理写操作沿用当前固定 `admin` 角色，删除按软停用实现；V5 reservation 不添加 seat 外键，避免臆造旧 seat 映射。此选择依据是项目负责人在 2026-12-05 明确授权代理人自行定义接口并实现。G1/G2/G3 的独立评审仍待 PR 审查；M1 的院系过滤另由后续 G2/M1 接入实现。

### LOCAL-033 选择的字段与行为

- `building` 使用稳定整数主键、唯一 code、名称和启用状态；`department` 使用稳定 code、名称和启用状态。
- `room` 保留现有 `id/name/capacity/is_active`，增加可空 `building_id`、受控 code 形式的 `room_type`、可空 `department_code`。可空关联兼容迁移前的历史房间；新建房间必须选楼宇。
- `seat` 使用稳定整数主键、room 外键、房间内唯一 label、位置、插座属性和启用状态。停用记录不删除或复用其 ID。
- 管理 API 路径为 `/d/spaces/{buildings|departments|rooms|seats}`。读取需登录，写入需固定 `admin` 角色；删除为软停用。重复值和不允许的停用返回冲突，缺失父记录返回 404，模型校验失败返回 422。
- adapter 的 `seat_ids` 与 `seats` 返回指定房间内按 label 排序的启用座位。`available` 仅判断 seat、room、building、department 是否存在且启用；时间参数保留 M1 接口形状，不在 D 内查询 M1 表。
- V7 保留所有既有 room ID 和引用，不向 V5 `reservation.seat_id` 补加外键。院系对用户的访问限制还未实现，需在后续 G2/M1 接入中处理。

## 责任与确认边界

- **G3**：作为 D-R03 和 `app/d/spaces`、`database/`、`app/bootstrap.py` 的责任组，负责 building/room/seat 字段、FK、种子和 adapter 的实现；LOCAL-033 PR 待其他组审阅。
- **G1**：确认 M1 消费字段、seat ID 生命周期、座位排序、adapter 的失败行为，以及 `available()` 与 M1 自有预约状态的边界。
- **G2**：确认现有 `room` 字段对 M2 的兼容性；M2 的申请、冲突和容量校验继续只依赖已冻结的 room 主键、名称、容量与启用状态。
- **G3/M3**：确认 room 主键及 room FK 兼容现有工单。M3 座位报修目前不在此处定义。
- **项目负责人 / infra**：协调 `app/main.py` 中 adapter 注入和应用装配归属。
- 公共 schema 必须先由受影响组确认；公共 schema PR 至少需一名其他组成员评审。当前 A–F 是角色占位，实际成员与账号尚待认领，所以本提案不填写个人确认者或 `Reviewed-by`。

## 迁移顺序依赖

`origin/main` 当前版本是 V6。LOCAL-033 在其后新增 V7，不改写 V1–V6。采用应用层 adapter 校验座位有效性，暂不为既有 V5 `reservation.seat_id` 增加 FK，避免对未知历史值臆造 seat 映射；该向后兼容策略仍需 G1/G2 审阅。

此前提案比较过两种策略：

1. **候选 A：保留数据库外键。** 后续版本先创建 D 的 building/seat 表并扩展 room；再用新的迁移重建 reservation 表，为 `seat_id` 增加外键。须另行决定旧 reservation 数据的保留、映射或拒绝规则及版本编号。
2. **候选 B：只用应用层校验。** 后续版本创建 D 空间表，但 reservation 暂不增加 seat 外键；由 M1 在创建预约时通过只读 adapter 校验 seat 归属。此方案迁移较简单，但数据库无法阻止非法 seat 引用。

LOCAL-033 选择在 V6 后新增 V7，并暂不为 V5 seat 引用增加外键。该决定不重排或改写已合入迁移，也不声明跨组 schema 评审已经完成。

## 不涵盖的范围

- M3 座位报修：当前 M3 请求模型和正式工单表都只有 `room_id`；增加 `seat_id`、可选性、归属校验、图片或工单迁移需要独立 M3/G3 契约与任务。
- M3→M1 维修写回：M1 的 `maintenance.hold_room/release_room` 是内部业务函数，不等同于跨模块网络接口。ADR-003 中 HTTP 路径、身份、重试、事务边界和失败语义均未冻结；本提案不实现或批准该写回。
- M2→M1 整教室占用及释放：M2-R06 另待 G1/G2 契约。
- 动态角色/权限管理；D-R03 当前固定 `admin` 写入授权不改变 D-R02。
- `app.main` 路由挂载、M1 adapter 注入和 M1 院系访问过滤，按独立责任组 PR 处理。

## 预计改动文件

- D-R03 的实际字段、迁移、管理 API、adapter 与测试见 [LOCAL-033](LOCAL-033-d-r03-space-master-data.md)；本文保留方案比较、消费边界和跨组评审事项。

PR 按责任组拆分：当前 LOCAL-033 为 G3 的 schema/seed/adapter/API；`app.main` 装配单独用 infra PR；用户院系策略由 G2/M1 接入 PR 实施。不得把不同业务组代码塞进同一个 PR。

## Given–When–Then 验收范围

LOCAL-033 对 G3 组件的验收结果见下表。跨组评审与主应用接入尚未完成，因此该表不声称 M1 端到端链路已交付。

| Given | When | Then |
|---|---|---|
| 空数据库和 V1–V6 历史数据库 | 应用 V7、重复执行种子 | schema 到 7；房间主键和业务引用保留；无重复演示记录且 `foreign_key_check` 通过 |
| 管理员、普通登录用户和匿名用户 | 读取及写入空间 API | 登录用户可读；仅管理员可写；未登录返回 401，非管理员写入返回 403 |
| 有效父记录或重复/无效父记录 | 对楼宇、院系、房间、座位执行 CRUD | 有效改动被持久化；重复值、缺失父项、空更新和停用约束返回相应拒绝状态 |
| 同一房间含启用和停用座位 | 调用 M1 adapter 的 `seats`、`seat_ids` 或 `available` | 仅返回静态有效 seat；D 不读取 M1 预约、开放时段、维修占用数据 |
| 房间关联的楼宇或院系后来停用 | 更新房间其他字段或读取空间目录 | 历史关联不被意外清空；adapter 将该房间下的座位视为不可用 |

## 验证与剩余风险

LOCAL-033 的相关迁移与空间测试为 95 passed；`scripts/ci.py` 为 679 passed，Git 范围、Note、Python 编译检查通过，pytest 报告 1 条 Starlette/httpx 弃用警告。跨组 PR 评审仍待完成。G3 的实现测试不覆盖主应用装配、M1 用户院系过滤、M2/M3 写回或真实浏览器验收。

剩余事项：由其他责任组审阅共享 schema、M1 adapter 协议与 admin 角色复用；另开 infra PR 挂载路由并注入 adapter；另开 G2/M1 任务实现用户院系过滤。不要把本地 G3 组件测试描述为全业务链验收。

## 实际结果

LOCAL-033 在 G3 工作分支新增 V7、种子、空间 CRUD API、只读 adapter 和行为测试。路由仍待 infra 装配；schema 与 adapter 契约仍待其他组在 PR 中实际评审。本文记录这些已选实现和未完成的接入边界，不代替评审结果。
