# LOCAL-015：报修模型复用 M3 文本规范化

日期：2026-12-04。需求：M3-R01（报修文本校验）。Issue：未创建，本地任务编号 LOCAL-015。状态：实现完成，全套本地 CI 通过，待 PR 评审。负责人：Codex。

## 背景与授权

`app/m3/report_validation.py` 已实现真实的首尾空白去除和文本类型校验；`ReportCreate` 又独立实现了一遍 `strip()`。本任务将共享的单字段规范化接入报修模型，降低两条入口产生差异的风险。用户已授权实现 M3 剩余逻辑，并要求每个功能独立推送；本任务与 LOCAL-014 分支隔离，不依赖其代码。

依据：[需求基线](../requirements.md)、[架构](../architecture.md)、[M3-LOCAL-003](M3-LOCAL-003-report-validation.md)、[M3-LOCAL-005](M3-LOCAL-005-report-create.md)。

## 范围与约束

- 抽出可由单字段模型验证器调用的共享规范化函数，并让 `validate_report_text` 继续保持现有二字段接口和行为。
- `ReportCreate` 的 `fault_type`、`description` 使用共享规范化逻辑；分类枚举、描述 1–1000 字符、NUL 和 UTF-8 有效性规则仍由 M3 模型实施。
- 保持严格类型、额外字段拒绝、字段级错误位置、现有 API 响应和数据库写入行为。
- 不新增接口、字段、权限、依赖、schema 或其他模块变更；不实现座位报修和图片。

## 候选方案

| 方案 | 收益 | 代价 | 结论 |
|---|---|---|---|
| 保留 helper 与模型内两套 `strip()` | 无代码调整，当前行为保持 | 同一规范化语义有两处实现，后续容易漂移 | 不采用 |
| 抽出单字段共享规范化函数，原二字段函数委托它，模型复用该函数 | 复用实际逻辑且保留既有 helper 契约；M3 专属分类、长度与字符集约束留在模型 | 增加一个明确的内部函数入口 | 采用；外部 API 行为不变 |

## 预计修改文件

- `app/m3/report_validation.py`：新增单字段规范化入口，现有 `validate_report_text` 委托它。
- `app/m3/models.py`：`ReportCreate` 的两项文本验证使用共享规范化。
- `tests/m3/test_report_validation.py`、`tests/m3/test_report_create.py`：覆盖 helper、真实模型/API 的成功与拒绝路径。
- 本文件：记录验收与实际验证结果。

## Given–When–Then 验收

| Given | When | Then |
|---|---|---|
| 故障类型、描述为合法非空字符串，含首尾空白和正文内部空白 | 通过 `ReportCreate` 创建报修 | 保存值只去除首尾空白，内部空格/换行保持不变；结果与共享 helper 一致 |
| 文本为非字符串或全空白 | 直接调用 helper 或通过真实 M3 API 提交 | 按原规则拒绝，helper 报错字段不变；API 保持原 422 响应，不新增工单 |
| 分类未知，描述超长、含 NUL 或含孤立代理码点 | 通过真实 M3 API 提交 | 保持现有 422 响应及对应字段约束，不新增工单 |
| 请求缺字段或包含额外身份/状态字段 | 提交报修 | 保持原严格输入校验、字段定位和拒绝行为 |

## 验证计划与风险

运行文本 helper、报修创建行为测试和 M3 全量测试，然后运行 `python scripts/ci.py`。规范化属于模型内共享逻辑；未知分类、长度、NUL 和 Unicode 编码约束不得因此放宽。本任务不代表 M3-R01 座位报修/图片或公共迁移已完成。

## 实际结果

| 命令 | 结果 |
|---|---|
| `python -m pytest tests/m3/test_report_validation.py tests/m3/test_report_create.py -q` | 71 passed，1 条 Starlette/httpx 弃用提示 |
| `python -m pytest tests/m3 -q` | 345 passed，1 条相同弃用提示 |
| `git diff --check` | 通过 |
| `python scripts/ci.py`（Python 3.10 虚拟环境，pytest 临时目录位于忽略的 `var/`） | 全部检查通过；509 passed，1 条 Starlette/httpx 弃用提示 |

首次设置 `--basetemp var\pytest-local015-targeted` 时未先创建 `var/` 父目录，测试 fixture setup 报错；创建目录后使用上述路径重跑成功，失败未进入业务代码。实际测试由本机 Python 3.10 虚拟环境执行；为 Windows 提供 `Asia/Shanghai` 数据的 `tzdata` 仅安装在本地环境，未修改项目依赖。全仓 `scripts/ci.py` 已在功能提交 `46555ec` 上运行并通过。未做浏览器或共享登录验收；PR 人工评审待完成。
