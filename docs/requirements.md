# 需求基线与实现追踪

基线日期：2026-10-20。来源：[课程任务书](Pj-任务书.md)、[PJ 计划书](PJ-计划书.md)。本文件维护需求状态、首轮实现范围与证据；集成顺序和公共依赖见 [架构](architecture.md)。

状态更新：2026-12-07。下表区分代码实现、PR 合入、跨组评审和真实环境验收状态。

## 当前整合状态

截至 2026-12-07，当前 main 已包含需求表中 M1/M2/M3 主路径、D-R03 空间主数据、D-R05 首批审计和 M3→M1 维修占用调用端（PR #77）。PR #81–#85 已完成首页、使用说明及三组业务页面的正式化。下表仍有若干实现状态未随 PR 更新；真实账号、浏览器/部署验收和必需的跨组人工评审分别列出，源码合并不代表这些事项已完成。

此前整合批次及其 PR/CI 记录见 [LOCAL-010](specs/LOCAL-010-branch-integration.md)；G2 登录和申请审批的接入记录见 [LOCAL-012](specs/LOCAL-012-g2-integration.md)。源码合入和 CI 通过不代表公共契约评审或人工验收完成。

## 本轮口径

- 目标是三条最小业务链：M1 搜索→预约；M2 登录→申请→一级审批；M3 文字报修→派单→维修中。
- “部分待开发”表示只安排下表注明的子范围，其余部分仍保留。统一延期原因 R1：首轮仅两天，先完成主路径，后续按 Review 2 计划补充；任何删减仍需确认课程要求。
- 全部验收条件以 Given–When–Then 描述。表内延期需求的条件是后续候选验收，涉及通知/定时等未决范围需先确认后细化，不能直接据此扩展本轮。
- G2 来源规格记载的申请角色为 `teacher`、`org_leader`，普通 `student` 用于无权限拒绝演示，详见 [G2-LOCAL-001](specs/G2-LOCAL-001-auth-session-rbac.md)。PR #28 已接入登录、会话与运行时授权；角色事实不代表所有公共契约均已通过跨组评审。

## M1：G1（A、B）

| ID | 需求 | Given–When–Then 验收 | 本轮安排 | 实现 / 测试 / PR |
|---|---|---|---|---|
| M1-R01 | 自习室、开放时间与院系管理 | Given 管理员及房间主数据，When 配置开放时间和院系限制，Then 搜索与预约遵循配置且普通用户不能更改。 | 开放时段配置、D-R03 空间主数据/adapter、G2 会话院系和 M1 搜索/预约院系过滤已随 PR #59、#61、#62 合入；真实账号和浏览器验收待完成 | [开放时段配置](specs/M1-LOCAL-012-opening-hours.md) / [D-R03](specs/LOCAL-033-d-r03-space-master-data.md) / [应用接入](specs/LOCAL-034-spaces-route-mount.md) / [院系访问规格](specs/LOCAL-038-m1-department-visibility.md)
| M1-R02 | 配置教室/运营角色权限 | Given 管理员与权限项，When 变更角色授权，Then 相关接口按新授权允许或拒绝。 | PR #63 已合入并由 V10 登记 `m1:manage_opening_hours` 与 `m1:operate`，默认授予 `admin`；LOCAL-044 已将 M1 管理路由接入 D RBAC，本地受影响 M1 测试通过；PR #64 的 GitHub Review 列表无跨组评审记录，真实管理员账号验收待完成 | [LOCAL-043](specs/LOCAL-043-m1-role-permissions.md) / [LOCAL-044](specs/LOCAL-044-m1-permission-enforcement.md) / [PR #64](https://github.com/lyjlyjlyjly/campus-seat-reservation/pull/64) |
| M1-R03 | 整点预约、最多 4 小时 | Given 可预约座位和开放时段，When 提交整点 1–4 小时且无冲突的预约，Then 保存；非整点、超过上限、结束不晚于开始或冲突时拒绝且不新增记录。 | 核心规则与正式迁移已实现；LOCAL-034 在应用启动检测到 V7 后注入 D adapter，M1 API 可读取正式座位主数据；浏览器人工验收待完成 | [模块实现](../app/m1/reservations.py) / [行为测试](../tests/m1/test_reservations.py) / [迁移与适配器](specs/LOCAL-033-d-r03-space-master-data.md) / [应用接入](specs/LOCAL-034-spaces-route-mount.md)
| M1-R04 | 每室每日动态码签到 | Given 有效预约和当日教室编码，When 输入匹配编码，Then 完成签到；错误编码或非本人预约被拒绝。 | 签到服务、本人 HTTP 入口、教室码展示与行为测试已实现；真实账号和浏览器验收待完成 | [内部服务与测试](specs/M1-LOCAL-008-attendance.md) / [本人签到入口与运维命令](specs/M1-LOCAL-009-check-in-entry.md) / [教室码展示](specs/M1-LOCAL-010-operations.md) |
| M1-R05 | 开始前及未签到提醒 | Given 预约未取消且满足时间条件，When 到达规定提醒时点，Then 按获准渠道提醒且不重复。 | 采用站内提醒；预约页打开时每分钟刷新，用户可主动启用浏览器桌面提示。页面关闭时不投递，真实浏览器权限验收待完成 | [站内提醒与测试](specs/M1-LOCAL-011-reminders-and-history.md)、[LOCAL-060](specs/LOCAL-060-m1-r05-browser-reminders.md) |
| M1-R06 | 超时未签到取消与违约 | Given 开始后 15 分钟仍未签到，When 超时处理执行，Then 预约释放并只记一次违约；通知方式另行确认。 | 幂等处理与 30 秒 watch 命令已实现；systemd service 模板已提供；真实主机路径、账号、数据库配置与启用验收待完成，提醒渠道另行确认 | [内部服务与测试](specs/M1-LOCAL-008-attendance.md) / [单次执行命令](specs/M1-LOCAL-009-check-in-entry.md) / [轮询处理](specs/M1-LOCAL-010-operations.md) / [systemd 部署模板](specs/LOCAL-031-m1-no-show-scheduler.md) |
| M1-R07 | 按房间、时段等搜索座位 | Given 主数据和已有预约，When 按教室、时段搜索，Then 仅返回该时段可预约座位；后续启用插座筛选时结果满足该条件。 | 房间/时段、插座筛选及 LOCAL-042 院系范围过滤已实现；M1 搜索与预约目录使用 D adapter，PR #62 已合入，真实浏览器验收待完成 | [搜索与座位详情](specs/M1-LOCAL-003-reservation-page.md) / [插座筛选](specs/M1-LOCAL-004-seat-details.md) / [空间 adapter](specs/LOCAL-033-d-r03-space-master-data.md) / [应用接入](specs/LOCAL-034-spaces-route-mount.md) / [LOCAL-042](specs/LOCAL-042-m1-department-filter.md) / [PR #62](https://github.com/lyjlyjlyjly/campus-seat-reservation/pull/62)
| M1-R08 | 历史与一键再约 | Given 本人的历史预约，When 点击再约并选择新时段，Then 带入同一座位并重新校验可约性；不能读取他人历史。 | LOCAL-046 的服务端本人来源校验和普通预订复核已随 PR #65 合入；真实账号与浏览器验收待完成 | [LOCAL-046](specs/LOCAL-046-m1-history-rebook.md) / [预约实现](../app/m1/reservations.py) / [专项测试](../tests/m1/test_rebooking.py) / [页面交互](../web/assets/m1/booking.js) / [PR #65](https://github.com/lyjlyjlyjly/campus-seat-reservation/pull/65) |
| M1-R09 | 预约、签到、违约统计 | Given 已确认的签到和违约数据，When 运营人员按教室/日期查询，Then 表格聚合与基础记录一致。 | 按教室和北京时间日期汇总的服务、管理员 API 与行为测试已实现；真实数据和管理员验收待完成 | [内部服务与测试](specs/M1-LOCAL-008-attendance.md) / [管理员查询](specs/M1-LOCAL-010-operations.md) |
| M1-R10 | 座位状态来源追溯 | Given M1/M2/M3 等合法来源的状态变更，When 查询历史，Then 可看到来源和引用号；重复写回不制造重复状态。 | M1 整教室占用逻辑已由 PR #50 合入；V13 时段占用 schema 已由 PR #73 合入，V14 无期限维修占用 schema 已由 PR #74 合入；G1 接收 API PR #75 已合入；G3 调用端已随 PR #77 合入；PR #77 的 GitHub Review 列表无跨组评审记录，真实账号与部署联调待完成 | [M1 本人状态历史](specs/M1-LOCAL-011-reminders-and-history.md) / [整教室占用](specs/M1-LOCAL-014-room-blocks.md) / [LOCAL-032](specs/LOCAL-032-room-block-migration.md) / [LOCAL-055](specs/LOCAL-055-m1-seat-maintenance-hold-schema.md) / [LOCAL-056](specs/LOCAL-056-maintenance-seat-hold-lifecycle.md) / [LOCAL-057](specs/LOCAL-057-m1-maintenance-seat-api.md) / [LOCAL-058](specs/LOCAL-058-m3-maintenance-http.md) / [PR #75](https://github.com/lyjlyjlyjly/campus-seat-reservation/pull/75) / [PR #77](https://github.com/lyjlyjlyjly/campus-seat-reservation/pull/77) |

## M2：G2（C、D）

| ID | 需求 | Given–When–Then 验收 | 本轮安排 | 实现 / 测试 / PR |
|---|---|---|---|---|
| M2-R01 | 申请角色门槛 | Given 有/无申请权限的演示账号，When 提交申请，Then 仅有权限者可创建记录；无权限返回拒绝。 | 角色检查和拒绝路径已随 PR #28 合入；真实账号与浏览器验收待完成 | [M2 路由](../app/m2/router.py)；申请角色见本轮口径，依赖 D-R01/D-R02 / [PR #28](https://github.com/lyjlyjlyjly/campus-seat-reservation/pull/28) |
| M2-R02 | 教室、时段、用途和人数申请 | Given 有权限的用户和开放房间，When 必填信息完整、人数不超容量、时段合法，Then 保存申请；非法输入被拒绝。 | 申请校验随 PR #28 合入；LOCAL-036 增加可配置时长上限，本地 42 项 M2 测试及 685 项全量 CI 通过，PR #56 已合入；真实申请流程验收待完成 | [G2 申请规格](specs/G2-LOCAL-002-room-application.md)、[LOCAL-036](specs/LOCAL-036-m2-configurable-duration.md)、[M2 行为测试](../tests/m2)；依赖 V1 与 D-R01/D-R02 / [PR #56](https://github.com/lyjlyjlyjly/campus-seat-reservation/pull/56) |
| M2-R03 | 多级通过/驳回 | Given 待审申请，When 有权限审批员操作，Then 按本级状态通过或驳回；普通用户与重复非法流转被拒绝。 | 两级状态流转、任一级驳回及不同账号完成二级审批已随 PR #60 合入；逐级审计范围见 D-R05，真实账号审批验收待完成 | [G2-LOCAL-002](specs/G2-LOCAL-002-room-application.md)、[LOCAL-040](specs/LOCAL-040-m2-two-stage-approval.md) / [PR #60](https://github.com/lyjlyjlyjly/campus-seat-reservation/pull/60) |
| M2-R04 | 超时撤销 | Given 某级超过配置处理时限或开始时间已过，When 定时处理，Then 申请仅撤销一次，不允许继续审批。 | 幂等命令与 systemd 周期调度模板已实现；LOCAL-040 已随 PR #60 合入，并在进入 PENDING_L2 时刷新阶段计时；真实主机的时限、数据库路径、账号配置和启用验收仍待完成 | [LOCAL-025](specs/LOCAL-025-m2-approval-timeout.md)、[LOCAL-030](specs/LOCAL-030-m2-timeout-scheduler.md)；实现 PR [#44](https://github.com/lyjlyjlyjly/campus-seat-reservation/pull/44)，调度模板 PR [#48](https://github.com/lyjlyjlyjly/campus-seat-reservation/pull/48) |
| M2-R05 | 申请人撤销与状态查询 | Given 本人的申请，When 查询或在允许状态撤销，Then 返回当前状态或完成撤销；不可修改他人申请。 | 本人列表/详情查询及待审撤销经 [PR #41](https://github.com/lyjlyjlyjly/campus-seat-reservation/pull/41) 合入 main（2026-12-05）；已批准申请撤销不在此范围；人工验收待完成 | [LOCAL-024](specs/LOCAL-024-m2-applicant-withdrawal.md)；[PR #41](https://github.com/lyjlyjlyjly/campus-seat-reservation/pull/41) |
| M2-R06 | 审批占用 M1 座位及恢复 | Given 已确认的占用/恢复契约，When 最终审批或撤销，Then M1 整教室时段状态与申请一致并可按申请来源追溯。 | M1 来源查询随 PR #79 合入；G2 调用及恢复随 [PR #80](https://github.com/lyjlyjlyjly/campus-seat-reservation/pull/80) 于 2026-12-06 合入，本地与 GitHub CI 通过；PR #80 的 GitHub Review 列表无跨组评审记录，真实浏览器与账号验收待完成 | [LOCAL-061](specs/LOCAL-061-m1-room-block-source-lookup.md)、[LOCAL-062](specs/LOCAL-062-m2-room-application-blocks.md)、[M1/M2 契约](M1_M2_API_CONTRACT.md) |

## M3：G3（E、F）

| ID | 需求 | Given–When–Then 验收 | 本轮安排 | 实现 / 测试 / PR |
|---|---|---|---|---|
| M3-R01 | 文字报修 | Given 登录用户和有效房间/座位，When 提交类型及描述，Then 创建 REPORTED 工单；未知位置、缺少必填信息时拒绝。 | 房间/座位文字报修及 V8 兼容迁移已随 PR #55 合入；图片按 PJ 计划书明确本轮不做，不列为未实现组件；真实账号和浏览器验收待完成 | [正式迁移与验证](specs/LOCAL-016-m3-repair-order-migration.md)、[权限初始化](specs/LOCAL-021-m3-repair-permissions.md)、[创建](specs/M3-LOCAL-005-report-create.md)、[本人查询](specs/M3-LOCAL-006-order-queries.md)、[座位报修](specs/LOCAL-035-m3-seat-reporting.md) / [PJ 计划书](PJ-计划书.md) |
| M3-R02 | 手动派单 | Given REPORTED 工单与合法维修人员，When 管理员指派，Then 记录受理人并进入 ASSIGNED；无权限者不能派单。 | 模块源码与正式 V2 工单表已合入（PR #32）；V3 已初始化 `repair:assign`（LOCAL-021）；真实账号联调和人工验收待完成 | [M3-LOCAL-007](specs/M3-LOCAL-007-manual-assignment.md)、[PR #20](https://github.com/lyjlyjlyjly/campus-seat-reservation/pull/20)、[LOCAL-016](specs/LOCAL-016-m3-repair-order-migration.md)、[LOCAL-021](specs/LOCAL-021-m3-repair-permissions.md)；人员资格与真实登录仍待联调 |
| M3-R03 | 工单状态流转 | Given 已派单工单，When 授权人员开始维修，Then ASSIGNED→IN_REPAIR；非法跳转被拒绝且原状态不变。 | 首阶段本人受理、开始维修与状态规则已合入；PR #32 补齐正式工单表；LOCAL-018 增加维修开始前重新指派；V3 初始化 `repair:start`（LOCAL-021）；LOCAL-022 增加 IN_REPAIR→PENDING_ACCEPTANCE 完工提交；LOCAL-023 增加待验收→DONE/IN_REPAIR 的报修人验收与驳回；真实账号和浏览器验收待完成 | [状态规则](specs/M3-LOCAL-002-state-transitions.md)、[开始维修](specs/M3-LOCAL-008-start-repair.md)、[LOCAL-016](specs/LOCAL-016-m3-repair-order-migration.md)、[LOCAL-018](specs/LOCAL-018-m3-reassignment.md)、[LOCAL-021](specs/LOCAL-021-m3-repair-permissions.md)、[LOCAL-022](specs/LOCAL-022-m3-completion.md)、[LOCAL-023](specs/LOCAL-023-m3-acceptance.md) |
| M3-R04 | 超时升级 | Given 已超过获准派单/维修时限的工单，When 超时扫描，Then 每阶段最多记录一次可追溯升级事件；不重派、不发通知。 | PR #66、#67 已合入；LOCAL-049 已随 PR #67 实现扫描、查询、幂等 CLI 和 systemd timer；真实 Linux 部署、账号联调与浏览器验收待完成 | [LOCAL-047](specs/LOCAL-047-m3-timeout-escalation.md)、[LOCAL-049](specs/LOCAL-049-m3-timeout-escalation-processing.md) |
| M3-R05 | 验收与评价 | Given 待验收工单，When 报修人验收，Then 通过后 DONE 并可保存 1–5 星评价，失败退回 IN_REPAIR；他人不可验收。 | 模块实现与本地测试完成（LOCAL-023）；复用 `repair:report` 并要求报修人身份；真实账号联调、浏览器人工验收与公共契约评审待完成 | [LOCAL-023](specs/LOCAL-023-m3-acceptance.md)、[验收/驳回 API 测试](../tests/m3/test_acceptance.py)、[页面行为测试](../tests/m3/order_pages.test.cjs) |
| M3-R06 | 维修下架座位及恢复 | Given 合法维修工单，When 经 HTTP 进入维修/验收完成，Then M1 下架/恢复座位，失败和重试符合冻结契约。 | V13、V14 schema 已分别随 PR #73、#74 合入；G1 接收端 PR #75 已合入；G3 调用端已随 PR #77 合入；PR #77 的 GitHub Review 列表无跨组评审记录，真实账号与部署联调待完成 | [LOCAL-055](specs/LOCAL-055-m1-seat-maintenance-hold-schema.md) / [LOCAL-056](specs/LOCAL-056-maintenance-seat-hold-lifecycle.md) / [LOCAL-057](specs/LOCAL-057-m1-maintenance-seat-api.md) / [LOCAL-058](specs/LOCAL-058-m3-maintenance-http.md) / [PR #75](https://github.com/lyjlyjlyjly/campus-seat-reservation/pull/75) / [PR #77](https://github.com/lyjlyjlyjly/campus-seat-reservation/pull/77) / [ADR-003](../.agents/notes/proposed/architecture/2026-10-20-adr-003-seat-state-integration.md) |

## D：公共层

| ID | 归属与需求 | Given–When–Then 验收 | 本轮安排 | 实现 / 测试 / PR |
|---|---|---|---|---|
| D-R01 | G2：登录与会话 | Given 虚构演示账号，When 正确登录，Then 设置 HttpOnly Cookie、服务端只存令牌哈希；错误凭据被拒绝，退出后旧会话失效。 | 登录、登出和服务端会话认证已随 PR #28 合入；PR #61 已增加每请求读取的账号院系身份及管理员配置 API；真实账号验收待完成 | [口令工具 PR #17](https://github.com/lyjlyjlyjly/campus-seat-reservation/pull/17)、[认证模块](../app/d/auth/)、[LOCAL-041 规格](specs/LOCAL-041-m2-department-identity.md) |
| D-R02 | G2：RBAC | Given 固定角色及权限种子，When 访问受限操作，Then 按当前授权允许/拒绝；管理员调整映射后后续请求立即采用新权限。 | V1 固定角色与 room:* 种子、PR #28 运行时认证及 V3 的五项 `repair:*` 权限已合入；非 admin 角色权限映射管理已随 PR #57 合入；该 PR 的 GitHub Review 列表无跨组评审记录，真实管理员账号验收待完成 | [数据库 PR #11](https://github.com/lyjlyjlyjly/campus-seat-reservation/pull/11)；运行时认证见 [LOCAL-012](specs/LOCAL-012-g2-integration.md)；M3 权限接入见 [LOCAL-021](specs/LOCAL-021-m3-repair-permissions.md)；[LOCAL-037](specs/LOCAL-037-dynamic-role-permissions.md) / [PR #57](https://github.com/lyjlyjlyjly/campus-seat-reservation/pull/57) |
| D-R03 | G3：空间主数据 | Given 空业务库，When 初始化及种子各执行两次，Then 虚构楼宇、房间、座位和用户存在且不重复、外键有效。 | V7 主数据与 PR #54 应用接入已合入；PR #59 增加 V9 可选用户院系字段及院系可见范围 adapter；G2 会话字段与 M1 消费逻辑分别见 PR #61 和 LOCAL-042。PR #53/#54 的 GitHub Review 列表无跨组评审记录，真实种子与浏览器验收待完成 | [LOCAL-033](specs/LOCAL-033-d-r03-space-master-data.md)、[V7 迁移](../database/migrations/V7__d_spaces.sql)、[LOCAL-028 契约](specs/LOCAL-028-d-spaces-m1-adapter-contract.md)、[院系访问规格](specs/LOCAL-038-m1-department-visibility.md) / [PR #53](https://github.com/lyjlyjlyjly/campus-seat-reservation/pull/53) / [PR #54](https://github.com/lyjlyjlyjly/campus-seat-reservation/pull/54) |
| D-R04 | G3 约定、三组页面采用：即时提示 | Given 当前操作成功或失败，When 页面收到结果，Then 显示对应提示；不创建异步通知。 | 首页和使用说明及 M1/M2/M3 页面正式化分别随 PR #81、#82、#84、#85 合入；PR #83 修正 M2 根级页面的责任组门禁；页面保留必要状态与结果反馈；真实浏览器验收和课程异步通知差异确认待完成 | [LOCAL-063](specs/LOCAL-063-frontend-copy-and-user-guide.md) / [使用说明](使用说明.md) / [PR #81](https://github.com/lyjlyjlyjly/campus-seat-reservation/pull/81) / [PR #82](https://github.com/lyjlyjlyjly/campus-seat-reservation/pull/82) / [PR #83](https://github.com/lyjlyjlyjly/campus-seat-reservation/pull/83) / [PR #84](https://github.com/lyjlyjlyjly/campus-seat-reservation/pull/84) / [PR #85](https://github.com/lyjlyjlyjly/campus-seat-reservation/pull/85) / [M3 交接](m3/INTEGRATION.md)；真实浏览器验收和课程异步通知要求的差异仍待确认 |
| D-R05 | G2：操作审计 | Given 关键管理操作，When 操作完成，Then 记录操作者、时间、对象和动作，不写入密码或会话明文。 | LOCAL-050 契约的跨组协调经负责人确认已完成；V12 schema 与 G2/G1/G3 首批审计实现（PR #69–#72）均已合入；这四个 PR 的 GitHub Review 列表均为空，按仓库要求仍待补齐跨组评审凭证和真实账号验收 | [LOCAL-050 契约](specs/LOCAL-050-d-r05-audit-contract.md)、[LOCAL-051 schema](specs/LOCAL-051-d-r05-audit-schema.md)、[LOCAL-052 G2 实现](specs/LOCAL-052-d-r05-g2-audit.md)、[LOCAL-054 M3 接入](specs/LOCAL-054-m3-d-r05-audit.md) / [PR #69](https://github.com/lyjlyjlyjly/campus-seat-reservation/pull/69) / [PR #70](https://github.com/lyjlyjlyjly/campus-seat-reservation/pull/70) / [PR #71](https://github.com/lyjlyjlyjly/campus-seat-reservation/pull/71) / [PR #72](https://github.com/lyjlyjlyjly/campus-seat-reservation/pull/72) |

## 附加项与工程交付

| ID / 项目 | 范围与验收 | 状态 / 证据 |
|---|---|---|
| EXT-01 自然语言业务代理 | 附加项；优先保证主线要求。本轮不建设代理。 | 不做；若改变范围先重审计划 |
| 仓库骨架与协作规则 | 可启动入口、三组目录、规则和 Note、统一 CI 检查、按三组绘图；实际验收见 spec。 | [SPEC-000](specs/000-repository-bootstrap.md)，待人工验收 |
| 正式公共层与技术决策 | 真实三组确认，ADR 状态有证据，成员与目录映射可追溯。 | [决策索引](decisions/README.md)，尚待确认 |
| 测试部署、生产审批与回滚 | 检查后自动部署测试环境；人工发布生产、可追溯版本和数据库备份/回滚演练。 | [LOCAL-078](specs/LOCAL-078-continuous-delivery.md) 已实现候选工作流、主机脚本和同 schema 故障回退。常驻测试环境、main 合入、生产审批和生产恢复演练待完成，见[发布流程](release-process.md) |
| schema 演进演示 | 从空库重放真实业务迁移，再展示一次新增版本和兼容性处理。 | V2 增加工单表，V3 增加报修权限映射，V4 重建工单表并增加完工/验收/评价列；LOCAL-023 在不改 schema 的前提下开放 DONE 与评价；空库、V1 与 V3 升级行为见 [LOCAL-016](specs/LOCAL-016-m3-repair-order-migration.md)、[LOCAL-021](specs/LOCAL-021-m3-repair-permissions.md)、[LOCAL-022](specs/LOCAL-022-m3-completion.md)、[LOCAL-023](specs/LOCAL-023-m3-acceptance.md)，课程展示和人工验收仍待完成 |
| 行为与故意破坏实验 | 每个业务模块有真实测试，至少一次破坏规则导致测试失败并恢复。 | G1 的 [M1-IMPLEMENTATION](specs/M1-IMPLEMENTATION.md)、G2/M3 来源规格均留有历史实验记录；本轮未重做，CI 通过不替代人工验收；基础设施检查和模块 CI 不替代人工验收 |

## 更新规则与风险

需求范围改变须保留原 ID 和未完成部分，并写明原因、确认依据和后续安排。完成时将“实现 / 测试 / PR”填为可点击证据，部分通过不得标成全部完成。G1 汇总本文件，各组维护自己需求的事实。

| 风险 | 应对 | 当前责任 |
|---|---|---|
| 公共身份/字段未确认或依赖未接入 | 先完成共享层评审，确认正式迁移与权限映射；保持认证缺失时拒绝操作 | 三组代表、项目负责人 |
| 骨架被当成业务完成 | 逐项维护以上证据列；Review 用真实业务链验收 | 各组 |
| AI 的测试只覆盖常量或模拟逻辑 | 审查可观察结果，补拒绝路径及故意破坏实验 | 实现人、评审人 |
| 两天内不断扩范围 | 延期项保持可见，新想法先记录后评审 | 项目负责人 |
| 服务器未准备而宣称交付完成 | 本轮明确本机与 CI 范围；后续排部署任务 | 发布/基础设施负责人 |
