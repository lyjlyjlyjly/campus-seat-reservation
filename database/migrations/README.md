# SQLite 迁移

`V1__init.sql` 由 G2 先提交自己需要的表（账号、角色、权限、会话、房间最小字段、教室申请），仍由 G3 汇总迁移。`V2__m3_repair_order.sql` 增加报修工单表，`V3__m3_repair_permissions.sql` 初始化五项 `repair:*` 权限与固定角色映射，`V4__m3_repair_completion.sql` 重建工单表以加入待验收/完成状态及完工、验收、评价列；LOCAL-023 已开放报修人验收与驳回，`DONE` 状态可达。`V5__m1_reservations.sql` 加入 M1 预约、预约历史、开放时段与维修占用表。`V6__m1_room_blocks.sql` 安装 M1 整教室占用表及有效占用索引；来源字段语义不由本迁移改变。V7 新增 D-R03 楼宇、院系和座位目录；V8（PR #55）为 `repair_order` 增加指向 `seat.id` 的可空外键和查询索引；V9 增加可空账号院系外键；V10 登记 M1 教室配置与运营权限；V11（PR #66）增加 M3 专用 `repair_order_escalation` 超时事件表；V12（LOCAL-051）增加 D-R05 的 `operation_audit_event`，其字段和动作目录遵循 [LOCAL-050](../../docs/specs/LOCAL-050-d-r05-audit-contract.md)。负责人确认 LOCAL-050 契约已完成协调。本地库按版本顺序应用，已提交迁移不改写；后续 G2、G1、G3 审计调用分别按组接入。演示数据由 `seed.sql` 提供。

默认数据库在仓库内 `var/campus.sqlite3`。`CAMPUS_DATABASE_PATH` 为相对路径时以仓库根目录解析；命令行显式传入 `--database path` 时以当前工作目录解析。

当前迁移从 V1 连续至 V13：V11 `m3_repair_order_escalations` 保存 M3 超时升级记录，V12 `d_operation_audit` 建立 D-R05 通用操作审计表；V13（PR #73）扩展 `m1_room_block` 以支持有时段的座位级占用，并用触发器确保座位属于记录的房间。LOCAL-056 候选 V14 将扩展 `m1_maintenance_hold`，以支持持续到验收/释放的无期限座位维修占用。M1 接收 API 与 M3 HTTP 调用仍需分别交付。文件主题使用 ASCII 字母、数字、下划线或连字符。迁移历史从 V1 开始，不缺号、不重复，已提交的迁移不改写。目录中的任何 `.sql` 文件都必须符合命名格式。

执行 `python -m app.bootstrap` 时，初始化器读取 `PRAGMA user_version`，按数值顺序仅执行新版本；数据库版本高于仓库迁移时拒绝执行。每个迁移单独使用事务，SQL 失败时回滚该迁移，版本号保持原值；此前已成功的迁移保留。

脚本使用 UTF-8。可以有多条 SQL、注释和触发器；事务、`user_version` 和 `foreign_keys` 由初始化器管理，脚本不得包含自己的事务控制或修改这些 PRAGMA。数据库连接默认启用外键。

演示数据独立放在 [`../seed.sql`](../seed.sql)，只在显式使用 `--seed` 时执行。种子需使用唯一约束及 `INSERT OR IGNORE` 等方式保证重复执行不产生重复数据；当前脚本写入 6 个虚构演示账号与 3 间虚构教室。业务迁移和种子均须通过行为测试及三组的公共契约评审。
