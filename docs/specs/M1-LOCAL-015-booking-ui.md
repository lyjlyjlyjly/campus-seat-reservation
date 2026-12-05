# M1-LOCAL-015：自习座位预约页时间选择器修复与图形化座位网格

日期：2026-12-05。状态：已实现待验收。负责人：G1。

## 背景与追踪

需求 ID：`M1-R01`、`M1-R03`、`M1-R07`。Issue：未创建。相关 ADR：不涉及。前置任务：[M1-LOCAL-003](M1-LOCAL-003-reservation-page.md)、[M1-LOCAL-004](M1-LOCAL-004-seat-details.md)。

## 范围与约束

- 允许改动范围：仅限 G1 负责前端文件与测试（`web/templates/m1/booking.html`、`web/assets/m1/booking.css`、`web/assets/m1/booking.js`、`tests/m1/test_router.py`）与本任务规格 `docs/specs/M1-LOCAL-015-booking-ui.md`。
- 解决的问题：
  1. 原 `booking.html` 使用 `<input type="datetime-local" step="3600">` 且无默认整点值，在 Chrome/Edge 中选择日期会带入非整点分钟，触发原生 `step` 校验报错导致无法正常选择预约时间；改为「日期（`date`）+ 开始整点下拉（`00:00`–`23:00`）+ 预约时长下拉（`1`–`4` 小时）+ 实时时段预览」，并自动填充下一个北京未来整点（默认 2 小时），支持跨午夜正确换算 `+08:00` 时间戳。
  2. 原座位展示为纯文本 `<ul>` 列表，升级为带「讲台 / 教室前方」标识、状态图例、响应式卡片网格、插座标记与选中高亮的图形化选座平面图。
- 不做项：不改动后端 API 契约或公共层 D/G3 的 `seat` 主数据表与适配器。

## 候选方案

| 方案 | 收益 | 代价 | 是否推荐及原因 |
|---|---|---|---|
| A：拆分日期 + 整点下拉 + 1–4 小时时长选择器，并以原生 CSS Grid 渲染图形化座位卡片网格 | 零第三方依赖，兼容所有桌面/移动浏览器，彻底消除 `datetime-local step="3600"` 校验卡死问题，且视觉直观 | 需要编写少量北京时间加减与跨日格式化代码 | 推荐。契合极简技术栈（ADR-002） |
| B：引入第三方日期选择库与 Canvas 选座组件 | 动效丰富 | 引入构建链与外部依赖，违背 ADR-002 且增加维护与无障碍成本 | 不推荐 |

AI 初始建议：采用方案 A。人的选择及授权依据：用户在当前会话反馈时间选择异常与缺少图形化座位并指示开新分支改造前端。

## 预计改动文件

- `docs/specs/M1-LOCAL-015-booking-ui.md`：本任务规格与验证记录
- `web/templates/m1/booking.html`：替换为日期/整点/时长选择器，增加状态图例、讲台栏与座位平面图容器
- `web/assets/m1/booking.css`：新增表单网格、图例、讲台栏及图形化座位卡片样式
- `web/assets/m1/booking.js`：实现北京时间整点默认初始化、跨日时段计算、图形化座位卡片渲染与选中联动
- `tests/m1/test_router.py`：新增预约页新表单控件、座位网格与 CSS 静态资源可访问性测试

## 验收标准

- Given 打开 `/m1/booking`，When 页面加载完成，Then 日期、开始整点、时长下拉框已默认填充下一个未来北京整点起 2 小时，并展示清晰的北京时间段预览。
- Given 选择任意日期、开始整点（含 `22:00` 跨日）与 `1`–`4` 小时时长，When 点击查询座位，Then 发送符合 `+08:00` 整点规范的 `start_at`/`end_at` 查询参数，不触发浏览器 `step` 拦截。
- Given 后端返回座位列表，When 渲染选座区，Then 以图形化网格展示讲台栏、状态图例及各座位卡片（含编号、位置、插座标记与状态色），仅 `AVAILABLE` 座位可点击选中并高亮，点击后弹出确认预约面板。

## 验证与风险

- 计划运行 `pytest tests/m1 -q` 与全仓 `scripts/ci.py` 验证后端路由、页面模板、静态资源与 Git 单模块策略。
- 风险：真实环境查座仍需等待 G3 落地 `seat` 表与 `app/d/spaces/` 适配器；当前可先在浏览器直接验证时间选择交互与图例/布局样式。

## 实际结果

命令与输出摘要：`.venv\Scripts\python.exe -m pytest tests/m1 -q` 通过（35 passed, 5 subtests passed）；全仓 `.venv\Scripts\python.exe scripts/ci.py` 通过（Git 策略、Note 检查、编译检查与全部 648 项 pytest 用例均通过）。未运行项及原因：真实座位数据渲染待 G3 `seat` 表与 `app/d/spaces/` 接入后在浏览器联调。人工验收人、日期、依据：待验收。
