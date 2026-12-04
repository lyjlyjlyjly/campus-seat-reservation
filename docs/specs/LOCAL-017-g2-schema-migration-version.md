# LOCAL-017：G2 schema 测试适配当前迁移版本

日期：2026-12-04。状态：实现已完成，待 PR 评审。负责人：用户（项目负责人）。

## 背景与追踪

需求 ID：D-R03（正式迁移链初始化）、G2-LOCAL-001/G2-LOCAL-002 的迁移兼容性。Issue：未创建，本地任务编号 LOCAL-017。相关 ADR：不涉及。前置任务：M3 LOCAL-016 新增 V2 正式工单迁移后，全仓 CI 的 G2 schema 测试仍固定断言初始化版本为 1，导致测试失败。

用户于 2026-12-04 授权将该 G2 测试单独修复；G2 改动独立分支、提交、push 和 PR，不与 M3 文件合并。

## 范围与约束

只调整 `tests/d/auth/` 中对正式迁移版本的断言及本任务规格。预期值依据 `app.bootstrap.find_migrations()` 返回的正式迁移链；测试同时核对初始化器返回值、数据库 `PRAGMA user_version` 和重复初始化结果。不得修改迁移文件、公共 schema、业务代码或 M3 文件，不新增依赖。

## 候选方案

| 方案 | 收益 | 代价 | 是否推荐及原因 |
|---|---|---|---|
| A：通过 `find_migrations()` 取得连续迁移链长度，并核对初始化返回值和数据库版本 | 与初始化器采用同一套迁移发现/校验规则；新增 V2、V3 时无需手工更新常量 | 测试直接导入一个初始化模块函数 | 推荐；验证目标是正式迁移链当前版本 |
| B：继续断言版本 `1`，在每次新增迁移时同步改 G2 测试 | 测试独立于初始化器的迁移发现函数 | 每次 schema 演进都要记得改另一组测试，容易再次阻断 CI | 不推荐；已由新增 V2 暴露维护负担 |

AI 初始建议：采用方案 A。人的选择及授权依据：用户于 2026-12-04 授权单独修复此 G2 阻断项。

## 预计改动文件

- `tests/d/auth/test_auth_schema.py`：按正式迁移链断言版本并保留种子幂等行为检查。
- `docs/specs/LOCAL-017-g2-schema-migration-version.md`：记录范围、方案、验收及实际验证结果。

## 验收标准

- Given 正式迁移目录包含连续编号的迁移，When 在空临时数据库执行初始化和种子，Then 返回版本及 `PRAGMA user_version` 均等于当前迁移链的最高版本。
- Given 已迁移并完成种子的数据库，When 再次执行初始化和种子，Then 版本不回退、不重复执行迁移，演示账号、房间、角色及授权数量保持预期。
- Given 全仓测试执行，When M3 V2 正式迁移已存在，Then G2 schema 测试通过且不会因版本从 1 增至 2 失败。

## 验证与风险

运行 G2 认证测试、全仓 `python scripts/ci.py`、`git diff --check` 和 Note 检查。主要风险是测试与生产初始化器共用迁移发现函数；数据库实际 `user_version` 的独立断言及迁移行为测试用于确认真正执行到期望版本。

## 实际结果

验证日期：2026-12-04。

- `.\.venv\Scripts\python.exe -m pytest tests/d/auth -q`：28 passed，1 条既有 Starlette/httpx 弃用警告。
- `.\.venv\Scripts\python.exe scripts/ci.py`：范围门禁、Note、编译检查通过；全仓 509 passed，1 条既有 Starlette/httpx 弃用警告，CI 通过。该次在 `origin/main` 的 V1 迁移目录上执行。
- 为复现触发问题，临时放入 M3 worktree 的 `V2__m3_repair_order.sql` 后运行 `.\.venv\Scripts\python.exe -m pytest tests/d/auth/test_auth_schema.py::test_d_r03_seed_runs_twice_without_duplicates -q`：1 passed，1 条既有弃用警告；临时迁移文件随后移除。此组合验证只运行了该 G2 回归用例。
- `.\.venv\Scripts\python.exe -m compileall -q app scripts tests`、`.\.venv\Scripts\python.exe scripts/check_notes.py`、`git diff --check`：通过。

未运行项：包含 V2 的全仓 CI；V2 组合验证只针对本次受影响的 G2 用例。人工验收人、日期、依据：待验收。
