# LOCAL-021：正式初始化 M3 报修权限

日期：2026-12-05。需求：M3-R01、M3-R02、M3-R03（公共授权依赖）、D-R02。Issue：未创建，本地任务编号 LOCAL-021。状态：实现与本地验证完成，待 PR CI、G2/迁移评审与真实账号人工验收。负责人：用户（G3）。

## 背景与授权

`main` 已由 V2 提供 `repair_order` 表，G2 登录会话也已接入，但五项 `repair:*` 

权限只在测试临时库或测试夹具中创建。使用正式种子账号（`student01`、`admin01`、`maint01`）登录后，报修、派单和开始维修都会被 403 拒绝，M3 演示链无法完成。

用户要求逐项补齐 M3 功能并逐项提交。本任务只初始化正式权限与角色映射，不修改工单表、状态名、业务代码或跨模块接口。权限映射属于共享授权契约，本批实现基于 `docs/m3/INTEGRATION.md` 已记录的五权限暂定映射；合入前仍需 G2/迁移负责人评审。

## 范围与约束

- 新增 `database/migrations/V3__m3_repair_permissions.sql`，使用 `INSERT OR IGNORE` 写入五项权限和固定角色映射，保持重复执行安全。
- 映射沿用交接文档的暂定方案：
  - `repair:report`、`repair:read_own`：student、teacher、org_leader、approver、repairer、admin。
  - `repair:assign`：admin。
  - `repair:read_assigned`、`repair:start`：repairer。
- 不修改 V1/V2、`seed.sql`、运行时授权逻辑或 M3 业务代码；不新增状态、表或 API。
- 更新 schema/升级测试与认证授权测试，使其从正式迁移链验证新增映射，而不是依赖临时权限夹具。
- 同步需求基线、架构、迁移说明、M3 交接、README 和首页依赖标记。

## 候选方案

| 方案 | 收益 | 代价 | 结论 |
|---|---|---|---|
| A：新增 V3 迁移写入权限与角色映射 | 已提交 V1/V2 不改写；空库和旧库自动获得授权；权限契约集中在一个版本 | 需要更新版本与计数测试，并接受共享授权评审 | 采用 |
| B：直接修改 V1 的权限插入 | 文件数少 | 违反“已提交迁移不改写”，旧库无法获得新授权 | 不采用 |
| C：启动时自动补权限 | 无需迁移 | 隐式写共享授权、重复执行难控，违反初始化边界 | 不采用 |

## 预计改动文件

- `database/migrations/V3__m3_repair_permissions.sql`
- `tests/m3/conftest.py`、`tests/m3/test_schema.py`、`tests/m3/test_assignment.py`、`tests/m3/test_start_repair.py`
- `tests/m1/test_m3_integration.py`、`tests/d/auth/test_auth_schema.py`
- `docs/requirements.md`、`docs/architecture.md`、`docs/m3/INTEGRATION.md`、`database/migrations/README.md`、`README.md`、`web/templates/index.html`
- 本 spec

## Given–When–Then 验收

| Given | When | Then |
|---|---|---|
| 空库或仅有 V1/V2 的旧库 | 执行 `python -m app.bootstrap` | 迁移到 `user_version=3`；新增 5 项权限和 15 条角色映射；原用户、房间、申请及工单数据不变 |
| 已完成 V3 的数据库 | 再次初始化 | 版本保持 3，权限与映射不重复，其余数据不变 |
| `student01` 等种子账号已通过 G2 登录 | 调用 `/m3/rooms`、创建报修 | 学生、教师、组织负责人、审批员、维修员、管理员均具备 `repair:report`/`repair:read_own`，不再因权限缺失被 403 |
| `admin01` 登录 | 查询派单队列、派单 | 具备 `repair:assign`，可进入管理派单 |
| `maint01` 登录 | 查询本人受理、开始维修 | 具备 `repair:read_assigned` 和 `repair:start` |
| 原有测试夹具自行声明临时授权 | 运行 M3、M1 集成与认证测试 | 不因正式权限重复插入而失败；使用真实 SQL 与迁移链断言可观察结果 |

## 验证计划与风险

运行 `pytest tests/m3`、`tests/m1/test_m3_integration.py`、`tests/d/auth` 及 `scripts/ci.py`。主要风险是权限映射尚未经 G2 正式批准；本批只在文档中记录为暂定契约，不宣称公共契约或真实浏览器验收完成。真实账号人工验收仍需单独执行。

## 实际验证

验证日期：2026-12-05。

- `python -m pytest tests/m3 tests/d/auth/test_auth_schema.py tests/m1/test_m3_integration.py -q`：366 passed。
- `python scripts/ci.py`：546 passed；Python 编译、Git 门禁、Note 与文档检查全部通过。
- 空库与 V1 旧库升级测试均断言 `user_version=3`、新增 5 项权限和 15 条角色映射，且原共享数据保留。
- 未执行：真实账号登录联调、浏览器人工验收、G2/迁移负责人评审。
