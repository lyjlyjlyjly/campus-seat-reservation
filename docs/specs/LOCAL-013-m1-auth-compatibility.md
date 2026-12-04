# LOCAL-013：M1 共享认证接入前后的拒绝响应兼容测试

日期：2026-12-03。状态：实施中。责任组：G1/M1。无外部 Issue。用户于 2026-12-03 授权将 CI 发现的 M1 兼容测试单独整理为 G1 PR；关联 G2 PR #25。

## 背景与追踪

需求 ID：关联 M1-R03、M1-R07 预约入口保护及 LOCAL-012 公共认证接入验收。当前 main 尚无 G2 共享认证依赖，未登录请求应返回 503；LOCAL-012 集成后共享认证可用，未登录请求由 current_user 拒绝并返回 401。CI 的旧断言只覆盖前一种状态，导致两种基线不能共用行为测试。

## 范围与约束

- 仅调整 tests/m1/test_router.py 的认证缺失/未登录行为断言，并新增本规格。
- 不改 app/m1、共享认证实现、公共字段或 M2/G2 代码，不改变生产行为。
- 测试按实际共享认证模块是否存在断言对应可观察响应；不跳过测试，不 mock 被测业务逻辑。
- PR 仅涉及 G1 业务测试，按 G1 分支与 G1 PR 单独推送。

## 候选方案

| 方案 | 收益 | 代价 | 选择 |
|---|---|---|---|
| A：测试按共享认证依赖是否存在，分别验证 503 fallback 与 401 未登录拒绝 | 兼容当前 main 和 LOCAL-012 集成结果；不改变生产行为 | 一个测试需表达两种明确状态 | 采用 |
| B：测试固定改为期望 401 | 断言更短 | 当前 main 未接入共享认证，G1 PR 单独运行会失败；需先合入 G2 或跳过当前行为 | 不采用 |
| C：让 M1 在共享认证存在时仍返回 503，等待后续激活 | 保留旧断言 | 需要改变生产行为，并阻止已经可用的共享登录保护 M1 路由 | 不采用 |

人的选择及授权依据：用户在确认 G1 专属 PR 后授权处理该 CI 失败；采用 A，以保持两种依赖状态均有真实断言。

## 预计改动文件

- tests/m1/test_router.py：按共享认证可用状态验证 503 或 401。
- docs/specs/LOCAL-013-m1-auth-compatibility.md：记录范围、方案、验收与 PR/CI 实际结果。

## Given–When–Then 验收

- Given main 未提供 app.d.auth.dependencies，When 未登录请求 GET /m1/reservations，Then 返回 503 且 detail 为“共享登录尚未接入”。
- Given G2 已提供共享认证模块但请求没有有效会话，When 请求 GET /m1/reservations，Then 返回 401、保留 M1 默认 detail 错误体且不泄露预约数据。
- Given 上述任一依赖状态，When 执行 M1 路由测试，Then 测试真实调用 FastAPI 路由，不跳过测试或 mock 业务认证逻辑。

## 验证计划

- 运行 python -m pytest tests/m1/test_router.py。
- 创建 PR 后记录 GitHub CI；G1 PR 在 main 上验证 503 fallback，G2 PR #25 在合并基线提供共享认证后验证 401 分支。
- 不执行或声称完成人工跨组评审；G2 认证公共契约仍由 G3/项目负责人评审。

## 实际结果

- 本地未运行 pytest；按仓库策略由 PR CI 执行。
- git diff --check、python scripts/check_notes.py、python scripts/check_git_policy.py --base origin/main --head HEAD 与实际 pre-push hook 均通过。
- PR #26：[test(m1): 兼容共享认证接入前后的拒绝响应](https://github.com/lyjlyjlyjly/campus-seat-reservation/pull/26)，测试提交为 4696723，尚待人工评审。
- 初始 G1 PR CI runs 47085688848（PR）与 47085607852（push）通过。随后仅推 docs(infra) 的 run 47086108541 在 push 范围检查失败；当前 G1 scoped follow-up 增加 M1 错误体断言并含 tests/m1/ 路径。
- PR #25 当前仍因原 M1 断言失败；须待本 G1 PR 评审、合并后重新运行其 CI。
