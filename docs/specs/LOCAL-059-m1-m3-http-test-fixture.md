# LOCAL-059：为 M1–M3 集成用例启动真实 M1 接收端

日期：2026-12-06。需求：M1-R10、M3-R06。责任组：G1。无外部 Issue，使用本地任务编号 LOCAL-059。项目负责人已授权按组件实现；本任务只调整 G1 测试，不记录为 G3 跨组评审。

## 范围与约束

- 现有 `tests/m1/test_m3_integration.py` 通过真实 M3 API 测试报修、派单和状态，但 M3 开始维修现在会调用 M1 loopback HTTP 接口；当前测试没有 M1 服务，导致调用端集成后返回 503。
- 为该集成用例启动绑定隔离测试库的真实 Uvicorn M1 服务，分配临时 loopback 端口和仅供测试的令牌，不 mock M1/M3 业务逻辑。
- 测试继续使用自己的临时 SQLite 文件，停止服务后关闭线程；不修改任何生产代码、schema 或 G3 实现。
- 重复开始请求的 HTTP 状态可能是既有冲突响应或幂等成功；本用例关注工单仍为 `IN_REPAIR`，具体幂等语义由 M3 专项用例断言。

## 候选方案

| 方案 | 做法 | 取舍 |
|---|---|---|
| A：启动真实 M1 loopback 服务（采用） | 将 M1 与 M3 应用接到同一个隔离数据库，测试端口通过 socket 临时分配 | 保留跨模块 HTTP 与真实数据库行为；增加一个短生命周期 Uvicorn 线程 |
| B：mock M3 的 M1 调用端 | 在测试中把 hold/release 替换成空函数 | 启动快，但无法验证当前 M1 接收 API、代理绕过和共享数据库交互，不适合这条跨模块集成测试 |

项目负责人授权采用 A；该授权不代表 G3 调用端的跨组代码评审已完成。

## 预计文件

- `tests/m1/test_m3_integration.py`：测试令牌、服务生命周期、loopback 地址及临时数据库。
- 本规格：维护范围、取舍、Given–When–Then 和验证记录。

## Given–When–Then 验收

- Given M1 页面和真实 M3 路由使用隔离 SQLite，When 集成测试开始维修，Then `CAMPUS_M1_BASE_URL` 指向启动中的 loopback M1 应用，且请求无需环境代理。
- Given 用例结束或启动失败，When fixture 清理执行，Then Uvicorn 线程停止，测试数据库之外没有持久副作用。
- Given M3 将维修状态设为 `IN_REPAIR`，When 查询工单，Then 报修人仍只看到本人数据，工单状态保持 `IN_REPAIR`。
- Given 重复调用开始维修，When M3 返回冲突或幂等成功，Then 工单状态与首次开始时间不被重复修改；响应细节由 M3 专项测试覆盖。

## 验证记录

- `python -m pytest tests/m1/test_m3_integration.py -q`：3 passed，2 条依赖弃用警告。
- Note 检查、全仓 CI 与 PR CI：待完成。
