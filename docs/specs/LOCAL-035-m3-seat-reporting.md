# LOCAL-035：M3 报修关联座位

日期：2026-12-05。责任组：G3。无外部 Issue，使用本地任务编号 LOCAL-035。用户已授权代理人自行确定接口、按组件实现并分别提交 PR。依赖 D-R03 的 V7 座位主数据（PR #53 已合入）。

需求：M3-R01 的座位报修部分；不扩展图片、超时升级或 M3→M1 状态写回。

## 范围与约束

- 允许 M3 工单关联一个座位；`seat_id` 可空，空值继续表示房间级报修，保持现有请求与历史工单兼容。
- 若请求提供 `seat_id`，座位必须由 D adapter 列为可用并属于 `room_id`；adapter 同时过滤停用房间、楼宇和院系。校验与工单写入在同一个 `BEGIN IMMEDIATE` 事务完成。
- 使用 M1/D-R03 已有只读空间 adapter 查询可报修座位，不写 D 或 M1 表。
- 新增 V8，仅为 `repair_order` 增加可空的 seat 外键及查询索引；V1–V7 不改写，既有工单升级后 seat_id 为 NULL。
- 认证仍使用现有 `repair:report`；工单状态和值权限不变。跨组 schema 评审仍需在 PR 中完成。

## 候选方案

| 方案 | 做法 | 取舍 |
|---|---|---|
| A：保留 room_id，增加可选 seat_id（采用） | 工单继续引用房间；可选座位必须属于所选房间，使用 V8 nullable FK | 兼容房间级故障和既有请求/历史记录；需增加一次向后兼容迁移 |
| B：将 room_id 改为必填 seat_id 并从座位反推房间 | 所有工单必须具体选座 | 无法表达公共区域或整间房屋问题，并破坏既有 room-only 请求；不采用 |

选择 A，依据是 M3-R01 同时覆盖房间和座位位置；用户授权代理人完成该组件接口定义。

## 接口约定

- `GET /m3/rooms/{room_id}/seats`：要求现有报修身份与 `repair:report` 权限，返回该房间启用座位的 `id/label/location/has_power` 列表。
- `POST /m3/work-orders` 接受可选正整数 `seat_id`。省略或传 null 表示房间级报修；有效座位时持久化 ID，并在 201 响应中返回 `seat_id`、`seat_label` 与 `seat_location`。
- 不存在、停用或不属于 `room_id` 的座位统一返回 422 `unknown_seat`，不创建工单。
- 本人列表、派单列表、受理列表和可见详情包含可空 `seat_id/seat_label/seat_location`，方便后续处理人识别位置。

## 预计文件

- `database/migrations/V8__m3_seat_reports.sql` 与两份数据库迁移说明。
- `app/m3/models.py`、`service.py`、`repository.py`、`router.py`。
- `web/templates/m3/report.html`、`web/assets/m3/report.js`、工单列表/详情呈现脚本。
- `tests/m3/` 的 API、迁移、repository 和页面行为测试。
- `docs/requirements.md`、`docs/architecture.md`、`docs/m3/INTEGRATION.md` 与本文。

## Given–When–Then 验收

- Given 有效房间但未选择座位，When 提交报修，Then 创建 REPORTED 房间级工单且 `seat_id` 为 NULL。
- Given 有效房间和该房间的启用座位，When 从页面选择座位并提交，Then 工单及 201 响应保存正确 `seat_id/seat_label`，其他维修状态流转不改变该关联。
- Given 不存在、停用或属于其他房间的座位，When 使用 API 提交，Then 返回 422 `unknown_seat` 且没有新增工单。
- Given V7 数据库已有工单，When 应用 V8，Then 既有工单、主键和状态完整保留，`seat_id` 均为 NULL，`foreign_key_check` 无错误；重复初始化不再改写数据。
- Given 未登录、禁用用户或缺少 `repair:report` 权限，When 查询座位或创建报修，Then 返回既有 401/403 且不泄露座位数据或新建工单。

## 验收结果与限制

- `python -m pytest tests/m3 -q`：466 passed。
- M3 页面 Node 测试：47 passed；D-R03 行为测试：5 passed。
- `python scripts/ci.py`：所有检查通过，完整 Python 行为测试 685 passed；另有 1 条 Starlette/httpx 弃用警告。
- `git diff --check`：通过。
- PR 需要其他责任组成员评审新增 `repair_order` 外键及 D adapter 消费契约。真实账号和浏览器验收依赖演示环境。
- 本组件不为既有工单臆造座位归属；历史行保留为房间级。
