# LOCAL-028：D-R03 楼宇/座位主数据与 M1 adapter 契约提案

日期：2026-12-05。状态：提案，等待 G1、G2、G3 确认。责任组：G3（具体负责人待认领）。Issue：未创建，使用本地任务编号 LOCAL-028。PR #45 已合入本文，但 GitHub Review API 没有评审记录；合入不代表共享字段、接口或迁移顺序获批。本文只供负责人审阅，不代表共享契约已批准。

## 背景与追踪

需求：[D-R03](../requirements.md)；受影响的消费方包括 M1-R01、M1-R03、M1-R07、M1-R10 和现有 M2/M3 房间引用。架构分工见[架构说明](../architecture.md)。相关规格：[M1-LOCAL-004 座位详情](M1-LOCAL-004-seat-details.md)、[M1-LOCAL-007 预约迁移候选](M1-LOCAL-007-reservation-migration.md)、[M1-LOCAL-012 开放时段](M1-LOCAL-012-opening-hours.md)、[M1-LOCAL-013 维修占用](M1-LOCAL-013-maintenance-holds.md)。持久取舍仍以 [ADR-001 公共层归属](../../.agents/notes/proposed/architecture/2026-10-20-adr-001-public-layer-ownership.md) 和 [ADR-003 座位状态边界](../../.agents/notes/proposed/architecture/2026-10-20-adr-003-seat-state-integration.md) 为准；二者当前均为 proposed，不因本规格而采纳。

截至 2026-12-05，基于 `origin/main=8aba9af`，正式迁移为 V1–V5。PR #46 已将 M1 预约、预约状态历史、开放时段和维修占用表纳入 V5；`reservation.seat_id` 目前只有正整数检查，没有引用 seat 表的外键。V1 的 `room` 含 `id/name/capacity/is_active`；V1 种子有 3 间虚构教室，没有 building 或 seat 表。V2/V4 的 `repair_order.room_id` 和 V1 的 `room_application.room_id` 都引用 `room.id`。`app/d/spaces/__init__.py` 仍是占位；M1 已有读取协议和座位展示逻辑，但 `app/main.py` 未设置 `application.state.m1_spaces`，所以依赖该 adapter 的 M1 查座、预约与签到等路由在当前装配下 fail closed 并返回 503。

PJ-计划书 §4 的 D-R03 硬性要求是楼宇、房间（类型、院系、容量）、座位（编号、插座）的空间主数据，提供增删改查和种子数据。当前基线把 D-R03 标为 G3 范围；本提案只讨论其中的 schema 与 M1 只读 adapter 契约，不把管理 CRUD 从 D-R03 删除或标成已完成。管理 CRUD 和种子实现仍须在后续 G3 实施任务中交付。

M1 目前的协议形状来自 `app/m1/reservations.py`、`app/m1/seats.py`：

- `Spaces.seat_ids(db, room_id) -> Iterable[int]`
- `Spaces.available(db, seat_id, start, end) -> bool`
- `SeatCatalog.seats(db, room_id) -> Iterable[Seat]`，其中 `Seat` 字段为 `id`、`label`、`location`、`has_power`

`available()` 的业务语义尚未冻结。M1 用它判断座位是否能用于给定时段，同时由 M1 自己检查预约冲突、开放时段与维修 hold。仓库规则明确 M1 管预约时段和可预约状态，D 管座位身份、位置、插座等主数据；因此不能把 M1 预约或维修状态复制成 D 的座位状态。

## 范围与约束

- 本提案讨论 D-R03 的 building/room/seat schema、幂等种子约束，以及 M1 需要的只读 adapter 接口；字段和接口均待三组确认。D-R03 的完整交付还必须包括 building、room（类型、院系、容量）、seat（编号、插座）的管理 CRUD 与种子数据，CRUD 不在本提案中实施，但保留为后续 G3 实现范围。
- 保留 V1 的 `room.id/name/capacity/is_active` 及现有含义；对共享表只做经确认的向后兼容扩展，不改写已提交迁移。
- D 维护空间与座位主数据；M1 继续写入自己的预约与预约历史。D adapter 只读，不得写 M1 表；M1 不写 D 主数据。
- 在同一 FastAPI/SQLite 单体中优先讨论传入调用方连接的 Python adapter；是否增加 HTTP API 另行确认，不能把 M3→M1 写回当成本提案授权。
- 管理 CRUD 的页面/API、字段级校验、删除/停用行为及操作权限映射仍是待定实现细节。G3 负责提出 CRUD 方案；G2 须确认可执行这些操作的角色、permission code 与授权配置方式，并确认房间院系是否复用现有用户/审批院系主数据。后续实现须覆盖创建、读取、更新、删除或经确认的停用操作以及拒绝无权限写入；未完成这些能力前不得宣称 D-R03 完成。
- 不添加图片、楼层/坐标/GIS、空间搜索等未被现有需求和 M1 consumer protocol 要求的字段或功能；如使用这些信息，先开新范围评估。
- 不在本提案中实现代码、迁移、种子或 API；不修改 M3 `repair_order` 契约。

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

**提议方案：** A 的规范化关系模型 + A 的只读 Python adapter。稳定整数 seat ID 与当前 M1 协议兼容；M1 保持预约状态所有权；共享 SQLite 的只读连接也符合单体架构。该建议尚待 G1、G2、G3 确认，不能视为字段冻结或实施授权。

### 待确认的最小字段与行为

以下仅为供评审的候选，不是冻结契约：

- building：稳定主键和必填显示名称；其创建、读取、更新、删除或停用属于后续管理 CRUD。
- room：保留现有 `id/name/capacity/is_active`；新增 building 外键和 D-R03 要求的类型、院系归属。类型候选为受控 `room_type` code；是否需独立类型词表由 G3 提案、G2 确认。院系候选为指向共享院系主数据的 `department_id`；若 G2 确认当前没有可复用目录，则由 G2/G3 决定使用稳定院系 code 还是新增院系目录，不能遗漏院系归属。`capacity` 保留为房间容量字段。楼宇名称是否需要唯一、房间是否允许跨 building 重名，需 G2/G3 确认；当前 room name 全局唯一约束不可在本提案中放宽。
- seat：稳定整数主键、所属 room 外键、房间内显示编号/label（满足 D-R03 的编号要求）、位置描述、`has_power`（满足插座属性要求）。是否需要 D 所有的资产停用字段，及其与 M1 可预约状态的区别，需 G1/G3 确认。
- 管理 CRUD：后续实现至少须维护 building、room 的类型/院系/容量、seat 编号/插座及所确认的其他主数据字段，并提供种子数据。G3 提交操作和删除/停用语义；G2 确认操作所需角色、permission code 和角色授权入口，并确认院系目录是否与 D-R01/D-R02 或 M2 审批数据共享。权限和页面/API 尚未冻结，不在本提案中假定任何角色可写。
- 外键默认限制删除有预约或工单引用的主数据；改名、停用、物理删除的维护规则与管理 CRUD 一并另行确认。
- M1 adapter 的 `seat_ids` 和 `seats` 只返回归属指定 room 的 seat；结果排序是否按 label 或稳定主键也需由 G1 确认。
- 对 `available(db, seat_id, start, end)`，建议限定为 D 主数据层的静态可用条件（例如 seat/room 存在、未被 D 停用；D 是否还负责提供基础开放时间待确认）。它不得查询 M1 的 reservation、opening-hours override 或 maintenance-hold 状态。M1 继续独立组合自己的冲突、开放时段和维修状态，再得出面向用户的可预约状态。G1/G3 须先确认现有方法是否能准确表达该边界；若不能，须在新 spec 中调整协议，不在本提案中自行改名或改签名。

## 责任与确认边界

- **G3**：作为 D-R03 和 `app/d/spaces`、`database/`、`app/bootstrap.py` 的责任组，提出 building/room/seat 字段、FK、种子和 adapter 实现方案。
- **G1**：确认 M1 消费字段、seat ID 生命周期、座位排序、adapter 的失败行为，以及 `available()` 与 M1 自有预约状态的边界。
- **G2**：确认现有 `room` 字段对 M2 的兼容性；M2 的申请、冲突和容量校验继续只依赖已冻结的 room 主键、名称、容量与启用状态。
- **G3/M3**：确认 room 主键及 room FK 兼容现有工单。M3 座位报修目前不在此处定义。
- **项目负责人 / infra**：协调 `app/main.py` 中 adapter 注入和应用装配归属。
- 公共 schema 必须先由受影响组确认；公共 schema PR 至少需一名其他组成员评审。当前 A–F 是角色占位，实际成员与账号尚待认领，所以本提案不填写个人确认者或 `Reviewed-by`。

## 迁移顺序依赖

main 当前的最新正式版本是 V5。PR #46 已合入 `V5__m1_reservations.sql`；不能在该迁移提交后改写 V5，也不能让 D-R03 重复使用 V5。D-R03 的正式迁移及 `reservation.seat_id` 的外键策略仍须 G1/G2/G3 确认。

可评审的后续顺序有两种：

1. **候选 A：保留数据库外键。** 后续版本先创建 D 的 building/seat 表并扩展 room；再用新的迁移重建 reservation 表，为 `seat_id` 增加外键。须另行决定旧 reservation 数据的保留、映射或拒绝规则及版本编号。
2. **候选 B：只用应用层校验。** 后续版本创建 D 空间表，但 reservation 暂不增加 seat 外键；由 M1 在创建预约时通过只读 adapter 校验 seat 归属。此方案迁移较简单，但数据库无法阻止非法 seat 引用。

候选方案不预定版本号，也未被采纳。不得因 LOCAL-026 的旧候选提交而重排或改写已合入的 V5；G1/G3（并由 G2 确认 room 兼容性）应在新增 schema 实现前明确迁移顺序、外键策略及旧数据处理。

## 不涵盖的范围

- M3 座位报修：当前 M3 请求模型和正式工单表都只有 `room_id`；增加 `seat_id`、可选性、归属校验、图片或工单迁移需要独立 M3/G3 契约与任务。
- M3→M1 维修写回：M1 的 `maintenance.hold_room/release_room` 是内部业务函数，不等同于跨模块网络接口。ADR-003 中 HTTP 路径、身份、重试、事务边界和失败语义均未冻结；本提案不实现或批准该写回。
- M2→M1 整教室占用及释放：M2-R06 另待 G1/G2 契约。
- 动态角色/权限管理的具体实现不在此处决定；D-R03 管理 CRUD 是仍须交付的后续范围，其操作人、授权粒度、页面/API 和删除/停用细节待 G2/G3 确认。
- 迁移文件、adapter、main 装配、M1 reservation FK 与任意业务写入。

## 预计改动文件

- `docs/specs/LOCAL-028-d-spaces-m1-adapter-contract.md`：记录 D-R03 候选 schema、M1 消费协议、组间确认和迁移依赖。

本提案如获确认，实现须再拆为责任组内任务/PR：G3 的 D schema/seed/adapter，以及需要修改的 G1 M1 migration/行为接入；infra 负责 main 装配协调。不得将两个责任组业务代码塞进同一 PR。

## Given–When–Then 验收草案

以下条件仅供负责人确认；只有确认后的契约才可作为实现验收：

| Given | When | Then |
|---|---|---|
| 空数据库以及已存在的 V1–V4 历史数据 | 按最终确认的连续迁移顺序初始化，再将幂等种子各执行两次 | 至少存在约定的 building、room、seat 与演示用户；无重复行，原有 room.id 与 M2/M3 引用保留，所有 FK 检查通过 |
| 同一 room 有多个 seat，且座位编号、位置和插座属性不同 | M1 adapter 按 room 调用 `seats` 或 `seat_ids` | 只返回该 room 的 D 主数据；seat ID 稳定且每项含确认后的 label、location、has_power |
| D master record 不存在或不符合确认后的静态有效条件 | M1 搜索或创建调用 `available` | adapter 按确认的 false/拒绝语义处理；不得自行创建空间数据或写入 M1 表 |
| seat 符合 D 静态条件，但该时段已有 M1 预约、关闭时段或维修 hold | M1 搜索或创建执行现有逻辑 | 仍由 M1 检查并拒绝/过滤；D 的 `available` 不覆盖这些 M1 状态 |
| 按最终确认的 D-R03 角色/权限配置，管理员与无管理权限用户分别登录 | 管理员对楼宇、房间类型/院系/容量、座位编号/插座执行获准的创建、读取、更新、删除或停用操作；普通用户尝试写操作 | 管理操作按确认的校验和删除/停用规则生效，无权限写入被拒绝；种子可幂等重复执行。具体权限码、CRUD 表面和删除语义由 G2/G3 在实现 spec 冻结 |
| M1 adapter 未注入应用 | 请求依赖该 adapter 的 M1 路由 | 按现状 fail closed，返回 503，不产生预约或其他写入 |
| 既有 M2 申请和 M3 工单引用 room | 应用 D 主数据迁移 | `room.id` 和现有 V1 字段保持兼容，业务记录保留 |

## 验证计划与风险

这是契约提案，不改代码或数据库，本轮不运行 pytest/CI。获 G1/G2/G3 确认、迁移顺序冻结后，另开实现 spec；相应测试至少覆盖空库安装、幂等种子、迁移升级保留旧 FK、adapter 真实查询、非法 room/seat、M1 预约冲突、open-hours 和 maintenance hold，以及 adapter 未注入时的 fail-closed 行为。后续 D-R03 CRUD 实现还须覆盖类型/院系/容量及座位编号/插座字段的持久化、授权允许与拒绝路径、删除/停用约束和种子幂等性。

主要未决项为 `available()` 语义、seat 是否有 D 管理的资产停用属性、room 类型的词表形式、院系字段是否复用共享目录、D-R03 CRUD 的操作人/权限码/API/删除语义、M1 seat FK 所需迁移先后。未解决前不要声称 M1 查座/预约端到端已接通或 D-R03 已完成。D-R03 完成判断必须覆盖楼宇、含类型/院系/容量的房间、含编号/插座的座位、管理 CRUD 与种子数据。

## 实际结果

仅新增本契约提案文件。代码、测试、迁移、种子和应用装配均未修改；人工确认尚待 G1、G2、G3 负责人完成。
