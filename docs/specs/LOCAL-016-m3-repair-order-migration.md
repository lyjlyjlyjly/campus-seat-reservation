# LOCAL-016：将 M3 工单表接入正式迁移

日期：2026-12-04。需求：M3-R01、M3-R02、M3-R03 的持久化基础。Issue：未创建，本地任务编号 LOCAL-016。状态：PR #32 已于 2026-12-04 合入 `main`，两项 CI 检查成功；GitHub 未记录正式 review，人工验收仍待完成。负责人：用户；实施：Codex。

## 背景与授权

PR #29、#30 已合入 `main`。开始时正式迁移目录只有 V1；M3 测试夹具把固定 V1 快照与 `app/m3/sql/repair_order.sql` 拼成临时数据库，因此默认初始化和已有 V1 库升级都不会创建 `repair_order`。用户明确承担本任务负责人并要求继续，Codex 在隔离分支推进本项。

用户承担 M3 迁移负责人后，本任务采用方案 B：沿用已经支撑 M3 service/repository 和测试的现有 `repair_order` DDL，将它作为 V2 正式迁移；本批不新增五项 `repair:*` 权限或角色映射。此处不宣称 G2 对权限映射或团队对公共契约已批准；PR 仍需另一组成员审阅迁移和共享 schema。

LOCAL-016 首次全仓测试发现 G2 schema 测试固定断言版本 1。用户授权后，G2 独立修复以 PR #31 合入，合并提交为 `61a553d02b4794ba935f5fb4ccc95d9be897f850`；M3 worktree 已快进到该基线后重新验证。

已使用 `http://127.0.0.1:10870` fetch `origin` 并检查当前远端分支及迁移历史：`origin/main` 的正式迁移仅有 V1，其他远端分支未发现已提交的 V2 文件。故采用连续编号 V2；README 原先提及的 `V2__reservation_index.sql` 并无对应已提交迁移，现更新为真实迁移文件名。V1 内容与历史 M3 测试快照 SHA-256 一致，保持原样。

## 范围与约束

- 把现有 M3 `repair_order` DDL 纳入 V2；保留 V1，不修改既有迁移。
- 让 M3 schema 行为测试使用正式迁移文件的隔离副本，覆盖空库初始化、V1 库升级、重复初始化、外键与三状态字段约束。
- 本批只迁移工单表及其索引；不初始化 `repair:*` 权限或角色映射，后者由 G2/迁移负责人另行确认和实现。
- 不改 M3 service/API、权限要求、房间/座位契约、工单状态范围；不实现验收/评价、超时、图片或 M1 联动。
- SQL 版本已由负责人在核对远端迁移后分配为 V2；后续新增迁移继续从 V3 顺序编号。
- 按 G3/`database/` 责任请求另一组成员评审；本次只改 `tests/m3/` 专属夹具，不改 `tests/d/`、`tests/test_bootstrap.py` 或 `tests/test_app.py`。

## 候选方案

| 方案 | 收益 | 代价 | 结论 |
|---|---|---|---|
| A：一份迁移同时新增 `repair_order` 和五项 `repair:*` 权限及角色映射 | 初始化后一并具备表与授权种子 | 需同时冻结 G2 权限/角色契约并修改共享授权行为测试，跨组范围较大 | 本任务不采用 |
| B：本批仅迁移 M3 工单表；权限种子由确认后的 G2/D 批次处理 | 可独立接入表结构和数据约束；保留 V1 授权事实 | 正式用户在权限初始化前仍无法执行受保护的 M3 操作；需后续明确映射 | 采用；负责人按现有模块契约先交付可评审迁移 |

## 预计文件

- `database/migrations/V2__m3_repair_order.sql`：现有 M3 工单表与索引，作为唯一正式 SQL 来源。
- `tests/m3/conftest.py`、`tests/m3/test_schema.py`：从正式 V1/V2 文件构造隔离迁移链；V1-only fixture 保留旧库升级覆盖。
- `docs/m3/INTEGRATION.md`、`docs/architecture.md`、`docs/requirements.md`、`database/README.md`、`database/migrations/README.md`：同步唯一维护位置、版本和剩余依赖。
- 删除 `app/m3/sql/repair_order.sql` 的重复副本；保留固定 V1 fixture 文件供历史规格引用，但不再用于运行测试。
- 本 spec：记录负责人与决策依据、验证结果和剩余评审依赖。

## Given–When–Then 验收

| Given | When | Then |
|---|---|---|
| 新建的空 SQLite 文件与 V1/V2 连续迁移集 | 运行真实 `initialize_database` | 应用版本推进到 2，创建空 `repair_order` 和索引，不隐式写入演示数据 |
| 已应用 V1 且有用户、房间数据的 SQLite 文件 | 运行真实初始化升级并重复执行 | 既有数据保留，`repair_order` 仅创建一次，`user_version` 为 2 |
| 合法 `REPORTED`、`ASSIGNED`、`IN_REPAIR` 字段组合 | 通过真实 SQLite 约束执行 INSERT/UPDATE | 合法组合成功；对应状态的错误 NULL 组合、未知状态、非法外键、空白/NUL/超长文本被拒绝，原数据不变 |
| 后续迁移执行中途失败 | 使用初始化器执行迁移 | 事务回滚新增的表/索引及部分数据，版本号保留在此前成功版本 |

## 确认、实施与剩余评审

1. 用户已承担负责人并要求继续；实现沿用现有 DDL，不增加或更改 M3 service/API、共享表或权限契约。
2. V2 编号依据本任务 fetch 后的 `origin/main` 和远端分支检查结果；V1 原样保留。
3. 已采用方案 B。G2 的五项权限与角色映射、真实共享登录仍为独立待办。
4. PR #32 正文请求 G2 成员评审，但 GitHub 的 reviews 与 reviewRequests 均为空；没有正式 review 记录，不将合入表述为完成了跨组评审或人工验收。
5. 本地实现、自动检查、commit/push/PR 状态按下表更新；PR 仍单独包含一个 G3 责任组和一个 ref。

## 实际结果与交付状态

| 检查项 | 状态 |
|---|---|
| 迁移版本和远端冲突核对 | 已完成：fetch 后未发现 V2；使用连续版本 V2 |
| 正式工单迁移 | 已实现：沿用原表字段、CHECK、外键和三个索引，不添加权限种子 |
| M3 schema 测试来源 | 已实现：完整 V1/V2 正式迁移文件复制到每个临时目录；升级测试从正式 V1 创建旧库 |
| M3 schema/repository 测试 | 已通过：99 passed，1 条已有 Starlette/httpx 弃用警告 |
| 完整 `tests/m3`（合并 PR #31 后重跑） | 已通过：345 passed，1 条已有 Starlette/httpx 弃用警告 |
| Note 检查与 Python 编译 | 已通过；`git diff --check` 已通过 |
| G2 迁移版本测试协调 | 已完成：G2 LOCAL-017 通过 PR #31 合入，测试按当前正式迁移链断言版本 |
| 全仓 pytest / CI | 已通过：在 G2 PR #31 与 M3 V2 同时存在的分支执行 `scripts/ci.py`，509 passed、1 条已有 Starlette/httpx 弃用警告，输出 `[CI] All checks passed.`；此前 508 passed、1 failed 是 PR #31 合入前的历史结果 |
| 提交、推送与 PR | 已完成：PR #32 于 2026-12-04 合入，merge commit `efdc6c8f24dae0161f4432199b1e0d0bddf21413`；PR 两项 CI 检查均成功 |
| GitHub 正式 review 与人工验收 | 未记录正式 review；人工验收待完成 |

M3 专项测试首次尝试将 pytest 临时目录设到工作区外，运行环境拒绝目录创建；移除该临时目录覆盖后在 worktree 默认临时目录重新执行，345 项全部通过。

V1 的正式文件与历史测试快照 SHA-256 为 `a23f6dbaed498d2bfda0d5942306a6d3535b8bf8f724ed0401474ac57259d319`。本地迁移与权限初始化分开；当前没有自动提供 M3 可登录/可操作的正式演示账号。
