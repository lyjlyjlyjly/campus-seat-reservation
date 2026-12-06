# LOCAL-057：M1 维修占用接收 API

日期：2026-12-06。需求：M1-R10、M3-R06。责任组：G1。无外部 Issue，使用本地任务编号 LOCAL-057。项目负责人已授权由我确定接口并逐组件提交 PR；本规格作为负责人确认后的跨组接口依据，不代表其他组成员已完成 PR 评审。

## 范围与约束

- 使用已随 PR #74 合入的 V14 `m1_maintenance_hold`，在 M1 增加房间级或座位级维修占用的幂等创建和释放 API。
- 房间级记录 `seat_id = null`，占用该房间全部座位；座位级记录只占用对应座位。房间、座位主数据由 D 管理；M1 只写自己的维修占用表。
- `POST /m1/internal/maintenance-holds` 请求使用 `order_id`、`room_id` 和可空 `seat_id`；首次创建返回 201，同工单同位置重试返回 200。相同工单改成其他房间或座位返回 409。释放后延迟到达的创建重试返回原释放记录，不会重新下架。
- `DELETE /m1/internal/maintenance-holds/{order_id}` 幂等释放并保留来源。记录暴露 `room_id`、`seat_id`、`source_module=M3`、`source_id`、`held_at`、`released_at`，供运营历史追溯。
- 维修接口只读取专用 `CAMPUS_M1_MAINTENANCE_TOKEN`（至少 32 字节），不得回退使用 M2 的 `CAMPUS_M1_INTERNAL_TOKEN`；两者相同视为配置错误。尚未配置返回 503，调用认证失败返回 401。
- 活动维修占用令搜索排除相关座位、预约创建拒绝相关座位、座位列表标记 `MAINTENANCE`、签到拒绝。已有预约记录保留，不由维修接口取消；预约人仍可按既有 M1 入口查看和取消。
- M2 整教室占用不能在存在维修占用的房间创建。M3 在 `IN_REPAIR` 时创建占用，只有验收达到 `DONE` 时释放；驳回返修保持占用。G3 的 HTTP 调用和失败/重试处理另按 G3 责任组提交。
- 不新增迁移、依赖、M2/M3 业务代码或跨组数据库写入。

## 候选方案

| 方案 | 做法 | 取舍 |
|---|---|---|
| A：扩展 V5 的 M1 维修占用接口（采用） | 复用 V14 表和工单主键，新增 M1 专用创建/释放路由与座位级过滤 | 保持 M1 对占用状态的所有权，使用既有无期限、可释放、可追溯模型；G3 通过 HTTP 调用 |
| B：把维修状态写入 V13 `m1_room_block` | 把无期限维修映射到时间区间表 | 与工单验收结束时间不明的生命周期不合，且重解释 V13 的来源约束 |
| C：由 M3 直接写 M1 表 | 在 M3 service 中更新 `m1_maintenance_hold` | 绕开 M1 预约规则与数据所有权，也无法形成约定的真实 HTTP 边界 |

项目负责人确认采用 A，并授权按本契约实施。

## 预计文件

- `app/m1/maintenance.py`、`reservations.py`、`seats.py`、`attendance.py`、`room_blocks.py`、`router.py`：占用生命周期、拦截和 API。
- `web/assets/m1/operations.js`：在运营历史中显示整室或座位位置。
- `tests/m1/test_maintenance.py` 及必要的 M1 行为测试：API 鉴权、幂等、范围、预约与搜索行为。
- `docs/M1_API.md`、`docs/architecture.md`、`docs/requirements.md`：接口与实际进度。
- 本规格：维护该 G1 组件的范围、接口和验收。

## Given–When–Then 验收

- Given 未配置专用令牌或误将其配置为 M2 令牌，When 调用维修 API，Then 返回 503；Given 专用令牌已单独配置但调用方只提供 M2 令牌或错误令牌，Then 返回 401，且不创建记录。
- Given V14 数据库及合法房间/座位，When 创建同一维修工单，Then 首次返回 201、相同内容重试返回 200；更改已绑定工单的位置时返回 409。
- Given 座位属于其他房间或不存在，When 创建座位级占用，Then 返回 404 且不产生占用记录。
- Given 活动整室占用，When 搜索或查看任一座位，Then 房间内座位都不可约并标记 `MAINTENANCE`；Given 活动单座位占用，Then 仅该座位不可约并标记维修，其他座位保持原状态。
- Given 活动维修占用，When 对被占座位创建预约或签到，Then 返回 409 且不改变预约状态；释放占用后，后续预约按原规则校验。
- Given 占用已释放，When 重复释放或重放原创建请求，Then 返回原释放记录，不重新下架；未知工单释放返回 404。
- Given 有 `m1:operate` 权限的运营用户，When 查看历史，Then 能区分整室/座位并读取来源工单及下架、恢复时间。
- Given M2 申请时段与有效维修占用冲突，When 创建整教室占用，Then 返回 409。

## 验证记录

- `.venv/Scripts/python.exe -m pytest tests/m1/test_maintenance.py tests/m1/test_attendance.py -q`：12 passed。
- `.venv/Scripts/python.exe scripts/check_notes.py`、`git diff --check`、Python 编译：通过。
- `.venv/Scripts/python.exe scripts/ci.py`：748 passed，191.94 秒；Git 范围/提交格式、Note 检查和编译均通过。FastAPI/Starlette 依赖有 2 条既有弃用提示。
- `node --check web/assets/m1/operations.js`：通过。
- PR #75 两项 GitHub CI 检查均通过；PR 仍待评审与合并。
- 真实账号与浏览器人工验收：未执行；需在集成环境配置独立的 `CAMPUS_M1_MAINTENANCE_TOKEN` 后验收。
