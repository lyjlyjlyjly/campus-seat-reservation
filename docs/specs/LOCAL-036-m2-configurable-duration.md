# LOCAL-036：M2 申请时长配置

日期：2026-12-06。责任组：G2。无外部 Issue，使用本地任务编号 LOCAL-036。用户已授权代理人自行补齐剩余组件并定义所需接口。

## 范围与约束

- 完成 M2-R02 中单次借用时长上限的部署配置；默认仍为 4 小时，可收紧到 1–4 小时的整数。
- 使用进程环境变量 `CAMPUS_M2_MAX_BOOKING_HOURS`，不改共享 schema、权限或其他模块。
- 申请服务端校验是最终约束；页面也读取同一策略并仅展示允许的时长。
- 配置缺失使用 4 小时默认值；配置不是整数或超出 1–4 时，接口 fail closed 返回 503，不能悄悄回退默认值。

## 候选方案

| 方案 | 做法 | 取舍 |
|---|---|---|
| A：进程环境变量（采用） | `CAMPUS_M2_MAX_BOOKING_HOURS` 默认 4，限制在 1–4；新增登录后读取策略的 M2 API，页面据此生成时长选项 | 不需要迁移和管理权限；部署配置可见，但需重启进程生效 |
| B：共享 SQLite 管理设置 | 将上限持久化并通过管理页修改 | 需要新增 schema、管理角色与审计契约，影响 G3/G2 公共边界，超出当前 M2 组件的最小范围 |

采用 A，依据是已有 `M1-LOCAL-005` 的配置方式及本轮 M2-R02 单模块范围。

## 接口约定

- `GET /m2/booking-policy`：需要登录，返回 `{"max_booking_hours": 1..4}`。
- `POST /m2/applications` 使用同一有效上限；超限仍返回 422 `invalid_request`。
- 环境变量无效时，策略和申请接口均返回 503 `configuration_unavailable`；失败请求不创建申请。

## 预计文件

- `app/m2/times.py`、`app/m2/router.py`
- `web/assets/m2.js`、`web/templates/m2-apply.html`
- `tests/m2/`、`README.md`、`docs/specs/G2-LOCAL-002-room-application.md`、`docs/requirements.md` 与本文

## Given–When–Then 验收

- Given 未设置 `CAMPUS_M2_MAX_BOOKING_HOURS`，When 读取策略并申请 4 小时，Then 策略返回 4 且合法申请创建成功。
- Given 环境配置为 2，When 读取策略或打开申请页，Then API 返回 2 且页面只允许 1 或 2 小时。
- Given 上限配置为 2，When 直接提交 3 小时申请，Then 返回 422 且数据库没有新增申请；提交 2 小时则成功。
- Given 上限配置为 0、5、非整数或空字符串，When 读取策略或提交申请，Then 返回 503 且不创建申请。
- Given 未登录用户，When 读取预约策略，Then 返回 401。

## 验证计划与限制

- `python -m pytest tests/m2 -q`：42 passed。
- `node --check web/assets/m2.js` 与 `git diff --check`：通过。
- `python scripts/ci.py`：685 passed，所有检查通过；有 1 条 Starlette/httpx 弃用警告。
- 浏览器实点、真实账号和部署进程环境变量仍需演示环境验收。
