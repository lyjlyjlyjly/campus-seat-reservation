# LOCAL-042：M1 院系范围过滤

日期：2026-12-06。责任组：G1。PR：[PR #62](https://github.com/lyjlyjlyjly/campus-seat-reservation/pull/62)（已创建，GitHub CI 两条检查通过，待评审）。依赖 PR #59 的 G3 V9 空间访问 adapter 与 PR #61 的 G2 `SessionUser.department_code`；两项已合入 `main`。用户此前已授权逐组件补完剩余需求、允许自行定义所需接口并逐项提交 PR，本 spec 记录该授权。

## 范围与约束

- 完成 [LOCAL-038](LOCAL-038-m1-department-visibility.md) 所列 G1 阶段：按当前服务端会话院系过滤房间目录、详情、座位目录和可预约座位；写预约时在同一写事务内复核座位访问范围。
- 未登录、失效会话、无院系身份仅可访问公共房间；用户不能经 query、body 或 header 选择院系。管理员角色不绕过院系范围。
- 不可访问的房间与座位查询返回与不存在相同的结果，不泄露跨院系信息；越权预约按不可预约拒绝且不写预约记录。
- 本人预约列表、详情、状态历史和取消继续依据 `user_id` 授权，不重新按当前院系过滤历史数据。
- 复用已合入的 G2 和 D 契约；不修改公共 schema、D adapter、认证/RBAC 或其他业务组代码，不添加依赖。
- 保持现有 M1 时段、开放时间、插座、维修、整教室占用、预约冲突规则。

## 候选方案

| 方案 | 做法 | 取舍 |
|---|---|---|
| A：M1 在每个 HTTP 入口显式传递服务端院系 | 从共享会话读取身份，将 `department_code` 传至 D 的 `rooms`、`room_accessible`、`seat_accessible`；预约服务在事务内调用 `seat_accessible` | 访问范围和已有 D 契约一致；查询与写入分别校验，不能只依赖页面过滤 |
| B：在 M1 SQL 中直接拼接院系条件 | M1 路由自行查询 `room.department_code`、`department` 和 `seat`，再实现展示与写入权限 | 少传 adapter 参数，但令 M1 依赖 D schema 并重复 D 的启用/楼宇有效性规则，违反数据边界 |

采用 A。依赖 LOCAL-038 已冻结的 D adapter 与 G2 会话字段；M1 只负责把当前身份交给 D 检查，保持预约写事务和 M1 状态规则归属不变。

## 预计文件

- `app/m1/router.py`：匿名/无效会话的公共身份读取、各目录入口范围注入。
- `app/m1/rooms.py`、`app/m1/reservations.py`、`app/m1/seats.py`：房间与座位目录过滤、预约事务内所属范围复核。
- `tests/m1/`：跨院系隐藏、公共访问、越权预约无写入及院系变化后历史访问行为测试。
- `docs/requirements.md`、`docs/M1_HANDOVER.md`：更新 M1-R01/R07 实现状态和证据。
- 本规格文件。

## Given–When–Then 验收

- Given 公共、SCIENCE、HUMANITIES 启用房间，When 匿名或失效会话读取 M1 房间目录，Then 仅返回公共房间；直接读取院系房间的详情、座位或可预约座位时不泄露其存在。
- Given SCIENCE 会话，When 读取 M1 房间和座位目录，Then 返回公共与 SCIENCE 范围；伪造其他院系 query/body/header 不改变范围。
- Given SCIENCE 会话与 HUMANITIES 座位，When 在预约写事务中提交预约，Then 请求按不可预约拒绝，`reservation` 和状态历史均无新增行。
- Given SCIENCE 会话与其可预约座位，When 预约合法未来时段，Then 继续执行 M1 原有规则并成功创建预约。
- Given 用户已有预约后，其账号院系发生变化，When 查询本人历史、详情、状态历史或取消符合现有条件的预约，Then 按本人 `user_id` 仍可访问；其他用户仍收到 404。

## 验证

- 定向 M1 测试：41 passed；完整 pytest：712 passed，1 条 Starlette/httpx 弃用警告（之后做破坏实验并恢复）。破坏实验中临时移除预约写事务的 `seat_accessible` 复核，`test_m1_r01_booking_rechecks_department_inside_write_and_keeps_owner_history` 按预期失败（越权请求返回 201）；恢复复核后新增 2 项范围测试通过。
- `python scripts/check_notes.py`、`python -m compileall -q app tests scripts`、`git diff --check` 及提交后的 `python scripts/ci.py` 均通过；完整 CI 为 712 passed，1 条 Starlette/httpx 弃用警告。
- 跨组身份/adapter 契约由已合入的 PR #59/#61 提供；本 PR 仅 G1 目录与预约逻辑，仍需人工评审。
- 真实账号和浏览器人工验收依赖演示环境，不以临时 SQLite 测试替代。
