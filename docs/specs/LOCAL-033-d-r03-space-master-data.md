# LOCAL-033：D-R03 空间主数据与管理 API

日期：2026-12-05。责任组：G3。无外部 Issue，使用本地任务编号 LOCAL-033。方案授权：用户于 2026-12-05 明确要求代理人自行定义接口并实现剩余组件。公共 schema 与 API 的跨组评审仍须在 PR 中完成；本文不伪称已获得组代表评审。

需求：[D-R03](../requirements.md)、M1-R01、M1-R07。先决提案：[LOCAL-028](LOCAL-028-d-spaces-m1-adapter-contract.md)。

## 范围与约束

- 新增楼宇、院系目录和座位主数据；向现有 `room` 表增加楼宇、房间类型和院系归属字段，保留 `room.id/name/capacity/is_active` 的现有含义。
- 提供受登录保护的空间管理 CRUD API；写操作沿用现有固定 `admin` 角色检查，不新增 G2 permission code 或修改 D-R02。
- 提供只读 M1 adapter：`seat_ids(db, room_id)`、`seats(db, room_id)`、`available(db, seat_id, start, end)`。`available` 仅判断座位/房间/楼宇的静态启用状态；预约冲突、开放时段、维修与整教室占用继续由 M1 处理。
- 删除采用软停用，保留历史引用；seat 主键稳定且不复用。V5/V6 不改写；本任务不为 V5 的 reservation 加 seat 外键，以免对已有 reservation 做未经映射的迁移。
- M1 的院系访问限制需要用户院系身份和 M1 过滤；这属于后续 G2/M1 接入 PR。本任务存储房间院系归属，但不声称完成该过滤。
- 路由定义在 G3 模块内，挂载到 FastAPI 与注入 M1 adapter 另开 infra PR，避免把 G3 和 infra 业务路径混在一个 PR。
- 不增加依赖，不访问或写入 M1/M2/M3 业务表。

## 候选方案

| 方案 | 做法 | 取舍 |
|---|---|---|
| A：规范化空间目录（采用） | `building`、`department`、`room`、`seat` 分表；room 与 building/department 关联，seat 使用稳定整数主键；由 D adapter 只读这些表 | 可表达楼宇、院系、房间和座位关系，符合现有 M1 integer seat ID 协议；需要新增 V7 并保留旧 room 行 |
| B：在 room 保存楼宇文本并把 seat 序列化进字段 | 少建表、迁移较短 | 无稳定 seat 行、无法建立房间归属约束，不能支持 M1 预约及插座筛选；不采用 |

## 数据与 API 契约

- `building`：稳定整数 `id`、唯一 `code`、`name`、`is_active`。
- `department`：稳定字符串 `code`、`name`、`is_active`。
- `room`：保留旧字段，新增可空 `building_id`、`room_type`、可空 `department_code`。空 `department_code` 表示不限定院系。旧 V1 room 保留并允许在管理 API 中补齐楼宇字段。
- `seat`：稳定整数 `id`、`room_id`、房间内唯一 `label`、`location`、`has_power`、`is_active`。
- GET `/d/spaces/{buildings|departments|rooms|seats}` 及 `/{id}` 需要登录；POST/PUT/DELETE 还需要 `admin` 角色。DELETE 将记录标记为停用，不物理删除。
- 管理 API 对唯一冲突和在用父项停用返回 409；缺少父记录返回 404；非法输入返回 422。
- M1 adapter 返回有序 seat ID 与 `id/label/location/has_power`；不查询 M1 状态表。未知或停用 seat/room/building 的 `available` 返回 `False`。

## 预计文件

- `database/migrations/V7__d_spaces.sql`、`database/seed.sql`、迁移说明。
- `app/d/spaces/`：adapter、CRUD repository、Pydantic API、router 与管理页面。
- `tests/d/spaces/`、迁移链版本断言。
- `docs/requirements.md`、LOCAL-028 状态、本文及 ADR-006。

## Given–When–Then 验收

- Given 已有 V1–V6 空间库和历史 M2/M3 room 引用，When 执行 V7，Then 旧 room ID 与业务记录保留，schema 版本为 7，外键检查通过。
- Given 空库，When 运行全部迁移并重复运行演示种子，Then 楼宇、院系、房间和座位数据存在且不重复。
- Given 登录管理员及有效父记录，When 创建/读取/更新/停用楼宇、院系、房间或座位，Then 数据持久化并返回规范化字段；已停用 seat 不再被 adapter 返回为可用。
- Given 普通登录用户，When 调用空间写 API，Then 返回 403 且数据库不变；Given 未登录用户，Then 返回 401。
- Given 重复 code、重名座位、无效 room/building/department 引用或停用仍含启用子项的 building/department，When 提交写请求，Then 返回 409/404/422 且不留下部分更改。
- Given 同一房间的启用与停用 seat，When M1 adapter 查询，Then 仅返回启用 seat；`available` 只依赖 D 静态状态，不把预约或维修规则复制到 D。

## 验证与交付

- `tests/d/spaces`、`tests/m3/test_schema.py`、`tests/m3/test_m1_reservation_migration.py`：95 passed。
- `scripts/ci.py`：679 passed；Git 范围、Note、Python 编译检查均通过。pytest 有 1 条 Starlette/httpx 弃用警告。
- `node --check web/assets/d/spaces/spaces.js`：通过。

路由挂载与 M1 端到端验收由后续 infra PR 完成；真实 Linux 部署与真实账号浏览器验收仍需人工环境。公共 schema、M1 adapter 和固定 admin 角色复用仍待其他责任组在本 PR 审阅。
