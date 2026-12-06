# LOCAL-051：D-R05 操作审计表结构

日期：2026-12-06。需求：D-R05。责任组：G3。依据：[LOCAL-050 契约](LOCAL-050-d-r05-audit-contract.md)及负责人确认已完成的方案协调。没有外部 Issue，使用本地任务编号 LOCAL-051。

## 范围与约束

- 新增 V12 `operation_audit_event` 表，保存契约定义的操作者、UTC 时间、动作代码和对象引用。
- 保留 V11 及以前的迁移，不改写已提交 SQL；升级和空库初始化均可到达 V12。
- 仅包含 G3 维护的迁移、迁移说明、G3 行为测试及当前 schema 版本相关的 G3 测试修正；不实现 G2/G1 的写入、查询 API 或页面。
- 根据项目负责人 2026-12-06 的确认，LOCAL-050 契约已经完成协调并可据此实施。本记录不填写未提供的评审人或 GitHub review。

## 候选方案

| 方案 | 做法 | 取舍 |
|---|---|---|
| A：新增 V12（采用） | 在 V11 后新增审计事件表和对象查询索引 | 保留所有已发布迁移和既有升级路径，版本变化可追踪 |
| B：修改 V11 | 把通用审计表直接加入已合入的 V11 | 已初始化的数据库不会重放修改后的迁移，导致相同版本对应不同 schema，因此不采用 |

## 预计文件

- `database/migrations/V12__d_operation_audit.sql`
- `database/README.md`、`database/migrations/README.md`
- `tests/m3/test_d_r05_audit_schema.py`、`tests/m3/test_schema.py`、`tests/m3/test_m1_reservation_migration.py`、`tests/m3/conftest.py`
- `docs/requirements.md`、`docs/architecture.md`、本规格

## Given–When–Then 验收

- Given 空 SQLite 数据库，When 执行完整迁移链，Then `user_version` 为 12，审计事件表及对象索引存在，且没有自动生成的事件。
- Given 已有 V11 业务数据，When 执行 V12，Then 原工单、超时升级记录和其他业务记录保持不变，外键检查通过，且审计表为空。
- Given 一个已迁移至 V12 的数据库，When 重复初始化，Then schema 版本与既有事件不变。
- Given 审计事件记录，When 插入契约动作码，Then 可存储调用方给定的操作者 ID、时间和对象引用；动作码无效时拒绝，操作者删除不会级联删除事件。
- Given 已写入审计事件，When 尝试更新或删除，Then SQLite 拒绝更改，以保持事件追加式。
- Given G3 既有测试检查当前 schema 版本，When 迁移链增加 V12，Then 这些检查读取实际最新版本，不依赖写死的 V11 常量；仅需 V11 的专项检查仍验证 V11。

## 验证记录

- `tests/m3/test_d_r05_audit_schema.py`、`tests/m3/test_schema.py`、`tests/m3/test_m1_reservation_migration.py`：95 项通过。
- `scripts/ci.py`：Git 范围/提交格式门禁、Note 检查、Python 编译及全量行为测试通过；727 项测试通过。运行环境报告两项来自 FastAPI/Starlette 的弃用提示。
- GitHub PR CI 和浏览器/部署验收待执行。

负责人确认 LOCAL-050 契约已完成协调；该确认未代替 PR 平台 review。部署和人工验收不由本规格替代。
