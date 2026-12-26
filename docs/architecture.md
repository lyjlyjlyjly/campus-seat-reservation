# 架构与分工

本文件说明目录、调用边界和接入依赖；需求状态和本轮合入证据统一见 [需求基线](requirements.md)，整合批次见 [LOCAL-010](specs/LOCAL-010-branch-integration.md)。架构取舍的权威记录在 [决策索引](decisions/README.md) 所链接的 Note 中。ADR-001、ADR-002、ADR-003 仍为提案，源码合入不代表三组已完成确认。

## 当前应用结构

浏览器访问同一个 FastAPI 进程。`app/main.py` 装配首页、健康/版本接口、`/assets` 静态资源、`/d/spaces` 公共空间管理 API，以及 `/m1`、`/m2`、`/m3` 三个业务路由。M1/M2/M3 路由和 D 空间管理路由共用应用装配；D 的只读空间 adapter 在应用创建时注入 M1。

SQLite 文件由 `app/bootstrap.py` 显式创建和迁移，运行时通过 `app/common/db.py` 的独立连接访问。配置集中在 `app/common/config.py`；默认数据库位于被 Git 忽略的 `var/`。页面使用 HTML/CSS 和必要的原生 JavaScript，通过同源 API 读写数据，不引入前端构建。

查看 [按三组组织的项目逻辑图](diagrams/project-logic.html)；[图源及校验说明](diagrams/README.md) 包含生成方式。图展示首轮开发目标与分工，不能作为业务已交付的证据。

## 三组职责

| 组 | 业务路由 | 公共职责 | 主要目录 |
|---|---|---|---|
| G1（A、B） | `/m1`：搜索与预约 | M1 拥有预约时段、冲突校验和座位预约状态 | `app/m1/`、`tests/m1/` |
| G2（C、D） | `/m2`：整教室申请、两级审批 | 认证、固定 RBAC、登录页面/公共布局；审计本轮延期 | `app/m2/`、`app/d/auth/`、`app/d/audit/`、`tests/m2/` |
| G3（E、F） | `/m3`：报修、派单、状态推进 | 空间/座位主数据、迁移种子汇总、即时反馈约定 | `app/m3/`、`app/d/spaces/`、`database/`、`tests/m3/` |

A–F 是计划中的角色占位，人员与 GitHub 账号须在实际认领时更新。G2 的公共布局与 G3 的反馈约定由三组页面共同使用。项目负责人协调 `main.py`、`common/` 和 CI 的修改。

## M3 的调用边界

```text
HTML / 原生 JavaScript
  → /m3 路由及严格输入模型
  → authenticated_reporter：共享身份入口
  → service：事务内复核身份、权限和对象范围
  → repository：参数绑定、查询与条件更新
  → SQLite：用户/权限/房间只读，repair_order 由 M3 写入
```

`app/m3/identity.py` 是唯一共享认证适配位置，调用 G2 的 `app.d.auth.dependencies.current_user(request)` 并提取服务端用户 ID。当前 main 已提供该同步身份依赖；M3 登录后的权限初始化与真实账号验收仍待完成。身份只从服务端会话读取，不从业务参数、浏览器开关或自定义请求头认领。

M3 service 在真实连接中复核 ACTIVE 身份和数据库权限。查询通过 SQL 限定本人或获准对象范围；创建、派单和开始维修在写事务中校验并保存。repository 的低层读取不自带完整鉴权，不能直接暴露给 HTTP。派单与开始维修保留条件 UPDATE 和 rowcount 检查。完整接口、字段与错误约定只在 [M3 整合交接](m3/INTEGRATION.md) 维护，公共契约仍待相关负责人确认。

已合入的 M3 页面源码与模块能力如下；公共接入状态见 [需求基线](requirements.md)，各批 PR 与 CI 见 [LOCAL-010](specs/LOCAL-010-branch-integration.md)：

| 页面 | 模块能力 |
|---|---|
| `/m3/report` | 房间或可选座位文字报修；[005 规格](specs/M3-LOCAL-005-report-create.md)、[LOCAL-035](specs/LOCAL-035-m3-seat-reporting.md) |
| `/m3/my-orders`、`/m3/orders/{order_id}` | 本人工单列表与有权限的详情读取；报修人对待验收工单验收（可选 1–5 星评价）或驳回返修；[006 规格](specs/M3-LOCAL-006-order-queries.md)、[LOCAL-023](specs/LOCAL-023-m3-acceptance.md) |
| `/m3/dispatch` | 管理队列、合法维修人员候选与手动派单；[007 规格](specs/M3-LOCAL-007-manual-assignment.md) |
| `/m3/assigned` | 本人受理列表、开始维修与提交完工；[008 规格](specs/M3-LOCAL-008-start-repair.md)、[LOCAL-022](specs/LOCAL-022-m3-completion.md) |

页面是公开外壳，私有数据和写入操作由 API 鉴权。默认初始化不会准备这些功能所需的真实账号、正式工单表或授权数据。M3 自动测试使用临时数据库，并在外部身份边界注入测试身份；这类结果不等同于真实共享登录或浏览器验收。

独立的 `state_rules.py` 和 `report_validation.py` 已进入 main。004–008 来源实现中的状态检查及创建文本处理仍各自存在，尚未统一复用这两个函数；不能因文件同时存在就声称调用整合完成。

## 数据与公共依赖

- D 管房间、座位身份、位置和属性；M1 管预约、可约时段和占用状态。共享一个 SQLite 文件不代表可以跨模块直接写表。
- 正式迁移链 V1–V5 建立用户、角色/权限、会话、房间、教室申请、M3 工单与 M1 预约/开放时段/维修占用表；V6 增加 M1 整教室占用表，V7（PR #53）增加 D-R03 空间主数据，V8（PR #55）为 M3 工单增加可空的座位引用。PR #54 已挂载空间 API 并向 M1 注入 adapter。PR #59 以 V9 增加可选 `app_user.department_code` 并扩展 D 只读院系可见范围查询；PR #61 接入会话院系与管理员配置，PR #62 接入 M1 搜索和预约过滤。PR #63 以 V10 登记 M1 教室配置与运营权限，默认授予固定 `admin`；G1 的 [LOCAL-044](specs/LOCAL-044-m1-permission-enforcement.md) 将 M1 管理路由接入 D RBAC，仍待 G2 跨组评审。PR #66 的 V11 保存 M3 专用超时升级事件；V12（LOCAL-051）新增 D-R05 通用操作审计表。PR #70、#71、#72 已分别合入 G2、G1、G3 的 D-R05 接入。V13（PR #73）增加有时段的座位级占用；V14（PR #74）为无期限维修占用增加可选 `seat_id`。G1 接收端 PR #75 已于 2026-12-06 合入；G3 的 [LOCAL-058](specs/LOCAL-058-m3-maintenance-http.md) 调用端候选实现已完成本地验证，G1/G3 契约评审与 G3 PR 待完成。后续 schema 变化必须新增连续版本，详见 [数据库说明](../database/README.md)。
- M3 工单表的创建位置为 `database/migrations/V2__m3_repair_order.sql`，完工状态重建为 `V4__m3_repair_completion.sql`，报修权限映射为 `V3__m3_repair_permissions.sql`。M3 测试从正式迁移链复制文件到隔离临时目录；`tests/m3/fixtures/V1__init.sql` 保留为早期历史快照，不再参与测试执行。
- G2 的会话、固定 RBAC、教室申请及页面已随 PR #28 接入；LOCAL-037 在现有角色表上增加管理员权限映射管理。规格见 [G2-LOCAL-001](specs/G2-LOCAL-001-auth-session-rbac.md)、[G2-LOCAL-002](specs/G2-LOCAL-002-room-application.md)、[LOCAL-012](specs/LOCAL-012-g2-integration.md) 与 [LOCAL-037](specs/LOCAL-037-dynamic-role-permissions.md)。接口为 `current_user(request)`/`SessionUser`，认证路径为 `/m2/auth/*`，登录页为 `/m2/login`。
- M3 的 `repair:report`、`repair:read_own`、`repair:assign`、`repair:read_assigned`、`repair:start` 已由 V3 初始化，并沿用固定角色映射（见 [LOCAL-021](specs/LOCAL-021-m3-repair-permissions.md)）。该映射仍是暂定契约，待 G2/迁移负责人评审；模块不自动创建权限或按角色名绕过检查。
- M1 以独立 `CAMPUS_M1_MAINTENANCE_TOKEN` 接收 G3 的维修占用创建与释放请求；令牌与 M2 的 `CAMPUS_M1_INTERNAL_TOKEN` 分离。M1 按 `seat_id` 是否为空区分整室和单座位维修，并在搜索、预约、签到中执行占用状态。LOCAL-058 的 G3 候选实现仅调用 loopback HTTP，开始维修先读后关连接、M1 建立幂等占用后才提交 `IN_REPAIR`；验收提交 `DONE` 后释放占用，失败可用相同业务请求重试。M1 接收端 PR #75 已合入，G1/G3 调用契约评审及 G3 PR 待完成；调用方不得持有 M3 SQLite 写事务等待 M1 HTTP 响应。
- 每次连接启用外键并明确事务范围；输入值采用 SQL 参数绑定，连接用完关闭。模块测试使用独立临时 SQLite，不读取开发库。
- M3 当前可经接口到达的状态为 `REPORTED → ASSIGNED → IN_REPAIR → PENDING_ACCEPTANCE → DONE`，待验收也可驳回回到 `IN_REPAIR`；`DONE`、`accepted_at` 与 `rating` 由 V4 提供结构，LOCAL-023 开放报修人验收与评价。PR #55 已合入座位报修；PR #67 已合入超时升级扫描、受限管理端查询、幂等 CLI 和 systemd timer 模板，真实 Linux 部署仍待验收；图片尚未实现；M3→M1 调用端 LOCAL-058 候选实现已通过 M3 专项和全仓 HTTP 集成验证，跨组评审与 PR 待完成。取舍见 [ADR-003](../.agents/notes/proposed/architecture/2026-10-20-adr-003-seat-state-integration.md)。

## 后续接入顺序

1. PR #59、#61、#62 已接入院系主数据、会话身份与 M1 查询/预约过滤；PR #63 已登记 M1 配置和运营权限。M1 权限路由接入见 [LOCAL-044](specs/LOCAL-044-m1-permission-enforcement.md)，等待 G2 跨组评审；真实账号和浏览器验收仍待完成。
2. 应用只在检测到 V7 或更新 schema 后注入 M1 的 D adapter；旧版库需先应用迁移并重启应用。V6 来源字段评审和 M2 审批端对 M1 的调用仍未完成；M3→M1 接收端 PR #75 已合入，调用端 LOCAL-058 的跨组评审与 G3 PR 待完成；M3 权限映射仍待 G2 与迁移负责人评审。
3. 在已准备的真实演示环境完成登录、报修、派单、开始维修、提交完工、验收/驳回、对象隔离、失败提示和浏览器交互验收，实际填写验收人与结果。

需求状态以 [需求基线](requirements.md) 为准。D-R05 共享 V12 schema 见 PR #69，G2 审计 API/页面见 PR #70，G1/G3 写入见 PR #71/#72。服务器部署、生产审批和定时任务的启用条件见[发布流程](release-process.md)。
