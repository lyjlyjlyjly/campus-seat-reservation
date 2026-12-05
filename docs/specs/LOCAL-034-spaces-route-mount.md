# LOCAL-034：装配 D-R03 空间 API 与 M1 adapter

日期：2026-12-05。责任范围：infra。无外部 Issue，使用本地任务编号 LOCAL-034。用户已授权按组件实现、单独建分支和 PR，并允许代理人自行确定接口。前置 G3 组件 LOCAL-033 已经 PR #53 合入（2026-12-05）。

## 范围与约束

- 在 `app.main.create_app()` 中挂载现有 D 空间管理 router 到 `/d/spaces`；仅在应用启动时检测到数据库 `PRAGMA user_version >= 7` 后，才将现有只读 `SpacesAdapter` 放入 `application.state.m1_spaces`。
- 复用现有登录、固定 `admin` 检查、数据库连接与 `/assets` 静态资源；不增加依赖、路由层或数据库改动。
- 不改 M1/D 模块业务逻辑或公共 schema；M1 用户院系过滤、浏览器人工验收和真实账号验收仍是后续事项。
- 本 PR 仅涉及 infra 路径及文档，不把 G1/G2/G3 业务代码混入同一个 PR。

## 候选方案

| 方案 | 做法 | 取舍 |
|---|---|---|
| A：应用装配时直接注入（采用） | `app.main` 导入 D router 与无状态 adapter；每个应用实例将 adapter 存入 `application.state` | 沿用 M1 已有的请求期读取边界；改动集中且可由 `create_app()` 统一配置 |
| B：在 `common` 增加 adapter 注册/工厂层 | 通过新配置或服务容器创建并注册空间依赖 | 可扩展多个 adapter，但引入当前没有需求的抽象和文件；不采用 |

选择 A，依据为 LOCAL-028/033 已冻结的 Python 只读 adapter 形状及用户对本组件的实施授权。

## 预计文件

- `app/main.py`
- `docs/architecture.md`、`docs/requirements.md`
- 本规格文件

## Given–When–Then 验收

- Given `create_app()` 创建应用，When 枚举应用路由，Then 存在 `/d/spaces/buildings`、`/d/spaces/admin`，且 `/assets/d/spaces/spaces.js` 可由现有静态挂载提供。
- Given 已执行 V7 迁移的数据库和启用的座位主数据，When 创建应用后调用 M1 座位读取/搜索路由，Then 请求从应用状态取得 D adapter；预约冲突、开放时间、维修和整教室占用仍由 M1 处理。
- Given 未登录用户或无 `admin` 角色用户，When 调用现有空间管理读写接口，Then 继续由既有 D 路由返回 401/403；本次装配不改变授权。

- Given 数据库尚未安装 V7、文件缺失或不可读，When 创建应用并调用 M1 座位搜索，Then 应用不注入 adapter，接口继续 fail closed 并返回 `空间主数据尚未接入`，且不创建数据库文件。

## 验证与待办

- 本地未新增或执行测试；`git diff --check` 与仓库 pre-push 单模块/提交格式门禁通过。
- PR #54 首轮 CI 发现空数据库 M1 夹具不再触发预期的“空间主数据尚未接入”；改为仅在 V7 已安装时注入 adapter 后，2026-12-05 两条 GitHub CI 检查均通过，各报告 `679 passed`、2 条弃用警告。
- M1 院系范围过滤需要用户院系身份契约，单独按受影响组边界实现；真实登录和浏览器人工验收依赖演示环境。
