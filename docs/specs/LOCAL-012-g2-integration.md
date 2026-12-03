# LOCAL-012：G2 会话认证与教室申请接入

本地任务，无外部 Issue。用户于 2026-12-03 明确授权：尝试把 m2/g2-login-and-room-application 的可兼容内容接入 main，必要时调整，并创建 PR。此授权仅覆盖本规格范围；PR 合入前仍须完成实际评审。

## 范围与证据

以当前 origin/main 为基线，选择性整合来源提交 dd7474918e9ca956e8fb2549fd6ea0ee1ac58042 的 G2 会话认证、固定 RBAC、M2 教室申请/一级审批、对应静态页面和既有行为测试。V1 schema、角色/权限映射与种子已在基线中，复用现有迁移和种子。保留 main 已有的 M1/M3 路由与 M3 认证适配。

来源分支的 ADR-004 与本仓库已采纳的推送流程 ADR-004 冲突；不会导入该旧 Note。认证决策继续链接现有 proposed ADR-005，不伪造跨组确认。认证接口和身份对象涉及公共使用方，PR 需请求 G3/项目负责人实际评审；在评审前不合入 main。

## 约束

- 不改写 database/migrations/V1__init.sql、database/seed.sql，不增加依赖、不增设业务挂载点。
- 保留现有 app.d.auth.password 实现；不从来源分支覆盖。
- G2 错误体在 /m2 使用 error/message；不改变 M1 默认 HTTP 错误体，M3 继续使用 M3Route 局部适配。
- M2 仅写 room_application，房间和用户身份只读；不实现二级审批、撤销、审计、超时任务或 M2→M1 写回。
- 不把源码合并或历史分支的验证记录描述成本次验证。

## 候选方案

| 方案 | 收益 | 代价 | 选择 |
|---|---|---|---|
| A：cherry-pick 来源 G2 提交，再解决与 main 的历史冲突 | 保留原提交链和各次提交意图 | 来源分支含旧 V1、旧规格、旧 ADR-004；会把已存在的共享 schema 与当前 Note 编号带入冲突 | 不采用 |
| B：以最新 origin/main 为基线，选择性移植 G2 运行代码、测试及兼容文档 | 复用已合入 V1，保留 M1/M3 现状，并可按当前认证适配器处理接口兼容 | 形成单个整合提交；需要逐项检查文件归属和错误响应边界 | 采用 |

## 预计文件

- app/d/auth/：会话、用户、权限依赖、错误适配及认证路由；保留现有 password.py。
- app/m2/：教室申请、时间校验、路由。
- app/main.py：挂接 /m2/auth/*，保留 M1/M2/M3 业务挂载。
- tests/conftest.py、tests/d/auth/、tests/m2/：来源分支现有测试和隔离的种子库 fixtures。
- web/assets/m2.*、web/templates/m2-*.html：登录、申请、审批页面。
- docs/requirements.md、docs/architecture.md、本规格：同步整合状态、接口边界与验收。

不改动 database/、M1/M3 业务目录或其测试。

## Given–When–Then 验收

- Given 基线 V1 种子中的有效账号，When 登录，Then 返回身份与权限并设置 HttpOnly 会话 Cookie，数据库只保存令牌哈希；错误口令、未知或停用账号被拒绝且不创建会话。
- Given 有效会话，When 查询身份或退出后重放旧 Cookie，Then 前者返回服务端身份，后者被拒绝。
- Given teacher/org_leader 及有效申请，When 提交合法房间时段，Then 创建 PENDING_L1；学生、未登录用户和非法/冲突申请被拒绝且不新增记录。
- Given approver/admin 的待审申请，When 首次通过或填写理由驳回，Then 记录一级决定；重复决定、无权限决定及自批申请被拒绝。
- Given M1/M3 的现有入口，When 发生一般 HTTP 错误或验证错误，Then M1 保留 framework detail envelope，M3 保留 M3Route 错误体；M1/M3 的未登录请求改由共享 current_user(request) 拒绝，具体身份异常需跨组评审。
- Given 此 PR 已推送，When 检查变更范围和提交信息，Then 仅涉及 G2 业务代码、允许随组修改的应用装配及相关全局文档；一个 push 只更新 m2 ref。

## 验证记录

本地未运行 pytest；静态检查及实际 pre-push hook 通过。PR #25：[feat(m2): 接入登录会话与教室申请审批](https://github.com/lyjlyjlyjly/campus-seat-reservation/pull/25)，当前 head 为 `0e54a19`。GitHub CI run `47080038444`：507 项通过、1 项失败（`tests/m1/test_router.py::test_reservations_fail_closed_without_shared_auth`，预期 503、实际 401；push CI 的另一次运行同样失败）。该用例与共享认证接入后的未登录响应存在 G1 公共契约确认项，需 G1 / 项目负责人审阅；本 PR 未改 G1 路径。公共认证契约跨组评审与人工页面验收仍待完成。
