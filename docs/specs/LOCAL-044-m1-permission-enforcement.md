# LOCAL-044：M1 路由接入可配置权限

日期：2026-12-06。责任组：G1。无外部 Issue，使用本地任务编号 LOCAL-044。用户已明确授权补完组件并按组件创建 PR。本任务接续已合入的 [LOCAL-043](LOCAL-043-m1-role-permissions.md)；PR #63 已将权限码写入 V10，本任务只消费既有权限码，不改公共契约或数据库 schema。

## 范围与约束

- 将 M1 管理接口从固定 `admin` 角色检查改为 D RBAC 提供的 `require_permission()`。
- 开放时间读取、配置和清除使用 `m1:manage_opening_hours`。
- 教室签到码、运营统计、维修历史和整室占用历史使用 `m1:operate`。
- 普通登录用户经管理员配置获得相应权限后可访问；角色名称不再作为 M1 路由的授权条件。未登录仍返回 401，已登录但无所需权限返回 403。
- 不更改登录、权限映射管理 API、权限码目录、M1 业务数据、内部 M2 token 或 SQLite schema；不引入新依赖。
- 权限码已由 PR #63 合入。PR #63 的 GitHub review 列表为空，因此本 spec 不声称发生过 G1/G2 评审；本 PR 仍需 G2 成员进行跨组评审后合并。

## 候选方案

| 方案 | 做法 | 取舍 |
|---|---|---|
| A：复用 D 的 `require_permission(code)`（采用） | 在受保护路由声明 `m1:manage_opening_hours` 或 `m1:operate` | 复用统一的登录和 401/403 处理，权限映射实时由 D RBAC 展开；权限码与 V10 一致 |
| B：M1 路由按固定角色自行检查 | 在路由里判断 `user.roles`，或复制权限查询 | 改动少，但会绕开管理员配置的映射或重复实现共享认证规则，不能满足 M1-R02 |

## 预计文件

- `app/m1/router.py`
- `tests/m1/conftest.py`、`tests/m1/test_attendance.py`、`tests/m1/test_opening_hours.py`、`tests/m1/test_maintenance.py`、`tests/m1/test_room_blocks.py`
- 本 spec、`docs/requirements.md`、`docs/architecture.md`

以上均属于 G1 路由和对应行为测试，文档同步随同一组 PR。

## Given–When–Then 验收

- Given 未登录用户，When 访问 M1 的教室码或开放时间管理接口，Then 返回 401。
- Given 已登录但没有 `m1:operate`，When 访问教室签到码、运营统计、维修历史或整室占用历史，Then 返回 403；获得 `m1:operate` 后，同一用户即使没有 `admin` 角色也能访问。
- Given 已登录但没有 `m1:manage_opening_hours`，When 读取、修改或清除开放时间，Then 返回 403；获得该权限后操作成功。
- Given 用户只拥有上述两项权限之一，When 访问另一权限保护的接口，Then 仍返回 403。
- Given 固定 `admin` 角色已由 V10 默认映射这两项权限，When 使用实际 RBAC 会话访问受保护接口，Then 原管理员操作保持可用。

## 验证记录

- `F:\gitlab\campus-seat-integration\.venv\Scripts\python.exe -m pytest tests/m1 -q --basetemp .pytest-temp-local044`：42 passed，5 subtests passed；有 2 条来自依赖的弃用警告。
- `python scripts/check_notes.py`：通过。
- `python -m compileall -q app scripts tests`：通过。
- `git diff --check`：通过。
- `F:\gitlab\campus-seat-integration\.venv\Scripts\python.exe scripts/ci.py`（代码提交 `143baf6`）：全部 CI 检查通过，714 个测试通过；另有 2 条依赖弃用警告。
- G2 跨组人工评审：待 PR 发起后完成；不以 CI 通过代替。
