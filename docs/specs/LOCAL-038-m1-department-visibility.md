# LOCAL-038：M1 院系范围访问

日期：2026-12-06。责任组：G1，依赖 G2 身份字段与 G3 空间主数据。无外部 Issue，使用本地任务编号 LOCAL-038。用户已授权代理人实现剩余组件并自行定义所需接口。

## 范围与约束

- 完成 M1-R01 中用户院系范围的房间发现、座位查询和预约拒绝路径。
- 仅从服务端会话读取用户院系；浏览器不得通过 query、body 或 header 指定自己的访问院系。
- 单个本地账号只有一个可选 `department_code`。房间 `department_code IS NULL` 表示公共房间；其他房间仅允许同院系用户使用。无院系或所属院系已停用的用户只能访问公共房间。
- M1 面向用户的搜索和预约不为 `admin` 角色绕过院系范围；空间配置仍由现有管理员 API 管理。
- 账号院系变更影响后续请求；既有预约不迁移，用户仍可查询和取消自己的历史预约。
- 不改变 M1 时段、座位启用、维修占用和冲突规则，不增加外部依赖。
- 必须先合入 PR #55 的 V8，再创建后续迁移 V9；不在 V8 尚未合入时预先提交 V9。

## 候选方案

| 方案 | 做法 | 取舍 |
|---|---|---|
| A：账号单院系字段（采用） | `app_user.department_code` 引用 D 的 `department.code`；G2 会话暴露该字段并提供管理员分配接口；M1 仅将该值传给 D adapter 决定房间和座位范围 | 与当前每间房一个 `department_code` 的字段形状一致；查询与写入能使用同一服务端身份；需按 G3→G2→G1 顺序交付 |
| B：账号与院系多对多成员关系 | 新建 `user_department` 表及多院系成员管理 API，再为每个 M1 查询组合成员范围 | 支持跨院系账号，但新增关联表、管理规则、迁移与授权语义；当前需求只要求按院系限制，不需要多归属 |

采用 A，依据是 D-R03 已有单一房间院系字段，M1-R01 只要求普通用户访问遵循院系配置。公共用户/未分配院系默认仅见 `department_code IS NULL` 的公共房间。

## 候选接口约定

### G3：数据与 D adapter（需在 PR #55 合入后实施）

- V9 为 `app_user` 增加可空 `department_code` 外键，引用现有 `department.code`，并建立过滤索引。既有账号迁移后为 NULL；显式演示种子可为虚构账号分配不同院系。
- 扩展 D 空间只读 adapter：`rooms(db, department_code)` 返回启用且可见房间的现有 M1 字段；`room_accessible(db, room_id, department_code)` 和 `seat_accessible(db, seat_id, department_code)` 校验房间、楼宇、院系均启用，且房间为公共或归属匹配院系。
- D adapter 只读 `app_user` / `room` / `seat`；不写 M1 预约表，也不负责会话或角色判断。

### G2：账号身份（依赖 G3 V9）

- `SessionUser` 增加 `department_code: str | None`，认证时从数据库重新读取，使账号变更在下一请求生效。
- `GET /m2/auth/users` 仅管理员可用，返回 `id/username/display_name/department_code`，不返回凭据或会话信息。
- `PUT /m2/auth/users/{user_id}/department` 仅管理员可用，请求体为 `{"department_code": "SCIENCE"}`；传 null 清除归属。只允许已存在且启用的院系。
- 未登录返回 401，非管理员返回 403；用户不存在返回 404；未知/停用院系返回 422。

### G1：M1 访问控制（依赖 G2 会话字段和 G3 adapter）

- `/m1/rooms`、`/m1/rooms/{room_id}/seats`、`/m1/rooms/{room_id}/available-seats` 按会话院系过滤；未登录访问视为无院系，只能查看公共房间。
- `POST /m1/reservations` 在写事务中由 adapter 复核目标座位是否属于公共或用户院系房间；越权座位不创建预约。不能仅依赖页面过滤。
- 被限制的房间详情/座位查询按现有 M1 错误约定返回不可见/不存在结果，不泄露其他院系信息。
- 预约列表、详情、状态历史和本人取消仍按本人 `user_id` 访问，不受之后更改的院系归属影响。

## 预计文件与 PR 顺序

1. **G3 PR（V9 与只读 adapter）**：`database/migrations/V9__user_departments.sql`、`database/seed.sql`、`app/d/spaces/adapter.py`、`tests/d/spaces/`、迁移说明；须由 G1 和 G2 评审共享字段及 adapter 契约。依赖 PR #55 合入。
2. **G2 PR（会话与管理员账号院系配置）**：`app/d/auth/users.py`、`app/d/auth/router.py`、`tests/d/auth/`、必要的管理页面与规格；须由 G1 评审会话身份字段。
3. **G1 PR（M1 范围过滤）**：`app/m1/router.py`、`app/m1/rooms.py`、`app/m1/reservations.py`、`tests/m1/`、`docs/requirements.md`、M1 交接文档。

一次只推送一个责任组的分支；按上述依赖顺序逐个 PR。不得将 G1/G2/G3 业务路径放进同一个 PR。

## Given–When–Then 验收

- Given 启用的公共房间、SCIENCE 房间、HUMANITIES 房间，When 未登录用户请求房间和座位目录，Then 只返回公共房间，直接查询其他房间不泄露座位。
- Given SCIENCE 用户，When 搜索房间/座位并预约 SCIENCE 房间座位，Then 请求可继续按 M1 时段、占用和冲突规则校验。
- Given SCIENCE 用户尝试直接查询或预约 HUMANITIES 座位，When 调用 M1 API（含伪造的院系 query/body/header），Then 返回不可见/不可用错误且数据库不新增预约。
- Given 管理员将账号从 SCIENCE 改为 HUMANITIES，When 同一登录会话发起下一次 M1 请求，Then 按 HUMANITIES 范围立即过滤；会话 cookie 不携带或缓存院系值。
- Given 用户没有院系或所属院系停用，When 查询房间和座位，Then 只能使用公共房间。
- Given 用户已有预约后被调整院系，When 查询自己的历史、状态历史或取消未开始预约，Then 仍可按本人身份执行，不可读取他人预约。
- Given V8 版本数据库已有账号和预约数据，When 升级 V9 并重复显式种子，Then 历史行与主键保留、旧账号院系为空、种子幂等、外键检查通过。

## 验证与未完成事项

- 实施前先确认 PR #55 V8 已合入，并确认各组接口评审顺序。
- 实施后按 G3、G2、G1 各自运行对应模块测试、统一 CI、Note 检查及 `git diff --check`；记录真实执行结果。
- 真实账号和浏览器验收依赖演示环境；不得将临时数据库测试写成真实用户验收。
- 本规格是接口提案，尚未实施或获 G1/G2/G3 交叉评审。

## G3 阶段实现记录

- PR #55 已于 2026-12-06 合入，V8 前置满足。
- 本分支的 V9 只增加 `app_user.department_code` 可空外键和 `(department_code, status)` 索引；迁移不回填现有账号。显式演示种子只在首次插入虚构账号时设置 SCIENCE/HUMANITIES，重复执行不覆盖已有账号归属。
- D adapter 新增 `rooms(db, department_code)`、`room_accessible(db, room_id, department_code)` 和 `seat_accessible(db, seat_id, department_code)`。三者只读取空间主数据；院系参数由后续 G2/G1 从服务端会话传递。无院系、停用院系或不存在的院系只可见公共房间，停用座位/房间/楼宇/院系均 fail closed。
- 既有 `seat_ids`、`seats`、`available` 签名和行为保持不变；本阶段不改 `app.d.auth`、M1 路由/预约逻辑或业务写回。
- V8→V9 保留账号与预约行、外键检查及院系范围 adapter 的行为测试已纳入本 PR。尚待实际执行本地检查与 GitHub CI，并待 G1/G2 对共享字段及 adapter 契约评审；G2 和 G1 后续阶段未实现。
