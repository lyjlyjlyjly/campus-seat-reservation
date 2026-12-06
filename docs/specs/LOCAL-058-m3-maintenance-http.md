# LOCAL-058：M3 维修状态经 localhost HTTP 同步到 M1

日期：2026-12-06。需求：M3-R06、M1-R10。责任组：G3。无外部 Issue，使用本地任务编号 LOCAL-058。项目负责人已授权自行确定 G3 实现和接口草案并按组件推进；这是实现授权，不代表 G1/G3 跨组评审已完成。G1 接收端 PR #75 已于 2026-12-06 合入（`6cb4345`）；本组件 PR 仍需请求 G1 对调用契约进行评审。

## 范围与约束

- M3 开始维修时，通过真实 localhost HTTP 调用 M1 的 `POST /m1/internal/maintenance-holds`，传 `order_id`、`room_id` 和可空 `seat_id`。该请求成功后，M3 才执行 `ASSIGNED → IN_REPAIR`。
- 发出创建占用前只做短只读预检并关闭 SQLite 连接；不得在持有 M3 写事务时等待 HTTP。
- M1 请求失败时，M3 不提交开始维修状态并返回依赖失败或占用冲突。若 M1 已成功处理但响应丢失，重复开始请求重放同一工单/位置，依靠 M1 幂等记录恢复。
- M3 完工提交只进入 `PENDING_ACCEPTANCE`，继续保留占用；报修人驳回后回到 `IN_REPAIR`，继续保留占用。验收进入 `DONE` 后先提交 M3 状态，再经 HTTP 调用 M1 释放。
- 如果 M1 释放失败，M3 已保存 `DONE`，接口返回 503 并说明维修占用尚未同步；重复提交完全相同的验收请求会幂等重试释放。不同评价值仍按冲突拒绝。M1 的 404 释放响应按“该工单当前无占用”处理，支持升级前已有工单。
- `CAMPUS_M1_BASE_URL` 默认 `http://127.0.0.1:8000`，只允许 HTTP loopback 地址；`CAMPUS_M1_MAINTENANCE_TOKEN` 至少 32 字节且必须与 M2 内部令牌不同。请求使用短超时，并明确禁用系统 HTTP proxy，避免本机回环请求被送入外部代理。
- 不新增依赖、跨模块表写入、M3 迁移或异步通知；M3 只通过接口调用 M1。失败后由相同业务请求重试，不声称实现后台调度。

## 候选方案

| 方案 | 做法 | 取舍 |
|---|---|---|
| A：有序同步 HTTP 与业务提交（采用） | 开始前先调用幂等创建；完成验收后提交 DONE 再调用幂等释放，允许精确重试 | 不在写锁内发 HTTP；M1 失败时不提前开始维修，释放失败则明确报错并允许同请求补偿 |
| B：直接在 M3 事务中更新 M1 表 | M3 同时写工单和维修占用 | 绕开 M1 数据所有权和 HTTP 边界，且把网络调用问题隐藏为共享表耦合 |
| C：新增事务发件箱和周期重试服务 | M3 写事件，独立 worker 异步投递 M1 | 能自动重试，但新增 schema、调度部署和可观测状态；当前需求只需明确请求级重试，后续可按实际故障率扩展 |

项目负责人授权采用 A 作为本组件实现方案；公共调用契约仍待跨组评审。

## 预计文件

- `app/m3/m1_maintenance.py`：localhost URL、独立令牌、短超时、无代理 HTTP 调用及受限错误映射。
- `app/m3/service.py`、`repository.py`：开始维修前的只读预检、占用同步、DONE 释放与精确重试。
- `tests/m3/`：状态成功/失败/重试行为，以及启动真实 Uvicorn 后验证 M3→M1 HTTP 的端到端用例。
- `docs/m3/INTEGRATION.md`、`docs/M1_API.md`、`docs/architecture.md`、`docs/requirements.md`：部署配置、调用时机和实际交付状态。
- 本规格：维护 G3 组件验收和验证结果。

## Given–When–Then 验收

- Given 有权限且为实际受理人的 `ASSIGNED` 工单，When M1 成功建立房间或座位占用，Then M3 才提交 `IN_REPAIR`；相同开始请求重试不改变首次 `started_at`。
- Given M1 返回冲突、配置错误、超时或不可用，When 开始维修，Then M3 保持 `ASSIGNED`；用户修复依赖后重试，同一来源请求可成功。
- Given `IN_REPAIR` 工单，When 提交完工或报修人驳回返修，Then M1 占用仍保持活动。
- Given M1 释放不可用，When 报修人验收并转入 `DONE`，Then M3 保存 `DONE`，接口明确返回同步失败；相同验收请求重试后释放成功且不重复改写验收时间。
- Given `DONE` 且首次占用因升级前状态而不存在，When M1 释放返回 404，Then M3 接口按已释放处理。
- Given M1 调用运行时，When 检查请求目标和代理设置，Then 仅访问 loopback，且不通过系统代理；令牌缺失、过短或与 M2 令牌相同不得发请求。
- Given 真实 M1/M3 FastAPI 应用由 Uvicorn 提供服务，When 执行开始、驳回、再次完工和验收，Then HTTP 调用使 M1 对应座位先下架、验收后恢复；无需持有 M3 写锁等待网络。

## 验证记录

实现与本地验证：

- `python -m pytest tests/m3 -q`：484 passed，2 条依赖弃用警告；包含真实 localhost HTTP、重复开始幂等、代理绕过、占用释放失败重试，以及旧工单无占用时对 M1 404 的幂等处理。
- 首次 `python -m pytest -q`（仅 G3 调用端）：748 passed、1 failed、5 subtests passed。失败原因为 `tests/m1/test_m3_integration.py` 未启动 M1 接收端；G1 单独提交 [LOCAL-059](LOCAL-059-m1-m3-http-test-fixture.md) 后，在组合两组提交的临时测试树中复跑：749 passed、5 subtests passed，2 条依赖弃用警告。
- PR [#77](https://github.com/lyjlyjlyjly/campus-seat-reservation/pull/77) 的提交 `8a92c98` 于 2026-12-06 完成两项 GitHub CI 检查，均通过。
- G1 对调用契约的跨组评审及真实账号/浏览器人工验收：待完成；本次规格更新推送后，新提交的 CI 也需重新通过。
