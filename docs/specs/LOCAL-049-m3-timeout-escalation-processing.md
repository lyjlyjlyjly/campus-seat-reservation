# LOCAL-049：M3 超时升级扫描与查询

日期：2026-12-06。需求：M3-R04。责任组：G3。无外部 Issue，使用本地任务编号 LOCAL-049。用户已授权逐组件实现并分别创建 PR；已确认派单默认 24 小时、维修默认 72 小时、阈值可配置、每阶段只记一次升级事件、不重派不通知，并采用幂等 CLI 与 systemd timer。

## 背景与追踪

前置任务 LOCAL-047 的 V11 迁移已由 PR #66 合入 `main`，CI 检查通过。PR #66 的 GitHub review 列表为空；本批只消费 M3 自有的 `repair_order_escalation` 表，不修改共享 schema 或其他组业务代码，不把 PR 合并视为跨组 schema review。

## 范围与约束

- 将 `REPORTED` 工单按 `created_at` 计入派单阶段；若扫描时仍未派单，用扫描时间判断是否逾期；若已派单，用 `assigned_at` 判断离开派单阶段时是否逾期，避免扫描间隔中刚好完成派单而漏记。满足时限后记 `ASSIGNMENT_TIMEOUT`。
- 将 `IN_REPAIR` 工单按 `started_at` 计入维修阶段；若扫描时仍在维修，用扫描时间判断是否逾期；若已经提交完工，用 `completed_at` 判断离开维修阶段时是否逾期。满足时限后记 `REPAIR_TIMEOUT`。时限边界包含等于截止时间。
- 默认值分别为 24 与 72 小时；`M3_ASSIGNMENT_TIMEOUT_HOURS`、`M3_REPAIR_TIMEOUT_HOURS` 可通过进程环境变量覆盖，必须是正整数。
- 扫描只新增审计事件，不改变工单状态、人员、工单时间，不重派、不通知。每张工单每阶段最多一条事件；重复或并发运行幂等。
- 提供仅 `ACTIVE + repair:assign` 可查的管理 API 与页面；返回最近事件，稳定排序并限制单次结果数。
- 提供单次 CLI 和 systemd oneshot service/timer 模板，默认每 5 分钟扫描。部署须将环境文件、服务账号、代码路径和 SQLite 目录调整为与 Web 服务一致；不操作真实服务器。
- 不新增依赖、迁移、权限、状态或跨模块调用；不实现 M3-R06 座位写回。

## 候选方案

| 方案 | 做法 | 收益 | 代价与结论 |
|---|---|---|---|
| A：独立扫描模块、单次 CLI 与 systemd timer（采用） | 使用独立事务扫描 V11 当前阶段并写入唯一事件；管理端只读查询 | 复用项目既有 M1/M2 调度方式，隔离 Web worker，容易重复执行和运维观察 | 需要部署方校准路径、账号和环境文件；不在本 PR 部署真实主机 |
| B：FastAPI 启动时后台轮询 | 每个 Web 进程周期扫描 | 无额外 unit 文件 | 多 worker 会重复运行，调度生命周期与 Web 进程耦合，不采用 |
| C：只提供管理端手动扫描接口 | 管理员请求触发扫描 | 部署简单 | 超时记录依赖人工访问，读查询带写副作用，不满足周期处理要求，不采用 |

用户此前对默认阈值、升级动作和调度方式的明确确认，作为本任务方案授权；不再重复请求确认。

## 预计改动文件

- `app/m3/escalation.py`、`app/m3/escalation_cli.py`：阈值读取、扫描事务与单次命令。
- `app/m3/repository.py`、`app/m3/service.py`、`app/m3/router.py`：候选事件、权限保护的管理查询 API。
- `web/templates/m3/escalations.html`、`web/assets/m3/escalations.js`、`web/templates/m3/dispatch.html`：管理端事件列表和入口。
- `deploy/systemd/campus-seat-m3-escalation.service`、`deploy/systemd/campus-seat-m3-escalation.timer`：周期调度模板。
- `tests/m3/test_escalation.py`、`tests/m3/escalations_page.test.cjs`：阈值、边界、幂等、权限、CLI 与页面行为测试。
- `docs/requirements.md`、`docs/architecture.md`、`docs/m3/INTEGRATION.md`、`database/migrations/README.md`、`docs/specs/LOCAL-047-m3-timeout-escalation.md`：更新当前 M3-R04 状态及 V11 说明。
- 本规格。

## 验收标准

- Given `REPORTED` 工单和配置阈值，When `created_at` 等于或早于截止时间且派单尚未发生或 `assigned_at` 到达截止时间时扫描，Then 记录包含实际阈值、阶段开始、截止与升级时间的 `ASSIGNMENT_TIMEOUT` 事件；及时离开阶段或只在截止时间后才到期的工单不记录。
- Given `IN_REPAIR` 工单，When `started_at` 等于或早于维修截止时间且仍在维修或 `completed_at` 到达截止时间时扫描，Then 记录 `REPAIR_TIMEOUT`；在维修阶段结束前未超时的工单不记录。
- Given 同一数据库重复或并发运行扫描，When 多次到期处理，Then 每个工单/阶段始终最多一条事件，后续扫描计数为零，工单字段保持不变。
- Given 未配置超时变量，When 执行 CLI，Then 使用 24/72 小时默认值；Given 配置合法覆盖值或非法值，When 扫描，Then 使用覆盖值或在连接数据库前以非零状态拒绝非法配置。
- Given 管理员具有 `repair:assign`，When 查询事件列表，Then 返回最新事件和稳定分页/上限；Given 无此权限或用户已禁用，Then 返回 403/401 且不泄露事件。
- Given V11 尚未应用或数据库不可用，When 扫描或查询，Then 明确失败，不创建空库、不伪报成功、不切换数据库。
- Given 已按部署说明配置 systemd timer，When timer 到期，Then service 调用同一数据库的单次 CLI；重复调用保持幂等。

## 验证与风险

使用隔离 SQLite 与真实 M3 迁移、权限和工单逻辑测试；执行 M3 测试、仓库 CI、Note/差异/责任组检查。Windows 本地无法直接完成 systemd 安装或服务启动，若 `systemd-analyze` 不可用则明确记录未运行。真实账号、Linux 主机和浏览器部署验收仍由环境负责人完成。

## 部署说明

1. 将 `deploy/systemd/campus-seat-m3-escalation.service` 和 `.timer` 复制到目标机 `/etc/systemd/system/`，修改 `User`、`Group`、`WorkingDirectory`、`ExecStart`、`ReadWritePaths`，与 FastAPI 主服务使用同一应用目录、虚拟环境、专用账号及 SQLite 文件目录。
2. 在目标机创建 root 管理的 `/etc/campus-seat-reservation/m3-escalation.env`，至少设置应用实际的绝对 `CAMPUS_DATABASE_PATH`；可选设置 `M3_ASSIGNMENT_TIMEOUT_HOURS`、`M3_REPAIR_TIMEOUT_HOURS`，省略时分别使用 24、72。不要将环境文件或数据库提交到仓库。
3. 先用 `systemd-analyze verify` 检查两个 unit，再执行 `systemctl daemon-reload` 与 `systemctl enable --now campus-seat-m3-escalation.timer`；用 `systemctl list-timers` 和 `journalctl -u campus-seat-m3-escalation.service` 检查调度及输出。
4. 在隔离验收库中手动启动 service，确认其读取的文件与应用共用数据库一致、超时事件只新增一次且工单字段不变。没有真实 Linux 目标机时只验证模板与 CLI，不声称部署完成。

## 实际结果

- `python -m pytest tests/m3/test_escalation.py -q`：7 passed，2 条现有 FastAPI/Starlette 依赖弃用警告。
- `node --test tests/m3/*.test.cjs`：49 passed。
- `git diff --cached --check`：提交前通过。
- `python scripts/ci.py`：通过责任组/Conventional Commits、Notes、Python 编译和全仓行为测试；725 passed，171.82 秒，保留 2 条现有依赖弃用警告。
- `systemd-analyze verify`、Linux service 启动及真实浏览器/账号验收：未运行；当前为 Windows 环境，没有目标 Linux 主机、部署账号或真实登录环境。
- PR [#67](https://github.com/lyjlyjlyjly/campus-seat-reservation/pull/67) 当前为 open；实现提交 head `e015460` 的两项 GitHub CI 检查已通过，人工审阅待完成。后续文档更补会触发新一轮检查。V11 独立跨组 schema review 尚无 GitHub review 记录。
