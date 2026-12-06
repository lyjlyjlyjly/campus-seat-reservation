# LOCAL-062：M2 审批占用 M1 教室及撤销恢复

日期：2026-12-06。状态：实现中。负责人：G2。

## 背景与追踪

需求 ID：`M2-R06`。Issue：未创建，本地任务编号。前置接口：[M1-LOCAL-014](M1-LOCAL-014-room-blocks.md) 与 [LOCAL-061](LOCAL-061-m1-room-block-source-lookup.md) 已合入；接口说明见 [M1/M2 候选契约](../M1_M2_API_CONTRACT.md)。

用户已授权本任务自行设计所需接口并完成实现，并明确要求将 M1/M2 占用与恢复顺序记录为已协调。本规格据此记录协调状态；G2 PR 的跨组代码评审与人工验收仍待完成。

## 范围与约束

- 仅在 M2 最终（二级）审批通过时，通过 loopback HTTP 请求 M1 创建对应的整教室时段占用；一级通过只进入 `PENDING_L2`，不占用 M1。
- 增加仅限 `room:approve` 的审批人撤销已批准申请入口。撤销提交为 `REVOKED` 后，按来源查找并幂等释放 M1 占用；`decided_by`、`updated_at` 和 M1 来源/释放记录保留当前责任人与状态变化。同一撤销请求可重试释放。
- 申请人取消、审批驳回以及超时 CLI 会尝试清理对应来源占用；超时 CLI 每次重扫终态申请，以便中断后的释放可再次执行。
- 使用 M1 已有来源键 `M2/ROOM_APPLICATION/{application_id}` 和 `CAMPUS_M1_INTERNAL_TOKEN`，不保存 M1 `block_id`、不直接写 M1 表、不新增数据库迁移或依赖。
- HTTP 调用期间不持有 M2 SQLite 写事务。创建在 M2 最终审批事务之前；M1 冲突或不可用时不完成审批。撤销先提交 M2 终态再调用 M1；释放失败返回可重试的明确错误。
- 内部 HTTP 使用 `CAMPUS_M1_BASE_URL` loopback 地址，默认 `http://127.0.0.1:8000`，并绕过通用 HTTP proxy。
- 不实现批准后申请人撤销、定时撤销的新规则或 UI；沿用现有 `room:approve` 权限和管理 API 模式。

## 候选方案

| 方案 | 收益 | 代价 | 是否推荐及原因 |
|---|---|---|---|
| A：最终审批前经 M1 HTTP 幂等创建占用，再条件更新 M2；撤销先落库再经 HTTP 释放，失败允许重试 | 占用冲突时申请保持待审；遵守模块所有权；来源键支持丢失响应后的重试 | 两个 SQLite/HTTP 操作无法形成一个分布式事务；需要冲突补偿和明确重试提示 | 推荐；复用 PR #79 已合入的来源查询和 M1 幂等接口，不持锁等待网络 |
| B：先把 M2 申请改为 `APPROVED`，再调用 M1，失败后回滚状态 | 实现路径简单 | M1 不可用或并发失败时短暂出现无 M1 占用的已批准状态，期间 M1 仍可接受预约 | 不采用，存在双重预约窗口 |
| C：给 M2 表增加 M1 占用 ID 或同步 outbox | 可保存明确同步进度，便于后台恢复 | 需要共享 schema 迁移、额外状态和跨组 DDL 评审，超出当前最小范围 | 本任务不采用；如需消除进程崩溃后的所有不一致，再单独提案 |

AI 初始建议：方案 A。人的选择及授权依据：用户在当前会话授权由实现者自行编写 M2-R06 所需接口，并确认该占用与恢复顺序已协调；具体实现仍由 PR 跨组人工评审。

## 预计改动文件

- `app/m2/m1_room_blocks.py`：loopback HTTP 客户端、令牌/地址校验、来源校验、幂等创建和释放。
- `app/m2/applications.py`：最终审批前所需只读申请快照、已批准申请撤销和终态来源清理查询。
- `app/m2/router.py`：接入最终审批占用、终态取消/驳回恢复与 `POST /m2/applications/{application_id}/revoke`，映射稳定错误。
- `app/m2/expiration_cli.py`：超时撤销完成后重扫终态申请，重试释放遗留 M1 占用。
- `tests/m2/`：审批阶段、撤销/重试、失败回滚、权限和真实 Uvicorn HTTP 集成测试。
- `docs/M1_M2_API_CONTRACT.md`、`docs/requirements.md`、本规格：记录实现和剩余评审状态。

## 验收标准

- Given `PENDING_L1` 申请与有效审批人，When 一级通过，Then 状态变为 `PENDING_L2` 且 M1 没有来源占用。
- Given `PENDING_L2` 申请和 M1 可用时段，When 第二位审批人通过，Then M1 先创建唯一 ACTIVE 整教室占用，M2 再提交 `APPROVED`；占用的来源、教室与 UTC 时段和申请一致。
- Given M1 检测到已有 M1 预约/占用，When 最终审批，Then 返回 `409`，申请仍为 `PENDING_L2`，不记录通过审计事件。
- Given M1 令牌缺失/无效或 loopback 不可达，When 最终审批，Then 返回 `503`，申请仍为 `PENDING_L2`；恢复依赖后以同一申请号重试，Then 返回成功且只存在一条来源占用。
- Given `APPROVED` 申请，When 有 `room:approve` 权限者调用撤销，Then M2 状态为 `REVOKED`、撤销人和更新时间可查询，M1 占用为 `RELEASED` 并保留来源历史。
- Given M1 释放暂时失败，When 撤销请求，Then 返回明确的 `503` 且 M2 状态仍为 `REVOKED`；修复依赖后重复同一撤销请求，Then 释放完成且首次 `released_at` 不变。
- Given 申请没有 M1 来源记录（例如旧数据），When 撤销，Then 按无活动占用处理并完成撤销。
- Given 申请人或无 `room:approve` 权限账号调用撤销，When 请求，Then 返回 `403` 且 M2/M1 状态不变。
- Given 占用创建成功后 M2 状态被并发改变，When 条件审批拒绝流转，Then 尝试补偿释放；补偿失败时返回可重试 `503`，不谎报审批成功。

## 验证与风险

先运行 M2 相关测试和真实 loopback HTTP 集成测试，再按 GitHub PR CI 执行全仓检查。主要风险是 SQLite 与 HTTP 无共同事务：创建超时可能已在 M1 成功，调用方必须用相同申请来源重试；撤销释放失败时保留 `REVOKED` 并重复调用撤销接口。SQLite 崩溃发生在 M1 创建提交后、M2 最终审批提交前时可能留下暂时占用；相同待审申请的最终审批重试会复用该来源记录，若申请后来进入取消、驳回或超时终态，终态清理会继续释放同一来源占用。

## 实际结果

命令与输出摘要：`python -m pytest tests/m2`：53 passed；`python scripts/ci.py`：Git 推送范围、Agent Note、Python 编译均通过，756 passed。PR CI、人工验收和 G1/G2 跨组代码评审待完成。
