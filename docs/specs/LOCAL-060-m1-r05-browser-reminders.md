# LOCAL-060：M1-R05 预约提醒定时刷新

日期：2026-12-06。无外部 Issue，责任组 G1。需求：M1-R05。用户授权只推进 M1-R05 与 M2-R06，并已授权按组件实施和创建 PR。M1-LOCAL-011 已选站内提醒；本任务补充已打开预约页的定时刷新和浏览器桌面提示。

## 范围与约束

- 复用 `GET /m1/reservation-reminders` 和 `app/m1/reminders.py` 的服务器端提醒时点，不改变预约状态、提醒窗口或权限。
- 预约页每 60 秒刷新一次提醒；用户通过显式按钮授予浏览器通知权限后，首次出现的提醒阶段可发出浏览器桌面通知。
- 按预约 ID 与提醒阶段去重，并跨页面重载保留去重标记；页面内的提醒列表始终可用。
- 只在预约页打开期间轮询；不发送邮件或短信，不增设后台通知服务、数据库表、迁移或依赖。
- 预计修改：`web/templates/m1/booking.html`、`web/assets/m1/booking.js`、`tests/m1/booking_page.test.cjs`、本规格、M1-R05 需求状态和 [M1-LOCAL-011](M1-LOCAL-011-reminders-and-history.md)。

## 候选方案

| 方案 | 收益 | 代价 | 选择 |
|---|---|---|---|
| A：预约页轮询并使用浏览器通知（采用） | 复用现有提醒服务，不需迁移或新依赖；页面打开时能在提醒时点附近更新 | 用户须打开预约页并主动允许浏览器通知；关闭页面时不投递 |
| B：服务端 outbox 加独立定时投递 | 页面关闭时仍可投递并能持久记录投递 | 需新增 schema、通知服务、凭据与部署，并需确定外部渠道及跨组契约，超出本任务授权范围 |

在用户授权的范围内选择方案 A。提醒内容沿用 M1-LOCAL-011，不记录“多组已协调”或未实际发生的评审。

## Given–When–Then 验收

- Given 用户打开预约页且浏览器通知权限已授予，When 提醒服务首次返回某预约的一个阶段，Then 页面列表显示提醒并显示一次对应的浏览器通知。
- Given 同一阶段提醒仍在服务端返回，When 定时刷新或页面重载，Then 不再次显示该阶段的浏览器通知；后续阶段可各提示一次。
- Given 用户未授予通知权限、浏览器不支持通知或本地存储不可用，When 页面刷新提醒，Then 页面内列表仍显示，且无未授权弹窗或脚本错误。
- Given 用户未打开预约页，When 到达提醒时点，Then 本任务不作后台或外部投递承诺。

## 验证

- `node --test tests/m1/booking_page.test.cjs`：3 passed。
- `python -m pytest tests/m1 -q`：51 passed、5 subtests passed；有 2 条既有依赖弃用警告。
- `python scripts/check_notes.py`：通过；`git diff --check`：通过。
- `python scripts/ci.py`：749 passed，所有检查通过；有 2 条依赖弃用警告。
- 真实浏览器权限和桌面提示验收：待人工执行。
