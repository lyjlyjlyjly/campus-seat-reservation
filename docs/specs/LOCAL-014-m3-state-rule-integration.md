# LOCAL-014：在 M3 派单与开始维修中执行状态规则

日期：2026-12-04。需求：M3-R02、M3-R03（现有状态流转）。Issue：未创建，本地任务编号 LOCAL-014。状态：实现及自动化验证完成，待 PR 评审。负责人：Codex。

## 背景与授权

`app/m3/state_rules.py` 已定义 `REPORTED → ASSIGNED → IN_REPAIR` 的合法相邻转换，但派单和开始维修服务仍各自使用状态字符串比较，没有调用该规则。用户已授权实现 M3 剩余逻辑，并要求每个功能独立推送；本批作为首个隔离功能，只把已存在的规则接入现有 M3 写流程。

依据：[需求基线](../requirements.md)、[架构](../architecture.md)、[M3-LOCAL-002](M3-LOCAL-002-state-transitions.md)、[M3-LOCAL-007](M3-LOCAL-007-manual-assignment.md)、[M3-LOCAL-008](M3-LOCAL-008-start-repair.md)。

## 范围与约束

- 在派单和开始维修的现有写事务中，对事务内读取的当前状态调用 `validate_transition`。
- 将 `InvalidStateTransition` 映射为现有的 409 `conflict` 响应，保留现有中文说明。
- 保留身份和权限检查顺序、对象范围检查、`BEGIN IMMEDIATE`、条件 UPDATE、rowcount 检查、提交/回滚及响应字段。
- 不新增状态、权限、接口、迁移或依赖；不改共享表、其他模块、页面或公共契约。
- 本批不实现待验收/完成/退回、评价、超时、座位报修或 M1 联动。

## 候选方案

| 方案 | 收益 | 代价 | 结论 |
|---|---|---|---|
| 保留 service 中两处独立状态比较 | 改动最小，当前行为明确 | 已有通用转换规则继续未被业务使用，之后扩展时需重复维护 | 不采用 |
| 在授权及对象检查后调用 `validate_transition`，再保留条件 UPDATE | 业务流程实际执行统一规则；状态校验与并发保护职责清楚 | 需要把规则异常映射为当前 API 的 409 | 采用；不改变现有状态或响应契约 |

## 预计修改文件

- `app/m3/service.py`：派单、开始维修流程调用状态规则并维持现有错误映射。
- `tests/m3/test_assignment.py`、`tests/m3/test_start_repair.py`：必要时补充真实服务流程的合法和拒绝路径断言。
- 本文件：记录实现、验证和交付状态。

## Given–When–Then 验收

| Given | When | Then |
|---|---|---|
| 有效 `REPORTED` 工单、操作者具备派单权限且维修人员合格 | 派单 | 规则允许 `REPORTED → ASSIGNED`；原条件更新成功，只修改派单字段，返回原有成功响应 |
| 有效 `ASSIGNED` 工单、当前用户为实际受理人且有开始权限 | 开始维修 | 规则允许 `ASSIGNED → IN_REPAIR`；原条件更新成功，只修改状态和开始/更新时间，返回原有成功响应 |
| 工单处于非目标前置状态 | 派单或开始维修 | 规则拒绝转换，API 返回现有 409 `conflict`，工单字段不变 |
| 权限不足或对象不属于操作者 | 请求流转 | 在状态校验前按原顺序拒绝，不泄漏其他状态/数据 |
| 合法状态在检查后发生竞争 | 条件 UPDATE 影响行数为零 | 原 409 保护仍拒绝，不能覆盖首次派单/开始时间 |

## 验证计划与风险

运行派单、开始维修及状态规则的 M3 行为测试，并运行 `python scripts/ci.py`。本次只用当前已定义的三种状态；新状态仍需独立需求、契约与 schema 评审。状态校验只作为业务规则，不替代事务内授权、数据库约束或条件更新。

## 实际结果

| 命令 | 结果 |
|---|---|
| `python -m pytest tests/m3/test_state_rules.py tests/m3/test_assignment.py tests/m3/test_start_repair.py -q` | 127 passed，1 条 Starlette/httpx 弃用提示 |
| `python -m pytest tests/m3 -q` | 344 passed，1 条相同弃用提示 |
| `python scripts/ci.py` | 全仓 508 passed，1 条相同弃用提示；Note、编译、Git 责任范围检查通过，All checks passed |
| `git diff --check` | 通过 |

Windows 本地虚拟环境额外安装了 `tzdata` 以提供 `Asia/Shanghai` 时区数据，没有把它加入项目依赖。无浏览器或共享登录验收；PR 人工评审待完成。
